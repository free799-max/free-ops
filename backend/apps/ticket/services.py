"""工单业务服务：创建、生命周期、SLA、分派、评论与告警接入。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.notify.models import NotifyChannel
from apps.workflow.engine import (
    WorkflowError,
    cancel_instance,
    enqueue_notify,
    start_process,
)
from apps.workflow.models import ProcessInstance, UserGroup
from apps.workflow.permissions import is_config_admin
from apps.workflow.schema import evaluate_condition, validate_form_data

from .models import (
    PRIORITY_ORDER,
    BusinessCalendar,
    SLAPolicy,
    Ticket,
    TicketAsset,
    TicketAssignmentRule,
    TicketAttachment,
    TicketComment,
    TicketCounter,
    TicketLink,
    TicketNotification,
    TicketTimeline,
    TicketType,
)
from .permissions import can_handle_ticket, visible_tickets_qs

User = get_user_model()

PREFIX_MAP = {
    "incident": "INC",
    "problem": "PRB",
    "change": "CHG",
    "release": "REL",
    "service_request": "REQ",
    "access": "ACC",
    "other": "GEN",
}


class TicketError(ValueError):
    pass


def display_name(user) -> str:
    if not user:
        return ""
    return getattr(user, "nickname", "") or getattr(user, "username", "") or str(user)


def create_ticket_notifications(
    users,
    title: str,
    content: str,
    *,
    type: str = "info",
    ticket: Ticket | None = None,
    task_id: int | None = None,
) -> list[TicketNotification]:
    user_ids = []
    for item in users or []:
        uid = getattr(item, "id", item)
        try:
            uid = int(uid)
        except (TypeError, ValueError):
            continue
        if uid and uid not in user_ids:
            user_ids.append(uid)
    if not user_ids:
        return []
    valid_ids = list(
        User.objects.filter(id__in=user_ids, is_active=True).values_list("id", flat=True)
    )
    return TicketNotification.objects.bulk_create(
        [
            TicketNotification(
                user_id=uid,
                ticket=ticket,
                task_id=task_id,
                type=type,
                title=title[:200],
                content=content,
            )
            for uid in valid_ids
        ]
    )


def record_timeline(
    ticket: Ticket,
    event_type: str,
    summary: str,
    *,
    actor=None,
    detail: dict | None = None,
) -> TicketTimeline:
    return TicketTimeline.objects.create(
        ticket=ticket,
        actor=actor if getattr(actor, "pk", None) else None,
        event_type=event_type,
        summary=summary[:255],
        detail=detail or {},
    )


def enqueue_ticket_notify(
    ticket: Ticket,
    title: str,
    content: str,
    *,
    extra_channel_ids: list[int] | None = None,
) -> None:
    channel_ids = list(
        ticket.type.notify_channels.filter(enabled=True).values_list("id", flat=True)
    )
    if extra_channel_ids:
        channel_ids.extend(int(cid) for cid in extra_channel_ids)
    channel_ids = list(dict.fromkeys(channel_ids))
    if not channel_ids:
        return
    enqueue_notify(
        channel_ids=channel_ids,
        title=title,
        content=content,
        source="ticket",
        aggregate_type="ticket",
        aggregate_id=ticket.id,
    )


def get_ticket_form_schema(ticket_type: TicketType) -> dict:
    workflow = ticket_type.workflow_definition
    if workflow is not None:
        schema = workflow.form_schema_snapshot or {}
        if not schema.get("fields") and workflow.form_id:
            schema = workflow.form.schema or {}
        if schema:
            return schema
    if ticket_type.form_id:
        return ticket_type.form.schema or {"fields": []}
    return {"fields": []}


def get_definition_form_schema(definition) -> dict:
    schema = definition.form_schema_snapshot or {}
    if not schema.get("fields") and definition.form_id:
        schema = definition.form.schema or {}
    return schema or {"fields": []}


def generate_ticket_no(category: str) -> str:
    prefix = PREFIX_MAP.get(category, "GEN")
    today = timezone.localdate()
    counter = (
        TicketCounter.objects.select_for_update()
        .filter(prefix=prefix, date=today)
        .first()
    )
    if counter is None:
        counter = TicketCounter.objects.create(prefix=prefix, date=today, value=1)
    else:
        counter.value += 1
        counter.save(update_fields=["value"])
    return f"{prefix}-{today:%Y%m%d}-{counter.value:04d}"


def _parse_hhmm(value: str) -> int:
    parts = str(value).split(":")
    return int(parts[0]) * 60 + int(parts[1] if len(parts) > 1 else 0)


def add_working_minutes(
    start: datetime, minutes: float, calendar: BusinessCalendar | None
) -> datetime:
    if minutes is None:
        return None  # type: ignore[return-value]
    if calendar is None:
        return start + timedelta(minutes=float(minutes))
    tz = ZoneInfo(calendar.timezone or settings.TIME_ZONE)
    workdays = set(calendar.workdays) if calendar.workdays else set(range(7))
    raw_hours = calendar.work_hours or [["09:00", "18:00"]]
    intervals = []
    for item in raw_hours:
        if isinstance(item, (list, tuple)) and len(item) == 2:
            a, b = _parse_hhmm(item[0]), _parse_hhmm(item[1])
            if b > a:
                intervals.append((a, b))
    if not intervals:
        intervals = [(9 * 60, 18 * 60)]
    intervals.sort()
    holidays = set(str(day) for day in (calendar.holidays or []))
    remaining = float(minutes)
    cursor = start.astimezone(tz)
    original_tz = start.tzinfo
    for _ in range(366 * 5):
        if cursor.weekday() in workdays and cursor.strftime("%Y-%m-%d") not in holidays:
            day_start = cursor.replace(hour=0, minute=0, second=0, microsecond=0)
            progressed = False
            for start_min, end_min in intervals:
                interval_start = day_start + timedelta(minutes=start_min)
                interval_end = day_start + timedelta(minutes=end_min)
                if cursor >= interval_end:
                    continue
                cur = max(cursor, interval_start)
                available = (interval_end - cur).total_seconds() / 60.0
                if available <= 0:
                    continue
                if remaining <= available:
                    result = cur + timedelta(minutes=remaining)
                    return result.astimezone(original_tz) if original_tz else result
                remaining -= available
                cursor = interval_end
                progressed = True
            if not progressed:
                pass
        next_day = (cursor + timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        cursor = next_day
    return start + timedelta(minutes=float(minutes))


def _rule_minutes(rules: dict | None, priority: str) -> float | None:
    if not isinstance(rules, dict):
        return None
    value = rules.get(priority)
    if value is None:
        value = rules.get("default")
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def apply_sla_deadlines(ticket: Ticket, now: datetime | None = None) -> None:
    policy = ticket.sla_policy or ticket.type.sla_policy
    ticket.sla_policy = policy
    if policy is None:
        ticket.response_due_at = None
        ticket.resolve_due_at = None
        return
    now = now or timezone.now()
    calendar = policy.calendar if policy.enabled else None
    response_minutes = _rule_minutes(policy.response_rules, ticket.priority)
    resolve_minutes = _rule_minutes(policy.resolve_rules, ticket.priority)
    ticket.response_due_at = (
        add_working_minutes(now, response_minutes, calendar)
        if response_minutes is not None
        else None
    )
    ticket.resolve_due_at = (
        add_working_minutes(now, resolve_minutes, calendar)
        if resolve_minutes is not None
        else None
    )


def _assignment_context(ticket: Ticket) -> dict:
    context = {
        "priority": ticket.priority,
        "type_code": ticket.type.code,
        "category": ticket.type.category,
        "title": ticket.title,
        "description": ticket.description,
        "project_id": ticket.project_id,
    }
    context.update(ticket.form_data or {})
    return context


def apply_assignment_config(ticket: Ticket) -> bool:
    config = ticket.type.assignment_config or {}
    changed = False
    group_id = config.get("assignee_group_id")
    assignee_id = config.get("assignee_id")
    if group_id:
        group = UserGroup.objects.filter(pk=group_id, enabled=True).first()
        if group and ticket.assignee_group_id != group.id:
            ticket.assignee_group = group
            changed = True
    if assignee_id:
        user = User.objects.filter(pk=assignee_id, is_active=True).first()
        if user and ticket.assignee_id != user.id:
            ticket.assignee = user
            changed = True
    return changed


def apply_assignment_rules(ticket: Ticket) -> bool:
    context = _assignment_context(ticket)
    for rule in TicketAssignmentRule.objects.filter(enabled=True).order_by("sort", "id"):
        matched = True if not rule.conditions else evaluate_condition(rule.conditions, context)
        if not matched:
            continue
        changed = False
        if rule.assignee_id and ticket.assignee_id != rule.assignee_id:
            ticket.assignee = rule.assignee
            changed = True
        if rule.assignee_group_id and ticket.assignee_group_id != rule.assignee_group_id:
            ticket.assignee_group = rule.assignee_group
            changed = True
        if changed:
            return True
    return False


def auto_assign_ticket(ticket: Ticket) -> bool:
    if ticket.assignee_id or ticket.assignee_group_id:
        return False
    return apply_assignment_config(ticket) or apply_assignment_rules(ticket)


def _attach_assets(ticket: Ticket, asset_ids: list | None) -> None:
    if not asset_ids:
        return
    from apps.cmdb.models import AssetInstance

    ids = []
    for item in asset_ids:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            continue
    if not ids:
        return
    existing = list(
        AssetInstance.objects.filter(id__in=ids).values_list("id", flat=True)
    )
    for asset_id in existing:
        TicketAsset.objects.get_or_create(
            ticket=ticket, asset_id=asset_id, relation="affected"
        )


def _add_watchers(ticket: Ticket, user_ids: list | None) -> None:
    if not user_ids:
        return
    ids = []
    for item in user_ids:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            continue
    if ids:
        ticket.watchers.add(*User.objects.filter(id__in=ids, is_active=True))


@transaction.atomic
def create_ticket(
    user,
    data: dict,
    *,
    source: str = "web",
    source_key: str = "",
    source_payload: dict | None = None,
    reporter=None,
    skip_workflow: bool = False,
) -> Ticket:
    type_id = data.get("type_id") or data.get("type")
    ticket_type = TicketType.objects.filter(pk=type_id, is_active=True).first()
    if ticket_type is None:
        raise TicketError("工单类型不存在或已停用")
    title = str(data.get("title") or "").strip()
    if not title:
        raise TicketError("工单标题不能为空")
    priority = data.get("priority") or ticket_type.default_priority
    if priority not in PRIORITY_ORDER:
        raise TicketError("优先级不合法")
    form_data = data.get("form_data") or {}
    schema = get_ticket_form_schema(ticket_type)
    try:
        cleaned = validate_form_data(schema, form_data, partial=False)
    except ValueError as exc:
        raise TicketError(str(exc))

    project = None
    project_id = data.get("project_id")
    if project_id:
        from apps.cmdb.models import AssetInstance

        project = AssetInstance.objects.filter(pk=project_id).first()
        if project is None:
            raise TicketError("关联项目不存在")
    alert = None
    alert_id = data.get("alert_id")
    if alert_id:
        from apps.monitor.models import MonitorAlert

        alert = MonitorAlert.objects.filter(pk=alert_id).first()

    workflow_definition = ticket_type.workflow_definition
    if workflow_definition is not None and workflow_definition.status != "published":
        if not skip_workflow:
            raise TicketError("工单类型绑定的流程定义未发布")
        workflow_definition = None
    if skip_workflow:
        workflow_definition = None

    ticket_no = generate_ticket_no(ticket_type.category)
    initial_status = "pending_approval" if workflow_definition else "open"
    real_reporter = reporter if reporter is not None else user
    if real_reporter is not None and not getattr(real_reporter, "pk", None):
        real_reporter = None
    ticket = Ticket.objects.create(
        ticket_no=ticket_no,
        type=ticket_type,
        title=title[:255],
        description=str(data.get("description") or ""),
        status=initial_status,
        priority=priority,
        impact=str(data.get("impact") or ""),
        urgency=str(data.get("urgency") or ""),
        source=source,
        source_key=(source_key or "")[:128],
        source_payload=source_payload or {},
        form_data=cleaned,
        form_schema_snapshot=schema,
        reporter=real_reporter,
        project=project,
        alert=alert,
        sla_policy=ticket_type.sla_policy,
        workflow_status="running" if initial_status == "pending_approval" else "",
    )
    apply_sla_deadlines(ticket)
    ticket.save(update_fields=["sla_policy", "response_due_at", "resolve_due_at"])
    _attach_assets(ticket, data.get("asset_ids"))
    _add_watchers(ticket, data.get("watcher_ids"))
    record_timeline(
        ticket,
        "created",
        "创建工单",
        actor=real_reporter,
        detail={"source": source, "priority": priority, "status": initial_status},
    )

    if workflow_definition:
        variables = {
            "ticket_id": ticket.id,
            "ticket_no": ticket.ticket_no,
            "project_id": ticket.project_id,
            "priority": ticket.priority,
            "type_code": ticket_type.code,
            "reporter_id": real_reporter.id if real_reporter else None,
            "assignee_id": ticket.assignee_id,
            "assignee_group_id": ticket.assignee_group_id,
        }
        try:
            instance = start_process(
                definition=workflow_definition,
                start_user=real_reporter,
                form_data=cleaned,
                business_type="ticket",
                business_id=ticket.id,
                business_key=f"ticket:{ticket.id}",
                title=ticket.title,
                summary=ticket.ticket_no,
                variables=variables,
                assignee_selections=data.get("assignee_selections") or {},
            )
        except WorkflowError as exc:
            raise TicketError(str(exc))
        ticket.workflow_instance = instance
        ticket.workflow_status = instance.status
        ticket.save(update_fields=["workflow_instance", "workflow_status", "updated_at"])
        ticket.refresh_from_db()
    else:
        if auto_assign_ticket(ticket):
            ticket.save(update_fields=["assignee", "assignee_group", "updated_at"])
        enqueue_ticket_notify(
            ticket,
            f"新工单 {ticket.ticket_no}：{ticket.title}",
            f"类型：{ticket_type.name}\n优先级：{ticket.get_priority_display()}\n"
            f"上报人：{real_reporter or '系统'}\n{ticket.description[:500]}",
        )
    return ticket


@transaction.atomic
def update_ticket(ticket: Ticket, user, data: dict) -> Ticket:
    if ticket.status in ("closed", "canceled"):
        raise TicketError("工单已关闭或取消，无法修改")
    if not (
        is_config_admin(user)
        or ticket.reporter_id == getattr(user, "id", None)
        or can_handle_ticket(user, ticket)
    ):
        raise TicketError("无权修改该工单")
    changed = []
    for field in ("title", "description", "impact", "urgency"):
        if field in data and data[field] is not None:
            value = str(data[field])
            if field == "title":
                value = value.strip()
                if not value:
                    raise TicketError("工单标题不能为空")
                value = value[:255]
            setattr(ticket, field, value)
            changed.append(field)
    if "priority" in data and data["priority"]:
        if data["priority"] not in PRIORITY_ORDER:
            raise TicketError("优先级不合法")
        if data["priority"] != ticket.priority:
            ticket.priority = data["priority"]
            changed.append("priority")
            if ticket.status not in ("resolved", "closed", "canceled", "rejected"):
                apply_sla_deadlines(ticket)
                changed.extend(["response_due_at", "resolve_due_at", "sla_policy"])
    if "form_data" in data and data["form_data"] is not None:
        if (
            ticket.workflow_instance_id
            and ticket.workflow_instance.status == "running"
        ):
            raise TicketError("审批中的工单请通过审批任务修改表单")
        schema = ticket.form_schema_snapshot or get_ticket_form_schema(ticket.type)
        try:
            ticket.form_data = validate_form_data(
                schema, data["form_data"], partial=False
            )
        except ValueError as exc:
            raise TicketError(str(exc))
        changed.append("form_data")
    if changed:
        ticket.save()
        record_timeline(
            ticket,
            "updated",
            "修改工单",
            actor=user,
            detail={"fields": list(dict.fromkeys(changed))},
        )
    return ticket


@transaction.atomic
def claim_ticket(ticket: Ticket, user) -> Ticket:
    if not can_handle_ticket(user, ticket):
        raise TicketError("无权认领该工单")
    if ticket.status not in ("open", "in_progress"):
        raise TicketError("当前状态无法认领")
    if ticket.assignee_id == user.id and ticket.status == "in_progress":
        return ticket
    old_assignee = ticket.assignee_id
    ticket.assignee = user
    if ticket.status == "open":
        ticket.status = "in_progress"
    ticket.save(update_fields=["assignee", "status", "updated_at"])
    record_timeline(
        ticket,
        "claimed",
        "认领工单",
        actor=user,
        detail={"from": old_assignee, "to": user.id},
    )
    return ticket


@transaction.atomic
def assign_ticket(
    ticket: Ticket,
    user,
    *,
    assignee_id: int | None = None,
    group_id: int | None = None,
    comment: str = "",
) -> Ticket:
    if not can_handle_ticket(user, ticket):
        raise TicketError("无权分派该工单")
    if ticket.status not in ("open", "in_progress", "pending"):
        raise TicketError("当前状态无法分派")
    detail = {"comment": comment}
    if assignee_id is not None:
        assignee = User.objects.filter(pk=assignee_id, is_active=True).first()
        if assignee is None:
            raise TicketError("目标处理人不存在或已禁用")
        detail["assignee_from"] = ticket.assignee_id
        detail["assignee_to"] = assignee.id
        ticket.assignee = assignee
    if group_id is not None:
        group = UserGroup.objects.filter(pk=group_id, enabled=True).first()
        if group is None:
            raise TicketError("目标处理组不存在或已停用")
        detail["group_from"] = ticket.assignee_group_id
        detail["group_to"] = group.id
        ticket.assignee_group = group
        if assignee_id is None:
            ticket.assignee = None
    if "assignee_to" in detail and ticket.status == "open":
        ticket.status = "in_progress"
    ticket.save(update_fields=["assignee", "assignee_group", "status", "updated_at"])
    record_timeline(ticket, "assigned", "分派工单", actor=user, detail=detail)
    enqueue_ticket_notify(
        ticket,
        f"工单分派：{ticket.ticket_no}",
        f"工单「{ticket.title}」已分派，请及时处理。",
    )
    return ticket


@transaction.atomic
def set_pending(ticket: Ticket, user, reason: str = "", note: str = "") -> Ticket:
    if not can_handle_ticket(user, ticket):
        raise TicketError("无权操作该工单")
    if ticket.status not in ("open", "in_progress"):
        raise TicketError("当前状态无法挂起")
    ticket.status = "pending"
    ticket.pending_reason = (reason or "")[:64]
    ticket.pending_note = (note or "")[:255]
    ticket.sla_paused_at = timezone.now()
    ticket.save(
        update_fields=["status", "pending_reason", "pending_note", "sla_paused_at", "updated_at"]
    )
    record_timeline(
        ticket,
        "pending",
        "挂起工单",
        actor=user,
        detail={"reason": ticket.pending_reason, "note": ticket.pending_note},
    )
    return ticket


@transaction.atomic
def resume_ticket(ticket: Ticket, user) -> Ticket:
    if not can_handle_ticket(user, ticket):
        raise TicketError("无权操作该工单")
    if ticket.status != "pending":
        raise TicketError("只有挂起的工单可以恢复")
    now = timezone.now()
    if ticket.sla_paused_at:
        delta = now - ticket.sla_paused_at
        seconds = int(delta.total_seconds())
        ticket.sla_paused_seconds += seconds
        if ticket.response_due_at and not ticket.first_response_at:
            ticket.response_due_at += delta
        if ticket.resolve_due_at:
            ticket.resolve_due_at += delta
    ticket.status = "in_progress"
    ticket.pending_reason = ""
    ticket.pending_note = ""
    ticket.sla_paused_at = None
    ticket.save(
        update_fields=[
            "status",
            "pending_reason",
            "pending_note",
            "sla_paused_at",
            "sla_paused_seconds",
            "response_due_at",
            "resolve_due_at",
            "updated_at",
        ]
    )
    record_timeline(ticket, "resumed", "恢复处理", actor=user)
    return ticket


@transaction.atomic
def resolve_ticket(ticket: Ticket, user, note: str = "") -> Ticket:
    if not can_handle_ticket(user, ticket):
        raise TicketError("无权解决该工单")
    if ticket.status not in ("open", "in_progress", "pending"):
        raise TicketError("当前状态无法解决")
    now = timezone.now()
    if ticket.status == "pending" and ticket.sla_paused_at:
        delta = now - ticket.sla_paused_at
        ticket.sla_paused_seconds += int(delta.total_seconds())
        ticket.sla_paused_at = None
    ticket.status = "resolved"
    ticket.resolved_at = now
    ticket.pending_reason = ""
    ticket.pending_note = ""
    if ticket.first_response_at is None:
        ticket.first_response_at = now
    ticket.save(
        update_fields=[
            "status",
            "resolved_at",
            "first_response_at",
            "pending_reason",
            "pending_note",
            "sla_paused_at",
            "sla_paused_seconds",
            "updated_at",
        ]
    )
    record_timeline(
        ticket,
        "resolved",
        "解决工单",
        actor=user,
        detail={"note": note},
    )
    enqueue_ticket_notify(
        ticket,
        f"工单已解决：{ticket.ticket_no}",
        f"工单「{ticket.title}」已解决。\n{note}",
    )
    return ticket


@transaction.atomic
def close_ticket(ticket: Ticket, user, comment: str = "") -> Ticket:
    is_reporter = ticket.reporter_id == getattr(user, "id", None)
    if not (is_config_admin(user) or can_handle_ticket(user, ticket) or is_reporter):
        raise TicketError("无权关闭该工单")
    if ticket.status != "resolved":
        raise TicketError("只有已解决的工单可以关闭")
    ticket.status = "closed"
    ticket.closed_at = timezone.now()
    ticket.closed_by = user
    ticket.save(update_fields=["status", "closed_at", "closed_by", "updated_at"])
    record_timeline(
        ticket, "closed", "关闭工单", actor=user, detail={"comment": comment}
    )
    return ticket


@transaction.atomic
def reopen_ticket(ticket: Ticket, user, reason: str = "") -> Ticket:
    is_reporter = ticket.reporter_id == getattr(user, "id", None)
    if not (is_config_admin(user) or can_handle_ticket(user, ticket) or is_reporter):
        raise TicketError("无权重开工单")
    if ticket.status not in ("resolved", "closed"):
        raise TicketError("只有已解决或已关闭的工单可以重开")
    ticket.status = "in_progress" if ticket.assignee_id else "open"
    ticket.resolved_at = None
    ticket.closed_at = None
    ticket.closed_by = None
    ticket.reopen_count += 1
    ticket.save(
        update_fields=[
            "status",
            "resolved_at",
            "closed_at",
            "closed_by",
            "reopen_count",
            "updated_at",
        ]
    )
    record_timeline(
        ticket, "reopened", "重开工单", actor=user, detail={"reason": reason}
    )
    return ticket


@transaction.atomic
def cancel_ticket(ticket: Ticket, user, reason: str = "") -> Ticket:
    is_reporter = ticket.reporter_id == getattr(user, "id", None)
    if not (is_config_admin(user) or is_reporter):
        raise TicketError("只有上报人或管理员可以取消工单")
    if ticket.status in ("closed", "canceled"):
        raise TicketError("工单已关闭或取消")
    if (
        ticket.workflow_instance_id
        and ticket.workflow_instance.status == "running"
    ):
        try:
            cancel_instance(
                ticket.workflow_instance_id, user, reason=reason, action="cancel"
            )
        except WorkflowError as exc:
            raise TicketError(str(exc))
        ticket.refresh_from_db()
        return ticket
    ticket.status = "canceled"
    ticket.closed_at = timezone.now()
    ticket.closed_by = user
    ticket.save(update_fields=["status", "closed_at", "closed_by", "updated_at"])
    record_timeline(
        ticket, "canceled", "取消工单", actor=user, detail={"reason": reason}
    )
    return ticket


@transaction.atomic
def add_comment(ticket: Ticket, user, content: str, is_internal: bool = False) -> TicketComment:
    content = (content or "").strip()
    if not content:
        raise TicketError("评论内容不能为空")
    if is_internal and not can_handle_ticket(user, ticket):
        raise TicketError("只有处理人可以添加内部备注")
    comment = TicketComment.objects.create(
        ticket=ticket, author=user, content=content, is_internal=is_internal
    )
    now = timezone.now()
    update_fields = []
    if not is_internal and can_handle_ticket(user, ticket):
        if ticket.first_response_at is None:
            ticket.first_response_at = now
            update_fields.append("first_response_at")
        if ticket.status == "open":
            ticket.status = "in_progress"
            update_fields.append("status")
    if update_fields:
        update_fields.append("updated_at")
        ticket.save(update_fields=update_fields)
    if not is_internal:
        record_timeline(
            ticket,
            "comment",
            "添加回复",
            actor=user,
            detail={"comment_id": comment.id},
        )
        enqueue_ticket_notify(
            ticket,
            f"工单有新回复：{ticket.ticket_no}",
            f"工单「{ticket.title}」有新回复：{content[:300]}",
        )
    return comment


@transaction.atomic
def upload_attachment(
    ticket: Ticket, user, file, comment_id: int | None = None
) -> TicketAttachment:
    comment = None
    if comment_id:
        comment = TicketComment.objects.filter(pk=comment_id, ticket=ticket).first()
    original_name = getattr(file, "name", "attachment")
    attachment = TicketAttachment.objects.create(
        ticket=ticket,
        comment=comment,
        uploader=user,
        file=file,
        original_name=original_name[:255],
        content_type=getattr(file, "content_type", "") or "",
        size=getattr(file, "size", 0) or 0,
    )
    record_timeline(
        ticket,
        "attachment",
        "上传附件",
        actor=user,
        detail={"attachment_id": attachment.id, "name": attachment.original_name},
    )
    return attachment


@transaction.atomic
def link_ticket(
    ticket: Ticket, to_ticket_id: int, link_type: str, user
) -> TicketLink:
    if int(to_ticket_id) == ticket.id:
        raise TicketError("不能关联自身")
    target = visible_tickets_qs(user).filter(pk=to_ticket_id).first()
    if target is None:
        raise TicketError("目标工单不存在或无权访问")
    link, created = TicketLink.objects.get_or_create(
        from_ticket=ticket,
        to_ticket=target,
        link_type=link_type or "related",
        defaults={"created_by": user},
    )
    if created:
        record_timeline(
            ticket,
            "linked",
            f"关联工单 {target.ticket_no}",
            actor=user,
            detail={"to_ticket": target.id, "link_type": link.link_type},
        )
    return link


@transaction.atomic
def link_asset(ticket: Ticket, asset_id: int, relation: str, user) -> TicketAsset:
    from apps.cmdb.models import AssetInstance

    asset = AssetInstance.objects.filter(pk=asset_id).first()
    if asset is None:
        raise TicketError("资产不存在")
    link, created = TicketAsset.objects.get_or_create(
        ticket=ticket, asset=asset, relation=relation or "affected"
    )
    if created:
        record_timeline(
            ticket,
            "asset_linked",
            f"关联资产 {asset.display_name}",
            actor=user,
            detail={"asset_id": asset.id, "relation": link.relation},
        )
    return link


@transaction.atomic
def intake_alert(payload: dict, user=None) -> tuple[Ticket, bool]:
    payload = payload or {}
    fingerprint = str(
        payload.get("fingerprint") or payload.get("source_key") or ""
    ).strip()
    if not fingerprint:
        base = json.dumps(
            {
                "summary": payload.get("summary"),
                "labels": payload.get("labels"),
                "alert_id": payload.get("alert_id"),
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        fingerprint = hashlib.sha1(base.encode("utf-8")).hexdigest()[:32]
    existing = Ticket.objects.filter(
        source="alert",
        source_key=fingerprint,
        status__in=Ticket.ACTIVE_STATUSES,
    ).first()
    if existing is not None:
        return existing, False

    type_code = payload.get("ticket_type_code") or "incident"
    ticket_type = TicketType.objects.filter(code=type_code, is_active=True).first()
    if ticket_type is None:
        ticket_type = (
            TicketType.objects.filter(category="incident", is_active=True)
            .order_by("sort", "id")
            .first()
        )
    if ticket_type is None:
        raise TicketError("未配置故障类工单类型，无法接收告警")
    severity = str(payload.get("severity") or "").lower()
    priority_map = {
        "critical": "urgent",
        "high": "high",
        "warning": "medium",
        "medium": "medium",
        "low": "low",
        "info": "low",
    }
    priority = priority_map.get(severity) or ticket_type.default_priority
    schema = get_ticket_form_schema(ticket_type)
    form_data = dict(payload.get("form_data") or {})
    labels = payload.get("labels") or {}
    candidates = {
        **labels,
        "severity": severity,
        "summary": payload.get("summary") or "",
        "description": payload.get("description") or "",
        "fingerprint": fingerprint,
        "alert_id": payload.get("alert_id"),
    }
    for field in schema.get("fields", []):
        key = field.get("key")
        if key and key not in form_data and candidates.get(key) not in (None, ""):
            form_data[key] = candidates[key]
    title = (
        payload.get("summary") or payload.get("title") or f"告警 {fingerprint}"
    )[:255]
    description = payload.get("description") or payload.get("summary") or ""
    data = {
        "type_id": ticket_type.id,
        "title": title,
        "description": description,
        "priority": priority,
        "form_data": form_data,
        "project_id": payload.get("project_id"),
        "alert_id": payload.get("alert_id"),
    }
    try:
        ticket = create_ticket(
            user,
            data,
            source="alert",
            source_key=fingerprint,
            source_payload=payload,
            reporter=user,
        )
    except IntegrityError:
        existing = Ticket.objects.filter(
            source="alert",
            source_key=fingerprint,
            status__in=Ticket.ACTIVE_STATUSES,
        ).first()
        if existing:
            return existing, False
        raise
    record_timeline(
        ticket,
        "alert_intake",
        "告警自动创建工单",
        detail={"fingerprint": fingerprint, "severity": severity},
    )
    return ticket, True


def _apply_escalation(ticket: Ticket, event: str) -> None:
    policy = ticket.sla_policy
    if policy is None or not policy.escalation_rules:
        return
    extra_channels = []
    for rule in policy.escalation_rules:
        if not isinstance(rule, dict):
            continue
        rule_event = rule.get("event") or "any"
        if rule_event not in (event, "any"):
            continue
        if rule.get("raise_priority"):
            priorities = ["low", "medium", "high", "urgent"]
            current = priorities.index(ticket.priority) if ticket.priority in priorities else 1
            new_priority = priorities[min(current + 1, len(priorities) - 1)]
            if new_priority != ticket.priority:
                record_timeline(
                    ticket,
                    "priority_escalated",
                    "SLA 超时升级优先级",
                    detail={"from": ticket.priority, "to": new_priority},
                )
                ticket.priority = new_priority
        if rule.get("set_priority") in PRIORITY_ORDER:
            ticket.priority = rule["set_priority"]
        group_id = rule.get("reassign_group_id")
        if group_id:
            group = UserGroup.objects.filter(pk=group_id, enabled=True).first()
            if group and ticket.assignee_group_id != group.id:
                record_timeline(
                    ticket,
                    "group_escalated",
                    f"升级处理组：{group.name}",
                    detail={"group_id": group.id},
                )
                ticket.assignee_group = group
                ticket.assignee = None
        if isinstance(rule.get("notify_channel_ids"), list):
            extra_channels.extend(rule["notify_channel_ids"])
    if extra_channels:
        enqueue_ticket_notify(
            ticket,
            f"SLA 升级：{ticket.ticket_no}",
            f"工单「{ticket.title}」触发 SLA 升级规则（{event}）。",
            extra_channel_ids=extra_channels,
        )


def scan_sla_breaches() -> dict:
    now = timezone.now()
    stats = {"response": 0, "resolve": 0, "errors": 0}
    ticket_ids = list(
        Ticket.objects.filter(
            status__in=["pending_approval", "open", "in_progress"],
            sla_paused_at__isnull=True,
        )
        .filter(
            Q(response_breached=False, response_due_at__lte=now, first_response_at__isnull=True)
            | Q(resolve_breached=False, resolve_due_at__lte=now)
        )
        .order_by("id")
        .values_list("id", flat=True)[:200]
    )
    for ticket_id in ticket_ids:
        try:
            with transaction.atomic():
                ticket = (
                    Ticket.objects.select_for_update(of=("self",))
                    .select_related("type", "sla_policy")
                    .get(pk=ticket_id)
                )
                if ticket.status not in ("pending_approval", "open", "in_progress"):
                    continue
                if ticket.sla_paused_at is not None:
                    continue
                changed = False
                if (
                    not ticket.response_breached
                    and ticket.response_due_at
                    and ticket.response_due_at <= now
                    and ticket.first_response_at is None
                ):
                    ticket.response_breached = True
                    ticket.sla_breached = True
                    changed = True
                    stats["response"] += 1
                    record_timeline(
                        ticket,
                        "sla_response_breach",
                        "响应 SLA 超时",
                        detail={"due_at": ticket.response_due_at.isoformat()},
                    )
                    _apply_escalation(ticket, "response_breach")
                    enqueue_ticket_notify(
                        ticket,
                        f"SLA 响应超时：{ticket.ticket_no}",
                        f"工单「{ticket.title}」超过响应时限，请尽快处理。",
                    )
                if (
                    not ticket.resolve_breached
                    and ticket.resolve_due_at
                    and ticket.resolve_due_at <= now
                ):
                    ticket.resolve_breached = True
                    ticket.sla_breached = True
                    changed = True
                    stats["resolve"] += 1
                    record_timeline(
                        ticket,
                        "sla_resolve_breach",
                        "解决 SLA 超时",
                        detail={"due_at": ticket.resolve_due_at.isoformat()},
                    )
                    _apply_escalation(ticket, "resolve_breach")
                    enqueue_ticket_notify(
                        ticket,
                        f"SLA 解决超时：{ticket.ticket_no}",
                        f"工单「{ticket.title}」超过解决时限，请尽快处理。",
                    )
                if changed:
                    ticket.save()
        except Exception:  # noqa: BLE001
            stats["errors"] += 1
    return stats
