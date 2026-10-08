"""应用模板 Jinja 渲染与模板片段的测试。"""

from django.test import TestCase
from rest_framework.test import APITestCase

from apps.users.models import User

from .models import AppConfig, AppDeployConfig, AppTemplate, AppTemplateSnippet
from .services import (
    TemplateRenderError,
    render_app_template,
    render_config_value,
    validate_jinja_source,
)


def make_template(**kube_config):
    return AppTemplate.objects.create(
        name="测试模板", dev_language="java", kube_config=kube_config)


class RenderConfigValueTests(TestCase):
    def test_placeholder_types_preserved(self):
        ctx = {"APP_PORT": 8080, "ENABLED": True}
        self.assertEqual(render_config_value(["${APP_PORT}"], ctx), [8080])
        self.assertEqual(render_config_value("${ENABLED}", ctx), True)
        self.assertEqual(render_config_value("端口 ${APP_PORT}", ctx),
                         "端口 8080")

    def test_jinja_expression(self):
        self.assertEqual(
            render_config_value("replicas: {{ N + 1 }}", {"N": 2}),
            "replicas: 3")

    def test_jinja_if_and_for(self):
        text = "{% if FLAG %}on{% else %}off{% endif %}"
        self.assertEqual(render_config_value(text, {"FLAG": True}), "on")
        self.assertEqual(render_config_value(text, {"FLAG": False}), "off")
        loop = "{% for p in PORTS %}{{ p }} {% endfor %}"
        self.assertEqual(render_config_value(loop, {"PORTS": [80, 443]}),
                         "80 443 ")

    def test_jinja_then_placeholder(self):
        text = "{% if FLAG %}值 ${VAL}{% endif %}"
        self.assertEqual(render_config_value(text, {"FLAG": True, "VAL": 5}),
                         "值 5")

    def test_plain_text_untouched(self):
        self.assertEqual(render_config_value("echo hello", {}), "echo hello")

    def test_jinja_syntax_error(self):
        with self.assertRaises(TemplateRenderError):
            render_config_value("{% if %}x{% endif %}", {})


class ValidateJinjaSourceTests(TestCase):
    def test_valid(self):
        self.assertIsNone(validate_jinja_source("{{ A }}"))
        self.assertIsNone(validate_jinja_source("纯文本"))

    def test_invalid(self):
        self.assertIn("语法错误", validate_jinja_source("{% for %}"))


class RenderAppTemplateTests(TestCase):
    def test_structured_json_unchanged(self):
        tpl = make_template(
            replicas=2,
            container={"resources": {"limits": {"cpu": "${CPU}"}}},
        )
        out = render_app_template(tpl, "kube", {"CPU": "500m"})
        self.assertEqual(out["replicas"], 2)
        self.assertEqual(out["container"],
                         {"resources": {"limits": {"cpu": "500m"}}})

    def test_object_key_jinja_yaml_text(self):
        tpl = make_template(
            deployment=(
                "kind: Deployment\n"
                "metadata:\n"
                "  name: \"{{ APP_NAME }}\"\n"
                "spec:\n"
                "  replicas: {{ REPLICAS }}\n"
            ),
        )
        out = render_app_template(
            tpl, "kube", {"APP_NAME": "demo", "REPLICAS": 3})
        self.assertEqual(out["deployment"]["metadata"]["name"], "demo")
        self.assertEqual(out["deployment"]["spec"]["replicas"], 3)

    def test_object_key_json_text_without_jinja(self):
        # 无 Jinja 标记的 JSON/YAML 文本同样解析回对象
        tpl = make_template(ingress='{"kind": "Ingress"}')
        out = render_app_template(tpl, "kube", {})
        self.assertEqual(out["ingress"], {"kind": "Ingress"})

    def test_object_key_jinja_empty_renders_empty_dict(self):
        tpl = make_template(
            ingress="{% if INGRESS_ON %}kind: Ingress{% endif %}")
        out = render_app_template(tpl, "kube", {"INGRESS_ON": False})
        self.assertEqual(out["ingress"], {})
        out = render_app_template(tpl, "kube", {"INGRESS_ON": True})
        self.assertEqual(out["ingress"], {"kind": "Ingress"})

    def test_enabled_switch(self):
        tpl = make_template(
            ingress={"kind": "Ingress"},
            ingress_enabled=False,
            deployment={"kind": "Deployment"},
            deployment_enabled="${DEPLOY_ON}",
        )
        out = render_app_template(tpl, "kube", {"DEPLOY_ON": True})
        self.assertEqual(out["ingress"], {})
        self.assertEqual(out["deployment"], {"kind": "Deployment"})
        self.assertNotIn("ingress_enabled", out)
        self.assertNotIn("deployment_enabled", out)
        out = render_app_template(tpl, "kube", {"DEPLOY_ON": False})
        self.assertEqual(out["deployment"], {})

    def test_enabled_switch_string_false(self):
        tpl = make_template(ingress={"kind": "Ingress"},
                            ingress_enabled="false")
        out = render_app_template(tpl, "kube", {})
        self.assertEqual(out["ingress"], {})

    def test_object_key_invalid_yaml(self):
        tpl = make_template(deployment="kind: [unclosed")
        with self.assertRaises(TemplateRenderError):
            render_app_template(tpl, "kube", {})

    def test_object_key_scalar_result(self):
        tpl = make_template(deployment="{{ 'just-a-string' }}")
        with self.assertRaises(TemplateRenderError):
            render_app_template(tpl, "kube", {})


class SnippetRenderTests(TestCase):
    def test_include_snippet(self):
        AppTemplateSnippet.objects.create(
            name="labels", body='  app: "{{ APP_NAME }}"')
        tpl = make_template(
            deployment="metadata:\n  {% include \"labels\" %}\n")
        out = render_app_template(tpl, "kube", {"APP_NAME": "demo"})
        self.assertEqual(out["deployment"],
                         {"metadata": {"app": "demo"}})

    def test_include_function_with_indent(self):
        # 表达式写法：片段内容按 Column 0 书写，indent 过滤器嵌入目标层级
        AppTemplateSnippet.objects.create(
            name="labels", body='app: "{{ APP_NAME }}"\nsystem: "{{ SYSTEM }}"')
        tpl = make_template(
            deployment=(
                "metadata:\n"
                '  name: "{{ APP_NAME }}"\n'
                '{{ include("labels") | indent(2, true) }}\n'
            ),
        )
        out = render_app_template(
            tpl, "kube", {"APP_NAME": "demo", "SYSTEM": "shop"})
        self.assertEqual(
            out["deployment"],
            {"metadata": {"name": "demo", "app": "demo", "system": "shop"}})

    def test_include_function_missing_snippet(self):
        tpl = make_template(container='{{ include("nope") }}')
        with self.assertRaises(TemplateRenderError) as cm:
            render_app_template(tpl, "kube", {})
        self.assertIn("nope", str(cm.exception))

    def test_include_function_cycle(self):
        AppTemplateSnippet.objects.create(
            name="fa", body='{{ include("fb") }}')
        AppTemplateSnippet.objects.create(
            name="fb", body='{{ include("fa") }}')
        tpl = make_template(container='{{ include("fa") }}')
        with self.assertRaises(TemplateRenderError) as cm:
            render_app_template(tpl, "kube", {})
        self.assertIn("循环引用", str(cm.exception))

    def test_nested_include(self):
        AppTemplateSnippet.objects.create(name="inner", body="v: 1")
        AppTemplateSnippet.objects.create(
            name="outer", body='{% include "inner" %}')
        tpl = make_template(container='{% include "outer" %}')
        out = render_app_template(tpl, "kube", {})
        self.assertEqual(out["container"], {"v": 1})

    def test_missing_snippet(self):
        tpl = make_template(container='{% include "nope" %}')
        with self.assertRaises(TemplateRenderError) as cm:
            render_app_template(tpl, "kube", {})
        self.assertIn("nope", str(cm.exception))

    def test_snippet_cycle(self):
        AppTemplateSnippet.objects.create(
            name="a", body='{% include "b" %}')
        AppTemplateSnippet.objects.create(
            name="b", body='{% include "a" %}')
        tpl = make_template(container='{% include "a" %}')
        with self.assertRaises(TemplateRenderError) as cm:
            render_app_template(tpl, "kube", {})
        self.assertIn("循环引用", str(cm.exception))

    def test_builtin_snippets_seeded(self):
        names = set(AppTemplateSnippet.objects.filter(is_builtin=True)
                    .values_list("name", flat=True))
        self.assertIn("app_labels", names)
        self.assertIn("container_resources", names)


class SnippetApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.user = User.objects.create_user(
            username="bob", password="pass1234")

    def login(self, username, password):
        resp = self.client.post("/api/auth/login/",
                                {"username": username, "password": password})
        assert resp.status_code == 200 and resp.data["code"] == 0, resp.data
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_crud_and_permission(self):
        self.login("bob", "pass1234")
        resp = self.client.get("/api/cicd/app-template-snippets/")
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post("/api/cicd/app-template-snippets/",
                                {"name": "s1", "body": "v: 1"})
        self.assertEqual(resp.status_code, 403)

        self.login("admin", "admin123")
        resp = self.client.post("/api/cicd/app-template-snippets/",
                                {"name": "s1", "body": "v: 1"})
        self.assertEqual(resp.status_code, 201, resp.data)
        sid = resp.data["id"]
        resp = self.client.patch(f"/api/cicd/app-template-snippets/{sid}/",
                                 {"body": "v: 2"})
        self.assertEqual(resp.status_code, 200, resp.data)
        resp = self.client.delete(f"/api/cicd/app-template-snippets/{sid}/")
        self.assertEqual(resp.status_code, 204)

    def test_name_validation(self):
        self.login("admin", "admin123")
        resp = self.client.post("/api/cicd/app-template-snippets/",
                                {"name": "1bad name", "body": "x"})
        self.assertEqual(resp.status_code, 400)

    def test_body_syntax_validation(self):
        self.login("admin", "admin123")
        resp = self.client.post("/api/cicd/app-template-snippets/",
                                {"name": "s2", "body": "{% if %}"})
        self.assertEqual(resp.status_code, 400)

    def test_builtin_snippet_not_deletable(self):
        self.login("admin", "admin123")
        snip = AppTemplateSnippet.objects.create(
            name="locked", body="x", is_builtin=True)
        resp = self.client.delete(
            f"/api/cicd/app-template-snippets/{snip.id}/")
        self.assertEqual(resp.status_code, 403)


class PreviewAndApplyApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        self.tpl = AppTemplate.objects.create(
            name="T", dev_language="java",
            variables=[{"name": "REPLICAS", "type": "number", "default": 1,
                        "required": False}],
            kube_config={
                "replicas": "${REPLICAS}",
                "deployment": (
                    "kind: Deployment\n"
                    "spec:\n"
                    "  replicas: {{ REPLICAS }}\n"
                ),
                "ingress": "{% if INGRESS_ON %}kind: Ingress{% endif %}",
            },
        )

    def test_preview_jinja(self):
        resp = self.client.post(
            f"/api/cicd/app-templates/{self.tpl.id}/preview/",
            {"release_type": "kube",
             "params": {"REPLICAS": 4, "INGRESS_ON": True}},
            format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["replicas"], 4)
        self.assertEqual(data["deployment"]["spec"]["replicas"], 4)
        self.assertEqual(data["ingress"], {"kind": "Ingress"})

    def test_preview_render_error(self):
        self.tpl.kube_config = {"deployment": "{% if %}"}
        self.tpl.save(update_fields=["kube_config"])
        resp = self.client.post(
            f"/api/cicd/app-templates/{self.tpl.id}/preview/",
            {"release_type": "kube"}, format="json")
        self.assertNotEqual(resp.data["code"], 0)
        self.assertIn("模板渲染失败", resp.data["message"])

    def test_apply_template_writes_and_clears(self):
        app = AppConfig.objects.create(
            name="p/s", project="p", system="s",
            git_url="https://example.com/a.git", release_type="kube",
            dev_language="java", template=self.tpl)
        cfg = AppDeployConfig.objects.create(
            app=app, origin="cn", env="test",
            ingress={"kind": "Ingress", "old": True})
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"origin": "cn", "env": "test",
             "params": {"REPLICAS": 2, "INGRESS_ON": False}},
            format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        cfg.refresh_from_db()
        # Jinja 条件未命中 → 清空已有的 ingress
        self.assertEqual(cfg.ingress, {})
        self.assertEqual(cfg.deployment["spec"]["replicas"], 2)
        self.assertEqual(cfg.replicas, 2)
