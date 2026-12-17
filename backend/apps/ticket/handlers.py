"""工单模块对工作流引擎的回调：同步表单、状态、时间线与通知。"""

from __future__ import annotations

import sys

from apps.workflow.business import register_business_handler
from apps.workflow.engine import enqueue_notify

from .models import Ticket


def _get_ticket(instance):
    if instance.business_type != "ticket" or not instance.business_id:
        return None
    return Ticket.objects.filter(pk=instance.business_id).select_related("type").first()


def _user_names(task) -> str:
    names = []
    for assignee in task.assignees.select_related("user").all():
        if assignee.status in ("pending", "waiting", "delegated"):
            names.append(assignee.user.nickname or assignee.user.username)
    return "、".join(names) or "未分配"


def _notify(ticket: Ticket, title: str, content: str) -> None:
    channel_ids = list(
        ticket.type.notify_channels.filter(enabled=True).values_list("id", flat=True)
    )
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


def _timeline(ticket: Ticket, event_type: str, summary: str, actor=None, detail=None):
    from .services import record_timeline

    return record_timeline(
        ticket, event_type, summary, actor=actor, detail=detail or {}
    )


def on_started(instance):
    return None


def on_task_created(instance, task):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    from .services import create_ticket_notifications

    _timeline(
        ticket,
        "approval_task",
        f"进入审批节点「{task.node_name}」",
        detail={"task_id": task.id, "node_id": task.node_id},
    )
    title = f"[{ticket.ticket_no}] 待审批：{ticket.title}"
    content = (
        f"审批节点：{task.node_name}\n审批人：{_user_names(task)}\n"
        f"工单：{ticket.ticket_no} {ticket.title}"
    )
    _notify(ticket, title, content)
    users = [
        assignee.user
        for assignee in task.assignees.select_related("user").all()
        if assignee.status in ("pending", "waiting")
    ]
    create_ticket_notifications(
        users, title, content, type="todo", ticket=ticket, task_id=task.id
    )


def on_task_assignee_activated(instance, task, user):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    from .services import create_ticket_notifications

    title = f"[{ticket.ticket_no}] 待处理：{task.node_name}"
    content = f"工单「{ticket.title}」的审批节点「{task.node_name}」需要处理。"
    _notify(ticket, title, content)
    create_ticket_notifications(
        [user], title, content, type="todo", ticket=ticket, task_id=task.id
    )


def on_delegate_done(instance, task, original_user, delegate_user, comment):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    _timeline(
        ticket,
        "delegate_done",
        f"{delegate_user.nickname or delegate_user.username if delegate_user else '被委派人'} 提交委派意见",
        actor=delegate_user,
        detail={
            "task_id": task.id,
            "original_user": original_user.id if original_user else None,
            "comment": comment,
        },
    )
    if original_user:
        from .services import create_ticket_notifications

        title = f"[{ticket.ticket_no}] 委派人已处理，请继续审批"
        content = f"工单「{ticket.title}」的委派意见：{comment}"
        _notify(ticket, title, content)
        create_ticket_notifications(
            [original_user], title, content, type="todo", ticket=ticket, task_id=task.id
        )


def on_task_submitted(instance, task, user, patch, merged):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    ticket.form_data = merged or {}
    ticket.save(update_fields=["form_data", "updated_at"])
    _timeline(
        ticket,
        "form_updated",
        "审批人更新了表单",
        actor=user,
        detail={"task_id": task.id, "fields": list((patch or {}).keys())},
    )


def on_task_completed(instance, task, result, operator, comment):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    action_label = {"approve": "通过", "reject": "驳回", "return": "退回"}.get(
        result, result
    )
    _timeline(
        ticket,
        "approval_completed",
        f"审批节点「{task.node_name}」{action_label}",
        actor=operator,
        detail={
            "task_id": task.id,
            "node_id": task.node_id,
            "result": result,
            "comment": comment,
        },
    )


def on_returned(instance, target, operator, reason):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    ticket.workflow_status = instance.status
    ticket.save(update_fields=["workflow_status", "updated_at"])
    _timeline(
        ticket,
        "returned",
        "流程退回",
        actor=operator,
        detail={"target": target, "reason": reason},
    )
    _notify(
        ticket,
        f"[{ticket.ticket_no}] 流程退回，请修改后重新提交",
        f"工单「{ticket.title}」被退回：{reason}",
    )


def on_instance_finished(instance, status):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    from .services import apply_sla_deadlines, auto_assign_ticket, record_timeline

    changed = False
    if status == "approved" and ticket.status == "pending_approval":
        ticket.status = "open"
        ticket.workflow_status = "approved"
        changed = True
        record_timeline(
            ticket,
            "approval_passed",
            "审批通过",
            detail={"instance_id": instance.id},
        )
        if auto_assign_ticket(ticket):
            changed = True
        if ticket.project_id is None and instance.form_data.get("project_id"):
            try:
                from apps.cmdb.models import AssetInstance

                project = AssetInstance.objects.filter(
                    pk=int(instance.form_data["project_id"])
                ).first()
                if project:
                    ticket.project = project
                    changed = True
            except (TypeError, ValueError):
                pass
        if ticket.sla_policy is None and ticket.status == "open":
            apply_sla_deadlines(ticket)
            changed = True
    elif status == "rejected":
        ticket.status = "rejected"
        ticket.workflow_status = "rejected"
        changed = True
        record_timeline(
            ticket, "approval_rejected", "审批驳回", detail={"instance_id": instance.id}
        )
    elif status in ("canceled", "terminated"):
        ticket.status = "canceled"
        ticket.workflow_status = status
        changed = True
        record_timeline(
            ticket,
            "workflow_" + status,
            "流程已取消" if status == "canceled" else "流程已终止",
            detail={"instance_id": instance.id},
        )
    if changed:
        ticket.save()
        from .services import create_ticket_notifications

        label = {
            "approved": "审批通过",
            "rejected": "审批驳回",
            "canceled": "流程取消",
            "terminated": "流程终止",
        }.get(status, status)
        title = f"[{ticket.ticket_no}] {label}"
        content = f"工单「{ticket.title}」{label}，当前状态：{ticket.get_status_display()}"
        _notify(ticket, title, content)
        if ticket.reporter_id:
            create_ticket_notifications(
                [ticket.reporter], title, content, type="result", ticket=ticket
            )


def on_cc_created(instance, node, user_ids):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    from .services import create_ticket_notifications

    _timeline(
        ticket,
        "cc",
        f"抄送 {len(user_ids)} 人",
        detail={"node_id": node.get("id"), "user_ids": user_ids},
    )
    title = f"[{ticket.ticket_no}] 抄送通知"
    content = f"工单「{ticket.title}」已抄送给你。"
    _notify(ticket, title, content)
    create_ticket_notifications(
        user_ids, title, content, type="cc", ticket=ticket
    )


def on_task_reminded(instance, task):
    ticket = _get_ticket(instance)
    if ticket is None:
        return
    from .services import create_ticket_notifications

    _timeline(
        ticket,
        "approval_reminder",
        f"待审批提醒：{task.node_name}",
        detail={"task_id": task.id, "remind_count": task.remind_count + 1},
    )
    title = f"[{ticket.ticket_no}] 审批超时提醒：{task.node_name}"
    content = f"工单「{ticket.title}」的审批节点「{task.node_name}」尚未处理，请尽快审批。"
    _notify(ticket, title, content)
    users = [
        assignee.user
        for assignee in task.assignees.select_related("user").all()
        if assignee.status == "pending"
    ]
    create_ticket_notifications(
        users, title, content, type="urge", ticket=ticket, task_id=task.id
    )


register_business_handler("ticket", sys.modules[__name__])
