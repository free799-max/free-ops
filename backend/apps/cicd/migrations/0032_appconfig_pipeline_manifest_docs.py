"""应用配置重构：关联流水线 + 资源清单按资源存储。

1. AppConfig 删除 template/template_params（存量模板绑定直接丢弃，
   发布配置一律由「从模板创建」产生），新增 pipeline（关联流水线，
   仅绑定展示）；
2. AppDeployConfig 的 manifest_yaml（multi-doc YAML 文本）拆分为
   manifest_docs（[{kind, name, yaml}]），每个资源独立展示与编辑。
"""

import django.db.models.deletion
import yaml
from django.db import migrations, models


def manifest_yaml_to_docs(text):
    """multi-doc YAML 文本 → [{kind, name, yaml}]；空文本返回 []。"""
    docs = []
    for chunk in (text or "").split("\n---\n"):
        lines = [
            line for line in chunk.splitlines()
            if not line.startswith("# ---") and line.strip() != "---"
        ]
        body = "\n".join(lines).strip("\n")
        if not body.strip():
            continue
        try:
            data = yaml.safe_load(body)
        except yaml.YAMLError:
            data = None
        kind = data.get("kind", "") if isinstance(data, dict) else ""
        name = ""
        if isinstance(data, dict) and isinstance(data.get("metadata"), dict):
            name = data["metadata"].get("name", "") or ""
        docs.append({"kind": kind, "name": name, "yaml": body + "\n"})
    return docs


def docs_to_manifest_yaml(docs):
    """[{kind, name, yaml}] → multi-doc YAML 文本（反向迁移用）。"""
    chunks = []
    for doc in docs or []:
        body = (doc.get("yaml") or "").strip("\n")
        if not body:
            continue
        chunks.append(f"# --- {doc.get('kind') or 'Unknown'}\n{body}\n")
    return "---\n".join(chunks)


def forwards(apps, schema_editor):
    AppDeployConfig = apps.get_model("cicd", "AppDeployConfig")
    for cfg in AppDeployConfig.objects.exclude(manifest_yaml=""):
        cfg.manifest_docs = manifest_yaml_to_docs(cfg.manifest_yaml)
        cfg.save(update_fields=["manifest_docs"])


def backwards(apps, schema_editor):
    AppDeployConfig = apps.get_model("cicd", "AppDeployConfig")
    for cfg in AppDeployConfig.objects.all():
        docs = cfg.manifest_docs or []
        if docs:
            cfg.manifest_yaml = docs_to_manifest_yaml(docs)
            cfg.save(update_fields=["manifest_yaml"])


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0031_filebeat_log_path_param"),
    ]

    operations = [
        migrations.AddField(
            model_name="appdeployconfig",
            name="manifest_docs",
            field=models.JSONField(
                default=list,
                help_text="按应用模板渲染出的 K8s 资源文档列表 "
                          "[{kind, name, yaml}]；每个资源独立展示与编辑，"
                          "重新渲染会覆盖",
                verbose_name="资源清单"),
        ),
        migrations.RunPython(forwards, backwards),
        migrations.RemoveField(
            model_name="appdeployconfig",
            name="manifest_yaml",
        ),
        migrations.RemoveField(
            model_name="appconfig",
            name="template",
        ),
        migrations.RemoveField(
            model_name="appconfig",
            name="template_params",
        ),
        migrations.AddField(
            model_name="appconfig",
            name="pipeline",
            field=models.ForeignKey(
                blank=True, null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="app_configs", to="cicd.pipeline",
                verbose_name="关联流水线"),
        ),
    ]
