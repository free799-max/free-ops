"""预置工单分类与演示流程「通用两级审批」。"""

from django.db import migrations

CATEGORIES = [
    ("server", "服务器申请", "ri:server-line", 1),
    ("permission", "权限申请", "ri:key-line", 2),
    ("change", "变更发布", "ri:swap-box-line", 3),
    ("incident", "故障处理", "ri:alarm-warning-line", 4),
]

DEMO_PROCESS_NAME = "通用两级审批"

FORM_FIELDS = [
    {"key": "reason", "label": "申请事由", "type": "textarea",
     "required": True, "options": []},
    {"key": "window", "label": "变更窗口", "type": "text",
     "required": False, "options": []},
]


def build_structure(assignee_ids):
    return {
        "nodes": [
            {"id": "start", "type": "start", "position": {"x": 0, "y": 120},
             "data": {"label": "发起申请"}},
            {"id": "leader", "type": "approval",
             "position": {"x": 220, "y": 120},
             "data": {"label": "直属主管审批", "assigneeType": "user",
                      "assignees": assignee_ids}},
            {"id": "ops", "type": "approval", "position": {"x": 440, "y": 120},
             "data": {"label": "运维负责人审批", "assigneeType": "user",
                      "assignees": assignee_ids}},
            {"id": "end", "type": "end", "position": {"x": 660, "y": 120},
             "data": {"label": "结束"}},
        ],
        "edges": [
            {"id": "e1", "source": "start", "target": "leader"},
            {"id": "e2", "source": "leader", "target": "ops"},
            {"id": "e3", "source": "ops", "target": "end"},
        ],
    }


def seed_builtin_data(apps, schema_editor):
    TicketCategory = apps.get_model("ticket", "TicketCategory")
    TicketProcess = apps.get_model("ticket", "TicketProcess")
    User = apps.get_model("users", "User")

    categories = {}
    for code, name, icon, order in CATEGORIES:
        obj, _ = TicketCategory.objects.get_or_create(
            code=code, defaults={"name": name, "icon": icon, "order": order})
        categories[code] = obj

    superuser = User.objects.filter(is_superuser=True, is_active=True) \
        .order_by("id").first()
    assignee_ids = [superuser.id] if superuser else []
    TicketProcess.objects.get_or_create(
        name=DEMO_PROCESS_NAME,
        defaults={
            "category": categories["change"],
            "description": "演示流程：直属主管审批 → 运维负责人审批",
            "form_fields": FORM_FIELDS,
            "structure": build_structure(assignee_ids),
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ("ticket", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(seed_builtin_data,
                             reverse_code=migrations.RunPython.noop),
    ]
