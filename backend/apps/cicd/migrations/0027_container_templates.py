"""容器发布重构：资源组合渲染 + 容器模板。

1. 新建 AppContainerTemplate（容器模板）并预置 2 个内置种子；
2. AppDeployConfig 增加 manifest_yaml（资源清单产物），旧
   container/deployment/service_yaml/ingress 四个 JSON 字段非空的
   翻译为 multi-doc YAML 存入后删列；
3. AppTemplate.kube_config 旧资源键与历史残留键翻译为
   resources（{enabled, template}）+ containers 新结构；
4. 5 个内置语言模板写入新结构：deployment/service 默认启用
   （template 空=用内置默认模板），其余资源关闭。
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

from apps.cicd.default_manifests import RESOURCE_KIND_ORDER
from apps.cicd.legacy_translate import (
    deploy_config_to_manifest,
    translate_kube_config,
)

CONTAINER_TEMPLATES = [
    {
        "name": "wait-db-init",
        "category": "init",
        "description": "初始化容器：等待数据库就绪（需提供 "
                       "DB_HOST/DB_PORT 参数）",
        "template": """\
- name: wait-db
  image: busybox:1.36
  command:
    - sh
    - -c
    - until nc -z ${DB_HOST} ${DB_PORT}; do echo "waiting for db"; sleep 2; done
""",
    },
    {
        "name": "filebeat-sidecar",
        "category": "sidecar",
        "description": "边车容器：Filebeat 日志收集（挂载路径用参数 "
                       "APP_LOG_PATH 控制，默认 /var/log/app；按需调整"
                       "镜像与配置）",
        "template": """\
- name: filebeat
  image: docker.elastic.co/beats/filebeat:8.14.3
  volumeMounts:
    - name: app-logs
      mountPath: {{ APP_LOG_PATH | default('/var/log/app', true) }}
""",
    },
]

BUILTIN_TEMPLATE_NAMES = [
    "Java 应用模板", "Node 应用模板", "Python 应用模板",
    "Go 应用模板", "Rust 应用模板",
]


def seed_container_templates(apps, schema_editor):
    """预置内置容器模板（幂等）。"""
    AppContainerTemplate = apps.get_model("cicd", "AppContainerTemplate")
    for item in CONTAINER_TEMPLATES:
        AppContainerTemplate.objects.get_or_create(
            name=item["name"],
            defaults={**item, "is_builtin": True},
        )


def remove_container_templates(apps, schema_editor):
    AppContainerTemplate = apps.get_model("cicd", "AppContainerTemplate")
    AppContainerTemplate.objects.filter(
        is_builtin=True,
        name__in=[t["name"] for t in CONTAINER_TEMPLATES]).delete()


def translate_app_templates(apps, schema_editor):
    """全部应用模板 kube_config 翻译为新结构。"""
    AppTemplate = apps.get_model("cicd", "AppTemplate")
    for tpl in AppTemplate.objects.all():
        tpl.kube_config = translate_kube_config(tpl.kube_config)
        tpl.save(update_fields=["kube_config", "updated_at"])


def migrate_deploy_configs(apps, schema_editor):
    """旧 AppDeployConfig 的 4 个 JSON 字段 → manifest_yaml。"""
    AppDeployConfig = apps.get_model("cicd", "AppDeployConfig")
    for cfg in AppDeployConfig.objects.all():
        manifest = deploy_config_to_manifest(
            cfg.container, cfg.deployment, cfg.service_yaml, cfg.ingress)
        if manifest:
            cfg.manifest_yaml = manifest
            cfg.save(update_fields=["manifest_yaml", "updated_at"])


def update_builtin_templates(apps, schema_editor):
    """内置语言模板：deployment/service 默认启用，其余资源关闭。

    template 一律置空（= 用内置默认模板），containers 置空列表。
    """
    AppTemplate = apps.get_model("cicd", "AppTemplate")
    for name in BUILTIN_TEMPLATE_NAMES:
        tpl = AppTemplate.objects.filter(
            name=name, is_builtin=True).first()
        if tpl is None:
            continue
        cfg = tpl.kube_config or {}
        cfg["resources"] = {
            kind: {"enabled": kind in ("deployment", "service"),
                   "template": ""}
            for kind in RESOURCE_KIND_ORDER
        }
        cfg["containers"] = []
        tpl.kube_config = cfg
        tpl.save(update_fields=["kube_config", "updated_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0026_builtin_template_snippets"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AppContainerTemplate",
            fields=[
                ("id", models.BigAutoField(
                    auto_created=True, primary_key=True, serialize=False,
                    verbose_name="ID")),
                ("name", models.CharField(
                    help_text="字母/下划线开头，可含数字、中划线",
                    max_length=64, unique=True, verbose_name="模板名称")),
                ("category", models.CharField(
                    choices=[("init", "初始化容器"),
                             ("sidecar", "边车容器")],
                    default="sidecar", max_length=16, verbose_name="类型")),
                ("description", models.CharField(
                    blank=True, default="", max_length=255,
                    verbose_name="描述")),
                ("template", models.TextField(
                    help_text="Jinja YAML 文本，一个容器 spec 列表项；可引用"
                              "渲染上下文变量（{{ VAR }}/${VAR}、"
                              "CFG/IMAGE 等）",
                    verbose_name="容器模板")),
                ("is_builtin", models.BooleanField(
                    default=False, verbose_name="内置")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(
                    blank=True, null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name="app_container_templates",
                    to=settings.AUTH_USER_MODEL, verbose_name="创建人")),
            ],
            options={
                "ordering": ["category", "name"],
            },
        ),
        migrations.AddField(
            model_name="appdeployconfig",
            name="manifest_yaml",
            field=models.TextField(
                blank=True, default="",
                help_text="按应用模板渲染出的 K8s 资源清单"
                          "（multi-doc YAML）；允许手工修改，重新渲染会覆盖",
                verbose_name="资源清单"),
        ),
        migrations.RunPython(seed_container_templates,
                             remove_container_templates),
        migrations.RunPython(translate_app_templates,
                             migrations.RunPython.noop),
        migrations.RunPython(migrate_deploy_configs,
                             migrations.RunPython.noop),
        migrations.RunPython(update_builtin_templates,
                             migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="appdeployconfig",
            name="container",
        ),
        migrations.RemoveField(
            model_name="appdeployconfig",
            name="deployment",
        ),
        migrations.RemoveField(
            model_name="appdeployconfig",
            name="service_yaml",
        ),
        migrations.RemoveField(
            model_name="appdeployconfig",
            name="ingress",
        ),
        migrations.AlterField(
            model_name="apptemplate",
            name="kube_config",
            field=models.JSONField(
                default=dict,
                help_text="标量键对齐 AppDeployConfig：image_registry/"
                          "base_image/kube_cluster/replicas/ports/"
                          "build_command/dockerfile；resources 为 6 种 "
                          "K8s 资源的 {enabled, template} 开关组合，"
                          "containers 为附加容器模板名列表",
                verbose_name="容器发布配置"),
        ),
    ]
