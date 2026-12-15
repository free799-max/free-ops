"""待确认动作的执行与会话辅助。"""

from typing import AsyncIterator

from django.conf import settings
from django.utils import timezone

from .models import AssistantMessage, AssistantPendingAction
from .tools import ToolContext, ToolError
from .tools.base import api_post


async def expire_stale_actions(session) -> None:
    now = timezone.now()
    await AssistantPendingAction.objects.filter(
        session=session, status="pending", expires_at__lte=now
    ).aupdate(status="expired")


def _record_summary(record: dict) -> str:
    record_id = record.get("id")
    status = record.get("status") or "pending"
    status_label = record.get("status_label") or status
    action = record.get("action_label") or record.get("action") or ""
    return f"记录 #{record_id}，动作 {action}，当前状态 {status_label}"


async def confirm_action(
    action_id: str, user, decision: str, auth_header: str
) -> AsyncIterator[dict]:
    """确认/取消待执行动作；确认后按服务端保存的参数调用发布接口。"""
    action = await AssistantPendingAction.objects.filter(
        pk=action_id, user=user
    ).select_related("session").afirst()
    if action is None:
        yield {"type": "error", "code": "NOT_FOUND", "message": "待确认动作不存在"}
        return
    if action.status != "pending":
        yield {"type": "error", "code": "INVALID_STATUS",
               "message": f"该动作已是「{action.get_status_display()}」状态"}
        return
    if action.is_expired():
        action.status = "expired"
        await action.asave(update_fields=["status"])
        yield {"type": "error", "code": "EXPIRED",
               "message": "确认已过期，请重新生成发布预览"}
        return

    session = action.session
    payload = action.payload or {}
    app_name = payload.get("app_name") or f"应用 #{payload.get('app_id')}"
    env = payload.get("env") or ""

    if decision != "confirm":
        action.status = "cancelled"
        action.confirmed_at = timezone.now()
        await action.asave(update_fields=["status", "confirmed_at"])
        text = f"已取消发布：{app_name} → {env}。"
        await AssistantMessage.objects.acreate(
            session=session, role="assistant", content={"text": text}
        )
        yield {"type": "meta", "session_id": str(session.id), "message_id": ""}
        yield {"type": "delta", "text": text}
        yield {"type": "done", "message_id": "", "usage": {}}
        return

    ctx = ToolContext(user=user, auth_header=auth_header, session=session)
    body = {
        "action": payload.get("action"),
        "tag_branch": payload.get("tag_branch"),
        "deploy_hosts": payload.get("deploy_hosts") or [],
    }
    yield {"type": "meta", "session_id": str(session.id), "message_id": ""}
    try:
        plan_id = payload.get("plan_id")
        if payload.get("plan_will_be_created") or not plan_id:
            plan = await api_post(ctx, "/api/cicd/release-plans/", {
                "app": payload.get("app_id"),
                "origin": payload.get("origin"),
                "env": env,
                "tag_branch": payload.get("tag_branch"),
                "deploy_hosts": payload.get("deploy_hosts") or [],
            })
            plan_id = plan.get("id") if isinstance(plan, dict) else None
        if not plan_id:
            raise ToolError("发布单创建失败，未获得计划 id")
        record = await api_post(
            ctx, f"/api/cicd/release-plans/{plan_id}/execute/", body
        )
    except ToolError as exc:
        action.status = "failed"
        action.result = {"ok": False, "error": exc.message}
        action.confirmed_at = timezone.now()
        await action.asave(
            update_fields=["status", "result", "confirmed_at"]
        )
        text = f"发布未执行：{exc.message}"
        await AssistantMessage.objects.acreate(
            session=session, role="assistant", content={"text": text}
        )
        yield {"type": "delta", "text": text}
        yield {"type": "error", "code": exc.code, "message": exc.message}
        yield {"type": "done", "message_id": "", "usage": {}}
        return

    action.status = "confirmed"
    action.confirmed_at = timezone.now()
    action.result = {"ok": True, "record": record}
    await action.asave(
        update_fields=["status", "confirmed_at", "result"]
    )
    summary = _record_summary(record or {})
    text = (
        f"已发起{payload.get('action_label') or '发布'}：{app_name} → {env}，"
        f"{summary}。可以在「CICD → 发布记录」查看进度和日志。"
    )
    await AssistantMessage.objects.acreate(
        session=session, role="assistant", content={"text": text,
                                                    "record": record or {}}
    )
    yield {"type": "delta", "text": text}
    yield {"type": "done", "message_id": "", "usage": {}}


def action_ttl() -> int:
    return int(getattr(settings, "ASSISTANT_ACTION_TTL", 600))
