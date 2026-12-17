"""初始化工单演示数据：表单、流程、工单类型、运维支持组与示例工单。"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.ticket.models import Ticket, TicketType
from apps.ticket.services import create_ticket
from apps.users.models import Role
from apps.workflow.models import FormDefinition, UserGroup, UserGroupMember, WorkflowDefinition
from apps.workflow.schema import validate_form_schema
from apps.workflow.services import publish_definition

User = get_user_model()


FORMS = [
    {
        "code": "ticket_incident_form",
        "name": "故障报修表单",
        "description": "故障类工单的详细信息",
        "schema": {
            "fields": [
                {
                    "key": "impact_scope",
                    "type": "select",
                    "label": "影响范围",
                    "required": True,
                    "options": [
                        {"label": "单机", "value": "single"},
                        {"label": "多实例", "value": "multi"},
                        {"label": "全站", "value": "all"},
                    ],
                },
                {
                    "key": "symptom",
                    "type": "textarea",
                    "label": "故障现象",
                    "required": True,
                    "placeholder": "请描述故障现象、报错信息等",
                },
                {"key": "expected_time", "type": "datetime", "label": "期望恢复时间"},
                {"key": "contact", "type": "input", "label": "联系电话"},
            ]
        },
    },
    {
        "code": "ticket_change_form",
        "name": "变更申请表单",
        "description": "变更类工单的详细信息",
        "schema": {
            "fields": [
                {
                    "key": "change_content",
                    "type": "textarea",
                    "label": "变更内容",
                    "required": True,
                    "placeholder": "请描述本次变更的具体操作",
                },
                {"key": "change_window", "type": "datetime", "label": "变更窗口"},
                {
                    "key": "risk_level",
                    "type": "radio",
                    "label": "风险等级",
                    "required": True,
                    "options": [
                        {"label": "低", "value": "low"},
                        {"label": "中", "value": "medium"},
                        {"label": "高", "value": "high"},
                    ],
                },
                {"key": "rollback_plan", "type": "textarea", "label": "回滚方案"},
            ]
        },
    },
    {
        "code": "ticket_access_form",
        "name": "权限申请表单",
        "description": "权限类工单的详细信息",
        "schema": {
            "fields": [
                {"key": "system_name", "type": "input", "label": "申请系统", "required": True},
                {
                    "key": "permission_type",
                    "type": "select",
                    "label": "权限类型",
                    "required": True,
                    "options": [
                        {"label": "只读", "value": "read"},
                        {"label": "读写", "value": "write"},
                        {"label": "管理员", "value": "admin"},
                    ],
                },
                {"key": "duration", "type": "date", "label": "使用期限"},
                {"key": "reason", "type": "textarea", "label": "申请理由", "required": True},
            ]
        },
    },
    {
        "code": "ticket_service_form",
        "name": "服务请求表单",
        "description": "服务请求类工单的详细信息",
        "schema": {
            "fields": [
                {
                    "key": "request_content",
                    "type": "textarea",
                    "label": "请求内容",
                    "required": True,
                    "placeholder": "请描述需要协助的事项",
                },
                {"key": "expected_date", "type": "date", "label": "期望完成日期"},
            ]
        },
    },
]


class Command(BaseCommand):
    help = "初始化工单演示数据（表单、流程、工单类型、用户组和示例工单）"

    @transaction.atomic
    def handle(self, *args, **options):
        admin = (
            User.objects.filter(is_superuser=True, is_active=True).order_by("id").first()
            or User.objects.filter(is_active=True).order_by("id").first()
        )
        if admin is None:
            self.stderr.write("没有可用用户，跳过工单演示数据初始化")
            return

        forms = {}
        for item in FORMS:
            schema = validate_form_schema(item["schema"])
            form, _ = FormDefinition.objects.update_or_create(
                code=item["code"],
                defaults={
                    "name": item["name"],
                    "description": item["description"],
                    "schema": schema,
                    "is_active": True,
                },
            )
            forms[item["code"]] = form

        group, _ = UserGroup.objects.get_or_create(
            code="ops_support",
            defaults={"name": "运维支持组", "description": "负责审批与处理运维工单"},
        )
        members = list(
            User.objects.filter(is_active=True)
            .filter(is_superuser=True)
            .values_list("id", flat=True)
        )
        try:
            ops_role = Role.objects.get(code="ops")
            members += list(
                User.objects.filter(is_active=True, roles=ops_role).values_list(
                    "id", flat=True
                )
            )
        except Role.DoesNotExist:
            pass
        if not members:
            members = [admin.id]
        members = list(dict.fromkeys(members))
        for uid in members:
            UserGroupMember.objects.get_or_create(
                group=group,
                user_id=uid,
                defaults={"is_leader": uid == admin.id},
            )

        group_param = {"group_ids": [group.id]}
        workflows = [
            {
                "key": "ticket_incident",
                "name": "故障处理流程",
                "description": "故障工单提交后由运维支持组审批，通过后进入处理并抄送运维组",
                "form": forms["ticket_incident_form"],
                "flow_model": {
                    "nodes": [
                        {"id": "start", "type": "start", "name": "发起人", "next": "approve_ops"},
                        {
                            "id": "approve_ops",
                            "type": "approval",
                            "name": "运维审批",
                            "approval_mode": "any",
                            "candidate": {"strategy": "USER_GROUP", "param": group_param},
                            "form_permissions": {"*": "read"},
                            "reject_policy": "terminate",
                            "next": "cc_ops",
                        },
                        {
                            "id": "cc_ops",
                            "type": "cc",
                            "name": "抄送运维组",
                            "candidate": {"strategy": "USER_GROUP", "param": group_param},
                            "next": "end",
                        },
                        {"id": "end", "type": "end", "name": "结束"},
                    ]
                },
            },
            {
                "key": "ticket_change",
                "name": "变更审批流程",
                "description": "变更工单由运维支持组审批，高风险变更需管理员复核",
                "form": forms["ticket_change_form"],
                "flow_model": {
                    "nodes": [
                        {"id": "start", "type": "start", "name": "发起人", "next": "approve_ops"},
                        {
                            "id": "approve_ops",
                            "type": "approval",
                            "name": "变更审批",
                            "approval_mode": "any",
                            "candidate": {"strategy": "USER_GROUP", "param": group_param},
                            "form_permissions": {
                                "*": "read",
                                "rollback_plan": "edit",
                            },
                            "reject_policy": "terminate",
                            "next": "risk_gateway",
                        },
                        {
                            "id": "risk_gateway",
                            "type": "condition",
                            "name": "风险评估",
                            "branches": [
                                {
                                    "id": "branch_high",
                                    "name": "高风险",
                                    "when": {
                                        "field": "risk_level",
                                        "op": "eq",
                                        "value": "high",
                                    },
                                    "next": "approve_admin",
                                },
                                {
                                    "id": "branch_default",
                                    "name": "其他情况",
                                    "default": True,
                                    "next": "end",
                                },
                            ],
                        },
                        {
                            "id": "approve_admin",
                            "type": "approval",
                            "name": "管理员复核",
                            "approval_mode": "any",
                            "candidate": {
                                "strategy": "USER",
                                "param": {"user_ids": [admin.id]},
                            },
                            "form_permissions": {"*": "read"},
                            "reject_policy": "terminate",
                            "next": "end",
                        },
                        {"id": "end", "type": "end", "name": "结束"},
                    ]
                },
            },
            {
                "key": "ticket_access",
                "name": "权限申请审批流程",
                "description": "权限申请由运维支持组审批",
                "form": forms["ticket_access_form"],
                "flow_model": {
                    "nodes": [
                        {"id": "start", "type": "start", "name": "发起人", "next": "approve_ops"},
                        {
                            "id": "approve_ops",
                            "type": "approval",
                            "name": "权限审批",
                            "approval_mode": "any",
                            "candidate": {"strategy": "USER_GROUP", "param": group_param},
                            "form_permissions": {"*": "read"},
                            "reject_policy": "terminate",
                            "next": "end",
                        },
                        {"id": "end", "type": "end", "name": "结束"},
                    ]
                },
            },
            {
                "key": "ticket_service",
                "name": "服务请求处理流程",
                "description": "服务请求由运维支持组受理",
                "form": forms["ticket_service_form"],
                "flow_model": {
                    "nodes": [
                        {"id": "start", "type": "start", "name": "发起人", "next": "approve_ops"},
                        {
                            "id": "approve_ops",
                            "type": "approval",
                            "name": "服务受理",
                            "approval_mode": "any",
                            "candidate": {"strategy": "USER_GROUP", "param": group_param},
                            "form_permissions": {"*": "read"},
                            "reject_policy": "terminate",
                            "next": "end",
                        },
                        {"id": "end", "type": "end", "name": "结束"},
                    ]
                },
            },
        ]

        definitions = {}
        for item in workflows:
            definition = (
                WorkflowDefinition.objects.filter(key=item["key"], status="published")
                .order_by("-version")
                .first()
            )
            if definition is None:
                max_version = (
                    WorkflowDefinition.objects.filter(key=item["key"])
                    .order_by("-version")
                    .values_list("version", flat=True)
                    .first()
                    or 0
                )
                definition = WorkflowDefinition.objects.create(
                    key=item["key"],
                    name=item["name"],
                    description=item["description"],
                    version=max_version + 1,
                    status="draft",
                    form=item["form"],
                    flow_model=item["flow_model"],
                    created_by=admin,
                    updated_by=admin,
                )
                definition = publish_definition(definition, admin)
            definitions[item["key"]] = definition

        ticket_types = [
            {
                "code": "incident",
                "name": "故障报修",
                "category": "incident",
                "description": "系统、服务或网络故障的报修与处理",
                "workflow": "ticket_incident",
                "form": "ticket_incident_form",
                "default_priority": "high",
                "sort": 1,
            },
            {
                "code": "change_request",
                "name": "变更申请",
                "category": "change",
                "description": "线上环境变更、配置调整等申请",
                "workflow": "ticket_change",
                "form": "ticket_change_form",
                "default_priority": "medium",
                "sort": 2,
            },
            {
                "code": "access_request",
                "name": "权限申请",
                "category": "access",
                "description": "系统账号、资源权限的申请与开通",
                "workflow": "ticket_access",
                "form": "ticket_access_form",
                "default_priority": "medium",
                "sort": 3,
            },
            {
                "code": "service_request",
                "name": "服务请求",
                "category": "service_request",
                "description": "日常运维协助、咨询等服务请求",
                "workflow": "ticket_service",
                "form": "ticket_service_form",
                "default_priority": "low",
                "sort": 4,
            },
        ]
        created_types = {}
        for item in ticket_types:
            ticket_type, _ = TicketType.objects.update_or_create(
                code=item["code"],
                defaults={
                    "name": item["name"],
                    "category": item["category"],
                    "description": item["description"],
                    "workflow_definition": definitions[item["workflow"]],
                    "form": forms[item["form"]],
                    "default_priority": item["default_priority"],
                    "handler_role_codes": ["ops"],
                    "is_active": True,
                    "sort": item["sort"],
                },
            )
            created_types[item["code"]] = ticket_type

        reporter = None
        try:
            ops_role = Role.objects.get(code="ops")
            reporter = (
                User.objects.filter(is_active=True, roles=ops_role)
                .exclude(pk=admin.pk)
                .order_by("id")
                .first()
            )
        except Role.DoesNotExist:
            pass
        self._seed_demo_tickets(admin, reporter or admin, created_types)

        self.stdout.write("演示数据初始化完成：")
        self.stdout.write(f"  表单 {len(forms)} 个，流程 {len(definitions)} 个，工单类型 {len(created_types)} 个")
        self.stdout.write(f"  运维支持组：{group.name}（成员 {len(members)} 人）")

    def _seed_demo_tickets(self, admin, reporter, ticket_types):
        if Ticket.objects.exists() or reporter is None:
            return
        try:
            incident = create_ticket(
                reporter,
                {
                    "type_id": ticket_types["incident"].id,
                    "title": "生产环境订单服务响应缓慢",
                    "description": "订单服务接口 P99 超过 3 秒，影响下单。",
                    "priority": "high",
                    "form_data": {
                        "impact_scope": "all",
                        "symptom": "订单服务接口响应缓慢，大量超时",
                        "contact": "13800000000",
                    },
                },
                source="web",
                reporter=reporter,
            )
            if incident.workflow_instance_id:
                from apps.workflow.engine import approve_task
                from apps.workflow.models import WorkflowTask

                first_task = (
                    WorkflowTask.objects.filter(
                        instance_id=incident.workflow_instance_id, status="pending"
                    )
                    .order_by("id")
                    .first()
                )
                if first_task:
                    try:
                        approve_task(first_task.id, admin, comment="故障已确认，安排处理")
                    except Exception:  # noqa: BLE001
                        pass
            create_ticket(
                reporter,
                {
                    "type_id": ticket_types["change_request"].id,
                    "title": "升级订单服务数据库连接池配置",
                    "description": "调整最大连接数与空闲超时时间。",
                    "priority": "medium",
                    "form_data": {
                        "change_content": "将订单服务数据库连接池最大连接数由 50 调整为 100",
                        "risk_level": "medium",
                        "rollback_plan": "改回 50 并重启服务",
                    },
                },
                source="web",
                reporter=reporter,
            )
        except Exception as exc:  # noqa: BLE001
            self.stderr.write(f"创建示例工单失败：{exc}")
