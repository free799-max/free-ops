from unittest import mock

from rest_framework.test import APITestCase

from apps.users.models import User

from . import provisioning
from .models import (
    AppConfig, AppDeployConfig, JenkinsInstance, JenkinsJobTemplate,
    Pipeline, ProvisionRecord, ReleaseRecord,
)


class ProvisionHistoryTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="ops", is_staff=True)
        instance = JenkinsInstance.objects.create(
            name="jenkins", base_url="http://jenkins.local", username="u", api_token="t")
        template = JenkinsJobTemplate.objects.create(
            name="test", instance=instance, config_xml="<project/>")
        pipeline = Pipeline.objects.create(
            name="test", jenkins_instance=instance, job_template=template)
        app = AppConfig.objects.create(
            name="shop/demo/server", project="shop", system="demo",
            release_type="server", dev_language="java", pipeline=pipeline)
        cls.config = AppDeployConfig.objects.create(
            app=app, origin="cn", env="test", manage_config="old")
        cls.other = AppDeployConfig.objects.create(app=app, origin="cn", env="prod")
        cls.url = f"/api/cicd/deploy-configs/{cls.config.id}/"

    def setUp(self):
        self.client.force_authenticate(self.user)
        self.target = {"resource": "vm", "value": "host-1", "label": "demo"}
        self.enterContext(mock.patch.object(
            provisioning, "resolve_server_targets", return_value=[self.target]))
        self.run_items = self.enterContext(mock.patch.object(
            provisioning, "_server_items", return_value=[provisioning._item(
                self.target, "success", changed=True, expected="raw-before",
                actual="raw-after", diff="-a\n+b\n+password=unsafe",
                log="log line\ntoken=unsafe")]))

    def post(self, action, **params):
        return self.client.post(self.url + "provision/", {"action": action, **params},
                                format="json")

    def detail(self, pk):
        response = self.client.get(self.url + f"provision-history/{pk}/")
        self.assertEqual(response.status_code, 200, response.data)
        return response.data["data"]

    def test_history_pagination_redaction_and_writeback(self):
        first = self.post("config_compare").data["data"]
        self.assertEqual(first["results"][0]["actual"], "raw-after")
        write = self.post("config_writeback").data["data"]
        self.assertTrue(self.detail(write["record_id"])["result"]["saved"])
        last = self.post("config_compare").data["data"]
        response = self.client.get(self.url + "provision-history/", {
            "action": "config_compare", "page_size": 1})
        self.assertEqual(response.status_code, 200, response.data)
        page = response.data["data"]
        self.assertEqual(page["total"], 2)
        self.assertEqual(len(page["list"]), 1)
        self.assertEqual(page["list"][0]["id"], last["record_id"])
        self.assertNotIn("result", page["list"][0])
        self.assertNotIn("build_log", page["list"][0])
        detail = self.detail(first["record_id"])
        self.assertEqual(detail["operator"], "ops")
        self.assertEqual(detail["status"], "success")
        self.assertTrue(detail["finished_at"])
        self.assertNotIn("unsafe", str(detail))
        self.assertNotIn("raw-", str(detail))
        self.assertIn("-a\n+b", detail["result"]["results"][0]["diff"])
        self.assertIn("log line", detail["result"]["results"][0]["log"])

    def test_denied_or_other_config_cannot_see_history(self):
        entry = self.post("config_compare").data["data"]["record_id"]
        url = f"/api/cicd/deploy-configs/{self.other.pk}/provision-history/"
        self.assertEqual(self.client.get(url).data["data"]["total"], 0)
        self.assertEqual(self.client.get(url + f"{entry}/").status_code, 404)
        self.client.force_authenticate(User.objects.create_user(username="reader"))
        history = self.url + "provision-history/"
        self.assertEqual(self.client.get(history).status_code, 403)
        self.assertEqual(self.client.get(history + f"{entry}/").status_code, 403)

    def test_secret_content_and_environment_credentials_not_in_history(self):
        self.run_items.return_value = [
            provisioning._item({"value": "Secret/demo"}, "success",
                               expected="private source", actual="private data",
                               diff="+private content"),
            provisioning._item({"value": "Deployment/demo"}, "success",
                               diff="+ - name: DB_PASSWORD\n+   value: private value")]
        record_id = self.post("config_compare").data["data"]["record_id"]
        detail = self.detail(record_id)
        self.assertNotIn("private", str(detail))
        self.assertIn("******", detail["result"]["results"][1]["diff"])

    def test_preflight_failure_and_partial_results_are_persisted(self):
        response = self.post("service_init", tag_branch="not-built")
        self.assertEqual(response.status_code, 400)
        detail = self.detail(ProvisionRecord.objects.get().pk)
        self.assertEqual(detail["status"], "failed")
        self.assertIn("尚未构建成功", detail["message"])
        self.assertIsNone(detail["result"])
        self.run_items.return_value.append(provisioning._item(
            {"value": "host-2"}, "failed", message="权限不足"))
        result = self.post("config_compare").data["data"]
        detail = self.detail(result["record_id"])
        self.assertEqual(detail["status"], "partial")
        self.assertEqual(detail["result"]["results"][1]["message"], "权限不足")

    def start_build(self, client):
        client.trigger_build.return_value = "http://jenkins.local/queue/1/"
        response = self.client.post(self.url + "build/", {
            "tag_branch": "main", "build_version": "main_12345678"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        record = ReleaseRecord.objects.get()
        record.jenkins_build_url = "http://jenkins.local/job/demo/5/"
        record.save()
        return record

    def poll(self, client, record, start, text, result):
        client.get_build_log.return_value = {
            "size": start + len(text.encode()), "text": text, "more": not result}
        client.get_build_status.return_value = {
            "number": 5, "building": not result, "result": result}
        response = self.client.get(f"/api/cicd/release-records/{record.id}/log/",
                                   {"start": start})
        self.assertEqual(response.status_code, 200, response.data)

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_build_and_startup_failure_share_one_record(self, jenkins):
        client = jenkins.return_value
        record = self.start_build(client)
        for _ in range(2):
            self.poll(client, record, 0, "abc", None)
        self.poll(client, record, 3, "done", "SUCCESS")
        self.run_items.return_value = [provisioning._item(
            self.target, "failed", message="启动失败", log="CrashLoopBackOff")]
        params = dict(build_record_id=record.pk, tag_branch="main",
                      build_version="main_12345678")
        result = self.post("service_init", **params)
        self.assertEqual(result.status_code, 200, result.data)
        entry = ProvisionRecord.objects.get()
        self.assertEqual(result.data["data"]["record_id"], entry.id)
        detail = self.detail(entry.id)
        self.assertEqual(detail["version"], "main_12345678")
        self.assertEqual(detail["build_log"], "abcdone")
        self.assertEqual(detail["status"], "failed")
        self.assertIn("CrashLoopBackOff", str(detail["result"]))
        self.assertEqual(self.post("service_init", **params).status_code, 400)
        self.run_items.assert_called_once()

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_build_failure_visible_without_provision_request(self, jenkins):
        client = jenkins.return_value
        record = self.start_build(client)
        self.poll(client, record, 0, "compile error", "FAILURE")
        entry = self.detail(ProvisionRecord.objects.get().pk)
        self.assertEqual(entry["status"], "failed")
        self.assertEqual(entry["build_log"], "compile error")
        self.assertIn("FAILURE", entry["message"])

    def test_failed_build_trigger_is_recorded(self):
        self.config.app.pipeline = None
        self.config.app.save()
        response = self.client.post(self.url + "build/", {"tag_branch": "dev"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ProvisionRecord.objects.get().status, "failed")
