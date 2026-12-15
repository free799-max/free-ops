"""模型调用封装：配置来自数据库，调用走 LiteLLM（OpenAI 兼容协议）。"""

import time
from typing import AsyncIterator

from asgiref.sync import sync_to_async

from .models import AiModelConfig


class ModelNotConfigured(Exception):
    pass


def _model_string(config: AiModelConfig) -> str:
    # Azure 走 LiteLLM 原生前缀；其余供应商都存在 OpenAI 兼容入口，统一 openai/
    if config.provider == "azure_openai":
        return f"azure/{config.model}"
    return f"openai/{config.model}"


# 这些键由字段/调用方控制，不允许在高级参数里覆盖
_RESERVED_PARAMS = {
    "model", "messages", "stream", "api_key", "api_base", "base_url",
    "temperature", "max_tokens", "timeout",
}


def _extra_params(config: AiModelConfig) -> dict:
    return {
        key: value
        for key, value in (config.extra_params or {}).items()
        if key not in _RESERVED_PARAMS
    }


def _client_kwargs(config: AiModelConfig, api_key: str) -> dict:
    kwargs = _extra_params(config)
    kwargs.update({
        "model": _model_string(config),
        "api_base": config.base_url,
        "api_key": api_key or "not-needed",
        "timeout": config.timeout,
    })
    return kwargs


def _field(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _sanitize_error(exc: Exception) -> str:
    name = type(exc).__name__
    text = str(exc)
    lower = text.lower()
    mapping = {
        "AuthenticationError": "模型鉴权失败，请检查 API Key",
        "PermissionDeniedError": "模型账号无权访问该模型",
        "NotFoundError": "模型或接口地址不存在，请检查模型名与 Base URL",
        "APIConnectionError": "无法连接模型服务，请检查接口地址与网络",
        "Timeout": "模型响应超时，请稍后重试",
        "RateLimitError": "模型调用频率超限，请稍后重试",
        "ContextWindowExceededError": "上下文超出模型限制，请缩短问题或新建会话",
        "InternalServerError": "模型服务返回错误，请检查接口地址、模型名与密钥",
    }
    for key, value in mapping.items():
        if key in name:
            return value
    if "connection" in lower or "connect" in lower:
        return "无法连接模型服务，请检查接口地址与网络"
    if "401" in text or "unauthorized" in lower:
        return "模型鉴权失败，请检查 API Key"
    if "404" in text or "not found" in lower:
        return "模型或接口地址不存在，请检查模型名与 Base URL"
    return "模型调用失败，请检查模型配置"


def get_default_config_sync() -> AiModelConfig:
    config = (
        AiModelConfig.objects.filter(enabled=True)
        .order_by("-is_default", "id")
        .first()
    )
    if config is None:
        raise ModelNotConfigured(
            "还没有可用的 AI 模型，请先在系统设置 → AI 模型 中配置"
        )
    return config


async def get_default_config() -> AiModelConfig:
    return await sync_to_async(get_default_config_sync)()


async def stream_chat(
    config: AiModelConfig,
    messages: list[dict],
    tools: list[dict] | None = None,
) -> AsyncIterator[dict]:
    """流式调用，产出 {type: delta|end, ...} 事件。

    end 事件带 tool_calls 与 usage；tool_calls 已按 index 合并完整。
    """
    import litellm

    api_key = await sync_to_async(config.resolved_api_key)()
    kwargs = _client_kwargs(config, api_key)
    kwargs.update({
        "messages": messages,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    })
    if tools:
        kwargs["tools"] = tools
        kwargs["tool_choice"] = "auto"

    calls: dict[int, dict] = {}
    usage = None
    try:
        response = await litellm.acompletion(**kwargs)
        async for chunk in response:
            chunk_usage = _field(chunk, "usage")
            if chunk_usage:
                usage = {
                    "prompt_tokens": _field(chunk_usage, "prompt_tokens"),
                    "completion_tokens": _field(chunk_usage, "completion_tokens"),
                }
            choices = _field(chunk, "choices") or []
            if not choices:
                continue
            delta = _field(choices[0], "delta")
            if delta is None:
                continue
            content = _field(delta, "content")
            if content:
                yield {"type": "delta", "text": content}
            for item in _field(delta, "tool_calls") or []:
                index = _field(item, "index", 0) or 0
                slot = calls.setdefault(
                    index, {"id": "", "name": "", "arguments": ""}
                )
                call_id = _field(item, "id")
                if call_id:
                    slot["id"] = call_id
                function = _field(item, "function")
                if function is not None:
                    name = _field(function, "name")
                    if name:
                        slot["name"] = name
                    arguments = _field(function, "arguments")
                    if arguments:
                        slot["arguments"] += arguments
    except Exception as exc:  # 统一转成可读错误
        yield {"type": "end", "error": _sanitize_error(exc), "tool_calls": []}
        return

    tool_calls = [
        {
            "id": slot["id"] or f"call_{index}",
            "type": "function",
            "function": {
                "name": slot["name"],
                "arguments": slot["arguments"] or "{}",
            },
        }
        for index, slot in sorted(calls.items())
        if slot["name"]
    ]
    yield {"type": "end", "tool_calls": tool_calls, "usage": usage}


async def test_connection(config: AiModelConfig) -> dict:
    """发一个最小请求验证地址、模型名和 Key。"""
    import litellm

    api_key = await sync_to_async(config.resolved_api_key)()
    started = time.monotonic()
    try:
        await litellm.acompletion(
            **_client_kwargs(config, api_key),
            messages=[{"role": "user", "content": "ping"}],
            max_tokens=1,
            temperature=0,
        )
    except Exception as exc:
        return {"ok": False, "latency_ms": int((time.monotonic() - started) * 1000),
                "error": _sanitize_error(exc)}
    return {
        "ok": True,
        "latency_ms": int((time.monotonic() - started) * 1000),
        "model": config.model,
    }
