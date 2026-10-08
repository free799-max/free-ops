"""清理模板 manage_config 注释中的 ${VAR} 写法。

前端保存校验会把 ${VAR} 当作未定义参数拦截；注释改写为 ${...}
（占位符正则要求首字符为字母或下划线，... 不会被命中）。
"""

from django.db import migrations

OLD = "支持 ${VAR} 占位符"
NEW = "支持 ${...} 占位符"


def fix_manage_config_comment(apps, schema_editor):
    AppTemplate = apps.get_model("cicd", "AppTemplate")
    for tpl in AppTemplate.objects.all():
        cfg = tpl.server_config or {}
        manage_config = cfg.get("manage_config") or ""
        if OLD in manage_config:
            cfg["manage_config"] = manage_config.replace(OLD, NEW)
            tpl.server_config = cfg
            tpl.save(update_fields=["server_config"])


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0022_update_builtin_app_templates"),
    ]

    operations = [
        migrations.RunPython(fix_manage_config_comment,
                             migrations.RunPython.noop),
    ]
