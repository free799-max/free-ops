"""服务初始化就绪检查及失败诊断。"""

from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase
from kubernetes.client.exceptions import ApiException

from . import kube_rollout, provisioning


def workload(**values):
    status = dict(observedGeneration=2, replicas=1, readyReplicas=1,
                  updatedReplicas=1, availableReplicas=1)
    status.update(values)
    return {
        "metadata": {"uid": "app", "generation": 2},
        "spec": {"replicas": 1, "selector": {"matchLabels": {"app": "demo"}}},
        "status": status,
    }


def owned(name, uid, owner):
    return {"metadata": {
        "name": name, "uid": uid,
        "ownerReferences": [{"controller": True, "uid": owner}]}}


class RolloutTests(SimpleTestCase):
    def setUp(self):
        self.apps = self.enterContext(mock.patch("kubernetes.client.AppsV1Api")).return_value
        self.core = self.enterContext(mock.patch("kubernetes.client.CoreV1Api")).return_value
        self.api = SimpleNamespace(sanitize_for_serialization=lambda obj: obj)
        self.apps.list_namespaced_replica_set.return_value = {
            "items": [owned("demo-1", "rs", "app"), owned("other", "rs2", "other")]}
        self.pod = owned("demo-1-x", "pod", "rs")
        self.pod["status"] = {"phase": "Running", "containerStatuses": [{
            "name": "demo", "ready": False, "restartCount": 3,
            "state": {"waiting": {"reason": "CrashLoopBackOff"}},
            "lastState": {"terminated": {"reason": "Error", "exitCode": 1}},
        }]}
        self.core.list_namespaced_pod.return_value = {"items": [self.pod]}
        self.core.list_namespaced_event.return_value = {"items": [
            {"reason": "Unhealthy", "message": "Readiness probe failed"}]}
        self.core.read_namespaced_pod_log.return_value = "startup failed\npassword=badpass"
        self.target = {"namespace": "shop", "kind": "Deployment", "name": "demo"}
        self.row = provisioning._kube_item(
            self.target, "success", log="已创建 Deployment/demo", changed=True)

    def timeout(self):
        with mock.patch.object(kube_rollout, "ROLLOUT_TIMEOUT", 0):
            kube_rollout.wait_for_workloads(self.api, [self.target], [self.row])
        self.assertEqual(self.row["status"], "failed")

    def test_wait_for_current_generation_and_new_available_replicas(self):
        self.apps.read_namespaced_deployment.side_effect = [
            workload(observedGeneration=1), workload(updatedReplicas=0),
            workload(availableReplicas=0), workload(replicas=2), workload()]
        self.row["changed"] = False
        with mock.patch.object(kube_rollout.time, "sleep") as sleep:
            kube_rollout.wait_for_workloads(self.api, [self.target], [self.row])
        self.assertEqual(sleep.call_count, 4)
        self.assertEqual(self.row["status"], "success")
        self.assertFalse(self.row["changed"])
        self.assertIn("就绪 1/1", self.row["log"])
        self.core.list_namespaced_pod.assert_not_called()

    def test_stateful_set_requires_new_revision(self):
        self.target["kind"] = "StatefulSet"
        self.apps.read_namespaced_stateful_set.side_effect = [
            workload(currentRevision="old", updateRevision="new"),
            workload(currentRevision="new", updateRevision="new")]
        with mock.patch.object(kube_rollout.time, "sleep") as sleep:
            kube_rollout.wait_for_workloads(self.api, [self.target], [self.row])
        sleep.assert_called_once()
        self.assertEqual(self.row["status"], "success")

    def test_timeout_logs_only_owned_pods_and_previous_crash(self):
        self.apps.read_namespaced_deployment.return_value = workload(readyReplicas=0)
        other = owned("other", "pod2", "rs2")
        other["status"] = self.pod["status"]
        self.core.list_namespaced_pod.return_value["items"].insert(0, other)
        self.timeout()
        self.assertTrue(self.row["changed"])
        self.assertIn("超时", self.row["message"])
        self.assertIn("就绪 0/1", self.row["message"])
        log = self.row["log"]
        for part in ("已创建 Deployment/demo", "demo-1-x", "CrashLoopBackOff",
                     "退出码 1", "上次容器日志", "startup failed", "******",
                     "Readiness probe failed"):
            self.assertIn(part, log)
        self.assertNotIn("badpass", log)
        self.assertNotIn("other", log)
        self.core.read_namespaced_pod_log.assert_called_once_with(
            namespace="shop", name="demo-1-x", container="demo", previous=True,
            tail_lines=80, limit_bytes=8192, _request_timeout=kube_rollout.REQUEST_TIMEOUT)
        self.assertEqual(self.core.list_namespaced_event.call_args.kwargs["field_selector"],
                         "involvedObject.uid=pod,type=Warning")

    def test_image_pull_failure_before_container_starts(self):
        self.apps.read_namespaced_deployment.return_value = workload(readyReplicas=0)
        self.pod["status"] = {"phase": "Pending", "initContainerStatuses": [{
            "name": "setup", "state": {"waiting": {
                "reason": "ImagePullBackOff", "message": "manifest unknown"}}}]}
        self.timeout()
        self.assertIn("ImagePullBackOff", self.row["log"])
        self.assertIn("manifest unknown", self.row["log"])
        self.core.read_namespaced_pod_log.assert_not_called()

    def test_unready_container_log_permission_does_not_hide_events(self):
        self.apps.read_namespaced_deployment.return_value = workload(readyReplicas=0)
        self.pod["status"]["containerStatuses"] = [
            {"name": "demo", "ready": False, "state": {"running": {}}}]
        self.core.read_namespaced_pod_log.side_effect = ApiException(
            status=403, reason="Forbidden")
        self.timeout()
        self.assertIn("当前容器日志失败", self.row["log"])
        self.assertIn("403", self.row["log"])
        self.assertIn("Readiness probe failed", self.row["log"])

    def test_controller_failure_without_pod_reports_replica_set_events(self):
        self.apps.read_namespaced_deployment.return_value = workload(
            readyReplicas=0, conditions=[{"type": "Progressing", "status": "False",
                                          "reason": "ProgressDeadlineExceeded"}])
        self.core.list_namespaced_pod.return_value = {"items": []}
        self.core.list_namespaced_event.return_value = {"items": [
            {"reason": "FailedCreate", "message": "exceeded quota"}]}
        with mock.patch.object(kube_rollout.time, "sleep") as sleep:
            kube_rollout.wait_for_workloads(self.api, [self.target], [self.row])
        sleep.assert_not_called()
        self.assertEqual(self.row["status"], "failed")
        self.assertIn("ProgressDeadlineExceeded", self.row["message"])
        self.assertIn("exceeded quota", self.row["log"])
        self.assertEqual(self.core.list_namespaced_event.call_count, 2)

    def test_read_failure_does_not_report_success_or_overwrite_other_results(self):
        self.apps.read_namespaced_deployment.side_effect = ApiException(
            status=403, reason="Forbidden")
        failed = provisioning._kube_item(self.target, "failed", message="创建失败")
        kube_rollout.wait_for_workloads(self.api, [self.target, self.target],
                                        [self.row, failed])
        self.apps.read_namespaced_deployment.assert_called_once()
        self.assertEqual(self.row["status"], "failed")
        self.assertIn("403", self.row["message"])
        self.assertEqual(failed["message"], "创建失败")

    def test_apply_all_resources_before_wait_and_propagate_failure(self):
        config = SimpleNamespace(
            id=1, app=SimpleNamespace(release_type="kube"), kube_cluster="c1",
            manifest_docs=[{"kind": kind, "name": "demo",
                            "yaml": f"kind: {kind}\nmetadata:\n  namespace: shop"}
                           for kind in ("Deployment", "Service")])
        applied = []

        def apply(config, target, api_client, tag):
            applied.append(target["kind"])
            return provisioning._kube_item(target, "success", changed=True)

        def read(**kwargs):
            self.assertEqual(applied, ["Deployment", "Service"])
            return workload(readyReplicas=0)

        self.apps.read_namespaced_deployment.side_effect = read
        with mock.patch.object(provisioning, "_require_built_version", return_value="main"), \
                mock.patch.object(provisioning, "_init_kube", side_effect=apply), \
                mock.patch("apps.secret.services.resolve_kube_credential",
                           return_value=({}, None)), \
                mock.patch("apps.secret.services.kube_api_client") as conn, \
                mock.patch.object(kube_rollout, "ROLLOUT_TIMEOUT", 0):
            conn.return_value.__enter__.return_value = self.api
            result = provisioning.execute(config, "service_init", tag_branch="main")
        self.assertEqual(result["summary"], {
            "total": 2, "success": 1, "failed": 1, "changed": 2})
        self.assertIn("服务初始化失败", result["message"])
        self.assertIn("startup failed", result["results"][0]["log"])
        self.assertEqual(result["results"][1]["status"], "success")
