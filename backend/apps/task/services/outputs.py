"""任务模板结构化输出：白名单声明、类型/必填校验、敏感信息过滤。"""

import json
import re

from .variables import VAR_NAME_RE

MAX_OUTPUT_BYTES = 64 * 1024
OUTPUT_TYPES = {"any", "string", "text", "number", "bool", "object", "list"}
SENSITIVE_KEY_RE = re.compile(
    r"password|passwd|secret|token|private[_-]?key|access[_-]?key|api[_-]?key|authorization|credential",
    re.I,
)


def validate_output_schema(value) -> list[str]:
    if value in (None, ""):
        return []
    if not isinstance(value, list):
        return ["输出定义应为数组"]
    errors = []
    names = set()
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            errors.append(f"第 {index + 1} 个输出定义应为对象")
            continue
        name = str(item.get("name") or "")
        if not VAR_NAME_RE.match(name):
            errors.append(f"输出变量名非法: {name!r}")
        elif name in names:
            errors.append(f"输出变量名重复: {name}")
        names.add(name)
        otype = item.get("type", "any")
        if otype not in OUTPUT_TYPES:
            errors.append(f"输出 {name} 类型非法: {otype}")
        source = item.get("source")
        if source is not None and not isinstance(source, str):
            errors.append(f"输出 {name} 的 source 应为字符串")
    return errors


def _lookup_path(value, path: str):
    current = value
    for part in str(path).split("."):
        if not part:
            return None, False
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return None, False
    return current, True


def _matches_type(value, otype: str) -> bool:
    if otype in ("any",):
        return True
    if otype in ("string", "text"):
        return isinstance(value, str)
    if otype == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if otype == "bool":
        return isinstance(value, bool)
    if otype == "object":
        return isinstance(value, dict)
    if otype == "list":
        return isinstance(value, list)
    return False


def _contains_secret(value, secrets) -> bool:
    if isinstance(value, str):
        if value.startswith("secret://"):
            return False
        lowered = value.lower()
        return any(secret and len(secret) >= 4 and str(secret).lower() in lowered for secret in (secrets or ()))
    if isinstance(value, dict):
        return any(_contains_secret(v, secrets) for v in value.values())
    if isinstance(value, list):
        return any(_contains_secret(v, secrets) for v in value)
    return False


def _is_sensitive_string(value) -> bool:
    if not isinstance(value, str):
        return False
    if re.fullmatch(r"secret://\d+", value.strip(), re.I):
        return False
    return "secret://" in value.lower()


def extract_declared_outputs(schema, raw_values, *, tf_sensitive=None,
                             secret_values=()) -> dict:
    """按 output_schema 提取可传递给下游的非敏感输出。

    schema 为空时导出原始结果中非敏感命名的顶层字段；非空时严格按白名单提取。
    必填输出缺失、含敏感信息或类型不匹配时抛 ValueError。
    """
    if not isinstance(raw_values, dict):
        raise ValueError("任务输出必须是 JSON 对象")
    schema = schema or []
    tf_sensitive = set(tf_sensitive or ())

    def safe_value(value):
        if _contains_secret(value, secret_values) or _is_sensitive_string(value):
            return False
        try:
            json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            return False
        return True

    outputs = {}
    if not schema:
        for key, value in raw_values.items():
            key_text = str(key)
            if SENSITIVE_KEY_RE.search(key_text) or key in tf_sensitive:
                continue
            if safe_value(value):
                outputs[key_text] = value
    else:
        for item in schema:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "")
            source = item.get("source") or name
            value, found = _lookup_path(raw_values, source)
            sensitive = bool(item.get("sensitive")) or source in tf_sensitive or name in tf_sensitive
            leaked = found and _contains_secret(value, secret_values)
            invalid = (
                sensitive or leaked
                or not found or value is None or not safe_value(value)
            )
            if invalid:
                if item.get("required"):
                    if sensitive or leaked or _is_sensitive_string(value):
                        raise ValueError(
                            f"输出 {name} 包含敏感信息，不能作为明文跨节点传递；请改用 secret:// 引用")
                    raise ValueError(f"任务缺少声明的必填输出: {name}")
                continue
            otype = item.get("type", "any")
            if not _matches_type(value, otype):
                raise ValueError(f"任务输出 {name} 类型应为 {otype}")
            outputs[name] = value

    encoded = json.dumps(outputs, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_OUTPUT_BYTES:
        raise ValueError("任务结构化输出超过 64 KiB 上限")
    return outputs
