import json
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from asgiref.sync import async_to_sync
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.models import User

from .models import (
    AiModelConfig, AssistantMessage, AssistantPendingAction, AssistantSession,
)
from .agent import run_chat
from .crypto import encrypt
from .services import confirm_action
from .tools import ToolContext
from .tools import cicd as cicd_tools
from .tools import cmdb as cmdb_tools


def make_user(username="alice", **kwargs):
    return User.objects.create_user(username=username, password="x", **kwargs)


class ModelConfigTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin", password="x", email="a@a.com"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def test_first_config_becomes_default(self):
        first = AiModelConfig.objects.create(
            name="a", base_url="http://x/v1", model="m"
        )
        self.assertTrue(first.is_default)
        second = AiModelConfig.objects.create(
            name="b", base_url="http://y/v1", model="m2", is_default=True
        )
        first.refresh_from_db()
        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_admin_only(self):
        AiModelConfig.objects.create(name="a", base_url="http://x/v1", model="m")
        user = make_user()
        client = APIClient()
        client.force_authenticate(user)
        self.assertEqual(client.get("/api/assistant/models/").status_code, 403)
        self.assertEqual(self.client.get("/api/assistant/models/").status_code, 200)

    def test_reject_bad_base_url(self):
        resp = self.client.post("/api/assistant/models/", {
            "name": "x", "base_url": "ftp://x", "model": "m",
        }, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_provider_catalog_endpoint(self):
        resp = self.client.get("/api/assistant/models/providers/")
        self.assertEqual(resp.status_code, 200)
        rows = resp.json()["data"]
        self.assertGreaterEqual(len(rows), 25)
        values = {row["value"] for row in rows}
        self.assertTrue({"qwen", "deepseek", "ollama", "azure_openai"} <= values)
        groups = {row["group"] for row in rows}
        self.assertTrue({"国内云厂商", "海外模型服务", "聚合与网关", "本地部署"} <= groups)

    def test_azure_requires_api_version(self):
        resp = self.client.post("/api/assistant/models/", {
            "name": "az", "provider": "azure_openai",
            "base_url": "https://demo.openai.azure.com",
            "model": "gpt-4o", "extra_params": {},
        }, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("api_version", json.dumps(resp.json(), ensure_ascii=False))

    def test_reject_placeholder_base_url(self):
        resp = self.client.post("/api/assistant/models/", {
            "name": "az", "provider": "azure_openai",
            "base_url": "https://<资源名>.openai.azure.com",
            "model": "gpt-4o", "extra_params": {"api_version": "2024-10-21"},
        }, format="json")
        self.assertEqual(resp.status_code, 400)


class ProviderRoutingTests(TestCase):
    def test_model_prefix(self):
        from .llm import _model_string

        plain = AiModelConfig(provider="qwen", model="qwen-plus")
        azure = AiModelConfig(provider="azure_openai", model="gpt-4o")
        self.assertEqual(_model_string(plain), "openai/qwen-plus")
        self.assertEqual(_model_string(azure), "azure/gpt-4o")

    def test_extra_params_passthrough_and_reserved_keys(self):
        from .llm import _client_kwargs

        config = AiModelConfig(
            provider="deepseek", base_url="http://x/v1", model="deepseek-chat",
            timeout=30,
            extra_params={
                "top_p": 0.8,
                "frequency_penalty": 0.2,
                "api_key": "leak",
                "model": "other",
                "messages": [],
                "stream": False,
                "timeout": 999,
            },
        )
        kwargs = _client_kwargs(config, "sk-real")
        self.assertEqual(kwargs["top_p"], 0.8)
        self.assertEqual(kwargs["frequency_penalty"], 0.2)
        self.assertEqual(kwargs["api_key"], "sk-real")
        self.assertEqual(kwargs["model"], "openai/deepseek-chat")
        self.assertEqual(kwargs["timeout"], 30)
        self.assertNotIn("messages", kwargs)
        self.assertNotIn("stream", kwargs)


class ApiKeyStorageTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin", password="x", email="a@a.com"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def _create(self, **overrides):
        payload = {
            "name": "key-test", "provider": "deepseek",
            "base_url": "https://api.deepseek.com/v1",
            "model": "deepseek-chat", "api_key": "sk-test-12345678",
        }
        payload.update(overrides)
        return self.client.post("/api/assistant/models/", payload, format="json")

    def test_key_is_encrypted_and_mask_only(self):
        resp = self._create()
        self.assertEqual(resp.status_code, 201)
        data = resp.json()["data"]
        self.assertNotIn("sk-test-12345678", json.dumps(data, ensure_ascii=False))
        self.assertTrue(data["has_api_key"])
        self.assertEqual(data["api_key_masked"], "sk-****5678")

        config = AiModelConfig.objects.get(pk=data["id"])
        self.assertNotEqual(config.api_key_encrypted, "sk-test-12345678")
        self.assertNotIn("sk-test-12345678", config.api_key_encrypted)
        self.assertEqual(config.resolved_api_key(), "sk-test-12345678")

    def test_blank_api_key_keeps_existing(self):
        created = self._create().json()["data"]
        resp = self.client.patch(
            f"/api/assistant/models/{created['id']}/",
            {"name": "renamed", "api_key": ""}, format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json()["data"]["has_api_key"])
        config = AiModelConfig.objects.get(pk=created["id"])
        self.assertEqual(config.resolved_api_key(), "sk-test-12345678")

    def test_clear_api_key(self):
        created = self._create().json()["data"]
        resp = self.client.patch(
            f"/api/assistant/models/{created['id']}/",
            {"clear_api_key": True}, format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["data"]["has_api_key"])
        config = AiModelConfig.objects.get(pk=created["id"])
        self.assertEqual(config.resolved_api_key(), "")


class DiscoverModelsTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="admin", password="x", email="a@a.com"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def _fake_client(self, status_code=200, payload=None, error=None):
        response = type("Resp", (), {
            "status_code": status_code,
            "json": lambda self: payload if payload is not None else {},
        })()

        class FakeClient:
            last_headers = None
            last_url = None

            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url, headers=None):
                FakeClient.last_url = url
                FakeClient.last_headers = headers
                if error:
                    raise error
                return response

        return FakeClient

    def test_returns_sorted_ids(self):
        fake = self._fake_client(payload={
            "data": [{"id": "m2"}, {"id": "m1"}, {"id": None}],
        })
        with patch("apps.assistant.views.httpx.Client", fake):
            resp = self.client.post("/api/assistant/models/discover/", {
                "provider": "deepseek",
                "base_url": "https://api.deepseek.com/v1",
                "api_key": "sk-x",
            }, format="json")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()["data"]
        self.assertEqual(data["models"], ["m1", "m2"])
        self.assertEqual(fake.last_url, "https://api.deepseek.com/v1/models")
        self.assertEqual(fake.last_headers, {"Authorization": "Bearer sk-x"})

    def test_saved_config_uses_stored_key(self):
        config = AiModelConfig.objects.create(
            name="c", provider="qwen", base_url="https://qwen.example/v1",
            model="m",
        )
        config.api_key_encrypted = encrypt("sk-stored")
        config.save(update_fields=["api_key_encrypted"])
        fake = self._fake_client(payload=[{"id": "qwen-max"}])
        with patch("apps.assistant.views.httpx.Client", fake):
            resp = self.client.post("/api/assistant/models/discover/", {
                "config_id": config.id,
            }, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["data"]["models"], ["qwen-max"])
        self.assertEqual(fake.last_headers, {"Authorization": "Bearer sk-stored"})

    def test_azure_is_manual(self):
        resp = self.client.post("/api/assistant/models/discover/", {
            "provider": "azure_openai",
            "base_url": "https://demo.openai.azure.com",
        }, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("部署名", resp.json()["message"])

    def test_auth_failure_message(self):
        fake = self._fake_client(status_code=401)
        with patch("apps.assistant.views.httpx.Client", fake):
            resp = self.client.post("/api/assistant/models/discover/", {
                "base_url": "https://x/v1",
            }, format="json")
        self.assertEqual(resp.status_code, 502)
        self.assertIn("API Key", resp.json()["message"])

    def test_connection_error(self):
        fake = self._fake_client(error=OSError("boom"))
        with patch("apps.assistant.views.httpx.Client", fake):
            resp = self.client.post("/api/assistant/models/discover/", {
                "base_url": "https://x/v1",
            }, format="json")
        self.assertEqual(resp.status_code, 502)
        self.assertIn("无法连接", resp.json()["message"])


class SessionTests(TestCase):
    def test_sessions_are_isolated(self):
        alice, bob = make_user("alice"), make_user("bob")
        session = AssistantSession.objects.create(user=alice, title="a")
        client = APIClient()
        client.force_authenticate(bob)
        self.assertEqual(
            client.get(f"/api/assistant/sessions/{session.id}/messages/").status_code,
            404,
        )
        client.force_authenticate(alice)
        self.assertEqual(
            client.get(f"/api/assistant/sessions/{session.id}/messages/").status_code,
            200,
        )

    def test_archive_session(self):
        user = make_user()
        session = AssistantSession.objects.create(user=user, title="a")
        client = APIClient()
        client.force_authenticate(user)
        resp = client.delete(f"/api/assistant/sessions/{session.id}/")
        self.assertEqual(resp.status_code, 204)
        session.refresh_from_db()
        self.assertTrue(session.archived)


class ToolMappingTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.session = AssistantSession.objects.create(user=self.user, title="t")
        self.ctx = ToolContext(
            user=self.user, auth_header="Bearer x", session=self.session,
            base_url="http://testserver",
        )

    def test_bool_filter_moves_to_query(self):
        fake = AsyncMock(return_value={"total": 1, "list": [{"id": 1, "name": "h"}]})
        with patch("apps.assistant.tools.cmdb.api_get", fake):
            result = async_to_sync(cmdb_tools.query_instances)(self.ctx, {
                "model_code": "vm",
                "filters": {"online": True},
            })
        params = fake.await_args.kwargs["params"]
        self.assertNotIn("online", params)
        payload = json.loads(params["query"])
        self.assertEqual(payload["conditions"][0]["field"], "online")
        self.assertEqual(result["total"], 1)

    def test_relation_direction(self):
        from apps.assistant.tools.cmdb import instance_relations

        rows = [
            {"id": 1, "source": 10, "target": 20,
             "relation_name": "运行于", "relation_inverse_name": "包含",
             "relation_is_symmetric": False,
             "source_display": "h0", "target_display": "sys",
             "source_model_name": "主机", "target_model_name": "系统"},
            {"id": 2, "source": 30, "target": 10,
             "relation_name": "包含", "relation_inverse_name": "属于",
             "relation_is_symmetric": False,
             "source_display": "proj", "target_display": "h0",
             "source_model_name": "项目", "target_model_name": "主机"},
        ]
        fake = AsyncMock(return_value=rows)
        with patch("apps.assistant.tools.cmdb.api_get", fake):
            result = async_to_sync(instance_relations)(
                self.ctx, {"instance_id": 10}
            )
        self.assertEqual(result["rows"][0]["direction"], "outbound")
        self.assertEqual(result["rows"][0]["relation"], "运行于")
        self.assertEqual(result["rows"][1]["direction"], "inbound")
        self.assertEqual(result["rows"][1]["relation"], "属于")


class PrepareReleaseTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.session = AssistantSession.objects.create(user=self.user, title="t")
        self.ctx = ToolContext(
            user=self.user, auth_header="Bearer x", session=self.session,
            base_url="http://testserver",
        )

    def _detail(self):
        return {
            "id": 1, "name": "order-api", "project": "shop", "system": "order",
            "release_type": "kube", "dev_stage": "TEST",
            "deploy_configs": [
                {"origin": "aliyun", "env": "test", "deploy_targets": []},
                {"origin": "aliyun", "env": "prod", "deploy_targets": []},
            ],
        }

    def test_prod_release_requires_build(self):
        async def fake_get(ctx, path, params=None, timeout=20.0):
            if "detail-config" in path:
                return self._detail()
            if path == "/api/cicd/release-plans/":
                return {"list": [{"id": 7, "name": "p", "tag_branch": "origin/master"}]}
            if path == "/api/cicd/release-records/":
                return {"total": 0, "list": []}
            return {}

        with patch("apps.assistant.tools.cicd.api_get", side_effect=fake_get):
            result = async_to_sync(cicd_tools.prepare_release)(self.ctx, {
                "app_id": 1, "origin": "aliyun", "env": "prod",
                "action": "release", "tag_branch": "origin/master",
            })
        self.assertFalse(result["ok"])
        self.assertIn("构建", result["reason"])

    def test_prepare_creates_pending_action(self):
        async def fake_get(ctx, path, params=None, timeout=20.0):
            if "detail-config" in path:
                return self._detail()
            if path == "/api/cicd/release-plans/":
                return {"list": []}
            return {}

        with patch("apps.assistant.tools.cicd.api_get", side_effect=fake_get):
            result = async_to_sync(cicd_tools.prepare_release)(self.ctx, {
                "app_id": 1, "origin": "aliyun", "env": "test",
                "action": "release", "tag_branch": "origin/master",
            })
        self.assertTrue(result["ok"])
        action = AssistantPendingAction.objects.get(pk=result["action_id"])
        self.assertEqual(action.status, "pending")
        self.assertEqual(action.payload["env"], "test")


class ConfirmActionTests(TestCase):
    def setUp(self):
        self.user = make_user()
        self.session = AssistantSession.objects.create(user=self.user, title="t")

    def _action(self):
        return AssistantPendingAction.objects.create(
            session=self.session, user=self.user,
            tool_name="cicd_prepare_release", title="发布 order-api",
            payload={"app_id": 1, "app_name": "order-api", "origin": "aliyun",
                     "env": "test", "action": "release",
                     "tag_branch": "origin/master", "plan_id": 7,
                     "plan_will_be_created": False, "deploy_hosts": []},
            expires_at=timezone.now() + timedelta(minutes=10),
        )

    def test_cancel_marks_status(self):
        action = self._action()

        async def run():
            events = []
            async for event in confirm_action(
                str(action.id), self.user, "cancel", "Bearer x"
            ):
                events.append(event)
            return events

        events = async_to_sync(run)()
        action.refresh_from_db()
        self.assertEqual(action.status, "cancelled")
        self.assertTrue(any(e["type"] == "delta" for e in events))

    def test_expired_action_returns_error(self):
        action = self._action()
        action.expires_at = timezone.now() - timedelta(seconds=1)
        action.save(update_fields=["expires_at"])

        async def run():
            return [e async for e in confirm_action(
                str(action.id), self.user, "confirm", "Bearer x"
            )]

        events = async_to_sync(run)()
        action.refresh_from_db()
        self.assertEqual(action.status, "expired")
        self.assertEqual(events[0]["type"], "error")


class AgentLoopTests(TransactionTestCase):
    def setUp(self):
        self.user = make_user()
        self.session = AssistantSession.objects.create(user=self.user, title="t")
        AiModelConfig.objects.create(
            name="fake", base_url="http://fake/v1", model="fake-model"
        )

    def _collect(self):
        async def run():
            return [
                event async for event in run_chat(
                    self.user, self.session, "有哪些主机", "Bearer x"
                )
            ]

        return async_to_sync(run)()

    def test_tool_call_then_answer(self):
        async def fake_stream(config, messages, tools=None):
            if any(m.get("role") == "tool" for m in messages):
                yield {"type": "delta", "text": "共 1 台主机"}
                yield {"type": "end", "tool_calls": [], "usage": {}}
            else:
                yield {"type": "delta", "text": "我查一下。"}
                yield {
                    "type": "end",
                    "tool_calls": [{
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "cmdb_list_models",
                                     "arguments": "{}"},
                    }],
                    "usage": {},
                }

        with patch("apps.assistant.agent.stream_chat", fake_stream), \
                patch("apps.assistant.agent.execute_tool",
                      AsyncMock(return_value={"total": 1, "rows": []})):
            events = self._collect()

        types = [event["type"] for event in events]
        self.assertIn("tool", types)
        self.assertIn("tool_result", types)
        self.assertEqual(types[-1], "done")
        message = AssistantMessage.objects.filter(
            session=self.session, role="assistant"
        ).first()
        self.assertIn("共 1 台主机", message.content["text"])

    def test_confirm_event_stops_loop(self):
        async def fake_stream(config, messages, tools=None):
            yield {"type": "end", "tool_calls": [{
                "id": "call_2",
                "type": "function",
                "function": {
                    "name": "cicd_prepare_release",
                    "arguments": "{\"app_id\": 1}",
                },
            }], "usage": {}}

        preview = {
            "action_id": "11111111-1111-1111-1111-111111111111",
            "preview": {
                "title": "发布 x", "details": [], "warnings": [],
            },
        }
        with patch("apps.assistant.agent.stream_chat", fake_stream), \
                patch("apps.assistant.agent.execute_tool",
                      AsyncMock(return_value=preview)):
            events = self._collect()

        confirm = [e for e in events if e["type"] == "confirm"]
        self.assertEqual(len(confirm), 1)
        self.assertEqual(
            confirm[0]["action_id"], "11111111-1111-1111-1111-111111111111"
        )
        message = AssistantMessage.objects.filter(
            session=self.session, role="assistant"
        ).first()
        self.assertEqual(message.content["confirm"]["title"], "发布 x")
