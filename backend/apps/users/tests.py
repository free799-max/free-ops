"""API Key 模型、认证与管理接口的测试。"""

import hashlib
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import ApiKey, User


def make_key(user, name="测试密钥", **kwargs):
    raw_key, prefix, key_hash = ApiKey.generate()
    api_key = ApiKey.objects.create(
        user=user, name=name, prefix=prefix, key_hash=key_hash, **kwargs
    )
    return api_key, raw_key


class ApiKeyGenerateTests(TestCase):
    def test_generate_format_and_hash(self):
        raw_key, prefix, key_hash = ApiKey.generate()
        self.assertTrue(raw_key.startswith("fok_"))
        self.assertEqual(prefix, raw_key[:12])
        self.assertEqual(key_hash, hashlib.sha256(raw_key.encode()).hexdigest())

    def test_is_valid(self):
        user = User.objects.create_user(username="u1", password="pass123456")
        api_key, _ = make_key(user)
        self.assertTrue(api_key.is_valid())

        api_key.is_active = False
        self.assertFalse(api_key.is_valid())

        api_key.is_active = True
        api_key.expires_at = timezone.now() - timedelta(minutes=1)
        self.assertFalse(api_key.is_valid())


class ApiKeyAuthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="pass123456")
        self.client = APIClient()

    def test_auth_with_authorization_header(self):
        _, raw_key = make_key(self.user)
        resp = self.client.get(
            "/api/auth/user-info/", HTTP_AUTHORIZATION=f"Api-Key {raw_key}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["username"], "alice")

    def test_auth_with_x_api_key_header(self):
        _, raw_key = make_key(self.user)
        resp = self.client.get("/api/auth/user-info/", HTTP_X_API_KEY=raw_key)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["username"], "alice")

    def test_wrong_key_returns_401(self):
        make_key(self.user)
        resp = self.client.get(
            "/api/auth/user-info/", HTTP_AUTHORIZATION="Api-Key fok_wrongkey"
        )
        self.assertEqual(resp.status_code, 401)

    def test_disabled_key_returns_401(self):
        _, raw_key = make_key(self.user, is_active=False)
        resp = self.client.get(
            "/api/auth/user-info/", HTTP_AUTHORIZATION=f"Api-Key {raw_key}"
        )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()["message"], "API Key 已禁用")

    def test_expired_key_returns_401(self):
        _, raw_key = make_key(self.user, expires_at=timezone.now() - timedelta(minutes=1))
        resp = self.client.get(
            "/api/auth/user-info/", HTTP_AUTHORIZATION=f"Api-Key {raw_key}"
        )
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.json()["message"], "API Key 已过期")

    def test_last_used_at_updated(self):
        api_key, raw_key = make_key(self.user)
        self.assertIsNone(api_key.last_used_at)
        self.client.get("/api/auth/user-info/", HTTP_AUTHORIZATION=f"Api-Key {raw_key}")
        api_key.refresh_from_db()
        self.assertIsNotNone(api_key.last_used_at)

    def test_last_used_at_throttled_within_60s(self):
        api_key, raw_key = make_key(self.user)
        recent = timezone.now() - timedelta(seconds=30)
        ApiKey.objects.filter(pk=api_key.pk).update(last_used_at=recent)
        self.client.get("/api/auth/user-info/", HTTP_AUTHORIZATION=f"Api-Key {raw_key}")
        api_key.refresh_from_db()
        self.assertEqual(api_key.last_used_at, recent)


class ApiKeyViewSetTests(TestCase):
    MAX_KEYS = 20

    def setUp(self):
        self.user_a = User.objects.create_user(username="user_a", password="pass123456")
        self.user_b = User.objects.create_user(username="user_b", password="pass123456")
        self.client = APIClient()
        self.client.force_authenticate(self.user_a)

    def _list_ids(self):
        resp = self.client.get("/api/api-keys/")
        self.assertEqual(resp.status_code, 200)
        return [item["id"] for item in resp.json()["data"]["list"]]

    def test_create_returns_one_time_key(self):
        resp = self.client.post("/api/api-keys/", {"name": "Jenkins 发布程序"}, format="json")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["message"], "请立即保存，密钥只显示一次")
        raw_key = body["data"]["key"]
        self.assertTrue(raw_key.startswith("fok_"))

        # 列表不再返回明文
        self.assertNotIn("key", self.client.get("/api/api-keys/").json()["data"]["list"][0])

        # 明文可立即用于认证
        self.client.force_authenticate(user=None)
        resp = self.client.get("/api/auth/user-info/", HTTP_X_API_KEY=raw_key)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["username"], "user_a")

    def test_user_cannot_see_or_delete_others_key(self):
        key_b, _ = make_key(self.user_b)
        self.assertNotIn(key_b.id, self._list_ids())

        resp = self.client.delete(f"/api/api-keys/{key_b.id}/")
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(ApiKey.objects.filter(pk=key_b.pk).exists())

    def test_staff_can_see_all_keys(self):
        key_a, _ = make_key(self.user_a)
        key_b, _ = make_key(self.user_b)
        staff = User.objects.create_user(username="staff", password="pass123456", is_staff=True)
        self.client.force_authenticate(staff)
        ids = self._list_ids()
        self.assertIn(key_a.id, ids)
        self.assertIn(key_b.id, ids)

    def test_max_active_keys_limit(self):
        for i in range(self.MAX_KEYS):
            make_key(self.user_a, name=f"key-{i}")
        resp = self.client.post("/api/api-keys/", {"name": "超限"}, format="json")
        self.assertEqual(resp.status_code, 400)
