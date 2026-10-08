"""合并 build_script 到 build_command（构建命令：一条命令或多行脚本）。

数据合并规则：build_script 非空时以它为准（脚本内容更完整），否则保留
build_command；AppTemplate 的 server_config/kube_config 同理。
"""
from django.db import migrations, models


def merge_build_fields(apps, schema_editor):
    AppDeployConfig = apps.get_model("cicd", "AppDeployConfig")
    for cfg in AppDeployConfig.objects.exclude(build_script=""):
        cfg.build_command = cfg.build_script
        cfg.save(update_fields=["build_command"])

    AppTemplate = apps.get_model("cicd", "AppTemplate")
    for tpl in AppTemplate.objects.all():
        changed = False
        for attr in ("server_config", "kube_config"):
            config = getattr(tpl, attr) or {}
            if "build_script" not in config:
                continue
            script = config.pop("build_script") or ""
            if script:
                config["build_command"] = script
            setattr(tpl, attr, config)
            changed = True
        if changed:
            tpl.save(update_fields=["server_config", "kube_config"])


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0016_cmdbresourcemapping_label_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="appdeployconfig",
            name="build_command",
            field=models.TextField(
                blank=True, default="", verbose_name="构建命令",
                help_text="可以是一条命令，也可以是多行 Shell 脚本"),
        ),
        migrations.RunPython(merge_build_fields,
                             reverse_code=migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="appdeployconfig",
            name="build_script",
        ),
    ]
