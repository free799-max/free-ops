import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import yaml
from django.test import SimpleTestCase, TestCase
from django.utils import timezone as dj_timezone
from rest_framework.test import APIClient

from apps.cmdb.models import (
    AssetInstance, AssetModel, InstanceValue, ModelField, ModelSubscription,
)
from apps.users.models import User

from .engines.ansible import AnsibleEngine
from .engines.base import ExecutionContext
from .models import (
    TaskEnvironment, TaskLog, TaskProject, TaskRepository, TaskRun,
    TaskSchedule, TaskTemplate,
)
from .runner import _cleanup_sensitive_files
from .serializers import TaskRunSerializer
from .services import queue
from .services.cron import next_run_time, validate_cron
from .services.inventory import TargetValidationError
from .services.logs import ANSI_RE, RunLogger
from .services.schedule import process_due
from .services.secrets import redact
from .services.variables import build_context, render_text


def create_cmdb_host():
    model = AssetModel.objects.create(code="vm", name="虚拟机")
    value_field = ModelField.objects.create(
        model=model, code="hostname", name="主机标识", field_type="char",
        unique_in_model=True)
    name_field = ModelField.objects.create(
        model=model, code="name", name="名称", field_type="char")
    ModelField.objects.create(model=model, code="ip", name="IP", field_type="char")
    model.display_field = name_field
    model.save(update_fields=["display_field"])
    instance = AssetInstance.objects.create(model=model)
    InstanceValue.objects.create(
        instance=instance, field=value_field, value="vm-1")
    InstanceValue.objects.create(
        instance=instance, field=name_field, value="VM 1")
    return {"resource": "vm", "value": "vm-1", "label": "VM 1"}


class VariableTests(TestCase):
    def setUp(self):
        self.project = TaskProject.objects.create(name="p")
        self.repo = TaskRepository.objects.create(
            project=self.project, name="r",
            git_url="https://example.com/r.git")
        self.env = TaskEnvironment.objects.create(
            project=self.project, name="dev",
            variables={"NAME": "from-env", "EXTRA": "e"})
        self.template = TaskTemplate.objects.create(
            project=self.project, name="t", engine="ansible",
            repository=self.repo, entrypoint="site.yml",
            environment=self.env,
            variable_schema=[
                {"name": "NAME", "type": "string", "default": "from-schema"},
                {"name": "COUNT", "type": "number", "default": 1},
                {"name": "FLAG", "type": "bool", "default": False},
            ])

    def test_precedence(self):
        context, _, errors = build_context(
            self.template, {"NAME": "from-input"},
            builtins={"TASK_PROJECT": "p"})
        self.assertEqual(errors, [])
        self.assertEqual(context["NAME"], "from-input")
        self.assertEqual(context["EXTRA"], "e")
        self.assertEqual(context["COUNT"], 1)

    def test_builtin_is_reserved(self):
        context, _, errors = build_context(
            self.template, {"TASK_PROJECT": "hack"}, builtins={"TASK_PROJECT": "p"})
        self.assertEqual(errors, [])
        self.assertEqual(context["TASK_PROJECT"], "p")

    def test_render(self):
        rendered = render_text("hello ${NAME} {{ COUNT }}",
                               {"NAME": "x", "COUNT": 2})
        self.assertEqual(rendered, 'hello x 2')

    def test_sensitive_requires_secret_ref(self):
        self.template.variable_schema = [
            {"name": "TOKEN", "type": "secret", "default": "plain-text"},
        ]
        self.template.save(update_fields=["variable_schema"])
        _, _, errors = build_context(self.template, {})
        self.assertTrue(any("secret://" in item for item in errors))

        self.template.variable_schema = [
            {"name": "TOKEN", "type": "secret", "default": "secret://1"},
        ]
        self.template.save(update_fields=["variable_schema"])
        _, _, errors = build_context(self.template, {})
        self.assertEqual(errors, [])


class UtilityTests(TestCase):
    def test_redact(self):
        self.assertEqual(redact("token abc12345 end", ["abc12345"]),
                         "token *** end")

    def test_ansi(self):
        self.assertEqual(ANSI_RE.sub("", "\x1b[31merror\x1b[0m"), "error")

    def test_cron(self):
        self.assertEqual(validate_cron("*/5 * * * *"), [])
        self.assertTrue(validate_cron("bad"))
        base = datetime(2026, 1, 1, 0, 1, tzinfo=timezone.utc)
        result = next_run_time("*/5 * * * *", base, "UTC")
        self.assertEqual(result, datetime(2026, 1, 1, 0, 5, tzinfo=timezone.utc))


class QueueTests(TestCase):
    def setUp(self):
        self.project = TaskProject.objects.create(name="q")
        self.repo = TaskRepository.objects.create(
            project=self.project, name="r",
            git_url="https://example.com/r.git")
        self.template = TaskTemplate.objects.create(
            project=self.project, name="t", engine="ansible",
            repository=self.repo, entrypoint="site.yml")
        self.target = {"resource": "vm", "value": "vm-1", "label": "VM 1"}

    def test_claim_and_finish(self):
        run = queue.create_run(
            self.template, target_hosts=[self.target], mode="plan")
        self.assertEqual(run.status, "queued")
        self.assertEqual(run.target_hosts, [self.target])
        claimed = queue.claim_next("worker-1", lease_seconds=60)
        self.assertEqual(claimed.id, run.id)
        self.assertEqual(claimed.status, "preparing")
        self.assertTrue(queue.heartbeat(run.id, "worker-1"))
        queue.finish_run(run.id, "success", summary={"ok": True})
        run.refresh_from_db()
        self.assertEqual(run.status, "success")
        self.assertTrue(run.summary["ok"])

    def test_reap_expired(self):
        run = queue.create_run(self.template, target_hosts=[self.target])
        queue.claim_next("worker-1", lease_seconds=60)
        TaskRun.objects.filter(pk=run.id).update(
            lease_expires_at=dj_timezone.now() - timedelta(minutes=1))
        self.assertEqual(queue.reap_expired_leases(), 1)
        run.refresh_from_db()
        self.assertEqual(run.status, "failed")

    def test_ansible_requires_targets(self):
        with self.assertRaises(TargetValidationError):
            queue.create_run(self.template, target_hosts=[])


class ApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="task-api", password="task-api-pass", is_staff=True,
            is_superuser=True)
        self.project = TaskProject.objects.create(name="api-project")
        self.repo = TaskRepository.objects.create(
            project=self.project, name="api-repo",
            git_url="https://example.com/r.git")
        self.template = TaskTemplate.objects.create(
            project=self.project, name="api-template", engine="ansible",
            repository=self.repo, entrypoint="site.yml",
            variable_schema=[{"name": "X", "type": "string", "default": "1"}])
        self.target = create_cmdb_host()
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_read_and_run_endpoints(self):
        response = self.client.get("/api/task/templates/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], 0)
        self.assertNotIn("inventory", response.json()["data"]["list"][0])

        run = queue.create_run(
            self.template, target_hosts=[self.target], mode="plan")
        response = self.client.get(f"/api/task/runs/{run.id}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["id"], run.id)
        self.assertEqual(response.json()["data"]["target_hosts"], [self.target])

        response = self.client.get(f"/api/task/runs/{run.id}/logs/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["items"], [])

        response = self.client.post(
            f"/api/task/templates/{self.template.id}/run/",
            {"mode": "plan", "inputs": {}, "target_hosts": [self.target]},
            format="json")
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["data"]["status"], "queued")
        self.assertEqual(response.json()["data"]["target_hosts"], [self.target])

    def test_run_debug_flag_passthrough(self):
        response = self.client.post(
            f"/api/task/templates/{self.template.id}/run/",
            {"mode": "plan", "inputs": {}, "target_hosts": [self.target],
             "debug": True},
            format="json")
        self.assertEqual(response.status_code, 202)
        self.assertTrue(response.json()["data"]["debug"])

        run = queue.create_run(
            self.template, target_hosts=[self.target], debug=True)
        response = self.client.get(f"/api/task/runs/{run.id}/")
        self.assertTrue(response.json()["data"]["debug"])

        response = self.client.post(f"/api/task/runs/{run.id}/retry/")
        self.assertEqual(response.status_code, 202)
        retried = TaskRun.objects.get(id=response.json()["data"]["id"])
        self.assertTrue(retried.debug)

    def test_run_rejects_empty_targets(self):
        count = TaskRun.objects.count()
        response = self.client.post(
            f"/api/task/templates/{self.template.id}/run/",
            {"target_hosts": []}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("不能为空", response.json()["message"])
        self.assertEqual(TaskRun.objects.count(), count)

    def test_retry_copies_and_revalidates_targets(self):
        source = queue.create_run(self.template, target_hosts=[self.target])
        with mock.patch(
                "apps.task.views.validate_target_hosts",
                wraps=__import__("apps.task.views", fromlist=["validate_target_hosts"]).validate_target_hosts) as validate:
            response = self.client.post(f"/api/task/runs/{source.id}/retry/")
        self.assertEqual(response.status_code, 202)
        validate.assert_called_once()
        retried = TaskRun.objects.get(id=response.json()["data"]["id"])
        self.assertEqual(retried.target_hosts, [self.target])

        InstanceValue.objects.filter(field__code="hostname").delete()
        response = self.client.post(f"/api/task/runs/{source.id}/retry/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("不存在", response.json()["message"])

    def test_schedule_save_and_run_now(self):
        response = self.client.post("/api/task/schedules/", {
            "template": self.template.id, "name": "hourly", "cron": "0 * * * *",
            "timezone": "UTC", "target_hosts": [self.target],
        }, format="json")
        self.assertEqual(response.status_code, 201)
        schedule = TaskSchedule.objects.get(name="hourly")
        self.assertEqual(schedule.target_hosts, [self.target])

        response = self.client.post(f"/api/task/schedules/{schedule.id}/run_now/")
        self.assertEqual(response.status_code, 202)
        run = TaskRun.objects.get(id=response.json()["data"]["id"])
        self.assertEqual(run.target_hosts, [self.target])

    def test_due_schedule_passes_targets(self):
        schedule = TaskSchedule.objects.create(
            template=self.template, cron="* * * * *", timezone="UTC",
            target_hosts=[self.target], created_by=self.user,
            next_run_at=dj_timezone.now() - timedelta(minutes=1))
        created = process_due(now=dj_timezone.now())
        self.assertEqual(len(created), 1)
        run = TaskRun.objects.get(id=created[0])
        self.assertEqual(run.target_hosts, [self.target])
        schedule.refresh_from_db()
        self.assertIsNotNone(schedule.next_run_at)

    def test_host_options_require_subscription_and_support_search(self):
        viewer = User.objects.create_user(
            username="host-viewer", password="pass", is_staff=True)
        self.client.force_authenticate(user=viewer)
        response = self.client.get(
            "/api/task/templates/host_options/", {"resource": "vm"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["items"], [])
        self.assertEqual(response.json()["data"]["total"], 0)

        model = AssetModel.objects.get(code="vm")
        ModelSubscription.objects.create(model=model, user=viewer)
        response = self.client.get(
            "/api/task/templates/host_options/",
            {"resource": "vm", "search": "VM"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["items"], [self.target])
        self.assertEqual(response.json()["data"]["total"], 1)
        response = self.client.get(
            "/api/task/templates/host_options/",
            {"resource": "vm", "search": "not-found"})
        self.assertEqual(response.json()["data"]["items"], [])
        self.assertEqual(response.json()["data"]["total"], 0)

    def test_host_options_paginate_by_resource(self):
        model = AssetModel.objects.get(code="vm")
        value_field = ModelField.objects.get(model=model, code="hostname")
        name_field = ModelField.objects.get(model=model, code="name")
        for index in range(4):
            instance = AssetInstance.objects.create(model=model)
            InstanceValue.objects.create(
                instance=instance, field=value_field, value=f"page-{index}")
            InstanceValue.objects.create(
                instance=instance, field=name_field, value=f"Page {index}")

        first = self.client.get(
            "/api/task/templates/host_options/",
            {"resource": "vm", "limit": 2})
        data = first.json()["data"]
        self.assertEqual(data["total"], 5)
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual([item["value"] for item in data["items"]],
                         ["vm-1", "page-0"])

        second = self.client.get(
            "/api/task/templates/host_options/",
            {"resource": "vm", "limit": 2, "offset": 2})
        data = second.json()["data"]
        self.assertEqual(data["total"], 5)
        self.assertEqual([item["value"] for item in data["items"]],
                         ["page-1", "page-2"])

        self.assertEqual(
            self.client.get(
                "/api/task/templates/host_options/",
                {"resource": "cloud_vm"}).json()["data"]["items"], [])


class EngineDebugTests(SimpleTestCase):
    def _ctx(self, debug):
        from types import SimpleNamespace

        return SimpleNamespace(
            run=SimpleNamespace(debug=debug),
            template=SimpleNamespace(engine_options={}),
            extras={"ansible_bin": "ansible-playbook"},
        )

    def test_ansible_debug_adds_verbosity(self):
        argv = AnsibleEngine()._base_argv(
            self._ctx(True), "inventory.yml", "site.yml", "vars.json")
        self.assertIn("-vvv", argv)

        argv = AnsibleEngine()._base_argv(
            self._ctx(False), "inventory.yml", "site.yml", "vars.json")
        self.assertNotIn("-vvv", argv)

    def test_ansible_version_label_condensed(self):
        output = (
            "ansible-playbook [core 2.21.5]\n"
            "  config file = /repo/ansible.cfg\n"
            "  python version = 3.12.3 (main, Aug 31 2026) [GCC 13.3.0]\n"
            "  jinja version = 3.1.6\n"
        )
        self.assertEqual(
            AnsibleEngine._version_label(output),
            "ansible-playbook [core 2.21.5] · python 3.12.3")
        self.assertEqual(
            AnsibleEngine._version_label("\n  ansible-playbook 2.21.5\n"),
            "ansible-playbook 2.21.5")

    def _preflight_ctx(self, debug):
        from types import SimpleNamespace

        logs = []
        ctx = SimpleNamespace(
            run=SimpleNamespace(debug=debug, id=1),
            template=SimpleNamespace(engine_options={}),
            extras={}, env={}, workspace=Path("ws"),
            system=logs.append,
            binary=lambda name, extra=(): "ansible-playbook",
        )
        return ctx, logs

    def _run_preflight(self, debug):
        from .engines.base import CommandResult

        version_output = (
            "ansible-playbook [core 2.21.5]\n"
            "  config file = /repo/ansible.cfg\n"
            "  python version = 3.12.3 (main, Aug 31 2026)\n"
        )
        ctx, logs = self._preflight_ctx(debug)
        engine = AnsibleEngine()
        with mock.patch.object(
                engine, "_playbook", return_value=Path("site.yml")), \
                mock.patch.object(
                    engine, "_inventory", return_value=Path("inventory.yml")), \
                mock.patch.object(
                    engine, "_extra_vars", return_value=Path("vars.json")), \
                mock.patch(
                    "apps.task.engines.ansible.CommandRunner") as runner_cls:
            runner_cls.return_value.capture.return_value = CommandResult(
                exit_code=0, output=version_output)
            engine.preflight(ctx)
            return logs, runner_cls.return_value

    def test_preflight_quiet_when_debug_off(self):
        logs, runner = self._run_preflight(False)
        self.assertEqual(logs, [
            "[INFO] ansible-playbook [core 2.21.5] · python 3.12.3\n",
            "[INFO] playbook 语法检查通过\n",
        ])
        for call in runner.capture.call_args_list:
            self.assertFalse(call.kwargs.get("log_command", True))
            self.assertFalse(call.kwargs.get("log_output", False))

    def test_preflight_verbose_when_debug_on(self):
        logs, runner = self._run_preflight(True)
        self.assertEqual(logs, [])
        for call in runner.capture.call_args_list:
            self.assertTrue(call.kwargs["log_command"])
            self.assertTrue(call.kwargs["log_output"])


class AnsibleInventoryTests(TestCase):
    def setUp(self):
        self.project = TaskProject.objects.create(name="engine")
        self.repo = TaskRepository.objects.create(
            project=self.project, name="repo",
            git_url="https://example.com/r.git")
        self.template = TaskTemplate.objects.create(
            project=self.project, name="dynamic", engine="ansible",
            repository=self.repo, entrypoint="site.yml",
            engine_options={
                "inventory_inline": "all:\n  hosts:\n    localhost:\n",
                "inventory_file": "legacy.yml", "forks": 7,
            })
        self.targets = [
            {"resource": "vm", "value": "password-host", "label": "密码主机"},
            {"resource": "vm", "value": "key-host", "label": "私钥主机"},
        ]
        self.run = queue.create_run(self.template, target_hosts=self.targets)
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.workspace = Path(self.tempdir.name)
        self.repo_root = self.workspace / "repo"
        self.repo_root.mkdir()
        (self.repo_root / "legacy.yml").write_text(
            "all:\n  hosts:\n    legacy:\n", encoding="utf-8")
        self.logger = RunLogger(self.run.id)
        self.ctx = ExecutionContext(
            run=self.run, template=self.template, workspace=self.workspace,
            repo_root=self.repo_root, workdir=self.repo_root, context={},
            sensitive_names=set(), secret_values=[], logger=self.logger,
            deadline=dj_timezone.now() + timedelta(hours=1))

    @mock.patch("apps.task.engines.ansible.resolve_host_credential")
    def test_dynamic_password_and_key_inventory_and_cleanup(self, resolve):
        password = "pw-super-secret"
        private_key = "-----BEGIN PRIVATE KEY-----\nprivate-secret\n-----END PRIVATE KEY-----"
        passphrase = "key-passphrase"
        resolve.side_effect = [
            ({
                "value": "password-host", "label": "密码主机",
                "addr": "10.0.0.1", "port": 22, "user": "root",
                "auth_type": "password", "password": password, "key": "",
                "passphrase": "", "become": "", "become_user": "",
            }, None),
            ({
                "value": "key-host", "label": "私钥主机",
                "addr": "10.0.0.2", "port": 2222, "user": "ubuntu",
                "auth_type": "key", "password": "", "key": private_key,
                "passphrase": passphrase, "become": "", "become_user": "",
            }, None),
        ]

        inventory = AnsibleEngine()._inventory(self.ctx)
        self.assertEqual(inventory, self.workspace / "inventory.yml")
        data = yaml.safe_load(inventory.read_text(encoding="utf-8"))
        hosts = data["all"]["hosts"]
        self.assertEqual(set(hosts), {"h0", "h1"})
        self.assertNotIn("localhost", hosts)
        self.assertNotIn("legacy", hosts)
        self.assertEqual(hosts["h0"]["ansible_password"], password)
        self.assertEqual(hosts["h1"]["ansible_port"], 2222)
        self.assertEqual(hosts["h1"]["ansible_ssh_pass"], passphrase)
        key_path = Path(hosts["h1"]["ansible_ssh_private_key_file"])
        self.assertEqual(key_path, self.workspace / "id-h1")
        self.assertEqual(key_path.read_text(encoding="utf-8"), private_key + "\n")
        self.assertEqual(
            resolve.call_args_list[0].kwargs["source"], f"task:{self.run.id}")

        for secret in (password, private_key, passphrase):
            self.assertIn(secret, self.ctx.secret_values)
            self.assertIn(secret, self.logger.secret_values)
        self.logger.system(f"echo {password} {private_key} {passphrase}\n")
        self.logger.close()
        log_text = "".join(
            TaskLog.objects.filter(run=self.run).values_list("content", flat=True))
        for secret in (password, private_key, passphrase):
            self.assertNotIn(secret, log_text)
            self.assertNotIn(secret, json.dumps(self.run.input_snapshot))
            self.assertNotIn(secret, json.dumps(TaskRunSerializer(self.run).data))
        self.assertIn("***", log_text)

        repo_file = self.repo_root / "inventory.yml"
        repo_file.write_text("repository file", encoding="utf-8")
        self.ctx.extras["sensitive_files"].append(repo_file)
        self.assertTrue(inventory.exists())
        self.assertTrue(key_path.exists())
        _cleanup_sensitive_files(self.ctx)
        self.assertFalse(inventory.exists())
        self.assertFalse(key_path.exists())
        self.assertTrue(repo_file.exists())
        self.assertTrue((self.repo_root / "legacy.yml").exists())

    @mock.patch("apps.task.engines.ansible.resolve_host_credential")
    def test_credential_error_identifies_target(self, resolve):
        resolve.return_value = (None, "未配置关联密钥")
        with self.assertRaisesMessage(
                Exception, "vm:password-host 认证解析失败"):
            AnsibleEngine()._inventory(self.ctx)
