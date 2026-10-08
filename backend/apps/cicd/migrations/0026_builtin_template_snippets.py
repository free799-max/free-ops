"""内置模板片段：app_labels / container_resources。

应用模板的对象类配置（container/deployment/service_yaml/ingress）写成
Jinja/YAML 模板文本时用 {% include "app_labels" %} 引用，渲染时共享
上下文变量，对应 Helm _helpers.tpl 的复用思想。
"""

from django.db import migrations

SNIPPETS = [
    {
        "name": "app_labels",
        "description": "标准 labels 块：app/system/project，用于资源的 metadata",
        "body": """labels:
  app: "{{ APP_NAME }}"
  system: "{{ SYSTEM }}"
  project: "{{ PROJECT }}"
""",
    },
    {
        "name": "container_resources",
        "description": "容器 resources 块：limits/requests，可用 CPU_LIMIT 等"
                       "参数覆盖默认值",
        "body": """resources:
  limits:
    cpu: "{{ CPU_LIMIT | default('500m') }}"
    memory: "{{ MEMORY_LIMIT | default('512Mi') }}"
  requests:
    cpu: "{{ CPU_REQUEST | default('100m') }}"
    memory: "{{ MEMORY_REQUEST | default('128Mi') }}"
""",
    },
]


def add_builtin_snippets(apps, schema_editor):
    AppTemplateSnippet = apps.get_model("cicd", "AppTemplateSnippet")
    for item in SNIPPETS:
        AppTemplateSnippet.objects.get_or_create(
            name=item["name"],
            defaults={**item, "is_builtin": True},
        )


def remove_builtin_snippets(apps, schema_editor):
    AppTemplateSnippet = apps.get_model("cicd", "AppTemplateSnippet")
    AppTemplateSnippet.objects.filter(
        is_builtin=True, name__in=[s["name"] for s in SNIPPETS]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0025_apptemplatesnippet"),
    ]

    operations = [
        migrations.RunPython(add_builtin_snippets, remove_builtin_snippets),
    ]
