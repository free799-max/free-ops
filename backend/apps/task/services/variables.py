"""变量定义、合并、校验与渲染。

优先级（低 -> 高）：
  schema 默认值 < 环境变量集 < 运行时输入 < 平台内置变量

敏感值只允许两种来源：变量定义 sensitive=true，或值为 secret://<id>。
变量本身不落库明文快照；执行时才解析密钥。
"""

import json
import re

import yaml
from jinja2 import Environment, StrictUndefined

VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLACEHOLDER_RE = re.compile(
    r"\$\{([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)?)\}")
VARIABLE_TYPES = {
    "string", "text", "number", "bool", "choice", "secret", "cmdb",
}
INTERNAL_PREFIX = "TASK_"


class VariableError(ValueError):
    pass


def validate_schema(schema) -> list[str]:
    if schema in (None, ""):
        return []
    if not isinstance(schema, list):
        return ["变量定义应为数组"]
    errors = []
    names = set()
    for index, item in enumerate(schema):
        if not isinstance(item, dict):
            errors.append(f"第 {index + 1} 个变量应为对象")
            continue
        name = str(item.get("name") or "")
        if not VAR_NAME_RE.match(name):
            errors.append(f"变量名非法: {name!r}")
        elif name in names:
            errors.append(f"变量名重复: {name}")
        names.add(name)
        vtype = item.get("type", "string")
        if vtype not in VARIABLE_TYPES:
            errors.append(f"变量 {name} 类型非法: {vtype}")
        if vtype == "cmdb":
            errors.append(f"变量 {name} 的 cmdb 类型将在下一阶段接入")
        choices = item.get("choices")
        if choices is not None and not isinstance(choices, list):
            errors.append(f"变量 {name} 的 choices 应为数组")
    return errors


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    raise VariableError(f"无法转换为布尔值: {value!r}")


def coerce_value(name: str, vtype: str, value):
    if vtype in ("string", "text", "secret", "cmdb"):
        return "" if value is None else str(value)
    if vtype == "number":
        if isinstance(value, bool):
            raise VariableError(f"变量 {name} 需要数字，收到布尔值")
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise VariableError(f"变量 {name} 需要数字: {value!r}") from exc
        return int(number) if number.is_integer() else number
    if vtype == "bool":
        return _to_bool(value)
    return value


def build_context(template, inputs=None, *, builtins=None):
    """按优先级合并变量，返回 (context, sensitive_names, errors)。

    环境变量集允许补充 schema 之外的变量；运行时输入同样可以补充。
    """
    inputs = inputs or {}
    schema = template.variable_schema or []
    env_vars = (
        template.environment.variables
        if template.environment and isinstance(template.environment.variables, dict)
        else {}
    )

    merged = {}
    sensitive = set()
    for item in schema:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not name:
            continue
        if item.get("default") is not None:
            merged[name] = item["default"]
        if item.get("sensitive") or item.get("type") == "secret":
            sensitive.add(name)

    merged.update(env_vars)
    merged.update(inputs)

    errors = []
    schema_by_name = {
        item.get("name"): item for item in schema
        if isinstance(item, dict) and item.get("name")
    }
    for name, value in list(merged.items()):
        item = schema_by_name.get(name, {})
        vtype = item.get("type", "string")
        if vtype == "cmdb":
            errors.append(f"变量 {name} 的 cmdb 类型将在下一阶段接入")
            continue
        try:
            merged[name] = coerce_value(name, vtype, value)
        except VariableError as exc:
            errors.append(str(exc))

    for item in schema:
        if not isinstance(item, dict) or not item.get("name"):
            continue
        name = item["name"]
        value = merged.get(name)
        if item.get("required") and (value is None or value == ""):
            errors.append(f"缺少必填变量: {name}")
            continue
        choices = item.get("choices")
        if choices and value not in choices:
            errors.append(f"变量 {name} 取值不在可选范围内: {value!r}")
        pattern = item.get("pattern")
        if pattern and value not in (None, "") and not re.match(str(pattern), str(value)):
            errors.append(f"变量 {name} 不匹配校验规则: {pattern}")

    for name in sensitive:
        value = merged.get(name)
        if value not in (None, "") and not (
                isinstance(value, str) and value.startswith("secret://")):
            errors.append(
                f"敏感变量 {name} 必须使用 secret:// 引用密钥库，禁止明文落库")

    for name, value in (builtins or {}).items():
        merged[name] = value

    return merged, sensitive, errors


def validate_input_values(schema, inputs=None) -> tuple[dict, set]:
    """按变量 schema 严格校验一组输入（不接受未声明键），供任务流入口使用。"""
    if inputs in (None, ""):
        inputs = {}
    if not isinstance(inputs, dict):
        raise VariableError("inputs 应为对象")
    schema = schema or []
    errors = validate_schema(schema)
    items = {
        item["name"]: item for item in schema
        if isinstance(item, dict) and item.get("name")
    }
    extra = sorted(set(inputs) - set(items))
    if extra:
        errors.append("存在未声明的输入变量: " + ", ".join(extra))
    merged = {}
    sensitive = set()
    for name, item in items.items():
        if item.get("default") is not None:
            merged[name] = item["default"]
        if item.get("sensitive") or item.get("type") == "secret":
            sensitive.add(name)
    merged.update(inputs)
    for name, value in list(merged.items()):
        vtype = items.get(name, {}).get("type", "string")
        try:
            merged[name] = coerce_value(name, vtype, value)
        except VariableError as exc:
            errors.append(str(exc))
    for name, item in items.items():
        value = merged.get(name)
        if item.get("required") and (value is None or value == ""):
            errors.append(f"缺少必填变量: {name}")
            continue
        choices = item.get("choices")
        if choices and value is not None and value != "" and value not in choices:
            errors.append(f"变量 {name} 取值不在可选范围内: {value!r}")
        pattern = item.get("pattern")
        if pattern and value not in (None, "") and not re.match(str(pattern), str(value)):
            errors.append(f"变量 {name} 不匹配校验规则: {pattern}")
    for name in sensitive:
        value = merged.get(name)
        if value not in (None, "") and not (
                isinstance(value, str) and value.startswith("secret://")):
            errors.append(
                f"敏感变量 {name} 必须使用 secret:// 引用密钥库，禁止明文落库")
    if errors:
        raise VariableError("; ".join(errors))
    return merged, sensitive


def snapshot_context(context, sensitive_names) -> dict:
    """落库用快照：敏感变量掩码，secret:// 引用可以保留用于审计。"""
    snapshot = {}
    for name, value in (context or {}).items():
        if name in sensitive_names and not (
                isinstance(value, str) and value.startswith("secret://")):
            snapshot[name] = "***"
        else:
            snapshot[name] = value
    return snapshot


def _jinja_env():
    env = Environment(undefined=StrictUndefined, autoescape=False)

    def to_yaml(value):
        return yaml.safe_dump(value, allow_unicode=True, sort_keys=False).rstrip()

    def nindent(value, width=2):
        text = str(value)
        pad = " " * int(width)
        return "\n" + "\n".join(pad + line for line in text.splitlines())

    env.filters["to_yaml"] = to_yaml
    env.filters["nindent"] = nindent
    env.filters["quote"] = lambda value: json.dumps(value, ensure_ascii=False)
    return env


def render_text(text: str, context: dict) -> str:
    """先 Jinja 决定结构，再替换 ${VAR} 填值。"""
    try:
        rendered = _jinja_env().from_string(text or "").render(**context)
    except Exception as exc:  # jinja2 的异常类型较杂，统一转成配置错误
        raise VariableError(f"Jinja 渲染失败: {exc}") from exc

    def repl(match):
        key = match.group(1)
        if key not in context:
            return match.group(0)
        value = context[key]
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, (dict, list)):
            return json.dumps(value, ensure_ascii=False)
        return "" if value is None else str(value)

    return PLACEHOLDER_RE.sub(repl, rendered)


def render_file(path, context: dict) -> str:
    from pathlib import Path

    return render_text(Path(path).read_text(encoding="utf-8"), context)


def engine_variables(context: dict) -> dict:
    """去掉平台内置变量，得到交给引擎的变量集合。"""
    return {
        key: value for key, value in (context or {}).items()
        if not key.startswith(INTERNAL_PREFIX) and key != "_cmdb"
    }
