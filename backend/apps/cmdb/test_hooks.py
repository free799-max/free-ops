import os
from unittest import mock

import requests
from cryptography.fernet import Fernet
from django.db import transaction
from django.test import TestCase
from rest_framework.test import APIClient

from apps.secret.crypto import encrypt_str
from apps.secret.models import Secret, SecretAccessLog
from apps.task.models import TaskLog, TaskProject, TaskRepository, TaskRun, TaskTemplate, WorkPool
from apps.task.runner import execute_run
from apps.task.services.queue import claim_next

from .models import (
    AssetInstance,
    AssetModel,
    HookExecution,
    InstanceChange,
    ModelHook,
    ModelPermission,
    ModelSubscription,
)
from apps.users.models import Role, User


class ModelHookTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="hook_admin", password="pass1234", nickname="管理员"
        )
        cls.role = Role.objects.create(code="hook_ops", name="钩子运维")
        cls.user = User.objects.create_user(username="hook_user", password="pass1234")
        cls.user.roles.add(cls.role)
        cls.other_user = User.objects.create_user(username="hook_stranger", password="pass1234")

        cls.vm = AssetModel.objects.create(code="hook_vm", name="钩子主机")
        cls.vm.fields.create(code="name", name="名称", field_type="char", required=True, order=1)
        cls.vm.fields.create(code="ip", name="IP", field_type="char", order=2)
        cls.vm.fields.create(code="status", name="状态", field_type="char", order=3)
        cls.vm.fields.create(code="cpu", name="CPU", field_type="int", order=4)
        cls.vm.fields.create(code="pwd", name="密码", field_type="password", order=5)

        cls.project = TaskProject.objects.create(name="钩子任务项目")
        cls.repo = TaskRepository.objects.create(
            project=cls.project, name="repo", git_url="https://example.com/repo.git"
        )
        cls.template = TaskTemplate.objects.create(
            project=cls.project, name="重启服务", engine="ansible", repository=cls.repo,
            entrypoint="restart.yml",
            variable_schema=[
                {"name": "service_ip", "type": "string"},
                {"name": "count", "type": "number"},
            ],
        )

    def setUp(self):
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        WorkPool.objects.get_or_create(name="hook", defaults={"title": "模型钩子"})

    def _create_http_hook_api(self, **overrides):
        payload = {
            "model": self.vm.id,
            "name": "同步到外部",
            "action_type": "http",
            "events": ["create"],
            "sources": ["manual"],
            "action_config": {
                "method": "POST",
                "url": "https://ops.example.com/hook?ip={{ data.ip }}",
                "headers": {"Content-Type": "application/json"},
                "body_type": "json",
                "body": '{"event": "{{ event }}", "ip": "{{ data.ip }}"}',
            },
            "timeout_seconds": 20,
        }
        payload.update(overrides)
        resp = self.client.post("/api/cmdb/hooks/", payload, format="json")
        assert resp.status_code in (200, 201), resp.data
        return ModelHook.objects.get(pk=resp.json()["data"]["id"])

    def test_config_permissions_and_validation(self):
        ModelHook.objects.create(
            model=self.vm, name="h", action_type="http", events=["create"],
            sources=["manual"], action_config={"url": "https://example.com"},
        )
        resp = self.client.get(f"/api/cmdb/hooks/?model={self.vm.id}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.json()["data"]), 1)

        stranger = APIClient()
        stranger.force_authenticate(self.other_user)
        self.assertEqual(stranger.get("/api/cmdb/hooks/").status_code, 403)
        self.assertEqual(
            stranger.post("/api/cmdb/hooks/", {"model": self.vm.id}, format="json").status_code, 403
        )

        # 空事件、非法字段、内部模板拒绝
        bad_cases = [
            {"events": []},
            {"events": ["create"], "watch_fields": ["not_exist"]},
            {
                "action_type": "task", "events": ["create"], "template": None,
            },
        ]
        for extra in bad_cases:
            payload = {"model": self.vm.id, "name": "bad", "action_type": "http",
                       "events": ["create"], "action_config": {"url": "https://example.com"}}
            payload.update(extra)
            r = self.client.post("/api/cmdb/hooks/", payload, format="json")
            self.assertEqual(r.status_code, 400, extra)

        internal_template = TaskTemplate.objects.filter(engine="internal").first()
        if internal_template is None:
            internal_template = TaskTemplate.objects.create(
                project=self.project, name="内部任务", engine="internal"
            )
        r = self.client.post("/api/cmdb/hooks/", {
            "model": self.vm.id, "name": "内部任务钩子", "action_type": "task",
            "events": ["create"], "template": internal_template.id,
        }, format="json")
        self.assertEqual(r.status_code, 400)

        r = self.client.post("/api/cmdb/hooks/", {
            "model": self.vm.id, "name": "坏模板", "action_type": "http",
            "events": ["create"], "action_config": {"url": "https://example.com/{{ broken"},
        }, format="json")
        self.assertEqual(r.status_code, 400)

    def test_create_update_delete_lifecycle_and_rollback(self):
        hook = self._create_http_hook_api(
            events=["create", "update", "delete"],
            watch_fields=["ip"],
            conditions=[{"field": "status", "op": "ne", "value": "offline"}],
        )
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post("/api/cmdb/instances/", {
                "model": self.vm.code, "name": "web-1", "ip": "10.0.0.1", "status": "online", "cpu": 4,
            }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        inst_id = r.json()["data"]["id"]
        exec_rows = HookExecution.objects.filter(instance_id=inst_id)
        self.assertEqual(exec_rows.count(), 1)
        log = exec_rows.first()
        self.assertEqual(log.status, "queued")
        self.assertEqual(log.request_data["url"], "https://ops.example.com/hook?ip=10.0.0.1")
        self.assertEqual(log.request_data["body"]["event"], "create")
        self.assertTrue(TaskRun.objects.filter(pk=log.task_run_id, pool_id="hook",
                                               engine="cmdb_hook", trigger_type="hook").exists())

        # 只改 cpu 不触发 watch_fields=['ip']
        with self.captureOnCommitCallbacks(execute=True):
            self.client.patch(f"/api/cmdb/instances/{inst_id}/", {"cpu": 8}, format="json")
        self.assertEqual(HookExecution.objects.filter(instance_id=inst_id).count(), 1)

        # 改 status 触发条件排除 offline；改 ip 且满足条件时触发
        with self.captureOnCommitCallbacks(execute=True):
            self.client.patch(f"/api/cmdb/instances/{inst_id}/",
                              {"ip": "10.0.0.2", "status": "offline"}, format="json")
        self.assertEqual(HookExecution.objects.filter(instance_id=inst_id).count(), 1)

        with self.captureOnCommitCallbacks(execute=True):
            self.client.patch(f"/api/cmdb/instances/{inst_id}/",
                              {"ip": "10.0.0.3", "status": "online"}, format="json")
        upd_logs = HookExecution.objects.filter(instance_id=inst_id, event="update")
        self.assertEqual(upd_logs.count(), 1)
        self.assertEqual(upd_logs.first().request_data["body"]["ip"], "10.0.0.3")
        # update 的 data 为全量字段，未修改的字段也可引用
        self.assertEqual(upd_logs.first().context_snapshot["data"]["cpu"], 8)

        # 回滚触发 update 事件
        with self.captureOnCommitCallbacks(execute=True):
            self.client.patch(f"/api/cmdb/instances/{inst_id}/", {"ip": "10.0.0.9"}, format="json")
        self.assertEqual(HookExecution.objects.filter(instance_id=inst_id, event="update").count(), 2)

        # 删除后实例行不存在，但钩子日志仍保留 instance_id 与快照
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.delete(f"/api/cmdb/instances/{inst_id}/")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(AssetInstance.objects.filter(pk=inst_id).exists())
        del_log = HookExecution.objects.filter(instance_id=inst_id, event="delete").first()
        self.assertIsNotNone(del_log)
        self.assertEqual(del_log.request_data["body"]["ip"], "10.0.0.9")
        self.assertEqual(del_log.instance_label, "web-1")

    def test_rollback_transaction_does_not_fire_hook(self):
        self._create_http_hook_api(events=["create"])
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    self.client.post("/api/cmdb/instances/", {
                        "model": self.vm.code, "name": "rollback-vm", "ip": "1.1.1.1",
                    }, format="json")
                    raise RuntimeError("force rollback")
            except RuntimeError:
                pass
        self.assertEqual(AssetInstance.objects.count(), 0)
        self.assertEqual(InstanceChange.objects.count(), 0)
        self.assertFalse(HookExecution.objects.exists())

    def test_sync_source_and_bulk_create(self):
        from .hooks.service import dispatch_hook_event

        hook = self._create_http_hook_api(events=["create"], sources=["manual"])
        inst = AssetInstance.objects.create(model=self.vm, created_by=self.admin)
        with self.captureOnCommitCallbacks(execute=True):
            dispatch_hook_event(self.vm, "create", [{
                "instance_id": inst.pk, "data": {"name": "a", "ip": "1.1.1.1"},
            }], operator=self.admin, source="sync")
        self.assertEqual(HookExecution.objects.count(), 0)

        hook.sources = ["manual", "sync"]
        hook.save(update_fields=["sources"])
        with self.captureOnCommitCallbacks(execute=True):
            dispatch_hook_event(self.vm, "create", [{
                "instance_id": inst.pk, "data": {"name": "a", "ip": "1.1.1.1"},
            }], operator=self.admin, source="sync")
        log = HookExecution.objects.get()
        self.assertEqual(log.source, "sync")

        # 批量导入
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post("/api/cmdb/instances/bulk-create/", {
                "model": self.vm.code,
                "rows": [{"name": "b1", "ip": "2.2.2.1"}, {"name": "b2", "ip": "2.2.2.2"}],
            }, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(HookExecution.objects.filter(source="manual", event="create").count(), 2)

    def test_password_and_header_masking_and_secret_resolution(self):
        with mock.patch.dict(os.environ, {"SECRET_ENCRYPTION_KEY": Fernet.generate_key().decode()}):
            secret = Secret.objects.create(
                name="hook-token", secret_type="token", value=encrypt_str("tok_super_secret_9999")
            )
            hook = self._create_http_hook_api(
                action_config={
                    "method": "POST",
                    "url": "https://ops.example.com/api",
                    "headers": {
                        "Authorization": f"Bearer secret://{secret.id}",
                        "X-Api-Key": "plain-key-123",
                    },
                    "body_type": "json",
                    "body": '{"ip": "{{ data.ip }}", "pwd": "{{ data.pwd | default("none") }}"}',
                },
            )
            with self.captureOnCommitCallbacks(execute=True):
                r = self.client.post("/api/cmdb/instances/", {
                    "model": self.vm.code, "name": "sec-vm", "ip": "10.1.1.1", "pwd": "should_not_leak",
                }, format="json")
            self.assertEqual(r.status_code, 201)
            log = HookExecution.objects.get(instance_id=r.json()["data"]["id"])
            self.assertNotIn("should_not_leak", str(log.request_data))
            self.assertNotIn("should_not_leak", str(log.context_snapshot))

            fake_resp = mock.Mock(status_code=200, text='{"ok": true, "echo": "tok_super_secret_9999"}')
            with mock.patch("apps.cmdb.hooks.executor.requests.request", return_value=fake_resp) as req_mock:
                claimed = claim_next("worker-hook-1", pool="hook")
                self.assertIsNotNone(claimed)
                execute_run(claimed.pk, worker_id="worker-hook-1")

            log.refresh_from_db()
            self.assertEqual(log.status, "success")
            self.assertEqual(log.response_status, 200)
            self.assertNotIn("tok_super_secret_9999", log.response_body)
            self.assertIn("***", log.response_body)
            self.assertEqual(log.duration_ms, 0)
            self.assertIsNotNone(log.started_at)
            self.assertIsNotNone(log.finished_at)

            sent_kwargs = req_mock.call_args.kwargs
            self.assertEqual(sent_kwargs["headers"]["Authorization"], "Bearer tok_super_secret_9999")
            self.assertIn(b'"ip": "10.1.1.1"', sent_kwargs["data"])

            # 密钥访问审计写入 use
            self.assertTrue(SecretAccessLog.objects.filter(secret=secret, action="use").exists())
            # 任务平台日志也不含明文 token
            logs_text = "".join(TaskLog.objects.filter(run_id=log.task_run_id).values_list("content", flat=True))
            self.assertNotIn("tok_super_secret_9999", logs_text)
            self.assertIn("***", logs_text)

            # API 返回的请求头遮盖敏感值
            r = self.client.get(f"/api/cmdb/hook-executions/?instance_id={log.instance_id}")
            self.assertEqual(r.status_code, 200)
            row = r.json()["data"]["list"][0]
            self.assertEqual(row["request_data"]["headers"]["Authorization"], "***")
            self.assertEqual(row["request_data"]["headers"]["X-Api-Key"], "***")

    def test_http_failure_and_retry(self):
        hook = self._create_http_hook_api(action_config={
            "method": "GET", "url": "https://ops.example.com/fail",
            "headers": {}, "body_type": "json", "body": "", "expected_status": [201],
        })
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post("/api/cmdb/instances/", {
                "model": self.vm.code, "name": "fail-vm", "ip": "10.0.0.99",
            }, format="json")
        self.assertEqual(r.status_code, 201)
        log = HookExecution.objects.get(hook=hook)
        fake_resp = mock.Mock(status_code=500, text="internal error")
        with mock.patch("apps.cmdb.hooks.executor.requests.request", return_value=fake_resp):
            claimed = claim_next("worker-hook-2", pool="hook")
            execute_run(claimed.pk, worker_id="worker-hook-2")
        log.refresh_from_db()
        self.assertEqual(log.status, "failed")
        self.assertEqual(log.response_status, 500)
        self.assertIn("500", log.error)

        # failed 为终态，可以重试
        r = self.client.post(f"/api/cmdb/hook-executions/{log.id}/retry/")
        self.assertEqual(r.status_code, 202, r.data)
        new_log = HookExecution.objects.exclude(pk=log.pk).get()
        self.assertEqual(new_log.retry_of_id, log.id)
        self.assertEqual(new_log.source, "retry")
        self.assertEqual(new_log.request_data["url"], "https://ops.example.com/fail")
        self.assertNotEqual(new_log.task_run_id, log.task_run_id)

        # 网络异常也收口为 failed
        with mock.patch("apps.cmdb.hooks.executor.requests.request",
                        side_effect=requests.ConnectionError("conn refused")):
            claimed = claim_next("worker-hook-2", pool="hook")
            execute_run(claimed.pk, worker_id="worker-hook-2")
        new_log.refresh_from_db()
        self.assertEqual(new_log.status, "failed")
        self.assertIn("conn refused", new_log.error)
        self.assertEqual(new_log.task_run.status, "failed")

    def test_task_action_and_status_sync_and_view_permissions(self):
        self._create_http_hook_api(
            name="重启任务钩子", action_type="task", template=self.template.id,
            action_config={
                "mode": "apply",
                "inputs": {"service_ip": "{{ data.ip }}", "count": "{{ data.cpu }}"},
                "target_hosts": [{"resource": "cloud_vm", "value": "{{ data.ip }}", "label": "{{ data.name }}"}],
            },
            events=["create"],
        )
        ModelSubscription.objects.create(model=self.vm, user=self.user)
        ModelPermission.objects.create(
            role=self.role, model=self.vm, can_view=True, can_change=True, can_add=True,
        )

        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post("/api/cmdb/instances/", {
                "model": self.vm.code, "name": "task-vm", "ip": "10.9.9.1", "cpu": 4,
            }, format="json")
        self.assertEqual(r.status_code, 201)
        inst_id = r.json()["data"]["id"]
        log = HookExecution.objects.get(instance_id=inst_id, action_type="task")
        self.assertEqual(log.status, "queued")
        run = log.task_run
        self.assertEqual(run.pool_id, "default")
        self.assertEqual(run.trigger_type, "hook")
        self.assertEqual(run.inputs["service_ip"], "10.9.9.1")
        self.assertEqual(run.inputs["count"], "4")
        self.assertEqual(run.input_snapshot["count"], 4)
        self.assertEqual(run.target_hosts[0]["value"], "10.9.9.1")

        # 实例维度查看（订阅用户可见）
        user_client = APIClient()
        user_client.force_authenticate(self.user)
        r = user_client.get(f"/api/cmdb/hook-executions/?instance_id={inst_id}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["data"]["total"], 1)
        # 非管理员不能查模型级列表
        self.assertEqual(user_client.get("/api/cmdb/hook-executions/").status_code, 403)
        # 管理员可以按模型/钩子查
        self.assertEqual(self.client.get(f"/api/cmdb/hook-executions/?model={self.vm.id}").status_code, 200)

        # 未订阅用户不能看实例记录
        stranger_client = APIClient()
        stranger_client.force_authenticate(self.other_user)
        self.assertEqual(
            stranger_client.get(f"/api/cmdb/hook-executions/?instance_id={inst_id}").status_code, 403
        )

        # TaskRun 失败 -> 查询时惰性同步到 HookExecution
        run.status = "failed"
        run.error = "ansible failed"
        run.save(update_fields=["status", "error"])
        r = user_client.get(f"/api/cmdb/hook-executions/?instance_id={inst_id}")
        row = r.json()["data"]["list"][0]
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["error"], "ansible failed")

        # 有 can_change 权限的用户可以重试任务钩子
        r = user_client.post(f"/api/cmdb/hook-executions/{log.id}/retry/")
        self.assertEqual(r.status_code, 202, r.data)
        self.assertEqual(HookExecution.objects.filter(instance_id=inst_id, source="retry").count(), 1)

    def test_test_endpoint_bypasses_filters(self):
        hook = self._create_http_hook_api(events=["delete"], conditions=[{"field": "status", "op": "eq", "value": "never"}])
        inst = AssetInstance.objects.create(model=self.vm, created_by=self.admin)
        r = self.client.post(f"/api/cmdb/hooks/{hook.id}/test/", {"event": "create"}, format="json")
        self.assertEqual(r.status_code, 202, r.data)
        log = HookExecution.objects.get(pk=r.json()["data"]["id"])
        self.assertEqual(log.source, "test")
        self.assertEqual(log.event, "create")
        self.assertEqual(log.instance_id, inst.pk)
        self.assertTrue(AssetInstance.objects.filter(pk=inst.pk).exists())

    def test_task_action_without_target_hosts(self):
        self._create_http_hook_api(
            name="本地参数任务", action_type="task", template=self.template.id,
            action_config={
                "mode": "apply",
                "inputs": {"service_ip": "{{ data.ip }}"},
            },
            events=["create"],
        )
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post("/api/cmdb/instances/", {
                "model": self.vm.code, "name": "no-target-vm", "ip": "10.9.9.8",
            }, format="json")
        self.assertEqual(r.status_code, 201)
        log = HookExecution.objects.get(action_type="task")
        self.assertEqual(log.status, "queued", log.error)
        run = log.task_run
        self.assertEqual(run.target_hosts, [])
        self.assertEqual(run.inputs["service_ip"], "10.9.9.8")

        r = self.client.post(f"/api/task/runs/{run.id}/retry/", {}, format="json")
        self.assertEqual(r.status_code, 202, r.data)
        retried = TaskRun.objects.get(retry_of_id=run.id)
        self.assertEqual(retried.target_hosts, [])
        self.assertEqual(retried.inputs["service_ip"], "10.9.9.8")
