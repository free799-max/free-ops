"""应用模板 Jinja 渲染、资源清单渲染与容器模板的测试。"""

import json
import shutil
import tempfile
from types import SimpleNamespace
from unittest import mock

import yaml
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APITestCase

from apps.users.models import User

from . import provisioning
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
    GitConfig,
    JenkinsInstance,
    JenkinsJobTemplate,
    ObjectStorage,
    Pipeline,
    ReleasePlan,
    ReleaseRecord,
)
from .serializers import AppTemplateSerializer, GitConfigSerializer
from .services import (
    TemplateRenderError,
    TriggerValueError,
    build_trigger_values,
    list_git_refs,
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
        result = self.render(kube_config,
                             ctx={"DOMAIN": "demo.example.com"})
        self.assertEqual(
            [d["kind"] for d in result["documents"]],
            ["ConfigMap", "Secret", "Deployment", "StatefulSet", "Service",
             "Ingress"])

    def test_ingress_skipped_without_domain(self):
        """未配置域名时不生成 Ingress：空 rules 的 Ingress 会被 K8s 拒绝。"""
        kube_config = {"resources": {
            "service": {"enabled": True, "template": ""},
            "ingress": {"enabled": True, "template": ""},
        }}
        result = self.render(kube_config)
        self.assertEqual([d["kind"] for d in result["documents"]],
                         ["Service"])
        self.assertNotIn("Ingress", result["manifest_yaml"])

    def test_ingress_rendered_with_domain(self):
        kube_config = {"resources": {
            "service": {"enabled": True, "template": ""},
            "ingress": {"enabled": True, "template": ""},
        }}
        result = self.render(kube_config,
                             ctx={"DOMAIN": "demo.example.com"})
        ingress = yaml.safe_load(result["docs"][-1]["yaml"])
        self.assertEqual(ingress["kind"], "Ingress")
        rule = ingress["spec"]["rules"][0]
        self.assertEqual(rule["host"], "demo.example.com")
        self.assertEqual(rule["http"]["paths"][0]["pathType"], "Prefix")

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


class ProvisionBuildTests(APITestCase):
    """配置初始化打包：没有发布计划时自动创建内部计划并触发构建。"""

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
                {"name": "branch_tag", "default": "{{TAG_BRANCH}}"},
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
        cls.dc = AppDeployConfig.objects.create(
            app=cls.app, origin="cn-north-4", env="test")

    def setUp(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"username": "admin", "password": "admin123"})
        token = resp.data["data"]["accessToken"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def build(self, **data):
        return self.client.post(
            f"/api/cicd/deploy-configs/{self.dc.id}/build/",
            data, format="json")

    def test_build_without_plan_creates_auto_plan(self):
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/1/"
            resp = self.build(tag_branch="origin/dev")
        self.assertEqual(resp.status_code, 201, resp.data)
        record = ReleaseRecord.objects.get()
        self.assertEqual(record.action, "build")
        self.assertEqual(record.tag_branch, "origin/dev")
        self.assertTrue(record.plan.is_auto)
        params = client.trigger_build.call_args[0][1]
        self.assertEqual(params["TAG_BRANCH"], "origin/dev")
        self.assertEqual(params["DEPLOY_ID"], str(record.id))

    def test_build_reuses_existing_plan(self):
        plan = ReleasePlan.objects.create(
            name="p1", app=self.app, origin="cn-north-4", env="test",
            tag_branch="v1.0.0", pipeline=self.pipeline)
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client_cls.return_value.trigger_build.return_value = \
                "http://jenkins.local/queue/item/2/"
            resp = self.build(tag_branch="origin/dev")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(ReleaseRecord.objects.get().plan_id, plan.id)
        self.assertFalse(ReleasePlan.objects.filter(is_auto=True).exists())

    def test_build_prod_without_plan_uses_selected_version(self):
        self.dc.env = "prod"
        self.dc.save(update_fields=["env"])
        with mock.patch("apps.cicd.jenkins.JenkinsClient") as client_cls:
            client = client_cls.return_value
            client.trigger_build.return_value = \
                "http://jenkins.local/queue/item/3/"
            resp = self.build(tag_branch="v2.0.0")
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(ReleaseRecord.objects.get().tag_branch, "v2.0.0")

    def test_build_requires_tag_branch(self):
        resp = self.build()
        self.assertEqual(resp.status_code, 400)
        self.assertIn("版本", resp.data["message"])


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

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_unmatched_archive_is_terminal_everywhere(self, jenkins):
        from datetime import timedelta
        from django.utils import timezone
        from .release_logs import due_records

        history = self.make_record(status="failed", message="手动取消",
                                   jenkins_build_url="http://jenkins.local/job/a/2/")
        stale = self.make_record(status="pending", jenkins_queue_url="http://retired.local/queue/item/7/")
        client = jenkins.return_value
        client.get_build_status.return_value = {"deploy_id": "other"}
        call_command("release_log_worker", once=True)
        for row in (history, stale):
            row.refresh_from_db()
            self.assertTrue(row.log_unavailable)
            self.assertFalse(row.log_complete)
            self.assertIsNone(row.log_retry_at)
            self.assertEqual(self.client.get(f"/api/cicd/release-records/{row.pk}/log/").status_code, 400)
        self.assertEqual((history.status, history.message), ("failed", "手动取消"))
        self.assertEqual(stale.status, "unknown")
        self.assertFalse(due_records(timezone.now() + timedelta(days=10)).exists())
        call_command("release_log_worker", once=True)
        client.get_build_status.assert_called_once()
        client.get_queue_item.assert_not_called()
        client.get_build_log.assert_not_called()

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_unified_worker_archives_once_and_skips_missing_log(self, jenkins):
        from apps.task.services import periodic, queue
        from apps.task.runner import execute_run
        from apps.task.models import TaskRun
        from django.utils import timezone

        record = self.make_record(status="running", jenkins_build_url="http://jenkins.local/job/a/5/")
        client = jenkins.return_value
        client.get_build_status.return_value = {"number": 5, "building": False, "result": "SUCCESS"}
        client.get_build_log.side_effect = JenkinsError("Jenkins 返回 HTTP 404")
        ids = periodic.schedule(timezone.now())
        self.assertEqual(len(ids), 1)
        self.assertEqual(periodic.schedule(timezone.now()), [])
        task = queue.claim_next("shared", pool="jenkins")
        self.assertEqual(task.pk, ids[0])
        execute_run(task.pk, worker_id="shared")
        task = TaskRun.objects.get(pk=task.pk)
        record.refresh_from_db()
        self.assertEqual(task.summary["unavailable"], 1)
        self.assertEqual(task.status, "success")
        self.assertTrue(record.log_unavailable)
        self.assertEqual(record.status, "success")
        self.assertIsNone(periodic.enqueue("jenkins_logs", timezone.now(), retry_of=task))
        client.get_build_log.assert_called_once()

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

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_worker_archives_unopened_build_then_reads_offline(self, jenkins):
        record = self.make_record(
            status="pending", jenkins_queue_url="http://jenkins.local/queue/item/1/")
        client = jenkins.return_value
        url = "http://jenkins.local/job/a/3/"
        client.get_queue_item.return_value = {"cancelled": False, "build_url": url}
        client.get_build_status.side_effect = [
            {"number": 3, "building": True, "result": None},
            {"number": 3, "building": False, "result": "SUCCESS"},
        ]
        client.get_build_log.side_effect = [
            {"text": "开始 token=abc\n", "size": 42, "more": True},
            {"text": "完成\n", "size": 63, "more": False},
        ]
        call_command("release_log_worker", once=True)
        call_command("release_log_worker", once=True)
        self.assertEqual(client.get_build_log.call_args_list,
                         [mock.call(url, 0), mock.call(url, 42)])
        record.refresh_from_db()
        self.assertTrue(record.log_complete)
        self.pipeline.jenkins_instance = None
        self.pipeline.save()
        jenkins.reset_mock()
        call_command("release_log_worker", once=True)
        endpoint = f"/api/cicd/release-records/{record.id}/log/"
        full = self.client.get(endpoint).data["data"]
        self.assertEqual(full["text"], "开始 token=******\n完成\n")
        self.assertEqual(full["status"], "success")
        self.assertFalse(full["more"])
        self.assertEqual(full["size"], 63)
        self.assertEqual(self.client.get(endpoint, {"start": 42}).data["data"]["text"],
                         "完成\n")
        self.assertEqual(self.client.get(endpoint, {"start": 63}).data["data"]["text"], "")
        jenkins.assert_not_called()

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_backfill_keeps_original_result_and_waits_for_log_tail(self, jenkins):
        record = self.make_record(status="failed", message="手动取消",
                                  jenkins_build_url="http://jenkins.local/job/a/2/")
        client = jenkins.return_value
        client.get_build_status.return_value = {
            "number": 2, "building": False, "result": "ABORTED",
            "deploy_id": str(record.pk)}
        client.get_build_log.side_effect = [
            {"text": "first", "size": 5, "more": True},
            {"text": "last", "size": 9, "more": False},
        ]
        call_command("release_log_worker", once=True)
        record.refresh_from_db()
        self.assertFalse(record.log_complete)
        call_command("release_log_worker", once=True)
        record.refresh_from_db()
        self.assertTrue(record.log_complete)
        self.assertEqual(record.message, "手动取消")
        self.assertEqual(record.status, "failed")
        data = self.client.get(f"/api/cicd/release-records/{record.pk}/log/").data["data"]
        self.assertEqual(data["text"], "firstlast")

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_reused_build_url_does_not_archive_someone_elses_log(self, jenkins):
        record = self.make_record(status="success",
                                  jenkins_build_url="http://jenkins.local/job/a/2/")
        client = jenkins.return_value
        client.get_build_status.return_value = {
            "number": 2, "building": False, "result": "FAILURE",
            "deploy_id": str(record.pk + 1)}
        response = self.client.get(f"/api/cicd/release-records/{record.pk}/log/")
        self.assertEqual(response.status_code, 400)
        self.assertIn("暂无归档日志", response.data["message"])
        client.get_build_log.assert_not_called()
        record.refresh_from_db()
        self.assertEqual(record.status, "success")
        self.assertFalse(record.log_complete)

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_concurrent_sync_and_deleted_build_keep_one_partial_copy(self, jenkins):
        from .release_logs import sync_record

        record = self.make_record(status="running",
                                  jenkins_build_url="http://jenkins.local/job/a/2/")
        stale = ReleaseRecord.objects.get(pk=record.pk)
        client = jenkins.return_value
        client.get_build_status.return_value = {
            "number": 2, "building": True, "result": None}
        client.get_build_log.return_value = {"text": "abc", "size": 3, "more": True}
        sync_record(record)
        sync_record(stale)
        self.assertEqual(record.log_chunks.count(), 1)
        client.get_build_status.side_effect = JenkinsError("Jenkins 返回 HTTP 404")
        data = self.client.get(f"/api/cicd/release-records/{record.pk}/log/").data["data"]
        self.assertEqual(data["text"], "abc")
        self.assertTrue(data["warning"])
        self.assertFalse(data["more"])
        self.assertEqual(data["status"], "unknown")

    @mock.patch("apps.cicd.jenkins.JenkinsClient")
    def test_failed_log_fetch_preserves_result_and_retries(self, jenkins):
        record = self.make_record(status="running",
                                  jenkins_build_url="http://jenkins.local/job/a/2/")
        client = jenkins.return_value
        client.get_build_status.return_value = {
            "number": 2, "building": False, "result": "FAILURE"}
        client.get_build_log.side_effect = [
            JenkinsError("timeout"), {"text": "error", "size": 5, "more": False}]
        call_command("release_log_worker", once=True, stderr=mock.Mock())
        record.refresh_from_db()
        self.assertEqual(record.status, "failed")
        self.assertIsNotNone(record.log_retry_at)
        self.assertFalse(record.log_complete)
        call_command("release_log_worker", once=True)
        self.assertEqual(client.get_build_log.call_count, 1)
        # 用户主动查看允许提前重试。
        response = self.client.get(f"/api/cicd/release-records/{record.pk}/log/")
        self.assertEqual(response.data["data"]["text"], "error")
        record.refresh_from_db()
        self.assertTrue(record.log_complete)
        self.assertIsNone(record.log_retry_at)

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


class DeployContextImageRegistryTests(APITestCase):
    """deploy-context 下发镜像仓库真实地址：image_registry 存 CMDB 标识。"""

    @classmethod
    def setUpTestData(cls):
        from apps.cmdb.models import (
            AssetInstance,
            AssetModel,
            InstanceValue,
            ModelField,
        )

        from .models import CmdbResourceMapping

        cls.user = User.objects.create_user(
            username="kube", password="kube123456")
        model = AssetModel.objects.create(
            code="image_registry", name="镜像仓库")
        name_field = ModelField.objects.create(
            model=model, code="name", name="仓库名称", field_type="char")
        slug_field = ModelField.objects.create(
            model=model, code="registry_slug", name="仓库标识",
            field_type="char", unique_in_model=True)
        url_field = ModelField.objects.create(
            model=model, code="url", name="仓库地址", field_type="url")
        model.display_field = name_field
        model.save(update_fields=["display_field"])
        CmdbResourceMapping.objects.create(
            key="image_registry", model=model, value_field=slug_field,
            name_field=name_field)
        instance = AssetInstance.objects.create(model=model)
        InstanceValue.objects.create(
            instance=instance, field=slug_field, value_char="harbor-local")
        InstanceValue.objects.create(
            instance=instance, field=url_field,
            value_char="https://harbor.cacty.top")
        InstanceValue.objects.create(
            instance=instance, field=name_field, value_char="本地harbor")

        cls.app = AppConfig.objects.create(
            name="demo-project/demo-java/kube", project="demo-project",
            system="demo-java",
            git_url="https://git.example.com/demo-java.git",
            release_type="kube", dev_language="java")
        cls.plan = ReleasePlan.objects.create(
            name="p1", app=cls.app, origin="private-cloud", env="test")
        cls.record = ReleaseRecord.objects.create(
            plan=cls.plan, action="build", tag_branch="origin/main")
        cls.config = AppDeployConfig.objects.create(
            app=cls.app, origin="private-cloud", env="test",
            image_registry="harbor-local")

    def setUp(self):
        self.client.force_authenticate(self.user)

    def deploy_context_config(self):
        resp = self.client.get(
            f"/api/cicd/release-records/{self.record.id}/deploy-context/")
        self.assertEqual(resp.data["code"], 0, resp.data)
        return resp.data["data"]["app"]["deploy_configs"][0]

    def test_resolves_cmdb_slug_to_registry_address(self):
        config = self.deploy_context_config()
        # 原始 CMDB 标识下发前已替换为可直接拼镜像名的仓库地址
        self.assertEqual(config["image_registry"], "harbor.cacty.top")

    def test_legacy_address_kept(self):
        AppDeployConfig.objects.filter(pk=self.config.pk).update(
            image_registry="https://harbor.cacty.top")
        config = self.deploy_context_config()
        self.assertEqual(config["image_registry"], "harbor.cacty.top")

    def test_unknown_slug_left_untouched(self):
        AppDeployConfig.objects.filter(pk=self.config.pk).update(
            image_registry="missing-registry")
        config = self.deploy_context_config()
        self.assertEqual(config["image_registry"], "missing-registry")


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
        self.assertEqual(resp.data["data"]["list"][0]["status"], "running")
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
            client.get_build_log.return_value = {
                "text": "error", "size": 5, "more": False}
            resp = self.list_records()
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["data"]["list"][0]["status"], "failed")
        record.refresh_from_db()
        self.assertEqual(record.status, "failed")
        self.assertIsNotNone(record.finished_at)
        self.assertTrue(record.log_complete)
        self.assertEqual(record.log_chunks.get().text, "error")
        self.assertNotIn("log_chunks", resp.data["data"]["list"][0])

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


class ProvisionHelperTests(SimpleTestCase):
    """配置比对/回写/初始化：文本归一化、路径推导与资源裁剪。"""

    def test_normalize_text_ignores_editor_noise(self):
        self.assertEqual(provisioning.normalize_text("a\r\nb  \r\n\r\n"),
                         "a\nb")
        self.assertEqual(provisioning.normalize_text(None), "")
        self.assertEqual(provisioning.normalize_text("a\nb"), "a\nb")

    def test_unified_diff(self):
        diff = provisioning.unified_diff("a\nb\n", "a\nc\n")
        self.assertIn("--- 平台配置", diff)
        self.assertIn("+++ 线上配置", diff)
        self.assertIn("-b", diff)
        self.assertIn("+c", diff)
        self.assertEqual(provisioning.unified_diff("a\n", "a"), "")

    def test_default_service_and_path(self):
        dc = SimpleNamespace(
            app=SimpleNamespace(system="order"), manage_type="systemd",
            manage_config="")
        self.assertEqual(provisioning.default_service_name(dc), "order")
        self.assertEqual(provisioning.default_config_path(dc),
                         "/etc/systemd/system/order.service")
        dc.manage_type = "supervisor"
        dc.manage_config = "[program:shop-order]\ncommand=/bin/true\n"
        self.assertEqual(provisioning.default_service_name(dc), "shop-order")
        self.assertEqual(provisioning.default_config_path(dc),
                         "/etc/supervisor/conf.d/shop-order.conf")
        # 初始化时保存过的服务名/路径优先于推导值
        dc.service_name = "custom"
        dc.config_path = "/etc/systemd/system/custom.service"
        self.assertEqual(provisioning.default_service_name(dc), "custom")
        self.assertEqual(provisioning.default_config_path(dc),
                         "/etc/systemd/system/custom.service")

    def test_service_name_sanitized(self):
        dc = SimpleNamespace(
            app=SimpleNamespace(system="order api/测试"),
            manage_type="systemd", manage_config="")
        self.assertEqual(provisioning.default_service_name(dc), "order-api")

    def test_config_path_validation(self):
        self.assertEqual(provisioning.validate_config_path(" /etc/a.service "),
                         "/etc/a.service")
        for bad in ("", "etc/a.service", "/etc/a b.service",
                    "/etc/../passwd", "/etc/a.service;rm -rf /"):
            with self.assertRaises(provisioning.ProvisionError):
                provisioning.validate_config_path(bad)

    def test_service_name_validation(self):
        self.assertEqual(provisioning.validate_service_name(" order-1 "),
                         "order-1")
        for bad in ("", "a b", "a/b", "a;b"):
            with self.assertRaises(provisioning.ProvisionError):
                provisioning.validate_service_name(bad)

    def test_parse_host_results(self):
        text = ('h0 | SUCCESS => {"changed": true}\n'
                'h1 | FAILED! => {"msg": "boom"}\n'
                'h2 | UNREACHABLE! => {"msg": "unreachable"}')
        parsed = provisioning.parse_host_results(text)
        self.assertTrue(parsed["h0"]["ok"])
        self.assertTrue(parsed["h0"]["changed"])
        self.assertFalse(parsed["h1"]["ok"])
        self.assertEqual(parsed["h1"]["msg"], "boom")
        self.assertFalse(parsed["h2"]["ok"])
        self.assertEqual(parsed["h2"]["msg"], "unreachable")

    def test_parse_host_results_python_repr(self):
        parsed = provisioning.parse_host_results(
            "h0 | FAILED! => {'changed': False, 'msg': 'boom'}")
        self.assertFalse(parsed["h0"]["ok"])
        self.assertEqual(parsed["h0"]["msg"], "boom")

    def test_comparison_view_strips_managed_fields(self):
        obj = {
            "apiVersion": "v1", "kind": "Service",
            "metadata": {"name": "s", "namespace": "ns", "uid": "u",
                         "resourceVersion": "1",
                         "annotations": {
                             "deployment.kubernetes.io/revision": "2",
                             "team": "ops"}},
            "spec": {"ports": []}, "status": {"loadBalancer": {}},
        }
        view = provisioning._comparison_view(obj)
        self.assertNotIn("uid", view["metadata"])
        self.assertNotIn("namespace", view["metadata"])
        self.assertNotIn("deployment.kubernetes.io/revision",
                         view["metadata"]["annotations"])
        self.assertEqual(view["metadata"]["annotations"], {"team": "ops"})
        self.assertNotIn("status", view)

    def test_project_ignores_cluster_defaults(self):
        expected = {
            "kind": "Deployment",
            "metadata": {"name": "s", "labels": {"app": "s"}},
            "spec": {"replicas": 1, "template": {"spec": {
                "containers": [{"name": "s", "image": "x"}]}}},
        }
        live = {
            "kind": "Deployment",
            "metadata": {"name": "s", "namespace": "default",
                         "labels": {"app": "s"}, "uid": "u"},
            "spec": {
                "replicas": 1, "progressDeadlineSeconds": 600,
                "template": {"metadata": {"creationTimestamp": None},
                             "spec": {
                                 "containers": [{"name": "s", "image": "x",
                                                 "imagePullPolicy": "Always"}],
                                 "restartPolicy": "Always"}}},
        }
        self.assertEqual(provisioning._project(expected, live), expected)
        self.assertEqual(provisioning._project({"a": 1}, {"a": 2}),
                         {"a": 2})
        self.assertEqual(provisioning._project({"a": 1}, {}), {"a": None})
        self.assertEqual(provisioning._project({"a": [1, 2]}, {"a": [1, 2, 3]}),
                         {"a": [1, 2, 3]})

    def test_normalize_manifest_masks_secret(self):
        obj = {
            "apiVersion": "v1", "kind": "Secret",
            "metadata": {"name": "s", "uid": "u"},
            "data": {"password": "c2VjcmV0"}, "type": "Opaque",
        }
        masked = provisioning.normalize_manifest(obj, mask_secret=True)
        self.assertEqual(masked["data"], {"password": provisioning.MASK})
        self.assertNotIn("uid", masked["metadata"])


class ProvisionVersionTests(TestCase):
    """服务初始化绑定发布版本：版本校验、上下文与镜像 tag 替换。"""

    @classmethod
    def setUpTestData(cls):
        cls.app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java")
        cls.dc = AppDeployConfig.objects.create(
            app=cls.app, origin="cn-north-4", env="test")
        cls.plan = ReleasePlan.objects.create(
            name="p1", app=cls.app, origin="cn-north-4", env="test",
            tag_branch="v1.0.0")

    def make_record(self, action="build", status="success",
                    tag_branch="v1.0.0"):
        return ReleaseRecord.objects.create(
            plan=self.plan, action=action, status=status,
            tag_branch=tag_branch, jenkins_build_number=3)

    def test_context_includes_plans_and_built_versions(self):
        self.make_record()
        # 发布动作与失败的打包不算已构建版本
        self.make_record(action="release", tag_branch="v0.9.0")
        self.make_record(status="failed", tag_branch="v0.9.1")
        context = provisioning.provision_context(self.dc)
        self.assertEqual([p["id"] for p in context["plans"]],
                         [self.plan.id])
        self.assertEqual(len(context["versions"]), 1)
        version = context["versions"][0]
        self.assertEqual(version["tag_branch"], "v1.0.0")
        self.assertEqual(version["build_number"], 3)
        self.assertEqual(version["plan_name"], "p1")

    def test_context_hides_auto_plan_but_keeps_built_version(self):
        """初始化自动创建的内部计划不作为发布计划下发，但构建版本可用。"""
        auto_plan = ReleasePlan.objects.create(
            name="auto", app=self.app, origin="cn-north-4", env="test",
            is_auto=True)
        ReleaseRecord.objects.create(
            plan=auto_plan, action="build", status="success",
            tag_branch="origin/dev")
        context = provisioning.provision_context(self.dc)
        self.assertEqual([p["id"] for p in context["plans"]], [self.plan.id])
        self.assertEqual([v["tag_branch"] for v in context["versions"]],
                         ["origin/dev"])

    def test_require_built_version(self):
        self.make_record()
        self.assertEqual(
            provisioning._require_built_version(self.dc, " v1.0.0 "),
            "v1.0.0")
        with self.assertRaises(provisioning.ProvisionError):
            provisioning._require_built_version(self.dc, "")
        with self.assertRaises(provisioning.ProvisionError):
            provisioning._require_built_version(self.dc, "v9.9.9")

    def test_execute_service_init_requires_version(self):
        with self.assertRaises(provisioning.ProvisionError) as ctx:
            provisioning.execute(self.dc, "service_init")
        self.assertIn("发布版本", str(ctx.exception))


class ProvisionRetagTests(SimpleTestCase):
    """kube 服务初始化：业务容器镜像 tag 替换（纯函数，不依赖数据库）。"""

    def test_retag_workload_image(self):
        dc = SimpleNamespace(
            app=SimpleNamespace(system="order"),
            image_registry="reg.example.com")
        body = {
            "kind": "Deployment",
            "spec": {"template": {"spec": {"containers": [
                {"name": "order",
                 "image": "reg.example.com/order:latest"},
                {"name": "filebeat", "image": "reg.example.com/filebeat:7"},
            ]}}},
        }
        provisioning._retag_workload_image(body, dc, "v1.2.3")
        containers = body["spec"]["template"]["spec"]["containers"]
        self.assertEqual(containers[0]["image"],
                         "reg.example.com/order:v1.2.3")
        # sidecar 容器不受影响
        self.assertEqual(containers[1]["image"], "reg.example.com/filebeat:7")

    def test_retag_fallback_by_image_prefix(self):
        dc = SimpleNamespace(
            app=SimpleNamespace(system="order"), image_registry="")
        body = {
            "kind": "StatefulSet",
            "spec": {"template": {"spec": {"containers": [
                {"name": "main", "image": "order:latest"},
                {"name": "other", "image": "busybox:1"},
            ]}}},
        }
        provisioning._retag_workload_image(body, dc, "v2")
        containers = body["spec"]["template"]["spec"]["containers"]
        self.assertEqual(containers[0]["image"], "order:v2")
        self.assertEqual(containers[1]["image"], "busybox:1")

    def test_retag_ignores_non_workload(self):
        dc = SimpleNamespace(
            app=SimpleNamespace(system="order"),
            image_registry="reg.example.com")
        body = {"kind": "ConfigMap", "metadata": {"name": "c"}}
        provisioning._retag_workload_image(body, dc, "v1")
        self.assertEqual(body, {"kind": "ConfigMap",
                                "metadata": {"name": "c"}})


class ProvisionServerExecutorTests(SimpleTestCase):
    """server 目标：配置文件采集、差异计算与下发管理。"""

    def make_config(self):
        return SimpleNamespace(
            manage_config="[Unit]\nDescription=x\n", manage_type="systemd",
            app=SimpleNamespace(system="order", release_type="server"))

    def make_target(self):
        return {"value": "10.0.0.1", "label": "app-01", "addr": "10.0.0.1",
                "port": 22, "user": "root", "auth_type": "password",
                "password": "p@ss", "key": "", "passphrase": "",
                "become": ""}

    def prepare(self):
        workdir = tempfile.mkdtemp(prefix="provision-test-")
        self.addCleanup(shutil.rmtree, workdir, True)
        inventory, aliases = provisioning.write_inventory(
            workdir, [self.make_target()])
        return workdir, inventory, aliases

    def test_inventory_keeps_secret_out_of_command(self):
        workdir, inventory, _ = self.prepare()
        with open(inventory, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("ansible_password", text)
        self.assertIn("p@ss", text)
        self.assertIn("10.0.0.1", text)

    def test_read_compare_per_host(self):
        deploy_config = self.make_config()
        workdir, inventory, aliases = self.prepare()
        with mock.patch.object(
                provisioning, "run_ansible",
                return_value='h0 | SUCCESS => {"changed": false}'), \
                mock.patch.object(provisioning, "_read_fetched",
                                  return_value="[Unit]\nDescription=y\n"):
            rows = provisioning._read_server(
                deploy_config, aliases, workdir, inventory,
                "/etc/x.service", ["p@ss"])
        self.assertEqual(rows[0]["status"], "success")
        self.assertTrue(rows[0]["changed"])
        self.assertIn("-Description=x", rows[0]["diff"])
        self.assertIn("+Description=y", rows[0]["diff"])

    def test_read_same_config_not_changed(self):
        deploy_config = self.make_config()
        workdir, inventory, aliases = self.prepare()
        with mock.patch.object(
                provisioning, "run_ansible",
                return_value='h0 | SUCCESS => {"changed": false}'), \
                mock.patch.object(provisioning, "_read_fetched",
                                  return_value=deploy_config.manage_config):
            rows = provisioning._read_server(
                deploy_config, aliases, workdir, inventory,
                "/etc/x.service", [])
        self.assertFalse(rows[0]["changed"])
        self.assertEqual(rows[0]["diff"], "")

    def test_read_missing_file_marks_failed(self):
        deploy_config = self.make_config()
        workdir, inventory, aliases = self.prepare()
        with mock.patch.object(
                provisioning, "run_ansible",
                return_value='h0 | FAILED! => {"msg": "not found"}'), \
                mock.patch.object(provisioning, "_read_fetched",
                                  return_value=None):
            rows = provisioning._read_server(
                deploy_config, aliases, workdir, inventory,
                "/etc/x.service", [])
        self.assertEqual(rows[0]["status"], "failed")
        self.assertIn("not found", rows[0]["message"])

    def test_read_scrubs_password_from_error(self):
        deploy_config = self.make_config()
        workdir, inventory, aliases = self.prepare()
        with mock.patch.object(
                provisioning, "run_ansible",
                return_value='h0 | FAILED! => {"msg": "auth p@ss failed"}'), \
                mock.patch.object(provisioning, "_read_fetched",
                                  return_value=None):
            rows = provisioning._read_server(
                deploy_config, aliases, workdir, inventory,
                "/etc/x.service", ["p@ss"])
        self.assertNotIn("p@ss", rows[0]["message"])
        self.assertIn(provisioning.MASK, rows[0]["message"])

    def test_init_writes_and_manages_service(self):
        deploy_config = self.make_config()
        workdir, inventory, aliases = self.prepare()
        outputs = ['h0 | SUCCESS => {"changed": true}',
                   'h0 | SUCCESS => {"changed": true}']
        with mock.patch.object(provisioning, "run_ansible",
                               side_effect=outputs) as runner:
            rows = provisioning._init_server(
                deploy_config, aliases, workdir, inventory,
                "/etc/systemd/system/order.service", "order", ["p@ss"])
        self.assertEqual(rows[0]["status"], "success")
        self.assertTrue(rows[0]["changed"])
        modules = [call.args[2] for call in runner.call_args_list]
        self.assertEqual(modules, ["copy", "systemd"])
        self.assertIn("name=order", runner.call_args_list[1].args[3])
        self.assertIn("enabled=yes", runner.call_args_list[1].args[3])

    def test_init_manager_failure_hints_sudo(self):
        deploy_config = self.make_config()
        workdir, inventory, aliases = self.prepare()
        outputs = ['h0 | SUCCESS => {"changed": true}',
                   'h0 | FAILED! => {"msg": "Missing sudo password"}']
        with mock.patch.object(provisioning, "run_ansible",
                               side_effect=outputs):
            rows = provisioning._init_server(
                deploy_config, aliases, workdir, inventory,
                "/etc/systemd/system/order.service", "order", [])
        self.assertEqual(rows[0]["status"], "failed")
        self.assertIn("提权", rows[0]["message"])

    def test_supervisor_init_uses_shell(self):
        deploy_config = self.make_config()
        deploy_config.manage_type = "supervisor"
        workdir, inventory, aliases = self.prepare()
        outputs = ['h0 | SUCCESS => {"changed": true}',
                   'h0 | SUCCESS => {"changed": true}']
        with mock.patch.object(provisioning, "run_ansible",
                               side_effect=outputs) as runner:
            provisioning._init_server(
                deploy_config, aliases, workdir, inventory,
                "/etc/supervisor/conf.d/order.conf", "order", [])
        self.assertEqual(runner.call_args_list[1].args[2], "shell")
        self.assertIn("supervisorctl", runner.call_args_list[1].args[3])


class ProvisionNamespaceTests(SimpleTestCase):
    """模拟集群返回值，验证命名空间和资源的实际操作顺序。"""

    def setUp(self):
        from kubernetes.client.exceptions import ApiException

        self.missing = ApiException(status=404, reason="Not Found")
        self.forbidden = ApiException(status=403, reason="Forbidden")
        self.core = mock.Mock()
        self.core.read_namespaced_service.side_effect = self.missing
        self.core.read_namespaced_config_map.side_effect = self.missing
        self.config = SimpleNamespace(kube_cluster="c1", manifest_docs=[
            {"kind": kind, "name": "demo-java",
             "yaml": f"apiVersion: v1\nkind: {kind}\nmetadata:\n"
                     "  name: demo-java\n  namespace: demo-project\n"}
            for kind in ("Service", "ConfigMap")
        ])

    def run_items(self, action="service_init"):
        with mock.patch("apps.secret.services.resolve_kube_credential",
                        return_value=({}, None)), \
                mock.patch("apps.secret.services.kube_api_client"), \
                mock.patch("kubernetes.client.CoreV1Api", return_value=self.core):
            return provisioning._kube_items(
                self.config, action, provisioning.resolve_kube_docs(self.config),
                "test")

    def test_create_missing_namespace_once_before_resources(self):
        self.core.read_namespace.side_effect = self.missing
        rows = self.run_items()
        self.assertEqual([row["status"] for row in rows], ["success", "success"])
        self.assertEqual([call[0] for call in self.core.method_calls], [
            "read_namespace", "create_namespace",
            "read_namespaced_service", "create_namespaced_service",
            "read_namespaced_config_map", "create_namespaced_config_map",
        ])
        self.core.read_namespace.assert_called_once_with(
            name="demo-project", _request_timeout=provisioning.KUBE_TIMEOUT)
        self.core.create_namespace.assert_called_once_with(
            body={"apiVersion": "v1", "kind": "Namespace",
                  "metadata": {"name": "demo-project"}},
            _request_timeout=provisioning.KUBE_TIMEOUT)
        self.assertIn("已创建命名空间 demo-project", rows[0]["log"])
        self.assertIn("创建 Service/demo-java", rows[0]["log"])
        self.assertNotIn("已创建命名空间", rows[1]["log"])

    def test_existing_namespace_is_reused(self):
        rows = self.run_items()
        self.core.read_namespace.assert_called_once()
        self.core.create_namespace.assert_not_called()
        self.assertIn("命名空间 demo-project 已存在", rows[0]["log"])
        self.assertTrue(all(row["status"] == "success" for row in rows))

    def test_concurrent_creation_rechecks_namespace(self):
        from kubernetes.client.exceptions import ApiException

        self.core.read_namespace.side_effect = [self.missing, mock.Mock()]
        self.core.create_namespace.side_effect = ApiException(status=409)
        rows = self.run_items()
        self.assertEqual(self.core.read_namespace.call_count, 2)
        self.core.create_namespace.assert_called_once()
        self.assertTrue(all(row["status"] == "success" for row in rows))

    def test_read_forbidden_does_not_create(self):
        self.core.read_namespace.side_effect = self.forbidden
        rows = self.run_items()
        self.assertEqual([c[0] for c in self.core.method_calls], ["read_namespace"])
        for row in rows:
            self.assertEqual(row["status"], "failed")
            self.assertIn("demo-project", row["message"])
            self.assertIn("403", row["message"])

    def test_create_forbidden_only_blocks_affected_namespace(self):
        self.config.manifest_docs[1]["yaml"] = (
            "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: demo-java\n")
        self.core.read_namespace.side_effect = [self.missing, mock.Mock()]
        self.core.create_namespace.side_effect = self.forbidden
        first, second = self.run_items()
        self.assertEqual(first["status"], "failed")
        self.assertIn("403", first["message"])
        self.core.read_namespaced_service.assert_not_called()
        self.assertEqual(second["status"], "success")
        self.assertEqual(self.core.create_namespaced_config_map.call_args.kwargs[
            "namespace"], "default")

    def test_terminating_namespace_blocks_resources(self):
        self.core.read_namespace.return_value.status.phase = "Terminating"
        rows = self.run_items()
        self.assertIn("正在删除", rows[0]["message"])
        self.assertEqual([c[0] for c in self.core.method_calls], ["read_namespace"])

    def test_compare_and_writeback_do_not_touch_namespaces(self):
        for action in ("config_compare", "config_writeback"):
            with self.subTest(action=action):
                self.run_items(action)
                self.core.read_namespace.assert_not_called()
                self.core.create_namespace.assert_not_called()


class ProvisionKubeExecutorTests(SimpleTestCase):
    """kube 目标：live 对象规范化、比对与回写内容。"""

    class FakeApiClient:
        def sanitize_for_serialization(self, obj):
            return obj

    def make_config(self, yaml_text):
        return SimpleNamespace(
            manage_config="", manage_type="systemd", kube_cluster="c1",
            manifest_docs=[{"kind": "Deployment", "name": "order",
                            "yaml": yaml_text}])

    def make_doc(self):
        return ("apiVersion: apps/v1\nkind: Deployment\nmetadata:\n"
                "  name: order\n  labels:\n    app: order\nspec:\n"
                "  replicas: 1\n")

    def make_live(self):
        return {
            "apiVersion": "apps/v1", "kind": "Deployment",
            "metadata": {"name": "order", "namespace": "default",
                         "labels": {"app": "order"}, "uid": "u",
                         "resourceVersion": "9",
                         "creationTimestamp": None},
            "spec": {
                "replicas": 1, "progressDeadlineSeconds": 600,
                "template": {"metadata": {"creationTimestamp": None},
                             "spec": {
                                 "containers": [{"name": "order",
                                                 "image": "x"}],
                                 "restartPolicy": "Always"}}},
            "status": {"readyReplicas": 1},
        }

    def test_compare_ignores_cluster_defaults(self):
        deploy_config = self.make_config(self.make_doc())
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live",
                               return_value=self.make_live()):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_compare")
        self.assertEqual(row["status"], "success")
        self.assertFalse(row["changed"])
        self.assertEqual(row["diff"], "")

    def test_compare_reports_replica_change(self):
        deploy_config = self.make_config(self.make_doc())
        live = self.make_live()
        live["spec"]["replicas"] = 2
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live", return_value=live):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_compare")
        self.assertTrue(row["changed"])
        self.assertIn("replicas", row["diff"])

    def test_compare_missing_resource(self):
        deploy_config = self.make_config(self.make_doc())
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live",
                               return_value=None):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_compare")
        self.assertEqual(row["status"], "failed")
        self.assertIn("不存在", row["message"])

    def test_writeback_ignores_key_order_only(self):
        """平台与集群内容一致、只是键顺序不同：不算变更，也不出 diff。"""
        deploy_config = self.make_config(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n"
            "  name: order\n  namespace: default\n  labels:\n"
            "    app: order\n    system: order\nspec:\n"
            "  replicas: 1\n  selector:\n    matchLabels:\n"
            "      app: order\n")
        live = {
            "kind": "Deployment", "apiVersion": "apps/v1",
            "spec": {"selector": {"matchLabels": {"app": "order"}},
                     "replicas": 1},
            "metadata": {"labels": {"system": "order", "app": "order"},
                         "namespace": "default", "name": "order"},
        }
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live", return_value=live):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_writeback")
        self.assertFalse(row["changed"], row["diff"])
        self.assertEqual(row["diff"], "")

    def test_writeback_detects_real_change_across_order(self):
        """只有真实差异（replicas）时给出 diff，且 diff 里不含纯顺序噪声。"""
        deploy_config = self.make_config(
            "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n"
            "  name: order\n  namespace: default\n  labels:\n"
            "    app: order\nspec:\n  replicas: 1\n")
        live = {
            "kind": "Deployment", "apiVersion": "apps/v1",
            "spec": {"replicas": 2},
            "metadata": {"labels": {"app": "order"},
                         "namespace": "default", "name": "order"},
        }
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live", return_value=live):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_writeback")
        self.assertTrue(row["changed"])
        added = [line for line in row["diff"].splitlines()
                 if line.startswith("+") and not line.startswith("+++")]
        removed = [line for line in row["diff"].splitlines()
                   if line.startswith("-") and not line.startswith("---")]
        self.assertEqual(added, ["+  replicas: 2"])
        self.assertEqual(removed, ["-  replicas: 1"])

    def test_writeback_uses_full_live_object(self):
        deploy_config = self.make_config(self.make_doc())
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live",
                               return_value=self.make_live()):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_writeback")
        self.assertTrue(row["changed"])
        self.assertIn("progressDeadlineSeconds", row["writeback_yaml"])
        self.assertNotIn("uid", row["writeback_yaml"])
        self.assertNotIn("status:", row["writeback_yaml"])

    def test_compare_masks_secret_values(self):
        deploy_config = self.make_config(
            "apiVersion: v1\nkind: Secret\nmetadata:\n  name: s\n"
            "data:\n  password: b2xk\n")
        deploy_config.manifest_docs[0]["kind"] = "Secret"
        deploy_config.manifest_docs[0]["name"] = "s"
        live = {"apiVersion": "v1", "kind": "Secret",
                "metadata": {"name": "s", "namespace": "default"},
                "data": {"password": "bmV3"}, "type": "Opaque"}
        target = {"kind": "Secret", "name": "s", "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live", return_value=live):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_compare")
        self.assertTrue(row["changed"])
        self.assertNotIn("bmV3", row["actual"])
        self.assertIn(provisioning.MASK, row["actual"])
        self.assertIn("打码", row["message"])

    def test_missing_cluster_credential_marks_all_failed(self):
        deploy_config = self.make_config(self.make_doc())
        docs = [{"kind": "Deployment", "name": "order",
                 "namespace": "default"}]
        with mock.patch(
                "apps.secret.services.resolve_kube_credential",
                return_value=(None, "缺少集群凭证")):
            rows = provisioning._kube_items(
                deploy_config, "config_compare", docs, "test")
        self.assertEqual(rows[0]["status"], "failed")
        self.assertIn("缺少集群凭证", rows[0]["message"])

    def test_compare_secret_string_data_matches_live_base64(self):
        """stringData 是只写字段：按 base64 归并到 data 后比对。"""
        deploy_config = self.make_config(
            "apiVersion: v1\nkind: Secret\nmetadata:\n  name: s\n"
            "stringData:\n  password: plain\n")
        deploy_config.manifest_docs[0]["kind"] = "Secret"
        deploy_config.manifest_docs[0]["name"] = "s"
        live = {"apiVersion": "v1", "kind": "Secret",
                "metadata": {"name": "s", "namespace": "default"},
                "data": {"password": "cGxhaW4="}, "type": "Opaque"}
        target = {"kind": "Secret", "name": "s", "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live", return_value=live):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_compare")
        self.assertEqual(row["status"], "success")
        self.assertFalse(row["changed"], row["diff"])

    def test_compare_secret_empty_string_data_not_changed(self):
        """默认模板的 stringData: {} 不应被判为差异。"""
        deploy_config = self.make_config(
            "apiVersion: v1\nkind: Secret\nmetadata:\n  name: s\n"
            "type: Opaque\nstringData: {}\n")
        deploy_config.manifest_docs[0]["kind"] = "Secret"
        deploy_config.manifest_docs[0]["name"] = "s"
        live = {"apiVersion": "v1", "kind": "Secret",
                "metadata": {"name": "s", "namespace": "default"},
                "type": "Opaque"}
        target = {"kind": "Secret", "name": "s", "namespace": "default"}
        with mock.patch.object(provisioning, "_read_live", return_value=live):
            row = provisioning._read_kube(
                deploy_config, target, self.FakeApiClient(),
                "config_compare")
        self.assertFalse(row["changed"], row["diff"])

    class FakeApi:
        def __init__(self):
            self.created = None
            self.replaced = None

        def create_namespaced_deployment(self, namespace, body, **kwargs):
            self.created = (namespace, body, kwargs)

        def replace_namespaced_deployment(self, name, namespace, body,
                                          **kwargs):
            self.replaced = (name, namespace, body, kwargs)

    def test_init_skips_replace_when_unchanged(self):
        """已存在且内容一致：不再无脑 replace，动作幂等。"""
        deploy_config = self.make_config(self.make_doc())
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        api = self.FakeApi()
        with mock.patch.object(provisioning, "_kube_api",
                               return_value=(api, "deployment")), \
                mock.patch.object(provisioning, "_read_live",
                                  return_value=self.make_live()):
            row = provisioning._init_kube(deploy_config, target, object())
        self.assertEqual(row["status"], "success")
        self.assertFalse(row["changed"])
        self.assertIsNone(api.replaced)
        self.assertIn("未做变更", row["log"])

    def test_init_creates_when_missing(self):
        deploy_config = self.make_config(self.make_doc())
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        api = self.FakeApi()
        with mock.patch.object(provisioning, "_kube_api",
                               return_value=(api, "deployment")), \
                mock.patch.object(provisioning, "_read_live",
                                  return_value=None):
            row = provisioning._init_kube(deploy_config, target, object())
        self.assertEqual(row["status"], "success")
        self.assertTrue(row["changed"])
        self.assertIn("创建", row["log"])
        self.assertIsNotNone(api.created)
        self.assertEqual(api.created[0], "default")

    def test_init_replaces_with_resource_version(self):
        deploy_config = self.make_config(self.make_doc())
        live = self.make_live()
        live["spec"]["replicas"] = 3
        target = {"kind": "Deployment", "name": "order",
                  "namespace": "default"}
        api = self.FakeApi()
        with mock.patch.object(provisioning, "_kube_api",
                               return_value=(api, "deployment")), \
                mock.patch.object(provisioning, "_read_live",
                                  return_value=live):
            row = provisioning._init_kube(deploy_config, target, object())
        self.assertEqual(row["status"], "success")
        self.assertTrue(row["changed"])
        self.assertIn("已更新", row["log"])
        self.assertIsNotNone(api.replaced)
        self.assertEqual(
            api.replaced[2]["metadata"]["resourceVersion"], "9")

    def test_init_rejects_ingress_without_rules(self):
        """空 rules 的 Ingress 在 K8s 必被拒：提前给出可读原因。"""
        deploy_config = self.make_config(
            "apiVersion: networking.k8s.io/v1\nkind: Ingress\n"
            "metadata:\n  name: web\nspec:\n  rules: []\n")
        deploy_config.manifest_docs[0]["kind"] = "Ingress"
        deploy_config.manifest_docs[0]["name"] = "web"
        target = {"kind": "Ingress", "name": "web",
                  "namespace": "default"}
        api = self.FakeApi()
        with mock.patch.object(provisioning, "_kube_api",
                               return_value=(api, "ingress")), \
                mock.patch.object(provisioning, "_read_live",
                                  return_value=None):
            with self.assertRaises(provisioning.ProvisionError) as ctx:
                provisioning._init_kube(deploy_config, target, object())
        self.assertIn("域名规则", str(ctx.exception))
        self.assertIsNone(api.created)

    def test_kube_error_includes_api_message(self):
        from kubernetes.client.exceptions import ApiException

        exc = ApiException(
            status=422, reason="Unprocessable Entity",
            http_resp=None)
        exc.body = ('{"kind":"Status","message":"Ingress is invalid: '
                    'either defaultBackend or rules must be specified"}')
        message = provisioning._kube_error(exc)
        self.assertIn("422", message)
        self.assertIn("either defaultBackend", message)


class ProvisionExecuteTests(SimpleTestCase):
    """执行编排：回写落库、参数校验与结果结构。"""

    def make_config(self, **overrides):
        config = SimpleNamespace(
            id=1, manage_type="systemd", manage_config="old\n",
            kube_cluster="", origin="cn", env="test", manifest_docs=[],
            app=SimpleNamespace(id=1, name="shop/order/server",
                                system="order", project="shop",
                                release_type="server"))
        config.__dict__.update(overrides)
        config.save = mock.Mock()
        return config

    def test_writeback_saves_first_successful_host(self):
        deploy_config = self.make_config()
        target = {"resource": "vm", "value": "10.0.0.1", "label": "app-01"}
        rows = [{"target": "10.0.0.1", "target_label": "app-01",
                 "status": "success", "changed": True, "expected": "old\n",
                 "actual": "new\n", "diff": "x", "message": "", "log": ""}]
        with mock.patch.object(provisioning, "resolve_server_targets",
                               return_value=[target]), \
                mock.patch.object(provisioning, "_server_items",
                                  return_value=rows):
            result = provisioning.execute(
                deploy_config, "config_writeback")
        self.assertTrue(result["saved"])
        self.assertEqual(deploy_config.manage_config, "new\n")
        deploy_config.save.assert_called_once()
        self.assertEqual(result["summary"],
                         {"total": 1, "success": 1, "failed": 0,
                          "changed": 1})
        self.assertIn("已回写", result["message"])

    def test_writeback_same_content_not_saved(self):
        deploy_config = self.make_config(manage_config="new\n")
        target = {"resource": "vm", "value": "10.0.0.1", "label": "app-01"}
        rows = [{"target": "10.0.0.1", "target_label": "app-01",
                 "status": "success", "changed": False, "expected": "new\n",
                 "actual": "new\n", "diff": "", "message": "", "log": ""}]
        with mock.patch.object(provisioning, "resolve_server_targets",
                               return_value=[target]), \
                mock.patch.object(provisioning, "_server_items",
                                  return_value=rows):
            result = provisioning.execute(
                deploy_config, "config_writeback")
        self.assertFalse(result["saved"])
        deploy_config.save.assert_not_called()
        self.assertIn("无需回写", result["message"])

    def test_invalid_action_rejected(self):
        deploy_config = self.make_config()
        with self.assertRaises(provisioning.ProvisionError):
            provisioning.execute(deploy_config, "unknown")

    def test_invalid_config_path_rejected(self):
        deploy_config = self.make_config()
        with mock.patch.object(provisioning, "resolve_server_targets",
                               return_value=[{"resource": "vm",
                                              "value": "10.0.0.1"}]):
            with self.assertRaises(provisioning.ProvisionError):
                provisioning.execute(deploy_config, "config_compare",
                                     config_path="relative/path")

    def test_missing_secret_key_returns_friendly_error(self):
        """未配置 SECRET_ENCRYPTION_KEY 时返回可读错误而不是 500。"""
        from django.core.exceptions import ImproperlyConfigured

        deploy_config = self.make_config()
        target = {"resource": "vm", "value": "10.0.0.1", "label": "app-01"}
        with mock.patch.object(provisioning, "resolve_server_targets",
                               return_value=[target]), \
                mock.patch(
                    "apps.secret.services.resolve_host_credential",
                    side_effect=ImproperlyConfigured("未配置主密钥")):
            with self.assertRaises(provisioning.ProvisionError) as ctx:
                provisioning.execute(deploy_config, "config_compare")
        self.assertIn("未配置主密钥", str(ctx.exception))

    def test_kube_writeback_skips_unchanged_rows(self):
        """语义一致（只是键顺序不同）时不再改写库里的资源文档。"""
        original = "kind: Deployment\napiVersion: apps/v1\n"
        deploy_config = self.make_config(
            id=3, manifest_docs=[{"kind": "Deployment", "name": "order",
                                  "yaml": original}],
            app=SimpleNamespace(id=3, name="shop/order/kube",
                                system="order", project="shop",
                                release_type="kube"))
        docs = [{"kind": "Deployment", "name": "order",
                 "namespace": "default"}]
        rows = [{"target": "Deployment/order",
                 "target_label": "Deployment/order", "status": "success",
                 "changed": False, "expected": original,
                 "actual": original, "diff": "", "message": "", "log": "",
                 "writeback_yaml": "apiVersion: apps/v1\nkind: Deployment\n"}]
        with mock.patch.object(provisioning, "resolve_kube_docs",
                               return_value=docs), \
                mock.patch.object(provisioning, "_kube_items",
                                  return_value=rows):
            result = provisioning.execute(
                deploy_config, "config_writeback")
        self.assertFalse(result["saved"])
        self.assertEqual(deploy_config.manifest_docs[0]["yaml"], original)
        deploy_config.save.assert_not_called()

    def test_kube_writeback_persists_manifest_docs(self):
        deploy_config = self.make_config(
            id=2, manifest_docs=[{"kind": "Deployment", "name": "order",
                                  "yaml": "old"}],
            app=SimpleNamespace(id=2, name="shop/order/kube",
                                system="order", project="shop",
                                release_type="kube"))
        docs = [{"kind": "Deployment", "name": "order",
                 "namespace": "default"}]
        rows = [{"target": "Deployment/order",
                 "target_label": "Deployment/order", "status": "success",
                 "changed": True, "expected": "old", "actual": "new",
                 "diff": "", "message": "", "log": "",
                 "writeback_yaml": "apiVersion: apps/v1\nkind: Deployment\n"}]
        with mock.patch.object(provisioning, "resolve_kube_docs",
                               return_value=docs), \
                mock.patch.object(provisioning, "_kube_items",
                                  return_value=rows):
            result = provisioning.execute(
                deploy_config, "config_writeback")
        self.assertTrue(result["saved"])
        self.assertEqual(deploy_config.manifest_docs[0]["yaml"],
                         "apiVersion: apps/v1\nkind: Deployment\n")
        self.assertNotIn("writeback_yaml", result["results"][0])


class ProvisionApiTests(APITestCase):
    """应用配置初始化入口：上下文、权限与执行结果。"""

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_superuser(
            username="admin", password="admin123", nickname="管理员")
        cls.user = User.objects.create_user(
            username="user", password="user123", nickname="普通用户")
        cls.app = AppConfig.objects.create(
            name="shop/order/server", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="server", dev_language="java")
        cls.deploy_config = AppDeployConfig.objects.create(
            app=cls.app, origin="cn-north-4", env="test",
            manage_type="systemd",
            manage_config="[Unit]\nDescription=x\n")

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def test_context_returns_server_defaults(self):
        targets = [{"resource": "vm", "value": "10.0.0.1",
                    "label": "app-01"}]
        with mock.patch.object(provisioning, "resolve_server_targets",
                               return_value=targets):
            resp = self.client.get(
                f"/api/cicd/deploy-configs/{self.deploy_config.id}"
                "/provision-context/")
        self.assertEqual(resp.data["code"], 0, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["release_type"], "server")
        self.assertEqual(data["service_name"], "order")
        self.assertEqual(data["config_path"],
                         "/etc/systemd/system/order.service")
        self.assertTrue(data["has_config"])
        self.assertEqual(data["targets"], targets)

    def test_context_returns_kube_docs(self):
        app = AppConfig.objects.create(
            name="shop/order/kube", project="shop", system="order",
            git_url="https://git.example.com/shop/order.git",
            release_type="kube", dev_language="java")
        deploy_config = AppDeployConfig.objects.create(
            app=app, origin="cn-north-4", env="test", kube_cluster="c1",
            manifest_docs=[{
                "kind": "Deployment", "name": "order",
                "yaml": ("apiVersion: apps/v1\nkind: Deployment\n"
                         "metadata:\n  name: order\n  namespace: shop\n")}])
        resp = self.client.get(
            f"/api/cicd/deploy-configs/{deploy_config.id}"
            "/provision-context/")
        self.assertEqual(resp.data["code"], 0, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["release_type"], "kube")
        self.assertEqual(data["docs"], [{"kind": "Deployment",
                                         "name": "order",
                                         "namespace": "shop"}])

    def test_provision_requires_admin(self):
        self.client.force_authenticate(self.user)
        resp = self.client.post(
            f"/api/cicd/deploy-configs/{self.deploy_config.id}/provision/",
            {"action": "config_compare"}, format="json")
        self.assertEqual(resp.status_code, 403, resp.data)

    def test_provision_invalid_action_returns_400(self):
        resp = self.client.post(
            f"/api/cicd/deploy-configs/{self.deploy_config.id}/provision/",
            {"action": "unknown"}, format="json")
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn("action", resp.data["message"])

    def test_provision_compare_returns_results(self):
        target = {"resource": "vm", "value": "10.0.0.1", "label": "app-01"}
        rows = [{"target": "10.0.0.1", "target_label": "app-01",
                 "status": "success", "changed": True, "expected": "a",
                 "actual": "b", "diff": "-a\n+b", "message": "", "log": ""}]
        with mock.patch.object(provisioning, "resolve_server_targets",
                               return_value=[target]), \
                mock.patch.object(provisioning, "_server_items",
                                  return_value=rows):
            resp = self.client.post(
                f"/api/cicd/deploy-configs/{self.deploy_config.id}"
                "/provision/",
                {"action": "config_compare", "hosts": [target]},
                format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        data = resp.data["data"]
        self.assertEqual(data["action"], "config_compare")
        self.assertEqual(data["results"][0]["target"], "10.0.0.1")
        self.assertEqual(data["summary"],
                         {"total": 1, "success": 1, "failed": 0,
                          "changed": 1})

    def test_provision_writeback_updates_manage_config(self):
        target = {"resource": "vm", "value": "10.0.0.1", "label": "app-01"}
        rows = [{"target": "10.0.0.1", "target_label": "app-01",
                 "status": "success", "changed": True, "expected": "old",
                 "actual": "[Unit]\nDescription=online\n", "diff": "x",
                 "message": "", "log": ""}]
        with mock.patch.object(provisioning, "resolve_server_targets",
                               return_value=[target]), \
                mock.patch.object(provisioning, "_server_items",
                                  return_value=rows):
            resp = self.client.post(
                f"/api/cicd/deploy-configs/{self.deploy_config.id}"
                "/provision/",
                {"action": "config_writeback"}, format="json")
        self.assertEqual(resp.data["code"], 0, resp.data)
        self.assertTrue(resp.data["data"]["saved"])
        self.deploy_config.refresh_from_db()
        self.assertEqual(self.deploy_config.manage_config,
                         "[Unit]\nDescription=online\n")

    def test_provision_remembers_service_settings(self):
        """显式覆盖的服务名/路径落库；等于推导值时不落库。"""
        target = {"resource": "vm", "value": "10.0.0.1", "label": "app-01"}
        rows = [{"target": "10.0.0.1", "target_label": "app-01",
                 "status": "success", "changed": False, "expected": "a",
                 "actual": "a", "diff": "", "message": "", "log": ""}]

        def run(config_path):
            with mock.patch.object(provisioning, "resolve_server_targets",
                                   return_value=[target]), \
                    mock.patch.object(provisioning, "_server_items",
                                      return_value=rows):
                return self.client.post(
                    f"/api/cicd/deploy-configs/{self.deploy_config.id}"
                    "/provision/",
                    {"action": "config_compare",
                     "service_name": "shop-order",
                     "config_path": config_path},
                    format="json")

        resp = run("/etc/systemd/system/shop-order.service")
        self.assertEqual(resp.data["code"], 0, resp.data)
        self.deploy_config.refresh_from_db()
        self.assertEqual(self.deploy_config.service_name, "shop-order")
        # 与推导值一致，保持空值以便管理方式/系统名变化后重新推导
        self.assertEqual(self.deploy_config.config_path, "")

        resp = run("/opt/conf/shop-order.service")
        self.assertEqual(resp.data["code"], 0, resp.data)
        self.deploy_config.refresh_from_db()
        self.assertEqual(self.deploy_config.config_path,
                         "/opt/conf/shop-order.service")
        with mock.patch.object(provisioning, "resolve_server_targets",
                               return_value=[target]):
            resp = self.client.get(
                f"/api/cicd/deploy-configs/{self.deploy_config.id}"
                "/provision-context/")
        self.assertEqual(resp.data["data"]["service_name"], "shop-order")
        self.assertEqual(resp.data["data"]["config_path"],
                         "/opt/conf/shop-order.service")

    def test_switch_manage_type_clears_saved_settings(self):
        """切换 systemd/supervisor 时清空已保存的路径，避免沿用旧推导值。"""
        AppDeployConfig.objects.filter(pk=self.deploy_config.pk).update(
            service_name="shop-order", config_path="/opt/x.service")
        resp = self.client.patch(
            f"/api/cicd/deploy-configs/{self.deploy_config.id}/",
            {"manage_type": "supervisor"}, format="json")
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data["manage_type"], "supervisor")
        self.deploy_config.refresh_from_db()
        self.assertEqual(self.deploy_config.manage_type, "supervisor")
        self.assertEqual(self.deploy_config.service_name, "")
        self.assertEqual(self.deploy_config.config_path, "")


class GitCredentialConfigTests(APITestCase):
    def setUp(self):
        from apps.secret.models import Secret

        self.admin = User.objects.create_superuser(
            username="git-admin", password="admin123", nickname="管理员")
        self.client.force_authenticate(self.admin)
        self.password_secret = Secret.objects.create(
            name="git-password", secret_type="account_password",
            username="git-user", value="encrypted")

    def payload(self, **overrides):
        data = {
            "name": "git",
            "provider": "gitlab",
            "base_url": "https://gitlab.example.com",
            "auth_type": "password",
            "username": "stale-user",
            "credential": f"secret://{self.password_secret.id}",
        }
        data.update(overrides)
        return data

    def test_secret_reference_output_hides_credential(self):
        resp = self.client.post(
            "/api/cicd/git-configs/", self.payload(), format="json")
        self.assertEqual(resp.status_code, 201, resp.data)
        data = resp.data
        self.assertNotIn("credential", data)
        self.assertEqual(data["credential_secret_id"], self.password_secret.id)
        self.assertTrue(data["has_credential"])

    def test_password_reference_supplies_username(self):
        serializer = GitConfigSerializer(data=self.payload(username=""))
        self.assertTrue(serializer.is_valid(), serializer.errors)

    def test_secret_type_must_match_auth_type(self):
        serializer = GitConfigSerializer(
            data=self.payload(auth_type="token", username=""))
        self.assertFalse(serializer.is_valid())
        self.assertIn("credential", serializer.errors)

    def test_password_reference_requires_secret_username(self):
        from apps.secret.models import Secret

        secret = Secret.objects.create(
            name="password-without-user", secret_type="password",
            username="", value="encrypted")
        serializer = GitConfigSerializer(data=self.payload(
            username="", credential=f"secret://{secret.id}"))
        self.assertFalse(serializer.is_valid())
        self.assertIn("credential", serializer.errors)

    def test_git_auth_uses_current_secret_username(self):
        config = GitConfig.objects.create(**self.payload())
        git_url = "https://gitlab.example.com/team/repo.git"
        with mock.patch(
                "apps.secret.services.resolve_value",
                return_value="p@ss") as resolve, mock.patch(
                    "subprocess.run") as run:
            run.return_value = SimpleNamespace(
                returncode=0, stdout="", stderr="")
            list_git_refs(git_url)
            first_url = run.call_args.args[0][-1]
            self.assertEqual(
                first_url,
                "https://git-user:p%40ss@gitlab.example.com/team/repo.git")

            self.password_secret.username = "new-user"
            self.password_secret.save()
            list_git_refs(git_url)
            second_url = run.call_args.args[0][-1]
            self.assertEqual(
                second_url,
                "https://new-user:p%40ss@gitlab.example.com/team/repo.git")
            self.assertEqual(resolve.call_count, 2)
            resolve.assert_called_with(
                f"secret://{self.password_secret.id}",
                source=f"cicd:git:{config.id}")
