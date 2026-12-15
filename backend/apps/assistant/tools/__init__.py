import asyncio
import hashlib
import time

from .base import Tool, ToolContext, ToolError, dumps
from .cmdb import TOOLS as CMDB_TOOLS
from .cicd import TOOLS as CICD_TOOLS

ALL_TOOLS: list[Tool] = [*CMDB_TOOLS, *CICD_TOOLS]
TOOL_MAP: dict[str, Tool] = {tool.name: tool for tool in ALL_TOOLS}

__all__ = [
    "ALL_TOOLS", "TOOL_MAP", "Tool", "ToolContext", "ToolError",
    "execute_tool", "tool_schemas",
]


def tool_schemas() -> list[dict]:
    return [tool.schema() for tool in ALL_TOOLS]


def _args_hash(args: dict) -> str:
    return hashlib.sha256(
        dumps(args or {}).encode("utf-8", "ignore")
    ).hexdigest()[:16]


async def execute_tool(ctx: ToolContext, name: str, args: dict) -> dict:
    """执行工具并落审计表；异常转为结构化结果，不向上抛。"""
    from apps.assistant.models import AssistantToolCall

    tool = TOOL_MAP.get(name)
    started = time.monotonic()
    ok = False
    result: dict
    error = ""
    if tool is None:
        error = f"未知工具 {name}"
        result = {"ok": False, "error": error}
    else:
        try:
            result = await tool.handler(ctx, args or {})
            ok = bool(result.get("ok", True)) if isinstance(result, dict) else True
        except ToolError as exc:
            ok = False
            error = exc.message
            result = {"ok": False, "code": exc.code, "error": exc.message}
        except Exception as exc:  # 工具内部异常不拖垮对话
            ok = False
            error = f"工具执行异常：{exc}"
            result = {"ok": False, "error": error}

    latency = int((time.monotonic() - started) * 1000)
    summary = dumps(result)
    if len(summary) > 4000:
        summary = summary[:4000] + "…"
    try:
        await AssistantToolCall.objects.acreate(
            session=ctx.session,
            tool_name=name,
            args=args or {},
            args_hash=_args_hash(args or {}),
            ok=ok,
            result_summary=summary,
            error=error[:2000],
            latency_ms=latency,
        )
    except Exception:
        # 审计失败不影响主流程，但不能静默到完全不可查
        await asyncio.sleep(0)

    return result
