"""任务中心：创建契约、列表过滤、取消与执行器失败路径的测试。"""

from django.test import TestCase
from rest_framework.test import APITestCase

from apps.cicd.models import AppConfig, AppDeployConfig
from apps.users.models import User

from .executors.base import finish_task, run_task
from .executors.diffutil import unified_diff
from .executors.kube import dump_yaml, normalize_manifest
from .executors.server import default_config_path, parse_host_results
from .models import Task, TaskItem

KUBE_DOC_YAML = (
    "apiVersion: apps/v1\n"
    "kind: Deployment\n"
    "metadata:\n"
    "  name: order\n"
    "  namespace: shop\n"
)


def make_server_config():
    app = AppConfig.objects.create(
        name="shop/order/server", project="shop", system="order",
        git_url="https://git.example.com/shop/order.git",
        release_type="server", dev_language="java")
    config = AppDeployConfig.objects.create(
        app=app, origin="cn-north-4", env="test",
        deploy_targets=[{"resource": "vm", "value": "10.0.0.1",
                         "label": "app-01"},
                        {"resource": "vm", "value": "10.0.0.2",
                         "label": "app-02"}],
        manage_type="systemd",
        manage_config="[Service]\nExecStart=/bin/app\n")
    return app, config


def make_kube_config():
    app = AppConfig.objects.create(
        name="shop/order/kube", project="shop", system="order",
        git_url="https://git.example.com/shop/order.git",
        release_type="kube", dev_language="java")
    config = AppDeployConfig.objects.create(
        app=app, origin="cn-north-4", env="test", kube_cluster="test-cluster",
        manifest_docs=[{"kind": "Deployment", "name": "order",
                        "yaml": KUBE_DOC_YAML}])
    return app, config


class TaskCreateApiTests(APITestCase):
    """创建任务：目标快照、默认值推导、类型校验与并发拦截。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.user = User.objects.create_user(
            username="ops", password="ops12345", nickname="运维")
        _, cls.server_config = make_server_config()
        _, cls.kube_config = make_kube_config()

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def create(self, **data):
        return self.client.post("/api/task/tasks/", data, format="json")

    def test_create_server_task_with_targets(self):
        """显式选定主机与配置文件路径，快照进 params。"""
        resp = self.create(
            task_type="config_compare",
            deploy_config_id=self.server_config.id,
            targets={"hosts": [{"resource": "vm", "value": "10.0.0.1",
                                "label": "app-01"}],
                     "config_path": "/etc/systemd/system/order.service"})
        self.assertEqual(resp.status_code, 201, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["target_type"], "server")
        self.assertEqual(data["status"], "pending")
        params = Task.objects.get(id=data["id"]).params
        self.assertEqual(len(params["hosts"]), 1)
        self.assertEqual(params["hosts"][0]["value"], "10.0.0.1")
        self.assertEqual(params["config_path"],
                         "/etc/systemd/system/order.service")

    def test_create_defaults_to_all_hosts_and_default_path(self):
        """未传 targets 时取全量部署目标，路径按 manage_type 推导。"""
        resp = self.create(task_type="service_init",
                           deploy_config_id=self.server_config.id)
        self.assertEqual(resp.status_code, 201, resp.data)
        params = Task.objects.get(id=resp.data["data"]["id"]).params
        self.assertEqual(len(params["hosts"]), 2)
        self.assertEqual(params["config_path"],
                         "/etc/systemd/system/order.service")

    def test_create_filters_unknown_host_value(self):
        """targets 中已不在部署目标里的主机被过滤；全部失效则报错。"""
        resp = self.create(
            task_type="config_compare",
            deploy_config_id=self.server_config.id,
            targets={"hosts": [{"resource": "vm", "value": "10.0.0.1"},
                               {"resource": "vm", "value": "9.9.9.9"}]})
        self.assertEqual(resp.status_code, 201, resp.data)
        params = Task.objects.get(id=resp.data["data"]["id"]).params
        self.assertEqual([h["value"] for h in params["hosts"]], ["10.0.0.1"])

    def test_create_kube_task_with_docs(self):
        """kube 目标按 kind/name 选定，namespace 从文档 yaml 解析。"""
        resp = self.create(
            task_type="config_compare",
            deploy_config_id=self.kube_config.id,
            targets={"docs": [{"kind": "Deployment", "name": "order"}]})
        self.assertEqual(resp.status_code, 201, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["target_type"], "kube")
        params = Task.objects.get(id=data["id"]).params
        self.assertEqual(params["docs"], [{"kind": "Deployment",
                                           "name": "order",
                                           "namespace": "shop"}])

    def test_duplicate_running_task_rejected(self):
        resp = self.create(task_type="config_compare",
                           deploy_config_id=self.server_config.id)
        self.assertEqual(resp.status_code, 201, resp.data)
        resp = self.create(task_type="config_writeback",
                           deploy_config_id=self.server_config.id)
        self.assertEqual(resp.status_code, 400)

    def test_invalid_task_type_rejected(self):
        resp = self.create(task_type="nope",
                           deploy_config_id=self.server_config.id)
        self.assertEqual(resp.status_code, 400)

    def test_non_admin_create_forbidden(self):
        resp = self.client.post(
            "/api/auth/login/", {"username": "ops", "password": "ops12345"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        resp = self.create(task_type="config_compare",
                           deploy_config_id=self.server_config.id)
        self.assertEqual(resp.status_code, 403)


class TaskListAndCancelApiTests(APITestCase):
    """列表分页/过滤、详情与取消。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        _, cls.config = make_server_config()
        cls.task = Task.objects.create(
            task_type="config_compare", target_type="server",
            app=cls.config.app, deploy_config=cls.config,
            origin="cn-north-4", env="test", status="success",
            created_by=cls.admin)

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_list_pagination_shape_and_filters(self):
        resp = self.client.get("/api/task/tasks/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data["data"]
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["list"][0]["app_name"], "shop/order/server")
        self.assertEqual(data["list"][0]["created_by_name"], "管理员")
        for query, expect in (
                ("?task_type=config_compare", 1),
                ("?task_type=service_init", 0),
                ("?status=success", 1),
                ("?search=order", 1),
                ("?search=nothing", 0),
                ("?created_at_after=2999-01-01T00:00:00Z", 0)):
            resp = self.client.get(f"/api/task/tasks/{query}")
            self.assertEqual(resp.data["data"]["total"], expect, query)

    def test_retrieve_detail_contains_items(self):
        TaskItem.objects.create(task=self.task, target="10.0.0.1",
                                status="success", changed=True,
                                diff="+a\n-b")
        resp = self.client.get(f"/api/task/tasks/{self.task.id}/")
        self.assertEqual(resp.status_code, 200)
        # resp.data 为渲染前数据：retrieve 由渲染器在响应层包装
        items = resp.data["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["target"], "10.0.0.1")
        self.assertTrue(items[0]["changed"])

    def test_cancel_pending_task(self):
        task = Task.objects.create(
            task_type="config_compare", target_type="server",
            app=self.config.app, deploy_config=self.config,
            origin="cn-north-4", env="test", created_by=self.admin)
        resp = self.client.post(f"/api/task/tasks/{task.id}/cancel/")
        self.assertEqual(resp.status_code, 200, resp.data)
        task.refresh_from_db()
        self.assertEqual(task.status, "failed")
        self.assertIn("手动取消", task.message)

    def test_cancel_terminal_task_rejected(self):
        resp = self.client.post(f"/api/task/tasks/{self.task.id}/cancel/")
        self.assertEqual(resp.status_code, 400)


class TaskExecutorFailureTests(TestCase):
    """执行器失败路径：目标/凭证缺失时不静默失败。"""

    def test_server_host_missing_in_cmdb(self):
        """CMDB 中不存在目标主机：任务失败，任务项写明原因。"""
        _, config = make_server_config()
        task = Task.objects.create(
            task_type="config_compare", target_type="server",
            app=config.app, deploy_config=config, origin="cn-north-4",
            env="test",
            params={"hosts": [{"resource": "vm", "value": "10.0.0.1",
                               "label": "app-01"}],
                    "config_path": "/etc/systemd/system/order.service"})
        run_task(task.id)
        task.refresh_from_db()
        self.assertEqual(task.status, "failed")
        self.assertEqual(task.summary["failed"], 1)
        item = task.items.get()
        self.assertEqual(item.status, "failed")
        self.assertTrue(item.message)

    def test_kube_cluster_missing(self):
        """CMDB 中不存在集群实例：任务级失败并写明原因。"""
        _, config = make_kube_config()
        task = Task.objects.create(
            task_type="config_compare", target_type="kube",
            app=config.app, deploy_config=config, origin="cn-north-4",
            env="test",
            params={"docs": [{"kind": "Deployment", "name": "order",
                              "namespace": "shop"}]})
        run_task(task.id)
        task.refresh_from_db()
        self.assertEqual(task.status, "failed")
        self.assertTrue(task.message)


class WritebackApplyTests(TestCase):
    """配置回写联动：任务项 actual 覆盖平台发布配置。"""

    def test_server_writeback_covers_manage_config(self):
        _, config = make_server_config()
        task = Task.objects.create(
            task_type="config_writeback", target_type="server",
            app=config.app, deploy_config=config, origin="cn-north-4",
            env="test",
            params={"hosts": [{"resource": "vm", "value": "10.0.0.1",
                               "label": "app-01"}],
                    "config_path": "/etc/systemd/system/order.service"})
        TaskItem.objects.create(task=task, target="10.0.0.1",
                                status="success",
                                actual="[Service]\nExecStart=/bin/new\n")
        finish_task(task)
        config.refresh_from_db()
        self.assertEqual(config.manage_config, "[Service]\nExecStart=/bin/new\n")

    def test_kube_writeback_covers_matching_doc_only(self):
        _, config = make_kube_config()
        config.manifest_docs.append(
            {"kind": "Service", "name": "order", "yaml": "kind: Service\n"})
        config.save(update_fields=["manifest_docs"])
        task = Task.objects.create(
            task_type="config_writeback", target_type="kube",
            app=config.app, deploy_config=config, origin="cn-north-4",
            env="test",
            params={"docs": [{"kind": "Deployment", "name": "order",
                              "namespace": "shop"}]})
        TaskItem.objects.create(task=task, target="Deployment/order",
                                status="success",
                                actual="kind: Deployment\nnew: true\n")
        finish_task(task)
        config.refresh_from_db()
        docs = {f"{d['kind']}/{d['name']}": d["yaml"]
                for d in config.manifest_docs}
        self.assertEqual(docs["Deployment/order"],
                         "kind: Deployment\nnew: true\n")
        self.assertEqual(docs["Service/order"], "kind: Service\n")


class ExecutorUtilTests(TestCase):
    """diff / ansible 输出解析 / kube 规范化等纯函数。"""

    def test_unified_diff(self):
        self.assertEqual(unified_diff("a\nb\n", "a\nb\n"), "")
        diff = unified_diff("a\nb\n", "a\nc\n")
        self.assertIn("-b", diff)
        self.assertIn("+c", diff)

    def test_parse_host_results(self):
        output = (
            'app-01 | SUCCESS => {"changed": true}\n'
            'app-02 | FAILED! => {"msg": "Permission denied"}\n'
            'app-03 | UNREACHABLE! => {"msg": "timed out"}\n')
        results = parse_host_results(output)
        self.assertTrue(results["app-01"]["ok"])
        self.assertTrue(results["app-01"]["changed"])
        self.assertEqual(results["app-02"]["msg"], "Permission denied")
        self.assertFalse(results["app-03"]["ok"])

    def test_default_config_path(self):
        _, config = make_server_config()
        self.assertEqual(default_config_path(config),
                         "/etc/systemd/system/order.service")
        config.manage_type = "supervisor"
        self.assertEqual(default_config_path(config),
                         "/etc/supervisor/conf.d/order.conf")

    def test_normalize_manifest_strips_managed_fields(self):
        obj = {
            "apiVersion": "apps/v1", "kind": "Deployment",
            "metadata": {"name": "order", "namespace": "shop",
                         "uid": "x", "resourceVersion": "1",
                         "managedFields": [{}],
                         "annotations": {
                             "kubectl.kubernetes.io/"
                             "last-applied-configuration": "...",
                             "team": "shop"}},
            "spec": {"replicas": 1}, "status": {"readyReplicas": 1},
        }
        normalized = normalize_manifest(obj)
        self.assertNotIn("status", normalized)
        meta = normalized["metadata"]
        for key in ("uid", "resourceVersion", "managedFields"):
            self.assertNotIn(key, meta)
        self.assertEqual(meta["annotations"], {"team": "shop"})

    def test_normalize_manifest_masks_secret(self):
        obj = {"apiVersion": "v1", "kind": "Secret",
               "metadata": {"name": "s"},
               "data": {"password": "c2VjcmV0"}}
        masked = normalize_manifest(obj, mask_secret=True)
        self.assertEqual(masked["data"], {"password": "******"})
        self.assertIn("password", dump_yaml(masked))
        self.assertNotIn("c2VjcmV0", dump_yaml(masked))
