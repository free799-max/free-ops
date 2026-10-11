from unittest import mock

from rest_framework.test import APITestCase

from apps.users.models import User

from .models import NotifyChannel, NotifyRecord
from .senders import notify_send


class NotifyTestBase(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.user = User.objects.create_user(
            username="dev", password="dev123", nickname="开发")

    def login(self, username="admin", password="admin123"):
        resp = self.client.post("/api/auth/login/",
                                {"username": username, "password": password})
        assert resp.status_code == 200 and resp.data["code"] == 0, resp.data
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")


class NotifyChannelApiTests(NotifyTestBase):
    def test_channel_crud(self):
        self.login()
        resp = self.client.post("/api/notify/channels/", {
            "name": "钉钉群", "channel_type": "dingtalk",
            "config": {"webhook": "https://oapi.dingtalk.com/robot/send?access_token=x"},
            "remark": "发布通知",
        }, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        cid = resp.data["id"]
        self.assertEqual(resp.data["created_by_name"], "admin")
        self.assertTrue(resp.data["enabled"])

        resp = self.client.get("/api/notify/channels/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["total"], 1)

        resp = self.client.patch(
            f"/api/notify/channels/{cid}/",
            {"enabled": False}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertFalse(resp.data["enabled"])

        resp = self.client.delete(f"/api/notify/channels/{cid}/")
        self.assertEqual(resp.status_code, 204)
        self.assertFalse(NotifyChannel.objects.filter(id=cid).exists())

    def test_write_requires_admin(self):
        self.login("dev", "dev123")
        resp = self.client.post("/api/notify/channels/", {
            "name": "钉钉群", "channel_type": "dingtalk",
            "config": {"webhook": "https://oapi.dingtalk.com/x"},
        }, format="json")
        self.assertEqual(resp.status_code, 403)
        resp = self.client.get("/api/notify/channels/")
        self.assertEqual(resp.status_code, 200)

    def test_validate_required_config(self):
        self.login()
        for channel_type in ("dingtalk", "wecom", "feishu"):
            resp = self.client.post("/api/notify/channels/", {
                "name": f"{channel_type}缺webhook",
                "channel_type": channel_type, "config": {},
            }, format="json")
            self.assertEqual(resp.status_code, 400, channel_type)

        resp = self.client.post("/api/notify/channels/", {
            "name": "邮件缺配置", "channel_type": "email",
            "config": {"host": "smtp.example.com"},
        }, format="json")
        self.assertEqual(resp.status_code, 400)

        resp = self.client.post("/api/notify/channels/", {
            "name": "邮件收件人为空", "channel_type": "email",
            "config": {"host": "smtp.example.com", "port": 465,
                       "from_addr": "ops@example.com", "to_addrs": []},
        }, format="json")
        self.assertEqual(resp.status_code, 400)

        resp = self.client.post("/api/notify/channels/", {
            "name": "webhook缺url", "channel_type": "webhook", "config": {},
        }, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_email_password_masked_and_preserved(self):
        self.login()
        resp = self.client.post("/api/notify/channels/", {
            "name": "邮件", "channel_type": "email",
            "config": {"host": "smtp.example.com", "port": 465,
                       "use_ssl": True, "username": "ops@example.com",
                       "password": "secret123",
                       "from_addr": "ops@example.com",
                       "to_addrs": ["a@example.com"]},
        }, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        cid = resp.data["id"]
        self.assertEqual(resp.data["config"]["password"], "***")

        # PATCH 传回掩码时应保留原密码
        resp = self.client.patch(
            f"/api/notify/channels/{cid}/",
            {"config": {"host": "smtp.example.com", "port": 465,
                        "use_ssl": True, "username": "ops@example.com",
                        "password": "***",
                        "from_addr": "ops@example.com",
                        "to_addrs": ["a@example.com", "b@example.com"]}},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        channel = NotifyChannel.objects.get(id=cid)
        self.assertEqual(channel.config["password"], "secret123")
        self.assertEqual(channel.config["to_addrs"],
                         ["a@example.com", "b@example.com"])

    def test_test_action(self):
        self.login()
        channel = NotifyChannel.objects.create(
            name="钉钉群", channel_type="dingtalk",
            config={"webhook": "https://oapi.dingtalk.com/robot/send?access_token=x"})
        with mock.patch("apps.notify.senders.requests.post") as post:
            post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}
            resp = self.client.post(f"/api/notify/channels/{channel.id}/test/")
        self.assertEqual(resp.status_code, 200, resp.data)
        result = resp.data["data"][0]
        self.assertEqual(result["channel"], "钉钉群")
        self.assertTrue(result["success"])
        self.assertEqual(result["error"], "")
        post.assert_called_once()
        record = NotifyRecord.objects.get(channel=channel)
        self.assertEqual(record.status, "success")
        self.assertEqual(record.source, "notify.test")

    def test_test_action_failure(self):
        self.login()
        channel = NotifyChannel.objects.create(
            name="飞书群", channel_type="feishu",
            config={"webhook": "https://open.feishu.cn/x"})
        with mock.patch("apps.notify.senders.requests.post") as post:
            post.return_value.json.return_value = {"code": 19021, "msg": "sign match fail"}
            resp = self.client.post(f"/api/notify/channels/{channel.id}/test/")
        self.assertEqual(resp.status_code, 200, resp.data)
        result = resp.data["data"][0]
        self.assertFalse(result["success"])
        self.assertIn("sign match fail", result["error"])
        record = NotifyRecord.objects.get(channel=channel)
        self.assertEqual(record.status, "failed")
        self.assertIn("sign match fail", record.error)


class NotifySendTests(NotifyTestBase):
    def test_notify_send_records_and_skips_disabled(self):
        enabled = NotifyChannel.objects.create(
            name="钉钉群", channel_type="dingtalk",
            config={"webhook": "https://oapi.dingtalk.com/x"})
        disabled = NotifyChannel.objects.create(
            name="停用渠道", channel_type="wecom",
            config={"webhook": "https://qyapi.weixin.qq.com/x"},
            enabled=False)
        with mock.patch("apps.notify.senders.requests.post") as post:
            post.return_value.json.return_value = {"errcode": 0, "errmsg": "ok"}
            results = notify_send(
                NotifyChannel.objects.all(), "标题", "内容",
                source="cicd.pipeline")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["channel"], "钉钉群")
        self.assertTrue(results[0]["success"])
        post.assert_called_once()
        self.assertEqual(NotifyRecord.objects.count(), 1)
        record = NotifyRecord.objects.get()
        self.assertEqual(record.channel_id, enabled.id)
        self.assertEqual(record.status, "success")
        self.assertEqual(record.source, "cicd.pipeline")

    def test_notify_send_exception_recorded(self):
        channel = NotifyChannel.objects.create(
            name="自建钩子", channel_type="webhook",
            config={"url": "https://example.com/hook"})
        with mock.patch("apps.notify.senders.requests.post") as post:
            post.side_effect = RuntimeError("connection refused")
            results = notify_send([channel], "标题", "内容")
        self.assertFalse(results[0]["success"])
        self.assertEqual(results[0]["error"], "connection refused")
        record = NotifyRecord.objects.get(channel=channel)
        self.assertEqual(record.status, "failed")
        self.assertEqual(record.error, "connection refused")


class NotifyRecordApiTests(NotifyTestBase):
    def test_records_list_and_filter(self):
        self.login()
        channel = NotifyChannel.objects.create(
            name="钉钉群", channel_type="dingtalk",
            config={"webhook": "https://oapi.dingtalk.com/x"})
        NotifyRecord.objects.create(
            channel=channel, title="A", status="success", source="notify.test")
        NotifyRecord.objects.create(
            channel=channel, title="B", status="failed", error="超时")

        resp = self.client.get("/api/notify/records/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["data"]["total"], 2)
        self.assertEqual(resp.data["data"]["list"][0]["channel_name"], "钉钉群")

        resp = self.client.get("/api/notify/records/?status=failed")
        self.assertEqual(resp.data["data"]["total"], 1)
        self.assertEqual(resp.data["data"]["list"][0]["title"], "B")

        resp = self.client.get(f"/api/notify/records/?channel={channel.id}")
        self.assertEqual(resp.data["data"]["total"], 2)

        # 记录只读：不允许创建
        resp = self.client.post("/api/notify/records/",
                                {"title": "X"}, format="json")
        self.assertEqual(resp.status_code, 405)
