"""Java 内置模板：基础镜像 / 镜像仓库 / K8s 集群改为自定义参数。

kube_config 的 base_image / image_registry / kube_cluster 改为 ${VAR}
引用，参数定义追加 BASE_IMAGE / IMAGE_REGISTRY / KUBE_CLUSTER
（scope=kube，仅容器发布时填写）。BASE_IMAGE 默认值沿用原固定值
eclipse-temurin:17-jre，行为不变。
"""

from django.db import migrations

NEW_VARIABLES = [
    {
        "name": "BASE_IMAGE",
        "type": "string",
        "label": "基础镜像",
        "choices": [],
        "default": "eclipse-temurin:17-jre",
        "required": False,
        "description": "容器构建的基础镜像（Dockerfile FROM）",
        "scope": "kube",
    },
    {
        "name": "IMAGE_REGISTRY",
        "type": "string",
        "label": "镜像仓库",
        "choices": [],
        "default": "",
        "required": False,
        "description": "镜像推送的仓库地址，如 registry.example.com",
        "scope": "kube",
    },
    {
        "name": "KUBE_CLUSTER",
        "type": "string",
        "label": "K8s 集群",
        "choices": [],
        "default": "",
        "required": False,
        "description": "部署目标 Kubernetes 集群",
        "scope": "kube",
    },
]

REFS = {
    "base_image": "${BASE_IMAGE}",
    "image_registry": "${IMAGE_REGISTRY}",
    "kube_cluster": "${KUBE_CLUSTER}",
}


def add_java_kube_variables(apps, schema_editor):
    AppTemplate = apps.get_model("cicd", "AppTemplate")
    tpl = AppTemplate.objects.filter(
        is_builtin=True, name="Java 应用模板").first()
    if tpl is None:
        return
    existing = {v.get("name") for v in tpl.variables or []}
    tpl.variables = (tpl.variables or []) + [
        v for v in NEW_VARIABLES if v["name"] not in existing
    ]
    cfg = tpl.kube_config or {}
    cfg.update(REFS)
    tpl.kube_config = cfg
    tpl.save(update_fields=["variables", "kube_config"])


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0023_fix_manage_config_var_comment"),
    ]

    operations = [
        migrations.RunPython(add_java_kube_variables,
                             migrations.RunPython.noop),
    ]
