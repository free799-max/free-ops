"""预置内置应用模板：前端构建部署。"""

from django.db import migrations

DEMO_GRAPH = {
    "nodes": [
        {
            "id": "tpl_1",
            "type": "pipelineNode",
            "position": {"x": 60, "y": 200},
            "data": {
                "label": "代码拉取",
                "nodeType": "git-checkout",
                "script": "git checkout ${BRANCH}",
                "timeout": 600,
                "retries": 0,
                "onFailure": "abort",
            },
        },
        {
            "id": "tpl_2",
            "type": "pipelineNode",
            "position": {"x": 290, "y": 200},
            "data": {
                "label": "依赖安装",
                "nodeType": "install-deps",
                "script": "pnpm install --frozen-lockfile",
                "timeout": 600,
                "retries": 0,
                "onFailure": "abort",
            },
        },
        {
            "id": "tpl_3",
            "type": "pipelineNode",
            "position": {"x": 520, "y": 200},
            "data": {
                "label": "单元测试",
                "nodeType": "unit-test",
                "script": "pnpm test",
                "timeout": 600,
                "retries": 0,
                "onFailure": "abort",
            },
        },
        {
            "id": "tpl_4",
            "type": "pipelineNode",
            "position": {"x": 750, "y": 200},
            "data": {
                "label": "构建打包",
                "nodeType": "build",
                "script": "pnpm build",
                "timeout": 600,
                "retries": 0,
                "onFailure": "abort",
            },
        },
        {
            "id": "tpl_5",
            "type": "pipelineNode",
            "position": {"x": 980, "y": 200},
            "data": {
                "label": "部署发布",
                "nodeType": "deploy",
                "script": "kubectl rollout restart deploy/${APP}",
                "timeout": 600,
                "retries": 0,
                "onFailure": "abort",
            },
        },
    ],
    "edges": [
        {"id": "tpl_e1", "source": "tpl_1", "target": "tpl_2", "animated": True},
        {"id": "tpl_e2", "source": "tpl_2", "target": "tpl_3", "animated": True},
        {"id": "tpl_e3", "source": "tpl_3", "target": "tpl_4", "animated": True},
        {"id": "tpl_e4", "source": "tpl_4", "target": "tpl_5", "animated": True},
    ],
}


def seed_builtin_templates(apps, schema_editor):
    PipelineTemplate = apps.get_model("cicd", "PipelineTemplate")
    PipelineTemplate.objects.get_or_create(
        name="前端构建部署",
        is_builtin=True,
        defaults={
            "category": "前端",
            "description": "拉取代码 → 依赖安装 → 单测 → 构建 → 部署",
            "graph": DEMO_GRAPH,
        },
    )


def remove_builtin_templates(apps, schema_editor):
    PipelineTemplate = apps.get_model("cicd", "PipelineTemplate")
    PipelineTemplate.objects.filter(name="前端构建部署", is_builtin=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("cicd", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_builtin_templates, remove_builtin_templates),
    ]
