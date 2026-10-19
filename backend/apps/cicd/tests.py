"""应用模板 Jinja 渲染、资源清单渲染与容器模板的测试。"""

import json
from types import SimpleNamespace
from unittest import mock

import yaml
from django.test import TestCase
from rest_framework.test import APITestCase

from apps.users.models import User

from .jenkins import JenkinsClient, JenkinsError
from .legacy_translate import (
    deploy_config_to_manifest,
    translate_kube_config,
)
from .models import (
    AppConfig,
    AppContainerTemplate,
    AppDeployConfig,
    AppEnvVar,
    AppResourceTemplate,
    AppTemplate,
    JenkinsInstance,
    JenkinsJobTemplate,
    ObjectStorage,
    Pipeline,
    ReleasePlan,
    ReleaseRecord,
)
from .serializers import AppTemplateSerializer
from .services import (
    TemplateRenderError,
    TriggerValueError,
    build_trigger_values,
    nodes_for_action,
    render_app_template,
    render_config_value,
    render_jinja,
    render_kube_manifest,
    sync_app_jenkins_job,
    validate_jinja_source,
)
from .views import validate_graph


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


class AppTemplateKubeConfigValidationTests(TestCase):
    """kube_config.resources 下自定义资源模板的 Jinja 语法校验。"""

    def _serializer(self, template):
        return AppTemplateSerializer(data={
            "name": "t",
            "dev_language": "java",
            "kube_config": {"resources": {
                "deployment": {"enabled": True, "template": template}}},
        })

    def test_invalid_template_rejected(self):
        s = self._serializer("{% if %}")
        self.assertFalse(s.is_valid())
        self.assertIn("Deployment 模板", str(s.errors))

    def test_valid_template_passes(self):
        s = self._serializer("kind: Deployment\n{% if ON %}x{% endif %}")
        self.assertTrue(s.is_valid(), s.errors)

    def test_empty_template_skipped(self):
        s = self._serializer("")
        self.assertTrue(s.is_valid(), s.errors)


class JinjaFilterTests(TestCase):
    def test_to_yaml(self):
        out = render_jinja('{{ V | to_yaml }}',
                           {"V": {"a": 1, "b": ["x", "y"]}})
        self.assertEqual(yaml.safe_load(out), {"a": 1, "b": ["x", "y"]})
        self.assertFalse(out.endswith("\n"))

    def test_nindent(self):
        out = render_jinja('spec:{{ "a: 1" | nindent(2) }}', {})
        self.assertEqual(out, "spec:\n  a: 1")

    def test_quote(self):
        self.assertEqual(render_jinja('{{ V | quote }}', {"V": "a b"}),
                         '"a b"')


class BuildTriggerValuesTests(TestCase):
    def make_app(self):
        return SimpleNamespace(
            project="ops", system="monitor", name="ops/monitor/kube",
            git_url="https://git.example.com/ops/monitor/kube.git",
            release_type="kube", dev_language="go", dev_stage="",
            gray_type="", build_region="", build_version="")

    def make_tpl(self, trigger_variables):
        return JenkinsJobTemplate(name="build-deploy", config_xml="<project/>",
                                  trigger_variables=trigger_variables)

    def test_name_matches_builtin(self):
        tpl = self.make_tpl([{"name": "env"}, {"name": "APP_NAME"}])
        values = build_trigger_values(self.make_tpl([]), self.make_app())
        self.assertEqual(values, {})
        values = build_trigger_values(tpl, self.make_app(), env="test")
        self.assertEqual(values, {"env": "test",
                                  "APP_NAME": "ops/monitor/kube"})

    def test_default_placeholder_rendered(self):
        tpl = self.make_tpl([
            {"name": "branch_tag", "default": "{{ TAG_BRANCH }}"},
            {"name": "region", "default": "{{ORIGIN}}"},
        ])
        values = build_trigger_values(tpl, self.make_app(),
                                      origin="cn-north-4",
                                      overrides={"TAG_BRANCH": "v1.2.3"})
        self.assertEqual(values, {"branch_tag": "v1.2.3",
                                  "region": "cn-north-4"})

    def test_overrides_beat_default(self):
        tpl = self.make_tpl([{"name": "region", "default": "{{ORIGIN}}"}])
        values = build_trigger_values(tpl, self.make_app(), origin="cn",
                                      overrides={"region": "hk"})
        self.assertEqual(values, {"region": "hk"})

    def test_unknown_placeholder_rejected(self):
        tpl = self.make_tpl([{"name": "region", "default": "{{NOPE}}"}])
        with self.assertRaises(TriggerValueError):
            build_trigger_values(tpl, self.make_app())

    def test_required_without_value_rejected(self):
        tpl = self.make_tpl([{"name": "region", "required": True}])
        with self.assertRaises(TriggerValueError):
            build_trigger_values(tpl, self.make_app())

    def test_empty_optional_param_omitted(self):
        tpl = self.make_tpl([{"name": "deploy_id", "default": ""}])
        self.assertEqual(
            build_trigger_values(tpl, self.make_app()), {})


class RenderAppTemplateTests(TestCase):
    def test_scalar_rendering(self):
        tpl = make_template(
            replicas="${REPLICAS}",
            ports=["${APP_PORT}"],
            image_registry="reg.example.com",
        )
        out = render_app_template(
            tpl, "kube", {"REPLICAS": 2, "APP_PORT": 8080})
        self.assertEqual(out["replicas"], 2)
        self.assertEqual(out["ports"], [8080])
        self.assertEqual(out["image_registry"], "reg.example.com")

    def test_resources_containers_keys_skipped(self):
        # resources/containers 由 render_kube_manifest 单独处理
        tpl = make_template(
            replicas=1,
            resources={"deployment": {"enabled": True, "template": ""}},
            containers=["wait-db-init"],
        )
        out = render_app_template(tpl, "kube", {})
        self.assertNotIn("resources", out)
        self.assertNotIn("containers", out)
        self.assertEqual(out["replicas"], 1)


class SnippetRenderTests(TestCase):
    def test_include_no_longer_supported(self):
        # 模板片段功能已移除：include 语句/表达式均按渲染错误处理
        with self.assertRaises(TemplateRenderError):
            render_jinja('{% include "labels" %}', {})
        with self.assertRaises(TemplateRenderError):
            render_jinja('{{ include("labels") }}', {})


class ContainerTemplateTests(TestCase):
    def test_builtin_container_templates_seeded(self):
        rows = {t.name: t for t in
                AppContainerTemplate.objects.filter(is_builtin=True)}
        self.assertEqual(rows["wait-db-init"].category, "init")
        self.assertEqual(rows["filebeat-sidecar"].category, "sidecar")

    def test_container_function_embed(self):
        AppContainerTemplate.objects.create(
            name="my-init", category="init",
            template='- name: init\n  image: "{{ IMG }}"')
        out = render_jinja(
            'initContainers:\n{{ container("my-init") | nindent(2) }}',
            {"IMG": "busybox:1.36"})
        data = yaml.safe_load(out)
        self.assertEqual(data["initContainers"],
                         [{"name": "init", "image": "busybox:1.36"}])

    def test_container_function_missing(self):
        with self.assertRaises(TemplateRenderError) as cm:
            render_jinja('{{ container("nope") }}', {})
        self.assertIn("容器模板不存在: nope", str(cm.exception))


class RenderKubeManifestTests(TestCase):
    def render(self, kube_config, cfg=None, ctx=None, env_vars=None):
        cfg = {"replicas": 2, "ports": [8080], "image_registry": "reg.io",
               **(cfg or {})}
        ctx = {"APP_NAME": "demo", "SYSTEM": "shop", "PROJECT": "mall",
               **(ctx or {})}
        return render_kube_manifest(kube_config, cfg, ctx, env_vars)

    def test_enabled_resources_combined(self):
        kube_config = {"resources": {
            "deployment": {"enabled": True, "template": ""},
            "service": {"enabled": True, "template": ""},
        }}
        result = self.render(kube_config)
        manifest = result["manifest_yaml"]
        self.assertIn("# --- Deployment", manifest)
        self.assertIn("# --- Service", manifest)
        docs = list(yaml.safe_load_all(manifest))
        self.assertEqual([d["kind"] for d in docs],
                         ["Deployment", "Service"])
        self.assertEqual(result["documents"],
                         [{"kind": "Deployment", "name": "shop"},
                          {"kind": "Service", "name": "shop"}])
        # docs：逐资源独立 YAML 文本（供按资源存储/编辑）
        self.assertEqual([d["kind"] for d in result["docs"]],
                         ["Deployment", "Service"])
        self.assertEqual(
            yaml.safe_load(result["docs"][0]["yaml"])["kind"], "Deployment")
        deploy = docs[0]
        # name/app 标签用 SYSTEM，namespace 用 PROJECT
        self.assertEqual(deploy["metadata"]["namespace"], "mall")
        self.assertEqual(deploy["metadata"]["labels"]["app"], "shop")
        self.assertEqual(
            deploy["spec"]["template"]["metadata"]["labels"]["app"], "shop")
        self.assertEqual(deploy["spec"]["replicas"], 2)
        container = deploy["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(container["image"], "reg.io/shop:latest")
        self.assertEqual(container["ports"],
                         [{"containerPort": 8080}])

    def test_fixed_order(self):
        kube_config = {"resources": {
            kind: {"enabled": True, "template": ""}
            for kind in ("ingress", "service", "deployment",
                         "statefulset", "secret", "configmap")
        }}
        result = self.render(kube_config)
        self.assertEqual(
            [d["kind"] for d in result["documents"]],
            ["ConfigMap", "Secret", "Deployment", "StatefulSet", "Service",
             "Ingress"])

    def test_custom_template(self):
        kube_config = {"resources": {"deployment": {
            "enabled": True,
            "template": (
                "apiVersion: apps/v1\nkind: Deployment\n"
                "metadata:\n  name: custom-{{ SYSTEM }}\n"),
        }}}
        result = self.render(kube_config)
        self.assertEqual(result["documents"],
                         [{"kind": "Deployment", "name": "custom-shop"}])

    def test_disabled_and_empty_render_skipped(self):
        kube_config = {"resources": {
            "deployment": {"enabled": False, "template": ""},
            "service": {"enabled": True,
                        "template": "{% if ON %}kind: Service{% endif %}"},
        }}
        result = self.render(kube_config, ctx={"ON": False})
        self.assertEqual(result["documents"], [])
        self.assertEqual(result["manifest_yaml"], "")

    def test_init_sidecar_injected_into_pod_spec(self):
        kube_config = {
            "resources": {"deployment": {"enabled": True, "template": ""}},
            "containers": ["wait-db-init", "filebeat-sidecar"],
        }
        result = self.render(kube_config)
        deploy = list(yaml.safe_load_all(result["manifest_yaml"]))[0]
        pod_spec = deploy["spec"]["template"]["spec"]
        self.assertEqual(pod_spec["initContainers"][0]["name"], "wait-db")
        names = [c["name"] for c in pod_spec["containers"]]
        self.assertEqual(names, ["shop", "filebeat"])

    def test_sidecar_volume_associated_with_main(self):
        """日志收集 sidecar 引用未定义卷：自动补 emptyDir 并挂进业务容器。"""
        kube_config = {
            "resources": {"deployment": {"enabled": True, "template": ""}},
            "containers": ["filebeat-sidecar"],
        }
        result = self.render(kube_config)
        pod_spec = list(yaml.safe_load_all(
            result["manifest_yaml"]))[0]["spec"]["template"]["spec"]
        main, sidecar = pod_spec["containers"]
        self.assertEqual(main["name"], "shop")
        self.assertEqual(
            sidecar["volumeMounts"],
            [{"name": "app-logs", "mountPath": "/var/log/app"}])
        self.assertEqual(
            main["volumeMounts"],
            [{"name": "app-logs", "mountPath": "/var/log/app"}])
        self.assertEqual(pod_spec["volumes"],
                         [{"name": "app-logs", "emptyDir": {}}])

    def test_defined_volume_not_associated(self):
        """Pod 已定义的同名卷不重复创建、不自动挂进业务容器。"""
        kube_config = {
            "resources": {"deployment": {
                "enabled": True,
                "template": """\
apiVersion: apps/v1
kind: Deployment
metadata:
  name: shop
spec:
  template:
    spec:
      containers:
        - name: shop
          image: img
{% if SIDECARS %}{{ SIDECARS | to_yaml | indent(8, true) }}
{% endif %}
      volumes:
        - name: app-logs
          persistentVolumeClaim:
            claimName: logs
""",
            }},
            "containers": ["filebeat-sidecar"],
        }
        result = self.render(kube_config)
        pod_spec = list(yaml.safe_load_all(
            result["manifest_yaml"]))[0]["spec"]["template"]["spec"]
        self.assertEqual(
            pod_spec["volumes"],
            [{"name": "app-logs",
              "persistentVolumeClaim": {"claimName": "logs"}}])
        self.assertNotIn("volumeMounts", pod_spec["containers"][0])
        self.assertEqual(pod_spec["containers"][1]["name"], "filebeat")

    def test_init_container_volume_associated(self):
        """init 容器引用的未定义卷同样补 emptyDir 并挂进业务容器。"""
        AppContainerTemplate.objects.create(
            name="prep-data", category="init",
            template="- name: prep\n  image: busybox\n  volumeMounts:\n"
                     "    - name: app-data\n      mountPath: /data\n")
        kube_config = {
            "resources": {"deployment": {"enabled": True, "template": ""}},
            "containers": ["prep-data"],
        }
        result = self.render(kube_config)
        pod_spec = list(yaml.safe_load_all(
            result["manifest_yaml"]))[0]["spec"]["template"]["spec"]
        self.assertEqual(pod_spec["initContainers"][0]["name"], "prep")
        self.assertEqual(
            pod_spec["containers"][0]["volumeMounts"],
            [{"name": "app-data", "mountPath": "/data"}])
        self.assertEqual(pod_spec["volumes"],
                         [{"name": "app-data", "emptyDir": {}}])

    def test_log_path_param_changes_mount(self):
        """APP_LOG_PATH 参数覆盖日志卷挂载路径，业务容器同步关联。"""
        kube_config = {
            "resources": {"deployment": {"enabled": True, "template": ""}},
            "containers": ["filebeat-sidecar"],
        }
        result = self.render(kube_config, ctx={"APP_LOG_PATH": "/app/logs"})
        pod_spec = list(yaml.safe_load_all(
            result["manifest_yaml"]))[0]["spec"]["template"]["spec"]
        main, sidecar = pod_spec["containers"]
        self.assertEqual(
            sidecar["volumeMounts"],
            [{"name": "app-logs", "mountPath": "/app/logs"}])
        self.assertEqual(
            main["volumeMounts"],
            [{"name": "app-logs", "mountPath": "/app/logs"}])
        self.assertEqual(pod_spec["volumes"],
                         [{"name": "app-logs", "emptyDir": {}}])

    def test_env_vars_into_configmap(self):
        kube_config = {"resources": {
            "configmap": {"enabled": True, "template": ""},
        }}
        result = self.render(kube_config, env_vars={"FOO": "bar"})
        cm = list(yaml.safe_load_all(result["manifest_yaml"]))[0]
        self.assertEqual(cm["data"], {"FOO": "bar"})

    def test_missing_kind_error(self):
        kube_config = {"resources": {"deployment": {
            "enabled": True, "template": "foo: bar\n"}}}
        with self.assertRaises(TemplateRenderError) as cm:
            self.render(kube_config)
        self.assertIn("deployment", str(cm.exception))
        self.assertIn("apiVersion", str(cm.exception))

    def test_missing_metadata_name_error(self):
        kube_config = {"resources": {"deployment": {
            "enabled": True,
            "template": "apiVersion: v1\nkind: Pod\n"}}}
        with self.assertRaises(TemplateRenderError) as cm:
            self.render(kube_config)
        self.assertIn("metadata.name", str(cm.exception))

    def test_unknown_container_template_error(self):
        kube_config = {
            "resources": {"deployment": {"enabled": True, "template": ""}},
            "containers": ["nope"],
        }
        with self.assertRaises(TemplateRenderError) as cm:
            self.render(kube_config)
        self.assertIn("容器模板不存在: nope", str(cm.exception))

    def test_global_override_fallback(self):
        """模板自定义留空时回退到平台级资源模板（AppResourceTemplate）。"""
        AppResourceTemplate.objects.create(
            kind="service",
            template="apiVersion: v1\nkind: Service\n"
                     "metadata:\n  name: global-{{ SYSTEM }}\n")
        kube_config = {"resources": {
            "service": {"enabled": True, "template": ""}}}
        result = self.render(kube_config)
        self.assertEqual(result["documents"],
                         [{"kind": "Service", "name": "global-shop"}])

    def test_template_custom_beats_global_override(self):
        """应用模板自定义优先级高于平台级资源模板。"""
        AppResourceTemplate.objects.create(
            kind="service",
            template="apiVersion: v1\nkind: Service\n"
                     "metadata:\n  name: global-{{ SYSTEM }}\n")
        kube_config = {"resources": {"service": {
            "enabled": True,
            "template": "apiVersion: v1\nkind: Service\n"
                        "metadata:\n  name: tpl-{{ SYSTEM }}\n"}}}
        result = self.render(kube_config)
        self.assertEqual(result["documents"],
                         [{"kind": "Service", "name": "tpl-shop"}])

    def test_replicas_app_port_params(self):
        """副本数/端口走自定义参数 REPLICAS/APP_PORT（CFG 无标量配置时）。"""
        kube_config = {"resources": {
            "deployment": {"enabled": True, "template": ""},
            "service": {"enabled": True, "template": ""},
        }}
        result = render_kube_manifest(
            kube_config, {"image_registry": "reg.io"},
            {"SYSTEM": "shop", "PROJECT": "mall",
             "REPLICAS": 3, "APP_PORT": 9090})
        deploy, svc = yaml.safe_load_all(result["manifest_yaml"])
        self.assertEqual(deploy["spec"]["replicas"], 3)
        container = deploy["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(container["ports"], [{"containerPort": 9090}])
        self.assertEqual(svc["spec"]["ports"],
                         [{"port": 9090, "targetPort": 9090,
                           "protocol": "TCP"}])

    def test_replicas_app_port_defaults(self):
        """REPLICAS/APP_PORT 与 CFG 都没有时：副本数默认 1、Service 端口默认 80、容器不写 ports。"""
        kube_config = {"resources": {
            "deployment": {"enabled": True, "template": ""},
            "service": {"enabled": True, "template": ""},
        }}
        result = render_kube_manifest(kube_config, {}, {"SYSTEM": "shop"})
        deploy, svc = yaml.safe_load_all(result["manifest_yaml"])
        self.assertEqual(deploy["spec"]["replicas"], 1)
        container = deploy["spec"]["template"]["spec"]["containers"][0]
        self.assertNotIn("ports", container)
        self.assertEqual(svc["spec"]["ports"][0]["port"], 80)


class LegacyTranslateTests(TestCase):
    def test_translate_kube_config(self):
        old = {
            "replicas": 1,
            "mirror_name": "${SYSTEM}",
            "entrypoint": "java -jar app.jar",
            "kube_namespace": "default",
            "build_script": "mvn package",
            "deployment": "kind: Deployment\nmetadata:\n  name: demo\n",
            "service_yaml": {"kind": "Service", "spec": {"type": "NodePort"}},
            "ingress": {"kind": "Ingress"},
            "ingress_enabled": False,
        }
        new = translate_kube_config(old)
        for key in ("mirror_name", "entrypoint", "kube_namespace",
                    "build_script", "deployment", "service_yaml",
                    "ingress", "ingress_enabled"):
            self.assertNotIn(key, new)
        self.assertEqual(new["replicas"], 1)
        self.assertEqual(new["containers"], [])
        resources = new["resources"]
        self.assertTrue(resources["deployment"]["enabled"])
        self.assertIn("kind: Deployment",
                      resources["deployment"]["template"])
        self.assertTrue(resources["service"]["enabled"])
        self.assertEqual(
            yaml.safe_load(resources["service"]["template"]),
            {"kind": "Service", "spec": {"type": "NodePort"}})
        # ingress 有旧值但开关为假
        self.assertFalse(resources["ingress"]["enabled"])
        self.assertIn("kind: Ingress", resources["ingress"]["template"])
        # 缺省种类补齐
        self.assertEqual(resources["configmap"],
                         {"enabled": False, "template": ""})
        self.assertEqual(resources["statefulset"],
                         {"enabled": False, "template": ""})

    def test_translate_container_dict(self):
        old = {"container": {"command": ["java", "-jar", "app.jar"],
                             "resources": {"limits": {"cpu": "1"}}}}
        new = translate_kube_config(old)
        deploy = new["resources"]["deployment"]
        self.assertTrue(deploy["enabled"])
        self.assertIn("command:", deploy["template"])
        self.assertIn("- java", deploy["template"])
        self.assertNotIn("container", new)

    def test_deploy_config_to_manifest(self):
        manifest = deploy_config_to_manifest(
            {"command": ["java"]},
            {"kind": "Deployment"},
            {"kind": "Service"},
            {},
        )
        self.assertTrue(manifest.startswith("# --- migrated"))
        docs = list(yaml.safe_load_all(manifest))
        self.assertEqual(len(docs), 2)
        self.assertEqual(docs[0]["kind"], "Deployment")
        self.assertEqual(docs[0]["container"], {"command": ["java"]})
        self.assertEqual(docs[1]["kind"], "Service")
        self.assertEqual(deploy_config_to_manifest({}, {}, {}, {}), "")


class ContainerTemplateApiTests(APITestCase):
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
        resp = self.client.get("/api/cicd/container-templates/")
        self.assertEqual(resp.status_code, 200)
        # 内置种子列表可见
        names = [r["name"] for r in resp.data]
        self.assertIn("wait-db-init", names)
        resp = self.client.post("/api/cicd/container-templates/",
                                {"name": "c1", "category": "init",
                                 "template": "- name: c1"})
        self.assertEqual(resp.status_code, 403)

        self.login("admin", "admin123")
        resp = self.client.post("/api/cicd/container-templates/",
                                {"name": "c1", "category": "init",
                                 "template": "- name: c1"})
        self.assertEqual(resp.status_code, 201, resp.data)
        cid = resp.data["id"]
        resp = self.client.patch(f"/api/cicd/container-templates/{cid}/",
                                 {"template": "- name: c2"})
        self.assertEqual(resp.status_code, 200, resp.data)
        resp = self.client.delete(f"/api/cicd/container-templates/{cid}/")
        self.assertEqual(resp.status_code, 204)

    def test_template_syntax_validation(self):
        self.login("admin", "admin123")
        resp = self.client.post("/api/cicd/container-templates/",
                                {"name": "bad", "template": "{% if %}"})
        self.assertEqual(resp.status_code, 400)

    def test_builtin_not_deletable(self):
        self.login("admin", "admin123")
        tpl = AppContainerTemplate.objects.get(name="wait-db-init")
        resp = self.client.delete(
            f"/api/cicd/container-templates/{tpl.id}/")
        self.assertEqual(resp.status_code, 403)


class ResourceTemplateApiTests(APITestCase):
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

    CUSTOM_SERVICE = ("apiVersion: v1\nkind: Service\n"
                      "metadata:\n  name: svc-{{ SYSTEM }}\n")

    def test_list_returns_six_effective_templates(self):
        self.login("bob", "pass1234")
        resp = self.client.get("/api/cicd/resource-templates/")
        self.assertEqual(resp.status_code, 200)
        rows = resp.data
        self.assertEqual([r["kind"] for r in rows],
                         ["configmap", "secret", "deployment", "statefulset",
                          "service", "ingress"])
        self.assertTrue(all(not r["is_custom"] for r in rows))
        dep = next(r for r in rows if r["kind"] == "deployment")
        self.assertIn("kind: Deployment", dep["template"])

    def test_save_reset_and_permission(self):
        self.login("bob", "pass1234")
        resp = self.client.put("/api/cicd/resource-templates/service/",
                               {"template": self.CUSTOM_SERVICE})
        self.assertEqual(resp.status_code, 403)

        self.login("admin", "admin123")
        resp = self.client.put("/api/cicd/resource-templates/service/",
                               {"template": self.CUSTOM_SERVICE})
        self.assertEqual(resp.status_code, 200, resp.data)
        resp = self.client.get("/api/cicd/resource-templates/")
        svc = next(r for r in resp.data if r["kind"] == "service")
        self.assertTrue(svc["is_custom"])
        self.assertEqual(svc["template"], self.CUSTOM_SERVICE.rstrip())
        self.assertEqual(svc["updated_by_name"], "admin")
        # kube-resource-defaults 返回有效默认模板（含平台级自定义）
        resp = self.client.get("/api/cicd/app-templates/kube-resource-defaults/")
        self.assertEqual(resp.data["data"]["service"],
                         self.CUSTOM_SERVICE.rstrip())
        self.assertIn("kind: Deployment", resp.data["data"]["deployment"])
        # 渲染调试走平台级自定义
        tpl = make_template(
            resources={"service": {"enabled": True, "template": ""}})
        resp = self.client.post(f"/api/cicd/app-templates/{tpl.id}/preview/",
                                {"release_type": "kube", "params": {},
                                 "context": {"SYSTEM": "shop"}},
                                format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["documents"],
                         [{"kind": "Service", "name": "svc-shop"}])
        # 恢复内置默认
        resp = self.client.delete("/api/cicd/resource-templates/service/")
        self.assertEqual(resp.status_code, 200)
        resp = self.client.get("/api/cicd/resource-templates/")
        svc = next(r for r in resp.data if r["kind"] == "service")
        self.assertFalse(svc["is_custom"])

    def test_unknown_kind_404(self):
        self.login("admin", "admin123")
        resp = self.client.put("/api/cicd/resource-templates/nope/",
                               {"template": "x"})
        self.assertEqual(resp.status_code, 404)

    def test_template_syntax_validation(self):
        self.login("admin", "admin123")
        resp = self.client.put("/api/cicd/resource-templates/service/",
                               {"template": "{% if %}"})
        self.assertEqual(resp.status_code, 400)


class ValidateTemplateApiTests(APITestCase):
    """app-templates/validate-template：前端「完成」前的 Jinja 语法校验。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="bob", password="pass1234")

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "bob", "password": "pass1234"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    URL = "/api/cicd/app-templates/validate-template/"

    def test_valid_template(self):
        resp = self.client.post(
            self.URL, {"template": "kind: Pod\n{% if ON %}x{% endif %}"},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIsNone(resp.data["data"]["error"])

    def test_unclosed_expression(self):
        resp = self.client.post(
            self.URL,
            {"template": "{{ V | to_yaml | indent(6, true)\n{% endif %}"},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn("语法错误", resp.data["data"]["error"])

    def test_template_must_be_string(self):
        resp = self.client.post(self.URL, {"template": 1}, format="json")
        self.assertEqual(resp.status_code, 400)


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
                "ports": [8080],
                "resources": {
                    "deployment": {"enabled": True, "template": ""},
                    "service": {"enabled": True, "template": ""},
                    "configmap": {"enabled": True, "template": ""},
                },
                "containers": [],
            },
            server_config={"build_command": "make build"},
        )

    def test_preview_kube(self):
        resp = self.client.post(
            f"/api/cicd/app-templates/{self.tpl.id}/preview/",
            {"release_type": "kube",
             "params": {"REPLICAS": 4},
             "context": {"APP_NAME": "demo", "SYSTEM": "shop"}},
            format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["config"]["replicas"], 4)
        docs = list(yaml.safe_load_all(data["manifest_yaml"]))
        self.assertEqual([d["kind"] for d in docs],
                         ["ConfigMap", "Deployment", "Service"])
        self.assertEqual(docs[1]["spec"]["replicas"], 4)
        self.assertEqual(data["documents"],
                         [{"kind": "ConfigMap", "name": "shop"},
                          {"kind": "Deployment", "name": "shop"},
                          {"kind": "Service", "name": "shop"}])

    def test_preview_server_unchanged(self):
        resp = self.client.post(
            f"/api/cicd/app-templates/{self.tpl.id}/preview/",
            {"release_type": "server"}, format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        self.assertEqual(resp.data["data"],
                         {"build_command": "make build"})

    def test_preview_render_error(self):
        self.tpl.kube_config = {"resources": {
            "deployment": {"enabled": True, "template": "{% if %}"}}}
        self.tpl.save(update_fields=["kube_config"])
        resp = self.client.post(
            f"/api/cicd/app-templates/{self.tpl.id}/preview/",
            {"release_type": "kube"}, format="json")
        self.assertNotEqual(resp.data["code"], 0)
        self.assertIn("模板渲染失败", resp.data["message"])

    def make_app(self, **kwargs):
        fields = dict(
            name="p/s", project="p", system="s",
            git_url="https://example.com/a.git", release_type="kube",
            dev_language="java")
        fields.update(kwargs)
        return AppConfig.objects.create(**fields)

    def test_apply_template_writes_manifest_docs(self):
        app = self.make_app()
        AppEnvVar.objects.create(
            app=app, origin="cn", env="test", env_key="FOO",
            env_value="bar", var_type="text")
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"template_id": self.tpl.id, "origin": "cn", "env": "test",
             "params": {"REPLICAS": 2}},
            format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        cfg = AppDeployConfig.objects.get(app=app, origin="cn", env="test")
        self.assertEqual(cfg.replicas, 2)
        kinds = [d["kind"] for d in cfg.manifest_docs]
        self.assertEqual(kinds, ["ConfigMap", "Deployment", "Service"])
        cm = yaml.safe_load(cfg.manifest_docs[0]["yaml"])
        self.assertEqual(cm["data"], {"FOO": "bar"})
        deploy = yaml.safe_load(cfg.manifest_docs[1]["yaml"])
        self.assertEqual(deploy["spec"]["replicas"], 2)
        # 返回体携带 manifest_docs
        self.assertEqual(resp.data["data"]["manifest_docs"],
                         cfg.manifest_docs)

    def test_apply_template_preview_not_saved(self):
        """preview=true 只返回渲染结果，不落库。"""
        app = self.make_app()
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"template_id": self.tpl.id, "origin": "cn", "env": "test",
             "params": {"REPLICAS": 3}, "preview": True},
            format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["config"]["replicas"], 3)
        self.assertEqual([d["kind"] for d in data["manifest_docs"]],
                         ["ConfigMap", "Deployment", "Service"])
        self.assertEqual(data["documents"],
                         [{"kind": "ConfigMap", "name": "s"},
                          {"kind": "Deployment", "name": "s"},
                          {"kind": "Service", "name": "s"}])
        self.assertFalse(
            AppDeployConfig.objects.filter(app=app).exists())

    def test_apply_template_existing_config_rejected(self):
        """该区域环境已有发布配置时报错，不覆盖；preview 不受影响。"""
        app = self.make_app()
        AppDeployConfig.objects.create(
            app=app, origin="cn", env="test", replicas=1)
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"template_id": self.tpl.id, "origin": "cn", "env": "test",
             "params": {"REPLICAS": 5}},
            format="json")
        self.assertNotEqual(resp.data["code"], 0)
        self.assertIn("已存在发布配置", resp.data["message"])
        self.assertEqual(
            AppDeployConfig.objects.get(app=app, origin="cn",
                                        env="test").replicas, 1)
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"template_id": self.tpl.id, "origin": "cn", "env": "test",
             "params": {"REPLICAS": 5}, "preview": True},
            format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)

    def test_apply_template_overwrite_rerenders(self):
        """overwrite=true 时按模板重新渲染已有配置，deploy_targets 保留。"""
        app = self.make_app()
        cfg = AppDeployConfig.objects.create(
            app=app, origin="cn", env="test", replicas=1,
            deploy_targets=[{"resource": "server", "value": "10.0.0.1"}])
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"template_id": self.tpl.id, "origin": "cn", "env": "test",
             "params": {"REPLICAS": 5}, "overwrite": True},
            format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        cfg.refresh_from_db()
        self.assertEqual(cfg.replicas, 5)
        self.assertEqual(cfg.deploy_targets,
                         [{"resource": "server", "value": "10.0.0.1"}])
        self.assertEqual(
            AppDeployConfig.objects.filter(app=app).count(), 1)

    def test_apply_template_requires_template_id(self):
        app = self.make_app()
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"origin": "cn", "env": "test"}, format="json")
        self.assertNotEqual(resp.data["code"], 0)
        self.assertIn("模板", resp.data["message"])

    def test_apply_template_language_mismatch(self):
        app = self.make_app(dev_language="go")
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"template_id": self.tpl.id, "origin": "cn", "env": "test"},
            format="json")
        self.assertNotEqual(resp.data["code"], 0)
        self.assertIn("开发语言", resp.data["message"])

    def test_apply_template_scope_mismatch(self):
        self.tpl.origin = "hz"
        self.tpl.save(update_fields=["origin"])
        app = self.make_app()
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/apply-template/",
            {"template_id": self.tpl.id, "origin": "cn", "env": "test"},
            format="json")
        self.assertNotEqual(resp.data["code"], 0)
        self.assertIn("不适用于区域", resp.data["message"])


class AppConfigJenkinsSyncTests(APITestCase):
    """创建/编辑应用配置时按关联流水线的接入平台 + Job 模板同步 Jenkins Job。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.instance = JenkinsInstance.objects.create(
            name="jenkins-a", base_url="http://jenkins.local",
            username="u", api_token="t")
        cls.job_template = JenkinsJobTemplate.objects.create(
            instance=cls.instance, name="发布模板",
            variables=[{"name": "GIT_URL", "default": "", "required": True}],
            config_xml="<project>{{ GIT_URL }}</project>")
        cls.pipeline = Pipeline.objects.create(
            name="流水线A", jenkins_instance=cls.instance,
            job_template=cls.job_template)
        cls.no_tpl_pipeline = Pipeline.objects.create(
            name="流水线C", jenkins_instance=cls.instance)
        cls.plain_pipeline = Pipeline.objects.create(name="流水线B")

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def make_payload(self, **kwargs):
        payload = {
            "name": "shop/order/server",
            "project": "shop",
            "system": "order",
            "git_url": "https://git.example.com/shop/order.git",
            "release_type": "server",
            "dev_language": "java",
            "pipeline": self.pipeline.id,
        }
        payload.update(kwargs)
        return payload

    def test_create_syncs_job_with_pipeline_job_template(self):
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.create_or_update_job.return_value = "Job 已创建"
            resp = self.client.post("/api/cicd/app-configs/",
                                    self.make_payload(), format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        client_cls.assert_called_once_with(self.instance)
        args, _ = client.create_or_update_job.call_args
        self.assertEqual(args[0], "shop/order/server")
        self.assertEqual(
            args[1], "<project>https://git.example.com/shop/order.git</project>")
        app = AppConfig.objects.get(id=resp.data["id"])
        self.assertEqual(app.sync_status, "success")
        self.assertIsNotNone(app.synced_at)

    def test_create_without_platform_skips_sync(self):
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            resp = self.client.post(
                "/api/cicd/app-configs/",
                self.make_payload(pipeline=self.plain_pipeline.id),
                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        client_cls.assert_not_called()
        app = AppConfig.objects.get(id=resp.data["id"])
        self.assertEqual(app.sync_status, "never")

    def test_create_without_job_template_fails_sync(self):
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            resp = self.client.post(
                "/api/cicd/app-configs/",
                self.make_payload(pipeline=self.no_tpl_pipeline.id),
                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        client_cls.assert_not_called()
        app = AppConfig.objects.get(id=resp.data["id"])
        self.assertEqual(app.sync_status, "failed")
        self.assertIn("未关联 Job 模板", app.sync_message)

    def test_inactive_job_template_fails_sync(self):
        self.job_template.is_active = False
        self.job_template.save(update_fields=["is_active"])
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            resp = self.client.post("/api/cicd/app-configs/",
                                    self.make_payload(), format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        client_cls.assert_not_called()
        app = AppConfig.objects.get(id=resp.data["id"])
        self.assertEqual(app.sync_status, "failed")
        self.assertIn("未启用", app.sync_message)

    def test_update_rename_deletes_old_job(self):
        app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java",
            pipeline=self.pipeline)
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.create_or_update_job.return_value = "Job 已更新"
            resp = self.client.patch(
                f"/api/cicd/app-configs/{app.id}/",
                {"name": "shop/order-api/server"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        client.create_or_update_job.assert_called_once()
        self.assertEqual(
            client.create_or_update_job.call_args[0][0],
            "shop/order-api/server")
        client.delete_job.assert_called_once_with("shop/order/server")

    def test_sync_failure_does_not_block_save(self):
        from .jenkins import JenkinsError

        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client_cls.return_value.create_or_update_job.side_effect = (
                JenkinsError("无法连接 Jenkins"))
            resp = self.client.post("/api/cicd/app-configs/",
                                    self.make_payload(), format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data["sync_status"], "failed")
        self.assertIn("无法连接 Jenkins", resp.data["sync_message"])

    def test_lowercase_template_vars_resolve_from_app(self):
        from .models import BuildRegion

        BuildRegion.objects.create(name="华东-上海", code="cn-east-1")
        JenkinsJobTemplate.objects.create(
            instance=self.instance, name="小写模板",
            variables=[
                {"name": "git_url", "default": "", "required": True},
                {"name": "region_code", "default": "", "required": True},
                {"name": "runtime_code", "default": "", "required": True},
            ],
            config_xml="<project>{{ git_url }}|{{ region_code }}|"
                       "{{ runtime_code }}</project>")
        pipeline = Pipeline.objects.create(
            name="流水线D", jenkins_instance=self.instance,
            job_template=JenkinsJobTemplate.objects.get(name="小写模板"))
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.create_or_update_job.return_value = "Job 已创建"
            resp = self.client.post(
                "/api/cicd/app-configs/",
                self.make_payload(
                    pipeline=pipeline.id, build_region="华东-上海",
                    build_version="go-1.20.14"),
                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        xml = client.create_or_update_job.call_args[0][1]
        self.assertEqual(
            xml,
            "<project>https://git.example.com/shop/order.git|cn-east-1|"
            "go-1.20.14</project>")

    def test_pipeline_job_template_must_belong_to_instance(self):
        other = JenkinsInstance.objects.create(
            name="jenkins-b", base_url="http://jenkins-b.local")
        resp = self.client.post(
            "/api/cicd/pipelines/",
            {"name": "流水线X", "jenkins_instance": other.id,
             "job_template": self.job_template.id}, format="json")
        self.assertEqual(resp.status_code, 400, resp.data)

    def test_sync_jenkins_action(self):
        app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java",
            pipeline=self.pipeline)
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client_cls.return_value.create_or_update_job.return_value = "ok"
            resp = self.client.post(
                f"/api/cicd/app-configs/{app.id}/sync-jenkins/")
        self.assertEqual(resp.data["code"], 0, resp.data)

    def test_sync_jenkins_action_without_platform(self):
        app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java",
            pipeline=self.plain_pipeline)
        resp = self.client.post(
            f"/api/cicd/app-configs/{app.id}/sync-jenkins/")
        self.assertNotEqual(resp.data["code"], 0)
        self.assertIn("接入平台", resp.data["message"])


class NodesForActionTests(TestCase):
    """编排图节点按发布动作筛选 + 拓扑排序。"""

    GRAPH = {
        "nodes": [
            {"id": "n1", "data": {"nodeType": "git-checkout", "label": "拉代码",
                                  "actions": ["build", "release"]}},
            {"id": "n2", "data": {"nodeType": "shell", "label": "打包",
                                  "actions": ["build"]}},
            {"id": "n3", "data": {"nodeType": "deploy", "label": "部署",
                                  "timeout": 300}},
            {"id": "n4", "data": {"nodeType": "shell", "label": "回退脚本",
                                  "actions": ["back"]}},
            {"id": "n5", "data": {"nodeType": "shell", "label": "废弃节点",
                                  "actions": []}},
        ],
        "edges": [
            {"source": "n1", "target": "n2"},
            {"source": "n2", "target": "n3"},
            {"source": "n1", "target": "n3"},
        ],
    }

    def test_filters_by_action(self):
        ids = [n["id"] for n in nodes_for_action(self.GRAPH, "build")]
        self.assertEqual(ids, ["n1", "n2", "n3"])
        ids = [n["id"] for n in nodes_for_action(self.GRAPH, "release")]
        self.assertEqual(ids, ["n1", "n3"])
        ids = [n["id"] for n in nodes_for_action(self.GRAPH, "back")]
        self.assertEqual(ids, ["n3", "n4"])

    def test_explicit_empty_actions_skipped_for_all_actions(self):
        """显式空 actions = 所有动作都跳过；未设置过 actions 的老节点全执行。"""
        for act in ("build", "release", "back"):
            ids = [n["id"] for n in nodes_for_action(self.GRAPH, act)]
            self.assertNotIn("n5", ids)
            self.assertIn("n3", ids)

    def test_topo_order_keeps_transitive_dependency(self):
        """中间节点被动作过滤掉后，剩余节点仍按连线先后排序。"""
        graph = {
            "nodes": [
                {"id": "a", "data": {"actions": ["build"]}},
                {"id": "b", "data": {"actions": ["release"]}},
                {"id": "c", "data": {}},
            ],
            "edges": [{"source": "a", "target": "b"},
                      {"source": "b", "target": "c"}],
        }
        ids = [n["id"] for n in nodes_for_action(graph, "build")]
        self.assertEqual(ids, ["a", "c"])

    def test_cycle_falls_back_to_canvas_order(self):
        graph = {
            "nodes": [{"id": "a", "data": {}}, {"id": "b", "data": {}}],
            "edges": [{"source": "a", "target": "b"},
                      {"source": "b", "target": "a"}],
        }
        ids = [n["id"] for n in nodes_for_action(graph, "build")]
        self.assertEqual(ids, ["a", "b"])

    def test_node_fields_and_defaults(self):
        nodes = nodes_for_action(self.GRAPH, "build")
        by_id = {n["id"]: n for n in nodes}
        self.assertEqual(by_id["n3"]["timeout"], 300)
        self.assertEqual(by_id["n1"]["timeout"], 0)
        self.assertEqual(by_id["n1"]["onFailure"], "abort")
        self.assertEqual(by_id["n1"]["nodeType"], "git-checkout")

    def test_empty_graph(self):
        self.assertEqual(nodes_for_action({}, "build"), [])
        self.assertEqual(nodes_for_action(None, "build"), [])


class ValidateGraphTests(TestCase):
    """graph 保存校验：节点 actions 只能取 build/release/back。"""

    def test_actions_values_validated(self):
        self.assertTrue(validate_graph({"nodes": [], "edges": []}))
        self.assertTrue(validate_graph({
            "nodes": [{"id": "n1", "data": {"actions": ["build", "back"]}}],
            "edges": [],
        }))
        self.assertFalse(validate_graph({
            "nodes": [{"id": "n1", "data": {"actions": ["deploy"]}}],
            "edges": [],
        }))
        self.assertFalse(validate_graph({
            "nodes": [{"id": "n1", "data": {"actions": "build"}}],
            "edges": [],
        }))


class ReleasePlanExecuteTests(APITestCase):
    """发布执行：固定参数 DEPLOY_ID/RELEASE_ACTION/TAG_BRANCH 与记录落库。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.instance = JenkinsInstance.objects.create(
            name="jenkins-a", base_url="http://jenkins.local",
            username="u", api_token="t")
        cls.job_template = JenkinsJobTemplate.objects.create(
            instance=cls.instance, name="发布模板",
            trigger_variables=[
                {"name": "deploy_id", "default": "{{DEPLOY_ID}}",
                 "required": True},
                {"name": "branch_tag", "default": "{{TAG_BRANCH}}"},
                {"name": "region", "default": "{{ORIGIN}}",
                 "required": True},
                {"name": "env", "default": "{{ENV}}", "required": True},
            ],
            config_xml="<project/>")
        cls.pipeline = Pipeline.objects.create(
            name="流水线A", jenkins_instance=cls.instance,
            job_template=cls.job_template)
        cls.app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java",
            pipeline=cls.pipeline)
        cls.plan = ReleasePlan.objects.create(
            name="p1", app=cls.app, origin="cn-north-4", env="test",
            tag_branch="v1.0.0", pipeline=cls.pipeline,
            deploy_hosts=[{"resource": "vm", "value": "10.0.0.1",
                           "label": "app-01"}],
            created_by=cls.admin)

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def execute(self, **data):
        return self.client.post(
            f"/api/cicd/release-plans/{self.plan.id}/execute/",
            data, format="json")

    def test_execute_passes_fixed_params_and_records(self):
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.execute(action="release")
        self.assertEqual(resp.status_code, 201, resp.data)
        record = ReleaseRecord.objects.get(id=resp.data["data"]["id"])
        args, _ = client.trigger_build.call_args
        self.assertEqual(args[0], "shop/order/server")
        params = args[1]
        self.assertEqual(params["DEPLOY_ID"], str(record.id))
        self.assertEqual(params["RELEASE_ACTION"], "release")
        self.assertEqual(params["TAG_BRANCH"], "v1.0.0")
        self.assertEqual(params["deploy_id"], str(record.id))
        self.assertEqual(params["branch_tag"], "v1.0.0")
        self.assertEqual(params["region"], "cn-north-4")
        self.assertEqual(params["env"], "test")
        self.assertEqual(record.params, params)
        self.assertEqual(record.jenkins_queue_url,
                         "http://jenkins.local/queue/item/1/")

    def test_execute_passes_selected_deploy_hosts(self):
        self.plan.deploy_hosts = [
            {"resource": "vm", "value": "10.0.0.1", "label": "app-01"},
            {"resource": "cloud_vm", "value": "10.0.0.2", "label": "app-02"},
        ]
        self.plan.save(update_fields=["deploy_hosts"])
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.execute(action="release")
        self.assertEqual(resp.status_code, 201, resp.data)
        params = client.trigger_build.call_args[0][1]
        self.assertEqual(params["DEPLOY_HOSTS"], "10.0.0.1,10.0.0.2")

    def test_execute_per_record_deploy_hosts_override(self):
        """每次发布可单独选机器：覆盖计划选定机器并在记录上留快照。"""
        self.plan.deploy_hosts = [
            {"resource": "vm", "value": "10.0.0.1", "label": "app-01"},
        ]
        self.plan.save(update_fields=["deploy_hosts"])
        hosts = [{"resource": "vm", "value": "10.0.0.9", "label": "app-09"}]
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.execute(action="release", deploy_hosts=hosts)
        self.assertEqual(resp.status_code, 201, resp.data)
        record = ReleaseRecord.objects.get(id=resp.data["data"]["id"])
        self.assertEqual(record.deploy_hosts, hosts)
        params = client.trigger_build.call_args[0][1]
        self.assertEqual(params["DEPLOY_HOSTS"], "10.0.0.9")

    def test_execute_test_env_allows_custom_tag_branch(self):
        """非生产环境每次发布可任选版本。"""
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.execute(action="release", tag_branch="origin/dev")
        self.assertEqual(resp.status_code, 201, resp.data)
        record = ReleaseRecord.objects.get(id=resp.data["data"]["id"])
        self.assertEqual(record.tag_branch, "origin/dev")
        params = client.trigger_build.call_args[0][1]
        self.assertEqual(params["TAG_BRANCH"], "origin/dev")

    def test_execute_prod_fixes_tag_branch(self):
        """生产环境发布固定为发布单版本，忽略请求里的 tag_branch。"""
        self.plan.env = "prod"
        self.plan.save(update_fields=["env"])
        ReleaseRecord.objects.create(plan=self.plan, action="build",
                                     status="success")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.execute(action="release", tag_branch="v9.9.9")
        self.assertEqual(resp.status_code, 201, resp.data)
        record = ReleaseRecord.objects.get(id=resp.data["data"]["id"])
        self.assertEqual(record.tag_branch, "v1.0.0")
        params = client.trigger_build.call_args[0][1]
        self.assertEqual(params["TAG_BRANCH"], "v1.0.0")

    def test_execute_invalid_deploy_hosts_rejected(self):
        resp = self.execute(action="release", deploy_hosts=[{"value": ""}])
        self.assertEqual(resp.status_code, 400)
        self.assertIn("部署机器", resp.data["message"])

    def test_execute_server_release_requires_deploy_hosts(self):
        """server 型发布/回退必须显式选定机器，空 = 一台都不部署，拒绝。"""
        self.plan.deploy_hosts = []
        self.plan.save(update_fields=["deploy_hosts"])
        resp = self.execute(action="release")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("机器", resp.data["message"])
        # 显式传空数组同样拒绝（不等同于「全部机器」）
        resp = self.execute(action="release", deploy_hosts=[])
        self.assertEqual(resp.status_code, 400)
        # build（打包）不部署到机器，不受机器必选约束
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.execute(action="build")
        self.assertEqual(resp.status_code, 201, resp.data)

    def test_execute_kube_release_without_deploy_hosts(self):
        """容器（kube）型发布不涉及机器，deploy_hosts 为空可正常触发。"""
        kube_app = AppConfig.objects.create(
            name="shop/order/kube", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="kube", dev_language="java",
            pipeline=self.pipeline)
        kube_plan = ReleasePlan.objects.create(
            name="p-kube", app=kube_app, origin="cn-north-4", env="test",
            tag_branch="v1.0.0", pipeline=self.pipeline,
            created_by=self.admin)
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/2/"
            resp = self.client.post(
                f"/api/cicd/release-plans/{kube_plan.id}/execute/",
                {"action": "release"}, format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        record = ReleaseRecord.objects.get(id=resp.data["data"]["id"])
        self.assertEqual(record.deploy_hosts, [])

    def test_execute_passes_pipeline_nodes_filtered_by_action(self):
        """编排图非空时按动作筛选节点，拓扑排序后以 PIPELINE_NODES 传入。"""
        self.pipeline.graph = {
            "nodes": [
                {"id": "n1", "data": {"nodeType": "git", "label": "拉代码"}},
                {"id": "n2", "data": {"nodeType": "shell", "label": "打包",
                                      "actions": ["build"]}},
                {"id": "n3", "data": {"nodeType": "deploy", "label": "部署",
                                      "actions": ["release", "back"]}},
            ],
            "edges": [{"source": "n1", "target": "n2"},
                      {"source": "n2", "target": "n3"}],
        }
        self.pipeline.save(update_fields=["graph"])
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.execute(action="release")
        self.assertEqual(resp.status_code, 201, resp.data)
        params = client.trigger_build.call_args[0][1]
        nodes = json.loads(params["PIPELINE_NODES"])
        self.assertEqual([n["id"] for n in nodes], ["n1", "n3"])
        self.assertEqual(nodes[1]["nodeType"], "deploy")

    def test_execute_no_matching_nodes_rejected(self):
        """所有节点都未标记本次动作时拒绝执行，提示检查动作标记。"""
        self.pipeline.graph = {
            "nodes": [{"id": "n1", "data": {"actions": ["build"]}}],
            "edges": [],
        }
        self.pipeline.save(update_fields=["graph"])
        resp = self.execute(action="release")
        self.assertEqual(resp.status_code, 400)
        self.assertIn("发布", resp.data["message"])

    def test_execute_empty_graph_omits_pipeline_nodes(self):
        """空编排图不传 PIPELINE_NODES，保持旧行为。"""
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.execute(action="release")
        self.assertEqual(resp.status_code, 201, resp.data)
        params = client.trigger_build.call_args[0][1]
        self.assertNotIn("PIPELINE_NODES", params)

    def test_trigger_failure_marks_record_failed(self):
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.side_effect = JenkinsError("boom")
            resp = self.execute(action="release")
        self.assertNotEqual(resp.data["code"], 0)
        record = ReleaseRecord.objects.get()
        self.assertEqual(record.status, "failed")


class ReleaseRecordLogTests(APITestCase):
    """发布日志：/log 增量拉取 Jenkins 控制台输出并顺带回查状态。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.instance = JenkinsInstance.objects.create(
            name="jenkins-a", base_url="http://jenkins.local",
            username="u", api_token="t")
        cls.pipeline = Pipeline.objects.create(
            name="流水线A", jenkins_instance=cls.instance)
        cls.app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java",
            pipeline=cls.pipeline)
        cls.plan = ReleasePlan.objects.create(
            name="p1", app=cls.app, origin="cn-north-4", env="test",
            tag_branch="v1.0.0", pipeline=cls.pipeline,
            created_by=cls.admin)

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def make_record(self, **kwargs):
        return ReleaseRecord.objects.create(
            plan=self.plan, action="release", tag_branch="v1.0.0",
            triggered_by=self.admin, **kwargs)

    def test_log_incremental_and_status_refresh(self):
        record = self.make_record(
            status="running",
            jenkins_build_url="http://jenkins.local/job/a/3/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.get_build_log.return_value = {
                "text": "hello\nworld\n", "size": 12, "more": False}
            client.get_build_status.return_value = {
                "building": False, "result": "SUCCESS", "number": 3,
                "duration": 1000, "timestamp": 1}
            resp = self.client.get(
                f"/api/cicd/release-records/{record.id}/log/?start=0")
        self.assertEqual(resp.data["code"], 0, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["text"], "hello\nworld\n")
        self.assertEqual(data["size"], 12)
        self.assertFalse(data["more"])
        self.assertEqual(data["status"], "success")
        client.get_build_log.assert_called_once_with(
            "http://jenkins.local/job/a/3/", 0)
        record.refresh_from_db()
        self.assertEqual(record.status, "success")
        self.assertIsNotNone(record.finished_at)

    def test_log_while_queued(self):
        record = self.make_record(
            status="pending",
            jenkins_queue_url="http://jenkins.local/queue/item/9/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.get_queue_item.return_value = {
                "cancelled": False, "build_url": None}
            resp = self.client.get(
                f"/api/cicd/release-records/{record.id}/log/")
        self.assertEqual(resp.data["code"], 0, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["text"], "")
        self.assertTrue(data["more"])
        self.assertEqual(data["status"], "pending")


class ReleaseRecordCancelTests(APITestCase):
    """取消发布：/cancel 排队撤队列、执行中停构建，记录置为失败。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.instance = JenkinsInstance.objects.create(
            name="jenkins-a", base_url="http://jenkins.local",
            username="u", api_token="t")
        cls.pipeline = Pipeline.objects.create(
            name="流水线A", jenkins_instance=cls.instance)
        cls.app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java",
            pipeline=cls.pipeline)
        cls.plan = ReleasePlan.objects.create(
            name="p1", app=cls.app, origin="cn-north-4", env="test",
            tag_branch="v1.0.0", pipeline=cls.pipeline,
            created_by=cls.admin)

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def make_record(self, **kwargs):
        return ReleaseRecord.objects.create(
            plan=self.plan, action="release", tag_branch="v1.0.0",
            triggered_by=self.admin, **kwargs)

    def test_cancel_queued_record(self):
        record = self.make_record(
            status="pending",
            jenkins_queue_url="http://jenkins.local/queue/item/9/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            resp = self.client.post(
                f"/api/cicd/release-records/{record.id}/cancel/")
        self.assertEqual(resp.data["code"], 0, resp.data)
        client.cancel_queue_item.assert_called_once_with(
            "http://jenkins.local/queue/item/9/")
        record.refresh_from_db()
        self.assertEqual(record.status, "failed")
        self.assertIn("取消", record.message)
        self.assertIsNotNone(record.finished_at)

    def test_cancel_running_record(self):
        record = self.make_record(
            status="running",
            jenkins_queue_url="http://jenkins.local/queue/item/9/",
            jenkins_build_url="http://jenkins.local/job/a/3/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            resp = self.client.post(
                f"/api/cicd/release-records/{record.id}/cancel/")
        self.assertEqual(resp.data["code"], 0, resp.data)
        client.stop_build.assert_called_once_with(
            "http://jenkins.local/job/a/3/")
        record.refresh_from_db()
        self.assertEqual(record.status, "failed")

    def test_cancel_finished_record_rejected(self):
        record = self.make_record(status="success")
        resp = self.client.post(
            f"/api/cicd/release-records/{record.id}/cancel/")
        self.assertEqual(resp.data["code"], 400, resp.data)


class DeployContextObjectStorageTests(APITestCase):
    """deploy-context 聚合：按发布计划 (origin, env) 下发对象存储配置。

    使用普通登录用户（非 staff）验证 deploy_context 在权限白名单里。
    """

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="dev", password="dev123456")
        cls.app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java")
        cls.plan = ReleasePlan.objects.create(
            name="p1", app=cls.app, origin="cn-north-4", env="test")
        cls.record = ReleaseRecord.objects.create(
            plan=cls.plan, action="release", tag_branch="v1.0.0")

    def setUp(self):
        self.client.force_authenticate(self.user)

    def deploy_context(self):
        return self.client.get(
            f"/api/cicd/release-records/{self.record.id}/deploy-context/")

    def make_storage(self, **kwargs):
        defaults = dict(
            name="minio-test", endpoint="127.0.0.1:9000",
            access_key="ak", secret_key="sk", bucket="free-cicd",
            origin="cn-north-4", env="test")
        defaults.update(kwargs)
        return ObjectStorage.objects.create(**defaults)

    def test_matched_storage_returned_with_secret_key(self):
        self.make_storage()
        resp = self.deploy_context()
        self.assertEqual(resp.data["code"], 0, resp.data)
        storage = resp.data["data"]["object_storage"]
        self.assertEqual(storage["name"], "minio-test")
        self.assertEqual(storage["storage_type"], "minio")
        self.assertEqual(storage["endpoint"], "127.0.0.1:9000")
        self.assertEqual(storage["secret_key"], "sk")
        self.assertEqual(storage["bucket"], "free-cicd")
        self.assertFalse(storage["secure"])
        # 原有 record/plan/app/pipeline 结构不变
        self.assertEqual(resp.data["data"]["record"]["id"], self.record.id)
        self.assertEqual(resp.data["data"]["plan"]["id"], self.plan.id)

    def test_no_match_returns_null(self):
        resp = self.deploy_context()
        self.assertEqual(resp.data["code"], 0, resp.data)
        self.assertIsNone(resp.data["data"]["object_storage"])

    def test_other_origin_env_not_matched(self):
        self.make_storage(name="minio-other", origin="cn-east-1", env="prod")
        resp = self.deploy_context()
        self.assertIsNone(resp.data["data"]["object_storage"])

    def test_inactive_storage_ignored(self):
        self.make_storage(is_active=False)
        resp = self.deploy_context()
        self.assertIsNone(resp.data["data"]["object_storage"])


class ObjectStorageApiTests(APITestCase):
    """对象存储管理接口：admin 可写，普通用户只读，secret_key 只写不回显。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123")
        cls.user = User.objects.create_user(
            username="dev", password="dev123456")

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def payload(self, **kwargs):
        data = {
            "name": "minio-a", "endpoint": "127.0.0.1:9000",
            "access_key": "ak", "secret_key": "sk", "bucket": "free-cicd",
            "origin": "cn-north-4", "env": "test",
        }
        data.update(kwargs)
        return data

    def create_storage(self, **kwargs):
        payload = self.payload(**kwargs)
        secret_key = payload.pop("secret_key")
        return ObjectStorage.objects.create(secret_key=secret_key, **payload)

    def test_admin_crud(self):
        resp = self.client.post("/api/cicd/object-storages/",
                                self.payload(), format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        data = resp.data
        self.assertNotIn("secret_key", data)
        storage = ObjectStorage.objects.get(id=data["id"])
        self.assertEqual(storage.secret_key, "sk")
        self.assertEqual(storage.created_by, self.admin)

        resp = self.client.patch(f"/api/cicd/object-storages/{storage.id}/",
                                 {"bucket": "ops"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertNotIn("secret_key", resp.data)
        storage.refresh_from_db()
        self.assertEqual(storage.bucket, "ops")
        # 不回显也不能被顺带清空
        self.assertEqual(storage.secret_key, "sk")

        resp = self.client.get("/api/cicd/object-storages/")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["total"], 1)
        self.assertNotIn("secret_key", resp.data["data"]["list"][0])

        resp = self.client.delete(f"/api/cicd/object-storages/{storage.id}/")
        self.assertEqual(resp.status_code, 204)
        self.assertFalse(ObjectStorage.objects.filter(id=storage.id).exists())

    def test_normal_user_read_only(self):
        storage = self.create_storage()
        self.client.force_authenticate(self.user)
        resp = self.client.get("/api/cicd/object-storages/")
        self.assertEqual(resp.status_code, 200)
        resp = self.client.get(f"/api/cicd/object-storages/{storage.id}/")
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post("/api/cicd/object-storages/",
                                self.payload(name="minio-b"), format="json")
        self.assertEqual(resp.status_code, 403)
        resp = self.client.patch(f"/api/cicd/object-storages/{storage.id}/",
                                 {"bucket": "ops"}, format="json")
        self.assertEqual(resp.status_code, 403)
        resp = self.client.delete(f"/api/cicd/object-storages/{storage.id}/")
        self.assertEqual(resp.status_code, 403)

    def test_unique_together_conflict_returns_400(self):
        self.create_storage()
        resp = self.client.post("/api/cicd/object-storages/",
                                self.payload(name="minio-dup"), format="json")
        self.assertEqual(resp.status_code, 400, resp.data)


class _FakeResponse:
    text = ""

    def __init__(self, data=None):
        self._data = data or {}

    def json(self):
        return self._data


def make_fake_jenkins(existing, plugins=("cloudbees-folder",)):
    """构造 JenkinsClient._request 的伪实现：existing 为已存在的 URL 路径集合。

    返回 (写请求记录列表, fake 函数)。GET .../api/json 模拟存在性检查，
    POST 只记录不执行。
    """
    calls = []

    def fake(method, path, **kwargs):
        if method == "GET" and path.startswith("/pluginManager/"):
            return _FakeResponse(
                {"plugins": [{"shortName": p} for p in plugins]})
        if method == "GET" and path.endswith("/api/json"):
            if path[: -len("/api/json")] in existing:
                return _FakeResponse({})
            raise JenkinsError("Jenkins 返回 HTTP 404")
        calls.append((method, path, kwargs.get("params")))
        return _FakeResponse({})

    return calls, fake


class JenkinsClientFolderTests(TestCase):
    """Job 名中的 / 映射为 Jenkins 目录层级。"""

    def setUp(self):
        self.instance = JenkinsInstance(
            name="j", base_url="http://jenkins.local")
        self.client = JenkinsClient(self.instance)

    def run_client(self, existing, method, *args, plugins=("cloudbees-folder",)):
        calls, fake = make_fake_jenkins(existing, plugins)
        with mock.patch.object(self.client, "_request", side_effect=fake):
            result = method(*args)
        return calls, result

    def test_flat_name_creates_at_root(self):
        calls, message = self.run_client(
            set(), self.client.create_or_update_job, "deploy", "<project/>")
        self.assertEqual(calls, [("POST", "/createItem", {"name": "deploy"})])
        self.assertIn("已创建", message)

    def test_nested_name_creates_folders(self):
        calls, message = self.run_client(
            set(), self.client.create_or_update_job,
            "shop/order/server", "<project/>")
        self.assertEqual(calls, [
            ("POST", "/createItem", {"name": "shop"}),
            ("POST", "/job/shop/createItem", {"name": "order"}),
            ("POST", "/job/shop/job/order/createItem", {"name": "server"}),
        ])
        self.assertIn("已创建", message)

    def test_existing_nested_job_is_updated(self):
        existing = {"/job/shop", "/job/shop/job/order",
                    "/job/shop/job/order/job/server"}
        calls, message = self.run_client(
            existing, self.client.create_or_update_job,
            "shop/order/server", "<project/>")
        self.assertEqual(
            calls,
            [("POST", "/job/shop/job/order/job/server/config.xml", None)])
        self.assertIn("已更新", message)

    def test_nested_name_requires_folder_plugin(self):
        with self.assertRaises(JenkinsError) as ctx:
            self.run_client(set(), self.client.create_or_update_job,
                            "shop/order", "<project/>", plugins=())
        self.assertIn("cloudbees-folder", str(ctx.exception))

    def test_delete_nested_job(self):
        job_path = "/job/shop/job/order/job/server"
        calls, _ = self.run_client(
            {job_path}, self.client.delete_job, "shop/order/server")
        self.assertEqual(calls, [("POST", f"{job_path}/doDelete", None)])

    def test_delete_missing_job_is_noop(self):
        calls, _ = self.run_client(set(), self.client.delete_job, "a/b")
        self.assertEqual(calls, [])

    def test_empty_name_rejected(self):
        with self.assertRaises(JenkinsError):
            self.run_client(set(), self.client.create_or_update_job,
                            " / ", "<project/>")


class PipelineAtomicNodeApiTests(APITestCase):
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

    def test_list_contains_seed_nodes(self):
        self.login("bob", "pass1234")
        resp = self.client.get("/api/cicd/atomic-nodes/")
        self.assertEqual(resp.status_code, 200)
        codes = [r["code"] for r in resp.data]
        self.assertIn("git-checkout", codes)
        self.assertIn("custom", codes)

    def test_crud_and_permission(self):
        self.login("bob", "pass1234")
        resp = self.client.post("/api/cicd/atomic-nodes/",
                                {"code": "scan", "name": "安全扫描"})
        self.assertEqual(resp.status_code, 403)

        self.login("admin", "admin123")
        resp = self.client.post("/api/cicd/atomic-nodes/",
                                {"code": "scan", "name": "安全扫描",
                                 "icon": "ri:shield-check-line",
                                 "color": "#0ea5e9", "sort": 15})
        self.assertEqual(resp.status_code, 201, resp.data)
        nid = resp.data["id"]
        self.assertEqual(resp.data["created_by_name"], "admin")

        resp = self.client.patch(f"/api/cicd/atomic-nodes/{nid}/",
                                 {"is_active": False})
        self.assertEqual(resp.status_code, 200, resp.data)

        resp = self.client.get("/api/cicd/atomic-nodes/?is_active=false")
        self.assertEqual([r["code"] for r in resp.data], ["scan"])

        resp = self.client.delete(f"/api/cicd/atomic-nodes/{nid}/")
        self.assertEqual(resp.status_code, 204)

    def test_code_unique(self):
        self.login("admin", "admin123")
        resp = self.client.post("/api/cicd/atomic-nodes/",
                                {"code": "custom", "name": "重复编码"})
        self.assertEqual(resp.status_code, 400)


class PipelineNotifyApiTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")

    def login(self):
        resp = self.client.post("/api/auth/login/",
                                {"username": "admin", "password": "admin123"})
        assert resp.status_code == 200 and resp.data["code"] == 0, resp.data
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def test_notify_defaults_and_update(self):
        from apps.notify.models import NotifyChannel

        self.login()
        resp = self.client.post("/api/cicd/pipelines/", {"name": "发布"},
                                format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        pid = resp.data["id"]
        self.assertTrue(resp.data["notify_on_failure"])
        self.assertFalse(resp.data["notify_on_success"])
        self.assertEqual(resp.data["notify_channels"], [])

        channel = NotifyChannel.objects.create(
            name="钉钉群", channel_type="dingtalk",
            config={"webhook": "https://oapi.dingtalk.com/robot/send?access_token=x"})
        channel2 = NotifyChannel.objects.create(
            name="自建钩子", channel_type="webhook",
            config={"url": "https://example.com/hook"})
        resp = self.client.patch(
            f"/api/cicd/pipelines/{pid}/",
            {"notify_on_success": True,
             "notify_channels": [channel.id, channel2.id]},
            format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data["notify_on_success"])
        self.assertCountEqual(resp.data["notify_channels"],
                              [channel.id, channel2.id])

        resp = self.client.get(f"/api/cicd/pipelines/{pid}/")
        self.assertCountEqual(resp.data["notify_channels"],
                              [channel.id, channel2.id])


class RenderPodTemplateEnvVarsTests(TestCase):
    """Pod 模板容器环境变量渲染：普通值与 Secret 引用两种形态。"""

    def _render(self, containers):
        from .jenkins import render_pod_template

        pod_template = SimpleNamespace(
            variables={},
            cloud=SimpleNamespace(build_region=None),
            config={"containers": containers},
        )
        runtime = SimpleNamespace(
            name="maven-3.9.4-jdk-17", version="3.9.4", category="java",
            image="harbor.cacty.top/baseimg/maven-3.9.4-jdk-17-cicd",
            cache_host_path="", cache_mount_path="")
        return render_pod_template(pod_template, runtime)

    def test_plain_and_secret_env_vars(self):
        payload = self._render([{
            "name": "release", "image": "{{image}}",
            "env_vars": [
                {"name": "FREEOPS_BASE_URL", "value": "http://x:8010"},
                {"name": "FREEOPS_API_KEY",
                 "secret_name": "free-cicd-platform", "secret_key": "api-key"},
            ],
        }])
        env = payload["containers"][0]["envVars"]
        self.assertEqual(env[0], {"name": "FREEOPS_BASE_URL",
                                  "value": "http://x:8010"})
        self.assertEqual(env[1], {"name": "FREEOPS_API_KEY",
                                  "secret_name": "free-cicd-platform",
                                  "secret_key": "api-key"})

    def test_env_vars_omitted_when_empty(self):
        payload = self._render([{"name": "release", "image": "{{image}}"}])
        self.assertNotIn("envVars", payload["containers"][0])

    def test_env_var_without_name_skipped(self):
        payload = self._render([{
            "name": "release", "image": "{{image}}",
            "env_vars": [{"value": "x"}, {"name": "A", "value": "1"}],
        }])
        env = payload["containers"][0]["envVars"]
        self.assertEqual(env, [{"name": "A", "value": "1"}])


class ReleaseRecordListSyncTests(APITestCase):
    """发布记录列表自动同步：list 返回前回查非终态记录的 Jenkins 状态。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.instance = JenkinsInstance.objects.create(
            name="jenkins-a", base_url="http://jenkins.local",
            username="u", api_token="t")
        cls.pipeline = Pipeline.objects.create(
            name="流水线A", jenkins_instance=cls.instance)
        cls.app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java",
            pipeline=cls.pipeline)
        cls.plan = ReleasePlan.objects.create(
            name="p1", app=cls.app, origin="cn-north-4", env="test",
            tag_branch="v1.0.0", pipeline=cls.pipeline,
            created_by=cls.admin)

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def make_record(self, **kwargs):
        return ReleaseRecord.objects.create(
            plan=self.plan, action="release", tag_branch="v1.0.0",
            triggered_by=self.admin, **kwargs)

    def list_records(self):
        return self.client.get(
            f"/api/cicd/release-records/?plan={self.plan.id}")

    def test_list_syncs_queued_record_to_running(self):
        """排队中的记录拿到 executable 后自动推进为执行中。"""
        record = self.make_record(
            status="pending",
            jenkins_queue_url="http://jenkins.local/queue/item/9/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.get_queue_item.return_value = {
                "cancelled": False,
                "build_url": "http://jenkins.local/job/shop/order/server/7/"}
            resp = self.list_records()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data[0]["status"], "running")
        record.refresh_from_db()
        self.assertEqual(record.status, "running")
        self.assertEqual(record.jenkins_build_number, 7)

    def test_list_syncs_build_failure(self):
        """Jenkins 构建失败后列表轮询即可看到失败终态。"""
        record = self.make_record(
            status="running",
            jenkins_build_url="http://jenkins.local/job/a/3/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.get_build_status.return_value = {
                "building": False, "result": "FAILURE", "number": 3,
                "duration": 1000, "timestamp": 1}
            resp = self.list_records()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data[0]["status"], "failed")
        record.refresh_from_db()
        self.assertEqual(record.status, "failed")
        self.assertIsNotNone(record.finished_at)

    def test_list_skips_terminal_records(self):
        """终态记录不再回查 Jenkins。"""
        self.make_record(status="success",
                         jenkins_build_url="http://jenkins.local/job/a/1/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            resp = self.list_records()
        self.assertEqual(resp.status_code, 200, resp.data)
        client_cls.assert_not_called()

    def test_list_tolerates_jenkins_unreachable(self):
        """Jenkins 不可达时静默跳过，列表正常返回且状态不变。"""
        record = self.make_record(
            status="pending",
            jenkins_queue_url="http://jenkins.local/queue/item/9/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client_cls.return_value.get_queue_item.side_effect = \
                JenkinsError("无法连接 Jenkins：boom")
            resp = self.list_records()
        self.assertEqual(resp.status_code, 200, resp.data)
        record.refresh_from_db()
        self.assertEqual(record.status, "pending")

    def test_list_marks_missing_queue_item_unknown(self):
        """队列项已在 Jenkins 侧清理（404）时置为 unknown 并记录原因。"""
        record = self.make_record(
            status="pending",
            jenkins_queue_url="http://jenkins.local/queue/item/9/")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client_cls.return_value.get_queue_item.side_effect = \
                JenkinsError("Jenkins 返回 HTTP 404")
            resp = self.list_records()
        self.assertEqual(resp.status_code, 200, resp.data)
        record.refresh_from_db()
        self.assertEqual(record.status, "unknown")
        self.assertIsNotNone(record.finished_at)

    def test_list_ignores_records_without_jenkins_url(self):
        """缺少队列/构建地址的记录不回查。"""
        self.make_record(status="pending")
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            resp = self.list_records()
        self.assertEqual(resp.status_code, 200, resp.data)
        client_cls.assert_not_called()
