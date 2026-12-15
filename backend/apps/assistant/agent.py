"""Agent 主循环：流式输出 + 工具调用 + 发布确认。"""

import json
from typing import AsyncIterator

from django.conf import settings
from django.utils import timezone

from .llm import ModelNotConfigured, get_default_config, stream_chat
from .models import AssistantMessage, AssistantSession
from .prompts import SYSTEM_PROMPT
from .tools import ToolContext, execute_tool, tool_schemas
from .tools.base import dumps

TOOL_TITLES = {
    "cmdb_list_models": "查询资产模型",
    "cmdb_describe_model": "查看模型字段",
    "cmdb_query_instances": "查询资产实例",
    "cmdb_get_instance": "查看资产详情",
    "cmdb_instance_relations": "查询关联关系",
    "cmdb_relation_graph": "遍历关系图",
    "cicd_list_apps": "搜索应用",
    "cicd_get_app": "查看应用详情",
    "cicd_list_git_refs": "查询分支/标签",
    "cicd_list_release_plans": "查询发布单",
    "cicd_release_history": "查询发布历史",
    "cicd_get_release": "查看发布记录",
    "cicd_release_log": "读取发布日志",
    "cicd_prepare_release": "生成发布预览",
}

MAX_STEPS = int(getattr(settings, "ASSISTANT_MAX_STEPS", 8))
MAX_TOOL_RESULT = 6000


def _tool_args(raw: str) -> dict:
    try:
        data = json.loads(raw or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


async def _load_history(session: AssistantSession, limit: int = 20):
    rows = []
    queryset = (
        AssistantMessage.objects
        .filter(session=session, role__in=("user", "assistant"))
        .order_by("-created_at")[:limit]
    )
    async for message in queryset:
        text = (message.content or {}).get("text") or ""
        if text.strip():
            rows.append({"role": message.role, "content": text})
    rows.reverse()
    return rows


async def run_chat(
    user, session: AssistantSession, text: str, auth_header: str
) -> AsyncIterator[dict]:
    """产出 SSE 事件；调用方负责把事件序列化成 text/event-stream。"""
    user_message = await AssistantMessage.objects.acreate(
        session=session, role="user", content={"text": text}
    )
    title = (session.title or "").strip() or text.strip()[:30]
    await AssistantSession.objects.filter(pk=session.pk).aupdate(
        title=title, updated_at=timezone.now()
    )

    try:
        config = await get_default_config()
    except ModelNotConfigured as exc:
        yield {"type": "error", "code": "MODEL_NOT_CONFIGURED",
               "message": str(exc)}
        return

    assistant_message = await AssistantMessage.objects.acreate(
        session=session, role="assistant", content={"text": ""}
    )
    yield {"type": "meta", "session_id": str(session.id),
           "message_id": str(assistant_message.id)}

    history = await _load_history(session, limit=20)
    # _load_history 已包含刚写入的用户消息，末尾重复，去掉一条
    if history and history[-1]["role"] == "user" \
            and history[-1]["content"] == text:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, *history]
    else:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            *history,
            {"role": "user", "content": text},
        ]

    ctx = ToolContext(user=user, auth_header=auth_header, session=session)
    full_text = ""
    usage_total = {"prompt_tokens": 0, "completion_tokens": 0}
    saved = False

    try:
        for _step in range(MAX_STEPS):
            step_text = ""
            tool_calls: list[dict] = []
            error = ""
            async for event in stream_chat(config, messages, tool_schemas()):
                if event["type"] == "delta":
                    step_text += event["text"]
                    full_text += event["text"]
                    yield {"type": "delta", "text": event["text"]}
                elif event["type"] == "end":
                    tool_calls = event.get("tool_calls") or []
                    error = event.get("error") or ""
                    usage = event.get("usage") or {}
                    for key in usage_total:
                        usage_total[key] += int(usage.get(key) or 0)

            if error:
                yield {"type": "error", "code": "MODEL_ERROR", "message": error}
                break
            if not tool_calls:
                break

            messages.append({
                "role": "assistant",
                "content": step_text or None,
                "tool_calls": tool_calls,
            })

            confirmed = False
            for call in tool_calls:
                call_id = call.get("id") or ""
                function = call.get("function") or {}
                name = function.get("name") or ""
                args = _tool_args(function.get("arguments") or "{}")
                yield {
                    "type": "tool",
                    "call_id": call_id,
                    "name": name,
                    "title": TOOL_TITLES.get(name, name),
                    "args_summary": dumps(args)[:200],
                }
                result = await execute_tool(ctx, name, args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": dumps(result)[:MAX_TOOL_RESULT],
                })
                yield {
                    "type": "tool_result",
                    "call_id": call_id,
                    "ok": bool(result.get("ok", True)),
                    "summary": _result_summary(name, result),
                }
                if result.get("action_id") and result.get("preview"):
                    preview = result["preview"]
                    await _save_message(assistant_message, full_text, {
                        "type": "confirm",
                        "action_id": result["action_id"],
                        "title": preview.get("title"),
                        "details": preview.get("details") or [],
                        "warnings": preview.get("warnings") or [],
                    })
                    saved = True
                    yield {
                        "type": "confirm",
                        "action_id": result["action_id"],
                        "title": preview.get("title"),
                        "details": preview.get("details") or [],
                        "warnings": preview.get("warnings") or [],
                    }
                    confirmed = True
                    break
            if confirmed:
                break
    except Exception as exc:  # 兜底：不让异常打断 SSE
        yield {"type": "error", "code": "AGENT_ERROR",
               "message": f"生成失败：{exc}"}
    finally:
        if not saved:
            await _save_message(assistant_message, full_text, None)

    yield {
        "type": "done",
        "message_id": str(assistant_message.id),
        "usage": usage_total,
    }


def _result_summary(name: str, result: dict) -> str:
    if not isinstance(result, dict):
        return "完成"
    if result.get("ok") is False:
        return result.get("error") or result.get("reason") or "执行失败"
    if result.get("action_id") and result.get("summary"):
        return result["summary"]
    if name == "cmdb_query_instances":
        return f"共 {result.get('total', 0)} 条，返回 {len(result.get('rows') or [])} 条"
    if name == "cicd_release_history":
        return f"共 {result.get('total', 0)} 条记录"
    if name == "cicd_list_apps":
        return f"匹配 {result.get('total', 0)} 个应用"
    if name == "cmdb_relation_graph":
        return f"{len(result.get('nodes') or [])} 个节点、{len(result.get('edges') or [])} 条关系"
    if name == "cicd_prepare_release":
        return "已生成发布预览"
    return "完成"


async def _save_message(message, text: str, confirm: dict | None):
    content = {"text": text}
    if confirm:
        content["confirm"] = confirm
    message.content = content
    await message.asave(update_fields=["content"])
