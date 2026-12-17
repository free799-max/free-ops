"""动态表单、条件表达式与流程模型校验。"""

from __future__ import annotations

import copy
import re
from typing import Any

ALLOWED_FIELD_TYPES = {
    "input",
    "textarea",
    "rich_text",
    "number",
    "select",
    "radio",
    "checkbox",
    "date",
    "datetime",
    "switch",
    "user",
    "users",
    "asset",
    "project",
    "alert",
    "release",
    "email",
    "link",
}

FIELD_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

ALLOWED_NODE_TYPES = {"start", "approval", "cc", "condition", "end", "delay"}
APPROVAL_MODES = {"any", "all", "sequential"}


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == []


def normalize_options(options: Any) -> list[dict]:
    if not isinstance(options, list):
        return []
    result = []
    for item in options:
        if isinstance(item, dict):
            if "value" not in item:
                continue
            result.append(
                {
                    "label": str(item.get("label", item.get("value"))),
                    "value": item.get("value"),
                }
            )
        else:
            result.append({"label": str(item), "value": item})
    return result


def validate_form_schema(schema: Any) -> dict:
    if schema is None:
        return {"fields": []}
    if not isinstance(schema, dict):
        raise ValueError("表单定义必须是 JSON 对象")
    fields = schema.get("fields", [])
    if not isinstance(fields, list):
        raise ValueError("表单 fields 必须是数组")
    normalized = copy.deepcopy(schema)
    normalized["fields"] = []
    seen: set[str] = set()
    for index, raw in enumerate(fields):
        if not isinstance(raw, dict):
            raise ValueError(f"第 {index + 1} 个字段格式错误")
        key = str(raw.get("key") or "").strip()
        if not key or not FIELD_KEY_RE.match(key):
            raise ValueError(f"第 {index + 1} 个字段 key 不合法")
        if key in seen:
            raise ValueError(f"字段 key 重复：{key}")
        seen.add(key)
        field_type = str(raw.get("type") or "input")
        if field_type not in ALLOWED_FIELD_TYPES:
            raise ValueError(f"字段 {key} 类型不支持：{field_type}")
        field = copy.deepcopy(raw)
        field["key"] = key
        field["type"] = field_type
        field["label"] = str(raw.get("label") or key)
        field["required"] = bool(raw.get("required", False))
        if field_type in ("select", "radio", "checkbox"):
            field["options"] = normalize_options(raw.get("options"))
        field.setdefault("validation", {})
        if not isinstance(field["validation"], dict):
            raise ValueError(f"字段 {key} 的 validation 必须是对象")
        normalized["fields"].append(field)
    return normalized


def field_permission_map(node: dict, schema: dict) -> dict[str, str]:
    """返回每个字段的权限：edit / read / hidden。"""
    config = node.get("form_permissions") or {}
    if not isinstance(config, dict):
        config = {}
    default = config.get("*")
    if default is None:
        default = "edit" if node.get("type") == "start" else "read"
    result = {}
    for field in schema.get("fields", []):
        key = field.get("key")
        if not key:
            continue
        mode = config.get(key, default)
        if mode not in ("edit", "read", "hidden"):
            mode = "read"
        result[key] = mode
    return result


def filter_form_schema(schema: dict, permissions: dict[str, str]) -> dict:
    result = copy.deepcopy(schema or {"fields": []})
    fields = []
    for field in result.get("fields", []):
        key = field.get("key")
        mode = permissions.get(key, "read")
        if mode == "hidden":
            continue
        field = copy.deepcopy(field)
        field["permission"] = mode
        fields.append(field)
    result["fields"] = fields
    return result


def filter_form_data(schema: dict, data: dict, permissions: dict[str, str]) -> dict:
    data = data or {}
    visible = {
        field.get("key")
        for field in (schema or {}).get("fields", [])
        if permissions.get(field.get("key"), "read") != "hidden"
    }
    return {k: v for k, v in data.items() if k in visible}


def _coerce_value(field: dict, value: Any) -> Any:
    key = field["key"]
    label = field.get("label") or key
    field_type = field["type"]
    validation = field.get("validation") or {}

    if field_type in ("input", "textarea", "rich_text", "link"):
        if not isinstance(value, str):
            raise ValueError(f"字段「{label}」必须是文本")
        max_length = validation.get("max_length")
        if max_length and len(value) > int(max_length):
            raise ValueError(f"字段「{label}」长度不能超过 {max_length}")
        pattern = validation.get("pattern")
        if pattern and not re.fullmatch(str(pattern), value):
            raise ValueError(f"字段「{label}」格式不正确")
        return value

    if field_type == "email":
        if not isinstance(value, str) or (value and not EMAIL_RE.match(value)):
            raise ValueError(f"字段「{label}」邮箱格式不正确")
        return value

    if field_type == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"字段「{label}」必须是数字")
        minimum = validation.get("min")
        maximum = validation.get("max")
        if minimum is not None and value < minimum:
            raise ValueError(f"字段「{label}」不能小于 {minimum}")
        if maximum is not None and value > maximum:
            raise ValueError(f"字段「{label}」不能大于 {maximum}")
        return value

    if field_type == "switch":
        if not isinstance(value, bool):
            raise ValueError(f"字段「{label}」必须是布尔值")
        return value

    if field_type in ("select", "radio"):
        options = field.get("options") or []
        if options:
            allowed = {str(item.get("value")) for item in options}
            if str(value) not in allowed:
                raise ValueError(f"字段「{label}」取值不在可选项内")
        return value

    if field_type == "checkbox":
        if not isinstance(value, list):
            raise ValueError(f"字段「{label}」必须是数组")
        options = field.get("options") or []
        if options:
            allowed = {str(item.get("value")) for item in options}
            for item in value:
                if str(item) not in allowed:
                    raise ValueError(f"字段「{label}」包含无效选项")
        return value

    if field_type in ("date", "datetime"):
        if not isinstance(value, str):
            raise ValueError(f"字段「{label}」必须是日期字符串")
        return value

    if field_type == "user":
        if isinstance(value, bool):
            raise ValueError(f"字段「{label}」必须是用户 ID")
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(f"字段「{label}」必须是用户 ID")

    if field_type == "users":
        if not isinstance(value, list):
            raise ValueError(f"字段「{label}」必须是用户 ID 数组")
        result = []
        for item in value:
            if isinstance(item, bool):
                raise ValueError(f"字段「{label}」包含无效用户 ID")
            try:
                result.append(int(item))
            except (TypeError, ValueError):
                raise ValueError(f"字段「{label}」包含无效用户 ID")
        return result

    if field_type in ("asset", "project", "alert", "release"):
        if isinstance(value, bool):
            raise ValueError(f"字段「{label}」必须是整数编号")
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValueError(f"字段「{label}」必须是整数编号")

    return value


def validate_form_data(
    schema: dict,
    data: Any,
    *,
    existing: dict | None = None,
    partial: bool = False,
    editable_keys: set[str] | None = None,
) -> dict:
    """校验并清洗表单数据，返回只包含 schema 中定义字段的结果。"""
    schema = schema or {"fields": []}
    fields = schema.get("fields", [])
    field_map = {field["key"]: field for field in fields}
    data = data or {}
    if not isinstance(data, dict):
        raise ValueError("表单数据必须是 JSON 对象")

    if editable_keys is not None:
        for key in data:
            if key in field_map and key not in editable_keys:
                label = field_map[key].get("label") or key
                raise ValueError(f"字段「{label}」在当前节点不允许编辑")

    base = dict(existing or {}) if partial else {}
    merged = dict(base)
    for key, value in data.items():
        if key not in field_map:
            continue
        merged[key] = value

    cleaned: dict[str, Any] = {}
    for field in fields:
        key = field["key"]
        label = field.get("label") or key
        if key in merged:
            value = merged[key]
        elif "default" in field and not partial:
            value = field.get("default")
        else:
            value = None
        if _is_empty(value):
            if field.get("required"):
                raise ValueError(f"字段「{label}」必填")
            if field["type"] == "checkbox":
                cleaned[key] = []
            elif field["type"] == "users":
                cleaned[key] = []
            elif field["type"] == "switch" and value is False:
                cleaned[key] = False
            elif value == "":
                cleaned[key] = ""
            else:
                cleaned[key] = None
            continue
        cleaned[key] = _coerce_value(field, value)
    return cleaned


def _get_context_value(context: dict, path: str) -> Any:
    if not path:
        return None
    current: Any = context
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
        if current is None:
            return None
    return current


def evaluate_condition(condition: Any, context: dict) -> bool:
    """JSON 条件 DSL 求值，禁止执行任意代码。"""
    if condition is None:
        return True
    if isinstance(condition, bool):
        return condition
    if not isinstance(condition, dict):
        return bool(condition)
    if "all" in condition:
        return all(evaluate_condition(item, context) for item in condition.get("all") or [])
    if "any" in condition:
        return any(evaluate_condition(item, context) for item in condition.get("any") or [])
    if "not" in condition:
        return not evaluate_condition(condition.get("not"), context)

    field = condition.get("field")
    if not field:
        return False
    op = str(condition.get("op") or "eq")
    expected = condition.get("value")
    actual = _get_context_value(context, str(field))

    try:
        if op == "eq":
            return str(actual) == str(expected) if isinstance(actual, (int, float)) and isinstance(expected, str) else actual == expected
        if op == "ne":
            return actual != expected
        if op == "in":
            return bool(expected) and actual in expected
        if op == "not_in":
            return expected is not None and actual not in expected
        if op == "gt":
            return actual is not None and actual > expected
        if op == "gte":
            return actual is not None and actual >= expected
        if op == "lt":
            return actual is not None and actual < expected
        if op == "lte":
            return actual is not None and actual <= expected
        if op == "contains":
            return actual is not None and expected in actual
        if op == "not_contains":
            return actual is None or expected not in actual
        if op == "exists":
            return (actual is not None and actual != "") == bool(expected if expected is not None else True)
        if op == "is_empty":
            return _is_empty(actual) == bool(expected if expected is not None else True)
    except TypeError:
        return False
    return False


def validate_flow_model(flow_model: Any) -> dict:
    if not isinstance(flow_model, dict):
        raise ValueError("流程模型必须是 JSON 对象")
    nodes = flow_model.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("流程模型必须包含 nodes 数组")

    node_map: dict[str, dict] = {}
    starts = []
    for raw in nodes:
        if not isinstance(raw, dict):
            raise ValueError("流程节点格式错误")
        node_id = str(raw.get("id") or "").strip()
        if not node_id:
            raise ValueError("流程节点缺少 id")
        if node_id in node_map:
            raise ValueError(f"流程节点 id 重复：{node_id}")
        node_type = str(raw.get("type") or "")
        if node_type not in ALLOWED_NODE_TYPES:
            raise ValueError(f"节点 {node_id} 类型不支持：{node_type}")
        if not raw.get("name"):
            raise ValueError(f"节点 {node_id} 缺少名称")
        node_map[node_id] = raw
        if node_type == "start":
            starts.append(node_id)

    if len(starts) != 1:
        raise ValueError("流程必须有且只有一个开始节点")
    if not any(node.get("type") == "end" for node in nodes):
        raise ValueError("流程至少需要一个结束节点")

    def check_next(node_id: str, target: Any, label: str = "next"):
        if not isinstance(target, str) or not target:
            raise ValueError(f"节点 {node_id} 缺少 {label}")
        if target not in node_map:
            raise ValueError(f"节点 {node_id} 的 {label} 指向不存在的节点：{target}")

    from .candidates import get_strategy, validate_strategy_config

    for node in nodes:
        node_id = node["id"]
        node_type = node["type"]
        if node_type == "end":
            continue
        if node_type in ("start", "cc", "delay"):
            if node_type != "delay" or not node.get("next"):
                check_next(node_id, node.get("next"))
            if node_type == "cc":
                candidate = node.get("candidate")
                if not isinstance(candidate, dict) or not candidate.get("strategy"):
                    raise ValueError(f"抄送节点 {node_id} 缺少抄送人策略")
                strategy = get_strategy(str(candidate.get("strategy")))
                if strategy is None:
                    raise ValueError(f"抄送节点 {node_id} 的策略不存在：{candidate.get('strategy')}")
                validate_strategy_config(strategy, candidate.get("param") or {})
            if node_type == "delay":
                seconds = node.get("seconds")
                if not isinstance(seconds, (int, float)) or seconds <= 0:
                    raise ValueError(f"延迟节点 {node_id} 需要正数 seconds")
                if node.get("next"):
                    check_next(node_id, node.get("next"))
        elif node_type == "approval":
            check_next(node_id, node.get("next"))
            mode = node.get("approval_mode") or "any"
            if mode not in APPROVAL_MODES:
                raise ValueError(f"审批节点 {node_id} 审批模式不合法：{mode}")
            candidate = node.get("candidate")
            if not isinstance(candidate, dict) or not candidate.get("strategy"):
                raise ValueError(f"审批节点 {node_id} 缺少审批人策略")
            strategy = get_strategy(str(candidate.get("strategy")))
            if strategy is None:
                raise ValueError(f"审批节点 {node_id} 的审批人策略不存在：{candidate.get('strategy')}")
            validate_strategy_config(strategy, candidate.get("param") or {})
            empty_policy = node.get("empty_policy")
            if empty_policy:
                if not isinstance(empty_policy, dict) or not empty_policy.get("strategy"):
                    raise ValueError(f"审批节点 {node_id} 的空审批人策略格式错误")
                empty_strategy = empty_policy.get("strategy")
                if empty_strategy not in ("AUTO_APPROVE", "AUTO_REJECT"):
                    empty_obj = get_strategy(str(empty_strategy))
                    if empty_obj is None:
                        raise ValueError(f"审批节点 {node_id} 的空审批人策略不存在：{empty_strategy}")
                    validate_strategy_config(empty_obj, empty_policy.get("param") or {})
            reject_policy = node.get("reject_policy") or "terminate"
            if isinstance(reject_policy, str):
                if reject_policy not in ("terminate", "return_start"):
                    raise ValueError(f"审批节点 {node_id} 的驳回策略不合法：{reject_policy}")
            elif isinstance(reject_policy, dict):
                policy_type = reject_policy.get("type")
                if policy_type not in ("terminate", "return_start", "return_node"):
                    raise ValueError(f"审批节点 {node_id} 的驳回策略类型不合法")
                if policy_type == "return_node":
                    target = reject_policy.get("target")
                    if target != "start" and target not in node_map:
                        raise ValueError(f"审批节点 {node_id} 的驳回目标不存在：{target}")
            else:
                raise ValueError(f"审批节点 {node_id} 的驳回策略格式错误")
            permissions = node.get("form_permissions")
            if permissions is not None and not isinstance(permissions, dict):
                raise ValueError(f"审批节点 {node_id} 的 form_permissions 必须是对象")
            timeout = node.get("timeout")
            if timeout is not None and not isinstance(timeout, dict):
                raise ValueError(f"审批节点 {node_id} 的 timeout 必须是对象")
        elif node_type == "condition":
            branches = node.get("branches")
            if not isinstance(branches, list) or not branches:
                raise ValueError(f"条件节点 {node_id} 至少需要一个分支")
            has_default = False
            for index, branch in enumerate(branches):
                if not isinstance(branch, dict):
                    raise ValueError(f"条件节点 {node_id} 第 {index + 1} 个分支格式错误")
                if branch.get("default"):
                    has_default = True
                check_next(node_id, branch.get("next"), f"branches[{index}].next")
            if not has_default:
                raise ValueError(f"条件节点 {node_id} 需要默认分支")
    return flow_model
