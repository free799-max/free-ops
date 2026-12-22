from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.secret.models import Secret, SecretAccessLog
from apps.secret.services import encode_secret_payload
from apps.users.models import User
from .models import (
    AssetInstance, AssetModel, InstanceChange, InstanceRelation, ModelGroup, ModelRelation,
    ModelRelationBinding, SyncBinding, SyncSource, SyncRun, SyncObservation,
)
from .serializers import read_instance_values, write_instance_values
from .sync.catalog import SyncError
from .sync.providers import numbered_pages
from .sync.reconcile import confirm
from apps.task.runner import execute_run
from apps.task.models import TaskProject, TaskRun, TaskSchedule, TaskTemplate
from apps.task.services.queue import claim_next, reap_expired_leases
from apps.task.services.schedule import process_due

BASE = "/api/cmdb/sync/"


def process_one():
    task = claim_next("test-worker", pool="cmdb")
    if not task:
        return False
    execute_run(task.pk, worker_id=task.worker_id)
    return True


class AssetSyncTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(username="root", password="test")
        cls.secret = Secret.objects.create(name="云账号", secret_type="access_key",
            metadata={"access_key_id": "id"}, value=encode_secret_payload(
                "access_key", {"secret_access_key": "sample-secret"}))
        cls.vm = AssetModel.objects.create(code="cloud_vm", name="云主机")
        cls.vpc = AssetModel.objects.create(code="vpc", name="网络")
        cls.subnet = AssetModel.objects.create(code="subnet", name="子网")
        cls.pm = AssetModel.objects.create(code="physical_machine", name="物理机")
        for model, keys in [(cls.vm, "instance_id name provider private_ip owner"),
                            (cls.vpc, "vpc_id name"), (cls.subnet, "subnet_id name"),
                            (cls.pm, "sn name ip bmc_ip")]:
            for key in keys.split():
                model.fields.create(code=key, name=key, field_type="char", required=key == "name")
        cls.subnet.fields.create(code="vpc", name="网络", field_type="ref",
                                 ref_model=cls.vpc, required=True)
        ModelRelationBinding.objects.create(source_model=cls.vpc, target_model=cls.subnet,
            relation=ModelRelation.objects.create(code="contain", name="包含"), cardinality="one_to_many")

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def post(self, path, body=None, expected=200):
        res = self.client.post(BASE + path + "/", body or {}, format="json")
        self.assertEqual(res.status_code, expected, res.data)
        return res.json().get("data")

    def apply(self, run, ids=None, expected=200):
        run_id = getattr(run, "pk", None) or run["id"]
        if expected == 200:
            return confirm(run_id, self.admin, ids)
        with self.assertRaises(SyncError):
            confirm(run_id, self.admin, ids)

    def create_source(self, kinds=None, platform_mapping=None, **options):
        inventory = kinds == ["physical_machine"]
        source = self.post("sources", dict(name="test", provider="inventory" if inventory else "aws",
            account="123", region="west", secret=None if inventory else self.secret.pk,
            networks=["10.1.0.0/24"], excluded=["10.1.0.1/32"],
            kinds=kinds or ["cloud_vm"], **options), 201)
        if platform_mapping:
            self.post("sources/platform-mapping", {"provider": source["provider"], "mapping": platform_mapping})
        return source["id"]

    def preview(self, source_id, rows):
        result = self.post(f"sources/{source_id}/preview", expected=202)
        with patch.dict("apps.cmdb.sync.providers.CONNECTORS", {"aws": lambda *args: iter(rows)}):
            self.assertTrue(process_one())
        run = SyncRun.objects.get(pk=result["id"])
        self.assertIn(run.status, ("ready", "applied"), run.error)
        return run

    def test_run_queries_apply_before_pagination_and_keep_section_scope(self):
        cloud = SyncSource.objects.get(pk=self.create_source())
        wanted = SyncRun.objects.create(source=cloud, operator=self.admin, trigger="cron", status="ready")
        for external_id in ("a", "b"):
            wanted.diffs.create(action="create", kind="cloud_vm", external_id=external_id)
        SyncRun.objects.bulk_create([SyncRun(source=cloud, status="failed") for _ in range(22)])
        source = self.post("sources", dict(
            name="上海机房", provider="inventory", account="dc", region="mgmt",
            networks=["10.1.0.0/24"]), 201)
        imported = SyncRun.objects.create(source_id=source["id"], status="ready")

        def results(**params):
            response = self.client.get(BASE + "runs/", params)
            self.assertEqual(response.status_code, 200, response.data)
            return response.json()["data"]

        self.assertEqual(results(status="failed", page=2)["total"], 22)
        self.assertEqual(len(results(status="failed", page=2)["list"]), 2)
        for keyword in (f"#{wanted.pk}", "TEST", "rooT"):
            data = results(keyword=keyword, source=cloud.pk, trigger="cron",
                           start=wanted.created_at.isoformat(), end=imported.created_at.isoformat())
            self.assertEqual([r["id"] for r in data["list"]], [wanted.pk])
        self.assertEqual(results(end=wanted.created_at.isoformat())["total"], 0)
        self.assertEqual(results(inventory=1, keyword="上海")["list"][0]["id"], imported.pk)
        self.assertEqual(results(inventory=1, source=cloud.pk)["total"], 0)
        self.assertEqual(results(status="ready")["total"], 2)
        self.assertEqual(results(status="ready", source=cloud.pk)["total"], 1)
        response = self.client.post(BASE + f"runs/{wanted.pk}/confirm/", {}, format="json")
        self.assertEqual(response.status_code, 404)
        for params in ({"start": "invalid"}, {"source": "x"}, {"status": "unknown"}):
            self.assertEqual(self.client.get(BASE + "runs/", params).status_code, 400)

    def test_sync_idempotent_audited_and_protected(self):
        source_id = self.create_source()
        rows = [("cloud_vm", dict(instance_id="i-1", name="vm", owner="bob", private_ip="10.0.1.1"))]
        run = self.preview(source_id, rows)
        self.assertFalse(AssetInstance.objects.exists())
        self.assertTrue(SecretAccessLog.objects.filter(action="use").exists())
        self.assertNotIn("owner", run.diffs.get().attrs)
        self.apply(run)
        self.apply(run)
        instance = AssetInstance.objects.get()
        again = self.preview(source_id, rows)
        self.assertEqual(again.summary["unchanged"], 1)
        self.apply(again)
        self.assertEqual(InstanceChange.objects.count(), 1)
        rows[0][1]["name"] = "new"
        newer = self.preview(source_id, rows)
        self.assertEqual(newer.summary["update"], 1)
        self.assertEqual(newer.status, "applied")
        self.assertEqual(read_instance_values(instance)["name"], "new")
        write_instance_values(instance, {"name": "manual"})
        self.assertEqual(self.preview(source_id, rows).summary["conflict"], 1)
        self.assertEqual(read_instance_values(instance)["name"], "manual")

    def test_discovery_aggregates_all_kinds_and_imports_once(self):
        source_id = self.create_source(["vpc", "subnet", "cloud_vm"])
        rows = [
            ("cloud_vm", dict(instance_id="vm-1", name="vm")),
            ("vpc", dict(vpc_id="v-1", name="vpc")),
            ("subnet", dict(subnet_id="s-1", name="sub", vpc="v-1")),
        ]
        run = self.preview(source_id, rows)
        self.assertEqual(run.summary["create"], 3)
        listed = self.client.get(BASE + "discoveries/").json()["data"]
        self.assertEqual(listed["total"], 3)
        self.assertEqual({i["kind"] for i in listed["list"]}, {"cloud_vm", "vpc", "subnet"})
        self.assertEqual(listed["list"][0]["source_name"], "test")
        filtered = self.client.get(BASE + "discoveries/", {"kind": "subnet"}).json()["data"]
        self.assertEqual([i["external_id"] for i in filtered["list"]], ["s-1"])
        self.assertEqual(self.client.get(BASE + "discoveries/", {"kind": "unknown"}).status_code, 400)
        self.post("discoveries/import", {"ids": [999999]}, 400)
        result = self.post("discoveries/import")
        self.assertEqual(result, {"imported": 3, "failed": []})
        self.assertEqual(AssetInstance.objects.count(), 3)
        dependency = AssetInstance.objects.get(model=self.subnet)
        self.assertEqual(read_instance_values(dependency)["vpc"],
                         AssetInstance.objects.get(model=self.vpc).pk)
        self.assertEqual(self.client.get(BASE + "discoveries/").json()["data"]["total"], 0)
        self.post("discoveries/import", expected=400)

    def test_dependencies(self):
        source_id = self.create_source(["subnet", "vpc"])
        rows = [("subnet", dict(subnet_id="s", vpc="v")), ("vpc", dict(vpc_id="v"))]
        run = self.preview(source_id, rows)
        self.assertEqual(run.summary["create"], 2)
        self.apply(run)
        self.assertEqual(read_instance_values(AssetInstance.objects.get(model=self.subnet))["vpc"],
                         AssetInstance.objects.get(model=self.vpc).pk)
        self.assertEqual(InstanceRelation.objects.count(), 1)
        self.assertEqual(self.preview(source_id, rows).summary["unchanged"], 2)

    def test_subnet_reference_is_resolved_in_its_region(self):
        source_id = self.create_source(["subnet", "vpc"])
        source = SyncSource.objects.get(pk=source_id)
        source.region = "east,west"
        source.save()
        run = self.preview(source_id, [("subnet", dict(subnet_id="s", vpc="v")), ("vpc", dict(vpc_id="v"))])
        self.assertEqual(run.summary["create"], 4)
        self.apply(run)
        for region in ("east", "west"):
            records = run.diffs.filter(region=region)
            self.assertEqual(read_instance_values(records.get(kind="subnet").instance)["vpc"],
                             records.get(kind="vpc").instance_id)

    def test_management_inventory(self):
        source_id = self.create_source(["physical_machine"])
        machine = AssetInstance.objects.create(model=self.pm)
        write_instance_values(machine, {"sn": "DELL01", "ip": "192.168.0.2", "name": "host"})
        path = f"sources/{source_id}/preview"
        for ip in ("10.1.0.1", "192.168.1.1", "invalid"):
            self.post(path, {"rows": [{"bmc_ip": ip}]}, 400)
        self.post(path, {"rows": [{"bmc_ip": "10.1.0.3", "password": "oops"}]}, 400)
        run = self.post(path, {"rows": [{"sn": "DELL01", "bmc_ip": "10.1.0.3"},
                                         {"bmc_ip": "10.1.0.4"}]}, 202)
        process_one()
        self.assertEqual(SyncRun.objects.get().summary["conflict"], 1)
        self.apply(run)
        values = read_instance_values(machine)
        self.assertEqual(values["ip"], "192.168.0.2")
        self.assertEqual(values["bmc_ip"], "10.1.0.3")
        self.assertEqual(self.client.get(f"/api/cmdb/instances/{machine.pk}/").json()[
            "data"]["_asset_sync"]["management"]["sn"], "DELL01")

    def test_denied_and_cancelled(self):
        source_id = self.create_source()
        run = self.post(f"sources/{source_id}/preview", expected=202)
        self.post(f"sources/{source_id}/preview", expected=400)
        self.post(f"runs/{run['id']}/cancel")
        self.assertFalse(process_one())
        self.client.force_authenticate(User.objects.create_user(username="x", is_staff=True))
        self.assertEqual(self.client.get(BASE + "sources/").status_code, 403)
        self.post(f"sources/{source_id}/preview", expected=403)

    def test_scope_and_credential_changes(self):
        source_id = self.create_source()
        run = self.preview(source_id, [("cloud_vm", dict(instance_id="x"))])
        self.secret.save()
        self.apply(run, expected=400)
        self.assertFalse(AssetInstance.objects.exists())
        with patch("apps.cmdb.sync.worker.collect", side_effect=RuntimeError("sample-secret")):
            failed = self.post(f"sources/{source_id}/preview", expected=202)
            process_one()
        result = self.client.get(BASE + f"runs/{failed['id']}/").json()["data"]
        self.assertEqual(result["status"], "failed")
        self.assertNotIn("sample-secret", str(result))
        self.assertNotIn("input_rows", result)

    def test_source_switch_gates_template_and_cancels_batches(self):
        pk = self.create_source(["vpc", "subnet"], enabled=False)
        url = BASE + f"sources/{pk}/"
        self.assertEqual(self.client.get(BASE + "plans/").status_code, 404)
        schedule = TaskSchedule.objects.get(input_overrides__source_id=pk)
        TaskSchedule.objects.filter(pk=schedule.pk).update(next_run_at=timezone.now())
        self.assertFalse(process_due())
        self.post(f"sources/{pk}/preview", expected=400)
        data = self.client.patch(url, {"enabled": True}, format="json").json()["data"]
        self.assertEqual(data["kinds"], ["vpc", "subnet"])
        self.assertEqual(data["task_template"], schedule.template_id)
        self.assertEqual(schedule.cron, "0 3 * * *")
        self.assertTrue(schedule.next_run_at)
        run = self.post(f"sources/{pk}/preview", expected=202)
        self.assertEqual(run["source"], pk)
        TaskSchedule.objects.filter(input_overrides__source_id=pk).update(next_run_at=timezone.now())
        process_due()
        self.assertEqual(SyncRun.objects.count(), 1)
        data = self.client.patch(url, {"enabled": False}, format="json").json()["data"]
        self.assertFalse(data["enabled"])
        self.assertTrue(TaskSchedule.objects.filter(pk=schedule.pk).exists())
        self.assertEqual(SyncRun.objects.get().status, "cancelled")
        self.assertFalse(process_one())
        self.assertEqual(self.client.delete(url).status_code, 400)

    def test_source_sync_validation_and_manual_mode(self):
        pk = self.create_source(cron="")
        url = BASE + f"sources/{pk}/"
        self.assertFalse(TaskSchedule.objects.filter(input_overrides__source_id=pk).exists())
        for payload in ({"kinds": []}, {"kinds": ["vpc", "vpc"]}, {"kinds": ["physical_machine"]},
                        {"cron": "60 * * * *"}, {"auto_update": True}):
            self.assertEqual(self.client.patch(url, payload, format="json").status_code, 400, payload)
        run = self.preview(pk, [("cloud_vm", {"instance_id": "x"})])
        self.assertEqual(self.client.patch(url, {"kinds": ["vpc"]}, format="json").status_code, 200)
        self.apply(run, expected=400)
        self.assertFalse(AssetInstance.objects.exists())

    def test_auto_update_switch_controls_existing_asset_writes(self):
        pk = self.create_source(cron="0 3 * * *")
        url = BASE + f"sources/{pk}/"
        run = self.preview(pk, [("cloud_vm", {"instance_id": "i-1", "name": "old"})])
        self.apply(run)
        self.assertEqual(self.client.patch(url, {"auto_update": False}, format="json").status_code, 200)
        self.preview(pk, [("cloud_vm", {"instance_id": "i-1", "name": "new"})])
        self.assertEqual(read_instance_values(AssetInstance.objects.get())["name"], "old")
        enabled = self.client.patch(url, {"auto_update": True}, format="json")
        self.assertEqual(enabled.status_code, 200, enabled.data)
        self.assertTrue(enabled.json()["data"]["auto_update"])
        self.preview(pk, [("cloud_vm", {"instance_id": "i-1", "name": "new"})])
        self.assertEqual(read_instance_values(AssetInstance.objects.get())["name"], "new")

    def test_inventory_is_manual_and_does_not_allow_auto_update(self):
        pk = self.create_source(["physical_machine"])
        url = BASE + f"sources/{pk}/"
        self.assertFalse(TaskSchedule.objects.filter(input_overrides__source_id=pk).exists())
        for payload in ({"cron": "0 3 * * *"}, {"auto_update": True}, {"kinds": ["cloud_vm"]}):
            self.assertEqual(self.client.patch(url, payload, format="json").status_code, 400)

    def test_disable_during_collection_cancels_the_batch(self):
        pk = self.create_source()
        self.post(f"sources/{pk}/preview", expected=202)

        def collect(run):
            response = self.client.patch(BASE + f"sources/{pk}/", {"enabled": False}, format="json")
            self.assertEqual(response.status_code, 200)
            yield "cloud_vm", {"instance_id": "x"}

        with patch("apps.cmdb.sync.worker.collect", collect):
            process_one()
        run = SyncRun.objects.get()
        self.assertEqual(run.status, "cancelled")
        self.assertFalse(run.diffs.exists())

    def test_worker_command_dispatches_only_its_pool(self):
        from apps.task.models import TaskWorker

        pk = self.create_source()
        self.post(f"sources/{pk}/preview", expected=202)
        with patch("apps.task.management.commands.task_worker.close_old_connections"), patch(
                "apps.task.management.commands.task_worker.signal.signal"), patch(
                "apps.cmdb.sync.worker.collect", return_value=[("cloud_vm", {"instance_id": "demo"})]):
            call_command("task_worker", once=True, worker_id="runner-a", pool="default")
            self.assertEqual(SyncRun.objects.get().status, "queued")
            call_command("task_worker", once=True, worker_id="runner-b", pool="cmdb")
        task = TaskRun.objects.get()
        self.assertEqual((task.worker_id, task.status, task.sync_run.status), ("runner-b", "success", "ready"))
        self.assertIsNotNone(TaskWorker.objects.get(pk="runner-b").stopped_at)

    def test_all_clouds_share_one_internal_template_with_independent_schedules(self):
        for provider in ("aliyun", "tencent", "huawei", "aws", "openstack"):
            source = self.post("sources", {
                "name": provider, "provider": provider, "account": "123", "region": "west",
                "endpoint": "https://cloud.example.org" if provider == "openstack" else "",
                "secret": self.secret.pk, "kinds": ["cloud_vm"],
            }, 201)
            template = TaskTemplate.objects.get(pk=source["task_template"])
            self.assertIsNone(template.repository_id)
            self.assertEqual(template.engine, "internal")
            self.assertEqual(template.project.name, "内部任务")
            self.assertTrue(template.schedules.filter(input_overrides={
                "module": "CMDB", "action": "sync", "source_id": source["id"]}).exists())
        self.assertEqual(TaskProject.objects.count(), 1)
        self.assertEqual(self.client.get("/api/task/templates/?engine=internal").json()["data"]["total"], 1)
        TaskSchedule.objects.update(next_run_at=timezone.now())
        self.assertEqual(len(process_due()), 5)
        self.assertFalse(process_due())
        for run in TaskRun.objects.all():
            self.assertEqual(run.template_id, template.pk)
            self.assertEqual(run.inputs, {"module": "CMDB", "action": "sync", "source_id": run.sync_run.source_id})
            self.assertEqual(run.project_id, run.template.project_id)
            self.assertEqual(run.input_snapshot["cron"], "0 3 * * *")
            self.assertEqual(run.trigger_type, "schedule")

    def test_template_settings_apply_to_every_entrypoint(self):
        pk = self.create_source()
        template = TaskTemplate.objects.get(engine="internal")
        url = f"/api/task/templates/{template.pk}/"
        schedule = template.schedules.get()
        schedule_url = f"/api/task/schedules/{schedule.pk}/"
        other = TaskProject.objects.create(name="其他项目")
        change = self.client.patch(url, {"name": "新模板", "project": other.pk}, format="json")
        self.assertEqual(change.status_code, 200, change.data)
        for body in ({}, {"mode": "plan", "inputs": schedule.input_overrides}, {"inputs": {"source": 42}},
                     {"inputs": dict(schedule.input_overrides, module="unknown")},
                     {"inputs": dict(schedule.input_overrides, action="unknown")},
                     {"inputs": dict(schedule.input_overrides, source_id=True)},
                     {"inputs": dict(schedule.input_overrides, secret="unexpected")}, {"debug": True}):
            self.assertEqual(self.client.post(url+"run/", body, format="json").status_code, 400)
        manual = self.client.post(url+"run/", {"inputs": schedule.input_overrides}, format="json")
        self.assertEqual(manual.status_code, 202, manual.data)
        task = manual.json()["data"]
        self.assertEqual((task["template"], task["project"], task["template_name"]),
                         (template.pk, other.pk, "新模板"))
        self.assertEqual(task["sync_run_id"], SyncRun.objects.get().pk)
        self.post(f"sources/{pk}/preview", expected=400)
        self.assertEqual(self.client.delete(url).status_code, 400)
        self.assertEqual(TaskRun.objects.count(), 1)
        self.post(f"runs/{task['sync_run_id']}/cancel")
        self.assertEqual(self.client.patch(url, {"enabled": False}, format="json").status_code, 200)
        for path in (url+"run/", schedule_url+"run_now/", f"/api/task/runs/{task['id']}/retry/"):
            self.assertEqual(self.client.post(path).status_code, 400)
        self.post(f"sources/{pk}/preview", expected=400)
        TaskSchedule.objects.update(next_run_at=timezone.now())
        self.assertFalse(process_due())
        self.assertEqual(self.client.patch(url, {"enabled": True}, format="json").status_code, 200)
        immediate = self.client.post(schedule_url+"run_now/")
        self.assertEqual(immediate.status_code, 202, immediate.data)
        self.assertEqual(immediate.json()["data"]["template"], template.pk)
        self.post(f"runs/{immediate.json()['data']['sync_run_id']}/cancel")
        batch = self.post(f"sources/{pk}/preview", expected=202)
        self.assertEqual(TaskRun.objects.get(pk=batch["task_run"]).template_id, template.pk)

    def test_internal_template_and_schedule_validation(self):
        pk = self.create_source(cron="")
        template = TaskTemplate.objects.get(engine="internal")
        url = "/api/task/templates/"
        payload = {"engine": "internal", "project": template.project_id, "name": "手动同步"}
        for body in (payload, dict(payload, sync_source=pk), dict(payload, engine="ansible", entrypoint="site.yml")):
            self.assertEqual(self.client.post(url, body, format="json").status_code, 400)
        self.assertEqual(self.client.delete(url+f"{template.pk}/").status_code, 400)
        schedule = {"template": template.pk, "cron": "0 8 * * *",
                    "input_overrides": {"module": "CMDB", "action": "sync", "source_id": pk}}
        for change in ({"input_overrides": {"source": 42}}, {"overlap_policy": "queue"}):
            self.assertEqual(self.client.post("/api/task/schedules/", schedule | change, format="json").status_code, 400)
        response = self.client.post("/api/task/schedules/", schedule, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(self.client.patch(BASE+f"sources/{pk}/", {"region": "north"}, format="json").status_code, 200)
        self.assertEqual(TaskSchedule.objects.get().cron, schedule["cron"])
        self.assertEqual(self.client.patch(BASE+f"sources/{pk}/", {"cron": ""}, format="json").status_code, 400)
        self.assertEqual(self.client.delete(BASE+f"sources/{pk}/").status_code, 204)
        self.assertFalse(TaskSchedule.objects.exists())
        self.assertTrue(TaskTemplate.objects.filter(pk=template.pk).exists())

    def test_cancel_previous_only_affects_matching_internal_inputs(self):
        first = self.create_source()
        second = self.post("sources", dict(name="other", provider="huawei", account="456",
            region="east", secret=self.secret.pk, kinds=["cloud_vm"]), 201)["id"]
        for pk in (first, second):
            self.post(f"sources/{pk}/preview", expected=202)
        filtered = self.client.get(f"/api/task/schedules/?source_id={first}").json()["data"]
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["list"][0]["input_overrides"]["source_id"], first)
        TaskSchedule.objects.filter(input_overrides__source_id=first).update(
            overlap_policy="cancel_previous", next_run_at=timezone.now())
        self.assertEqual(len(process_due()), 1)
        self.assertEqual(SyncRun.objects.get(source_id=second).status, "queued")
        self.assertEqual(SyncRun.objects.filter(source_id=first, status="cancelled").count(), 1)
        self.assertEqual(SyncRun.objects.filter(source_id=first, status="queued").count(), 1)

    def test_sync_template_and_schedule_are_superuser_only(self):
        pk = self.create_source()
        template = TaskTemplate.objects.get(engine="internal")
        plan = template.schedules.get()
        self.client.force_authenticate(User.objects.create_user(username="operator", is_staff=True))
        for path, obj in (("templates", template), ("schedules", plan)):
            url = f"/api/task/{path}/"
            self.assertEqual(self.client.get(url).json()["data"]["total"], 0)
            self.assertEqual(self.client.get(url+f"{obj.pk}/").status_code, 404)
            self.assertEqual(self.client.delete(url+f"{obj.pk}/").status_code, 404)
        self.assertEqual(self.client.post("/api/task/schedules/", {
            "template": template.pk, "cron": "* * * * *"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(f"/api/task/templates/{template.pk}/run/").status_code, 404)
        self.assertFalse(TaskRun.objects.exists())

    def test_invalid_schedule_owner_cannot_cancel_running_sync(self):
        pk = self.create_source()
        self.post(f"sources/{pk}/preview", expected=202)
        staff = User.objects.create_user(username="former-admin", is_staff=True)
        TaskSchedule.objects.update(created_by=staff, overlap_policy="cancel_previous", next_run_at=timezone.now())
        self.assertFalse(process_due())
        self.assertFalse(TaskSchedule.objects.get().enabled)
        self.assertEqual(SyncRun.objects.get().status, "queued")

    def test_task_platform_schedule_retry_and_approval_boundary(self):
        pk = self.create_source()
        TaskSchedule.objects.filter(input_overrides__source_id=pk).update(next_run_at=timezone.now())
        task_id, = process_due()
        self.assertFalse(process_due())
        self.assertIsNone(claim_next("automation"))
        task = claim_next("cloud", pool="cmdb")
        self.assertEqual((task.id, task.pool_id, task.trigger_type), (task_id, "cmdb", "schedule"))
        url = f"/api/task/runs/{task.id}/"
        execute_run(task.pk, worker_id="wrong")
        self.assertEqual(SyncRun.objects.get().status, "queued")
        with patch("apps.cmdb.sync.worker.collect", side_effect=RuntimeError("sample-secret")):
            execute_run(task.pk, worker_id="cloud")
        result = self.client.get(url).json()["data"]
        self.assertNotIn("sample-secret", str(result))
        self.assertEqual(result["input_snapshot"]["kinds"], ["cloud_vm"])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["sync_run_id"], SyncRun.objects.get().pk)
        self.assertEqual(result["steps"][0]["status"], "failed")
        retry = self.client.post(url + "retry/").json()["data"]
        self.assertEqual(retry["retry_of"], task.pk)
        self.assertEqual(retry["inputs"], task.inputs)
        self.assertNotEqual(retry["sync_run_id"], result["sync_run_id"])
        self.assertEqual(retry["mode"], "apply")
        self.assertTrue(retry["input_snapshot"]["auto_update"])
        self.assertEqual(self.client.post(url + "retry/").status_code, 400)
        with patch("apps.cmdb.sync.worker.collect", return_value=[("cloud_vm", {"instance_id": "x"})]):
            self.assertTrue(process_one())
        new = TaskRun.objects.get(pk=retry["id"])
        self.assertEqual(new.status, "success")
        self.assertEqual(new.sync_run.status, "ready")
        self.assertFalse(AssetInstance.objects.exists())
        self.assertEqual(TaskRun.objects.get(pk=task.id).status, "failed")

    def test_task_platform_cancellation_reaping_and_permissions(self):
        pk = self.create_source()
        for event in ("task", "cmdb", "expired"):
            data = self.post(f"sources/{pk}/preview", expected=202)
            task = claim_next("cloud", pool="cmdb")
            url = f"/api/task/runs/{task.pk}/"
            if event == "expired":
                TaskRun.objects.filter(pk=task.pk).update(lease_expires_at=timezone.now()-timedelta(minutes=1))
                self.assertEqual(reap_expired_leases(), 1)
            elif event == "task":
                self.assertEqual(self.client.post(url + "cancel/").status_code, 200)
            else:
                self.post(f"runs/{data['id']}/cancel")
            task.refresh_from_db()
            self.assertEqual(task.status, "failed" if event == "expired" else "canceled")
            self.assertEqual(task.sync_run.status, "failed" if event == "expired" else "cancelled")
        self.client.force_authenticate(User.objects.create_user(username="staff", is_staff=True))
        for path in (url, url+"logs/"):
            self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/api/task/runs/").json()["data"]["total"], 0)
        self.assertEqual(self.client.post(url+"retry/").status_code, 404)
        self.assertEqual(self.client.post("/api/task/pools/cmdb/configure/", {"paused": True}).status_code, 404)

    def test_inventory_retry_requires_new_file_and_no_public_rows(self):
        pk = self.create_source(["physical_machine"])
        rows = [{"sn": "private-row", "bmc_ip": "10.1.0.3"}]
        result = self.post(f"sources/{pk}/preview", {"rows": rows}, 202)
        url = f"/api/task/runs/{result['task_run']}/"
        self.assertNotIn("private-row", str(self.client.get(url).json()))
        self.post(f"runs/{result['id']}/cancel")
        self.assertEqual(self.client.post(url+"retry/").status_code, 400)
        self.assertEqual(self.client.post(url+"retry/", {"rows": rows}, format="json").status_code, 202)

    def test_scheduled_updates_only(self):
        source_id = self.create_source(cron="0 4 * * *")
        run = self.preview(source_id, [("cloud_vm", dict(instance_id="a", name="old"))])
        self.apply(run)
        TaskSchedule.objects.filter(input_overrides__source_id=source_id).update(next_run_at=timezone.now() - timedelta(minutes=1))
        process_due()
        rows = [("cloud_vm", dict(instance_id="a", name="new")), ("cloud_vm", dict(instance_id="b"))]
        with patch("apps.cmdb.sync.worker.collect", return_value=rows):
            process_one()
        self.assertEqual(read_instance_values(AssetInstance.objects.get())["name"], "new")
        self.assertEqual(SyncRun.objects.get(trigger="cron").status, "ready")
        self.assertEqual(SyncBinding.objects.count(), 1)

    def test_missing_guard_and_recovery(self):
        source_id = self.create_source()
        rows = [("cloud_vm", dict(instance_id=str(n))) for n in range(5)]
        for sample in (rows, rows[:2], rows[:4]):
            run = self.preview(source_id, sample)
            self.apply(run)
        self.assertEqual(SyncObservation.objects.get(missing_count=1).binding.baseline["instance_id"], "4")
        SyncObservation.objects.filter(missing_count=1).update(
            missing_count=2, missing_since=timezone.now() - timedelta(days=2))
        run = self.preview(source_id, rows[:4])
        self.assertEqual(self.apply(run).summary["suspected"], ["4"])
        self.assertEqual(AssetInstance.objects.count(), 5)
        run = self.preview(source_id, rows)
        self.apply(run)
        self.assertFalse(SyncObservation.objects.exclude(missing_count=0).exists())

    def test_paging_aborts(self):
        with self.assertRaises(SyncError):
            list(numbered_pages(lambda offset: ([1] if not offset else [], 2)))

    def test_netbox_restricts_site_scope_and_updates_existing_assets(self):
        endpoint = "https://netbox.example.com"
        secret = Secret.objects.create(name="NetBox", secret_type="api_token",
                                       value=encode_secret_payload("api_token", {"token": "nbt_test"}))
        data = dict(name="资产台账", provider="netbox", endpoint=endpoint, account="dc1",
                    region="mgmt", secret=secret.id, networks=["10.2.0.0/24"], excluded=["10.2.0.2/32"])
        self.post("sources", {**data, "endpoint": "http://netbox.example.com"}, 400)
        machine = AssetInstance.objects.create(model=self.pm)
        write_instance_values(machine, {"sn": "A1", "ip": "192.168.2.5", "name": "host"})
        with patch("requests.get") as get:
            get.return_value.status_code = 200
            get.return_value.json.return_value = {"count": 3, "results": [
                {"site": {"slug": "dc1"}, "serial": "A1", "oob_ip": {"address": address}}
                for address in ("10.2.0.1/24", "10.2.0.2/24", "10.3.0.1/24")]}
            src = self.post("sources", data, 201)
            self.post(f"sources/{src['id']}/preview", expected=202)
            process_one()
            self.assertEqual(get.call_args.kwargs["headers"]["Authorization"], "Bearer nbt_test")
            self.assertEqual(SyncRun.objects.get().summary["total"], 1)
            self.assertEqual(SyncRun.objects.get().status, "applied")
            self.assertEqual(read_instance_values(machine)["bmc_ip"], "10.2.0.1")

    def test_partial_selection_and_mapping(self):
        source_id = self.create_source(platform_mapping={"cloud_vm": {"private_ip": ""}})
        rows = [("cloud_vm", {"instance_id": name, "private_ip": "10.0.0.1"}) for name in ("a", "b")]
        run = self.preview(source_id, rows)
        one = run.diffs.first()
        self.apply(run, {one.pk})
        self.assertNotIn("private_ip", read_instance_values(AssetInstance.objects.get()))
        self.apply(run)
        self.assertEqual(AssetInstance.objects.count(), 2)

    def test_platform_mapping_shared_across_accounts_and_invalidates_previews(self):
        self.vm.fields.create(code="address", name="地址", field_type="char")
        first = self.create_source()
        source = SyncSource.objects.get(pk=first)
        other = self.post("sources", dict(name="other", provider="aws", account="456",
                          region="east", secret=self.secret.pk), 201)
        rows = [("cloud_vm", {"instance_id": "x", "private_ip": "10.0.0.1"})]
        old = self.preview(first, rows)
        rules = {"cloud_vm": {"private_ip": "address"}, "vpc": {"name": ""}}
        self.assertNotIn("mapping", other)
        self.assertEqual(self.client.patch(BASE + f"sources/{source.pk}/", {"mapping": rules},
                                           format="json").status_code, 400)
        self.post("sources/platform-mapping", {"provider": "aws", "mapping": rules})
        mappings = self.client.get(BASE + "sources/catalog/").json()["data"]["platform_mappings"]
        self.assertEqual(mappings["aws"], rules)
        self.apply(old, expected=400)
        for source_id in (first, other["id"]):
            run = self.preview(source_id, rows)
            after = run.diffs.get().after
            self.assertEqual(after["address"], "10.0.0.1")
            self.assertNotIn("private_ip", after)
        self.apply(run)
        self.assertEqual(SyncBinding.objects.get().baseline["address"], "10.0.0.1")
        self.assertEqual(self.preview(other["id"], rows).summary["unchanged"], 1)
        self.post("sources/platform-mapping", {"provider": "aws", "mapping": {}})
        self.assertIn("private_ip", self.preview(other["id"], rows).diffs.get().after)

    def test_mapping_before_account_and_provider_isolation(self):
        rules = {"cloud_vm": {"private_ip": ""}}
        self.post("sources/platform-mapping", {"provider": "aws", "mapping": rules})
        first = self.create_source()
        run = self.preview(first, [("cloud_vm", {"instance_id": "x", "private_ip": "10.0.0.2"})])
        self.assertNotIn("private_ip", run.diffs.get().after)
        self.post("sources/platform-mapping", {"provider": "aliyun", "mapping": {"cloud_vm": {"name": ""}}})
        self.apply(run)
        self.assertEqual(self.client.get(BASE + "sources/catalog/").json()["data"]["platform_mappings"]["aws"], rules)
        self.post("sources/platform-mapping", {"provider": "unknown", "mapping": {}}, 400)


    def test_platform_mapping_validation(self):
        source_id = self.create_source()
        self.vm.fields.create(code="credential", name="凭证", field_type="password")
        catalog = self.client.get(BASE + "sources/catalog/").json()["data"]
        targets = catalog["targets"]["cloud_vm"]
        self.assertIn("name", targets)
        self.assertNotIn("owner", targets)
        self.assertNotIn("credential", targets)
        # 来源字段按平台区分：AWS 不采集 cpu/os，阿里云支持，腾讯云安全组没有 vpc
        self.assertNotIn("cpu", catalog["provider_fields"]["aws"]["cloud_vm"])
        self.assertNotIn("os", catalog["provider_fields"]["aws"]["cloud_vm"])
        self.assertIn("cpu", catalog["provider_fields"]["aliyun"]["cloud_vm"])
        self.assertIn("os", catalog["provider_fields"]["aliyun"]["cloud_vm"])
        self.assertNotIn("vpc", catalog["provider_fields"]["tencent"]["security_group"])
        for mapping in ({"cloud_vm": {"name": dest}} for dest in
                        ("owner", "credential", "missing", "private_ip", "instance_id")):
            result = self.client.post(BASE + "sources/platform-mapping/",
                                      {"provider": "aws", "mapping": mapping}, format="json")
            self.assertEqual(result.status_code, 400, mapping)
        for mapping in ({"cloud_vm": {"instance_id": ""}}, {"unknown": {}},
                        {"cloud_vm": {"unknown": ""}}, {"physical_machine": {"bmc_ip": ""}},
                        {"cloud_vm": {"cpu": "name"}}):
            result = self.client.post(BASE + "sources/platform-mapping/",
                                      {"provider": "aws", "mapping": mapping}, format="json")
            self.assertEqual(result.status_code, 400, mapping)
        res = self.client.patch(BASE + f"sources/{source_id}/",
            {"mapping": {"cloud_vm": {"private_ip": ""}}}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_catalog_groups_active_models_in_cmdb_order(self):
        cloud = ModelGroup.objects.create(code="cloud", name="云资源", order=2)
        infra = ModelGroup.objects.create(code="infra", name="基础设施", order=1)
        empty = ModelGroup.objects.create(code="empty", name="其他")
        AssetModel.objects.create(code="hidden", name="已停用", group=empty, is_active=False)
        AssetModel.objects.filter(pk=self.vm.pk).update(group=cloud, order=2)
        AssetModel.objects.filter(pk=self.vpc.pk).update(group=cloud, order=1)
        AssetModel.objects.filter(pk=self.pm.pk).update(group=infra)
        catalog = self.client.get(BASE + "sources/catalog/").json()["data"]
        self.assertEqual(catalog["model_groups"], [
            {"id": infra.pk, "name": "基础设施", "models": ["physical_machine"]},
            {"id": cloud.pk, "name": "云资源", "models": ["vpc", "cloud_vm"]},
            {"id": None, "name": "未分组", "models": ["subnet"]},
        ])

    def test_catalog_and_complete_missing_fields(self):
        source = self.post("sources", dict(name="cloud", provider="aliyun", account="123",
                           region="west", secret=self.secret.pk), 201)
        path = "sources/complete-fields"
        catalog = self.client.get(BASE + "sources/catalog/").json()["data"]
        self.assertEqual(set(catalog["field_labels"]), {c for codes in catalog["fields"].values() for c in codes})
        self.assertEqual(catalog["provider_fields"]["netbox"]["physical_machine"],
                         ["sn", "bmc_ip", "manufacturer", "model_no"])
        self.assertIn("hardware_uuid", catalog["provider_fields"]["inventory"]["physical_machine"])
        self.assertIn("cpu", catalog["missing_fields"]["cloud_vm"])
        self.assertFalse(self.vm.fields.filter(code="cpu").exists())
        self.vm.fields.create(code="zone", name="旧字段", field_type="char", is_active=False)
        for code in ("owner", "system_disk_gb", "zone", "instance_id", "private_ip"):
            self.post(path, {"provider": "aliyun", "kind": "cloud_vm", "codes": ["cpu", code]}, 400)
        self.assertFalse(self.vm.fields.filter(code="cpu").exists())
        fields = self.post(path, {"provider": "aliyun", "kind": "cloud_vm", "codes": ["cpu", "memory_gb"]})
        self.assertEqual(fields["cpu"], "CPU 核数")
        self.assertFalse(self.vm.fields.get(code="zone").is_active)
        self.assertEqual(self.vm.fields.get(code="memory_gb").field_type, "float")
        run = self.post(f"sources/{source['id']}/preview", expected=202)
        rows = [("cloud_vm", dict(instance_id="i", name="vm", cpu=2, memory_gb=1.5))]
        with patch.dict("apps.cmdb.sync.providers.CONNECTORS", {"aliyun": lambda *args: iter(rows)}):
            self.assertTrue(process_one())
        self.apply(run)
        values = read_instance_values(AssetInstance.objects.get(model=self.vm))
        self.assertEqual((values["cpu"], values["memory_gb"]), (2, 1.5))

    def test_new_default_never_overwrites_existing_custom_target(self):
        self.vpc.fields.create(code="description", name="描述", field_type="text")
        source_id = self.create_source(["vpc"], platform_mapping={"vpc": {"cidr": "description"}})
        rows = [("vpc", dict(vpc_id="vpc-1", name="vpc", cidr="10.0.0.0/8", description="new"))]
        self.assertEqual(self.preview(source_id, rows).diffs.get().after["description"], "10.0.0.0/8")

    def test_custom_target_model_identity_and_manual_properties(self):
        model = AssetModel.objects.create(code="compute", name="计算节点")
        created = self.client.post("/api/cmdb/fields/", {
            "model": model.pk, "code": "dns", "name": "域名", "field_type": "char",
            "required": False, "is_active": True}, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        for key in ("cloud_id", "title", "environment", "account_no"):
            model.fields.create(code=key, name=key, field_type="char", required=key == "cloud_id")
        model.fields.create(code="token", name="密钥", field_type="password")
        source_id = self.create_source()
        before = self.preview(source_id, [("cloud_vm", {"instance_id": "x"})])
        rules = {"instance_id": "cloud_id", "name": "title", "extra:PrivateDnsName": "dns",
                 "extra:tag.Environment": "environment", "extra:account": "account_no"}
        config = {"provider": "aws", "target_models": {"cloud_vm": "compute"}, "mapping": {"cloud_vm": rules}}
        self.post("sources/platform-mapping", config)
        catalog = self.client.get(BASE + "sources/catalog/").json()["data"]
        self.assertEqual(catalog["platform_targets"]["aws"]["cloud_vm"], "compute")
        self.assertEqual(catalog["model_ids"]["compute"], model.pk)
        self.assertNotIn("token", catalog["targets"]["compute"])
        self.apply(before, expected=400)
        row = {"InstanceId": "x", "State": {"Name": "running"}, "PrivateDnsName": "vm.example.org",
               "Tags": [{"Key": "Environment", "Value": "prod"}, {"Key": "Name", "Value": "worker"}],
               "UserData": "must-not-be-stored"}
        def preview():
            result = self.post(f"sources/{source_id}/preview", expected=202)
            with patch("boto3.Session") as sdk:
                client = sdk.return_value.client.return_value
                client.get_caller_identity.return_value = {"Account": "123"}
                client.get_paginator.return_value.paginate.return_value = [{"Reservations": [{"Instances": [row]}]}]
                self.assertTrue(process_one())
            return SyncRun.objects.get(pk=result["id"])
        run = preview()
        diff = run.diffs.get()
        self.assertEqual(diff.action, "create", diff.reason)
        self.assertNotIn("must-not-be-stored", str(diff.attrs))
        self.apply(run)
        asset = AssetInstance.objects.get(model=model)
        self.assertEqual(read_instance_values(asset), {
            "cloud_id": "x", "title": "worker", "dns": "vm.example.org", "environment": "prod", "account_no": "123"})
        self.assertEqual(preview().summary["unchanged"], 1)
        row.pop("PrivateDnsName")
        row["Tags"][0]["Value"] = "test"
        update = preview()
        self.assertEqual(update.diffs.get().after, {"environment": "test"})
        self.assertIn("PrivateDnsName", update.diffs.get().reason)
        self.assertEqual(self.client.get(BASE + f"runs/{run.pk}/").json()["data"]["target_models"],
                         {"cloud_vm": "compute"})
        self.apply(update)
        self.assertEqual(read_instance_values(asset)["dns"], "vm.example.org")
        self.post("sources/platform-mapping", {"provider": "aws", "mapping": {}})
        self.assertEqual(preview().summary["conflict"], 1)
        self.assertFalse(AssetInstance.objects.filter(model=self.vm).exists())

    def test_manual_mapping_rejects_invalid_fields_and_models(self):
        self.vm.fields.create(code="count", name="数量", field_type="int")
        self.vm.fields.create(code="inactive", name="停用", field_type="char", is_active=False)
        for rules in ({"instance_id": "count"}, {"extra:UserData": "count"},
                      {"extra:tag.api_token": "count"}, {"extra:cpu": "owner"},
                      {"extra:prop": "inactive"}, {"extra:prop": "name"},
                      {"extra:prop": ""}, {"extra:__class__": "count"}):
            self.post("sources/platform-mapping", {"provider": "aws", "mapping": {"cloud_vm": rules}}, 400)
        for model in ("missing", "subnet"):
            self.post("sources/platform-mapping", {"provider": "aws", "mapping": {},
                      "target_models": {"cloud_vm": model}}, 400)

    def test_custom_model_references(self):
        net = AssetModel.objects.create(code="network", name="自定义网络")
        net.fields.create(code="net_id", name="网络标识", field_type="char")
        self.subnet.fields.create(code="parent_net", name="网络", field_type="ref", ref_model=net, required=True)
        self.subnet.fields.filter(code="vpc").update(required=False)
        self.post("sources/platform-mapping", {"provider": "aws", "target_models": {"vpc": "network"},
                  "mapping": {"vpc": {"vpc_id": "net_id"}, "subnet": {"vpc": "parent_net"}}})
        source_id = self.create_source(["subnet", "vpc"])
        run = self.preview(source_id, [("subnet", dict(subnet_id="s", vpc="v")), ("vpc", dict(vpc_id="v"))])
        self.apply(run)
        self.assertEqual(read_instance_values(AssetInstance.objects.get(model=self.subnet))["parent_net"],
                         AssetInstance.objects.get(model=net).pk)

    def test_manual_reference_uses_unambiguous_model_key(self):
        site = AssetModel.objects.create(code="site", name="站点")
        site.fields.create(code="site_key", name="站点编号", field_type="char", unique_in_model=True)
        asset = AssetInstance.objects.create(model=site)
        write_instance_values(asset, {"site_key": "a1"})
        self.vm.fields.create(code="site", name="站点", field_type="ref", ref_model=site, required=True)
        source_id = self.create_source(platform_mapping={"cloud_vm": {"extra:site_code": "site"}})
        run = self.preview(source_id, [("cloud_vm", {"instance_id": "x", "site_code": "a1"})])
        self.assertEqual(run.diffs.get().after["site"], asset.pk)
        self.apply(run)
        self.assertEqual(read_instance_values(AssetInstance.objects.get(model=self.vm))["site"], asset.pk)

    def test_manual_inventory_updates_existing_and_discovers_new(self):
        asset = AssetInstance.objects.create(model=self.pm)
        self.pm.fields.create(code="asset_no", name="资产编号", field_type="char")
        self.pm.fields.create(code="location", name="位置", field_type="char")
        write_instance_values(asset, {"name": "server", "asset_no": "SN001", "ip": "10.3.0.1"})
        self.post("sources/platform-mapping", {"provider": "inventory", "mapping": {
            "physical_machine": {"sn": "asset_no", "extra:floor": "location"}}})
        source_id = self.create_source(["physical_machine"])
        result = self.post(f"sources/{source_id}/preview", {"rows": [
            {"sn": "SN001", "bmc_ip": "10.1.0.5", "floor": "3F"},
            {"sn": "other", "bmc_ip": "10.1.0.6", "floor": "4F"}]}, 202)
        self.assertTrue(process_one())
        run = SyncRun.objects.get(pk=result["id"])
        self.assertEqual(run.summary["create"], 1)
        # 已建档物理机自动更新，新序列号进入资产发现等待导入。
        self.assertEqual(read_instance_values(asset)["location"], "3F")
        self.assertEqual(AssetInstance.objects.count(), 1)
        discovered = self.client.get(BASE + "discoveries/").json()["data"]
        self.assertEqual(discovered["total"], 1)
        item = discovered["list"][0]
        self.assertEqual((item["kind"], item["external_id"], item["attrs"]["sn"]), ("physical_machine", "other", "other"))
        self.post("discoveries/import")
        self.assertEqual(AssetInstance.objects.count(), 2)
        created = AssetInstance.objects.get(model=self.pm, values__field__code="asset_no", values__value_char="other")
        self.assertEqual(read_instance_values(created)["location"], "4F")
        self.assertEqual(self.client.get(BASE + "discoveries/").json()["data"]["total"], 0)

    def test_physical_mapping_cannot_overwrite_business_ip(self):
        self.post("sources/platform-mapping",
                  {"provider": "inventory", "mapping": {"physical_machine": {"bmc_ip": "ip"}}}, 400)

    def test_existing_unchanged_values_establish_baseline(self):
        vm = AssetInstance.objects.create(model=self.vm)
        write_instance_values(vm, {"name": "old", "instance_id": "x", "owner": "Alice"})
        source_id = self.create_source()
        rows = [("cloud_vm", {"instance_id": "x", "name": "old"})]
        run = self.preview(source_id, rows)
        self.assertEqual(run.diffs.get().action, "link")
        self.apply(run)
        rows[0][1]["name"] = "new"
        update = self.preview(source_id, rows)
        self.apply(update)
        self.assertEqual(read_instance_values(vm)["name"], "new")
        self.assertEqual(read_instance_values(vm)["owner"], "Alice")

    def test_multi_region_source_validation_and_scoped_collect(self):
        source = self.post("sources", dict(
            name="多地域", provider="aws", account="123",
            region=" cn-beijing , cn-hangzhou ", secret=self.secret.pk), 201)
        self.assertEqual(source["region"], "cn-beijing,cn-hangzhou")
        for region in ("cn-beijing,cn-beijing", "cn beijing", "a" * 65):
            self.post("sources", dict(
                name="非法" + region[:10], provider="aws", account="123",
                region=region, secret=self.secret.pk), 400)
        source_id = source["id"]
        seen = []

        def connector(scoped, kinds, key, value):
            seen.append(scoped.region)
            yield "cloud_vm", {"instance_id": "i-1", "name": "vm"}

        result = self.post(f"sources/{source_id}/preview", expected=202)
        with patch.dict("apps.cmdb.sync.providers.CONNECTORS", {"aws": connector}):
            self.assertTrue(process_one())
        run = SyncRun.objects.get(pk=result["id"])
        self.assertEqual(run.status, "ready", run.error)
        self.assertEqual(seen, ["cn-beijing", "cn-hangzhou"])
        # 同一实例 ID 在不同地域是不同资源，归属与身份标识按地域隔离
        self.assertEqual(run.diffs.count(), 2)
        self.assertEqual({d.attrs["region"] for d in run.diffs.all()},
                         {"cn-beijing", "cn-hangzhou"})
        self.apply(run)
        identities = set(SyncBinding.objects.values_list("identity", flat=True))
        self.assertEqual(identities, {
            "aws|123|cn-beijing|cloud_vm|i-1",
            "aws|123|cn-hangzhou|cloud_vm|i-1",
        })

    def test_source_scope_edit_migrates_bindings(self):
        source_id = self.create_source()
        run = self.preview(source_id, [("cloud_vm", dict(instance_id="x", name="vm"))])
        self.apply(run)
        source = SyncSource.objects.get(pk=source_id)
        self.assertTrue(SyncBinding.objects.filter(identity="aws|123|west|cloud_vm|x").exists())
        # 账号修改后绑定身份迁移，资产关联保留
        res = self.client.patch(BASE + f"sources/{source.pk}/",
            {"account": "456"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        binding = SyncBinding.objects.get()
        self.assertEqual(binding.identity, "aws|456|west|cloud_vm|x")
        self.assertIsNotNone(binding.instance)
        # 平台决定资源语义，仍不可更换
        res = self.client.patch(BASE + f"sources/{source.pk}/",
            {"provider": "aliyun"}, format="json")
        self.assertEqual(res.status_code, 400)
        # 增加地域保留绑定，移除地域解除绑定但保留资产
        res = self.client.patch(BASE + f"sources/{source.pk}/",
            {"region": "west,east"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertTrue(SyncBinding.objects.filter(identity="aws|456|west|cloud_vm|x").exists())
        res = self.client.patch(BASE + f"sources/{source.pk}/",
            {"region": "east"}, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        self.assertFalse(SyncBinding.objects.exists())
        self.assertTrue(AssetInstance.objects.exists())
