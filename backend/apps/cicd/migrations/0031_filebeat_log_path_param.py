"""内置 filebeat-sidecar 容器模板：挂载路径参数化（APP_LOG_PATH）。

旧种子模板硬编码 mountPath: /var/log/app，业务容器卷关联只能跟随
该固定路径；改为 {{ APP_LOG_PATH | default('/var/log/app', true) }}，
应用模板在「参数定义」中声明 APP_LOG_PATH 即可调整挂载目录，
业务容器自动挂载到渲染后的同一路径。
只更新模板文本仍是旧种子内容的内置记录，用户自行改过的不动。
"""

from django.db import migrations

OLD_TEMPLATE = """\
- name: filebeat
  image: docker.elastic.co/beats/filebeat:8.14.3
  volumeMounts:
    - name: app-logs
      mountPath: /var/log/app
"""

NEW_TEMPLATE = """\
- name: filebeat
  image: docker.elastic.co/beats/filebeat:8.14.3
  volumeMounts:
    - name: app-logs
      mountPath: {{ APP_LOG_PATH | default('/var/log/app', true) }}
"""

OLD_DESCRIPTION = "边车容器：Filebeat 日志收集（按需调整镜像、卷挂载与配置）"
NEW_DESCRIPTION = ("边车容器：Filebeat 日志收集（挂载路径用参数 "
                   "APP_LOG_PATH 控制，默认 /var/log/app；按需调整"
                   "镜像与配置）")


def parametrize_filebeat_mount(apps, schema_editor):
    AppContainerTemplate = apps.get_model("cicd", "AppContainerTemplate")
    tpl = AppContainerTemplate.objects.filter(
        name="filebeat-sidecar", is_builtin=True,
        template=OLD_TEMPLATE).first()
    if tpl is None:
        return
    tpl.template = NEW_TEMPLATE
    tpl.description = NEW_DESCRIPTION
    tpl.save(update_fields=["template", "description", "updated_at"])


def restore_filebeat_mount(apps, schema_editor):
    AppContainerTemplate = apps.get_model("cicd", "AppContainerTemplate")
    tpl = AppContainerTemplate.objects.filter(
        name="filebeat-sidecar", is_builtin=True,
        template=NEW_TEMPLATE).first()
    if tpl is None:
        return
    tpl.template = OLD_TEMPLATE
    tpl.description = OLD_DESCRIPTION
    tpl.save(update_fields=["template", "description", "updated_at"])


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0030_apptemplate_env_apptemplate_origin"),
    ]

    operations = [
        migrations.RunPython(parametrize_filebeat_mount,
                             restore_filebeat_mount),
    ]
