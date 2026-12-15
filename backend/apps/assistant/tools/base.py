"""工具层基础设施：HTTP 客户端、错误映射、结果裁剪。"""

import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import httpx
from django.conf import settings


class ToolError(Exception):
    """工具执行失败，message 会原样返回给模型。"""

    def __init__(self, message: str, code: str = "TOOL_ERROR"):
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass
class ToolContext:
    user: Any
    auth_header: str
    session: Any
    base_url: str = field(
        default_factory=lambda: getattr(
            settings, "ASSISTANT_INTERNAL_BASE_URL", "http://127.0.0.1:8010"
        )
    )

    async def client(self, timeout: float = 20.0) -> httpx.AsyncClient:
        headers = {}
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers=headers,
            timeout=timeout,
        )


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict
    handler: Callable[[ToolContext, dict], Awaitable[dict]]

    def schema(self) -> dict:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


async def api_get(ctx: ToolContext, path: str, params: dict | None = None,
                  timeout: float = 20.0) -> Any:
    return await _request(ctx, "GET", path, params=params, timeout=timeout)


async def api_post(ctx: ToolContext, path: str, body: dict | None = None,
                   timeout: float = 30.0) -> Any:
    return await _request(ctx, "POST", path, json=body, timeout=timeout)


async def _request(ctx: ToolContext, method: str, path: str, **kwargs) -> Any:
    try:
        async with await ctx.client(timeout=kwargs.pop("timeout", 20.0)) as client:
            resp = await client.request(method, path, **kwargs)
    except httpx.TimeoutException:
        raise ToolError("接口请求超时，请稍后重试", "TIMEOUT")
    except httpx.HTTPError as exc:
        raise ToolError(f"接口不可用：{exc}", "UNREACHABLE")

    try:
        payload = resp.json()
    except ValueError:
        raise ToolError(f"接口返回非 JSON（HTTP {resp.status_code}）", "BAD_RESPONSE")

    if resp.status_code >= 400:
        message = payload.get("message") if isinstance(payload, dict) else None
        if resp.status_code == 401:
            raise ToolError("登录已过期，请重新登录", "UNAUTHORIZED")
        if resp.status_code == 403:
            raise ToolError(message or "当前账号无权限执行该操作", "FORBIDDEN")
        if resp.status_code == 404:
            raise ToolError(message or "对象不存在", "NOT_FOUND")
        raise ToolError(message or f"接口返回 HTTP {resp.status_code}",
                        "API_ERROR")

    if isinstance(payload, dict) and "data" in payload and "code" in payload:
        return payload["data"]
    return payload


def truncate_text(text: str, limit: int = 500) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit] + "…"


def compact_instance(row: dict, fields: list[str] | None = None) -> dict:
    """只保留关键字段，避免把整行数据塞进上下文。"""
    if fields:
        picked = {key: row.get(key) for key in fields if key in row}
    else:
        picked = {
            key: value
            for key, value in row.items()
            if key in ("id", "display_name", "created_at", "updated_at")
            or not isinstance(value, (dict, list))
        }
    if row.get("ref_display"):
        picked["ref_display"] = row["ref_display"]
    return picked


def compact_list(rows: list, limit: int = 20, fields: list[str] | None = None) -> dict:
    rows = rows or []
    items = [compact_instance(row, fields) for row in rows[:limit]]
    return {
        "total": len(rows),
        "rows": items,
        "truncated": len(rows) > limit,
    }


def dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)
