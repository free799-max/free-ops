"""流水线执行上下文解析：参数收集 → CMDB 实例解析 → 脚本占位符渲染。

占位符语法（与前端约定一致）：
  ${VAR}          普通参数 / 内置变量，直接替换为字符串
  ${VAR.field}    cmdb 类型参数，点取 CMDB 实例的字段值（field 为模型字段编码）
未命中的占位符原样保留，便于节点脚本里使用 shell 自身的变量时不冲突
（shell 的 ${VAR} 若与流水线参数同名会被替换，命名时请避开）。
"""

import json
import re

from apps.cmdb.models import AssetInstance
from apps.cmdb.serializers import read_instance_values

VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)?)\}")

VARIABLE_TYPES = {"string", "text", "number", "bool", "choice", "secret", "cmdb"}


def validate_variables(variables):
    """流水线参数定义校验，返回错误信息列表（空列表为合法）。"""
    if not isinstance(variables, list):
        return ["variables 应为数组"]
    errors = []
    names = set()
    for i, var in enumerate(variables):
        if not isinstance(var, dict):
            errors.append(f"第 {i + 1} 个参数应为对象")
            continue
        name = var.get("name") or ""
        if not VAR_NAME_RE.match(name):
            errors.append(f"参数名非法: {name!r}（须为字母/下划线开头的标识符）")
        elif name in names:
            errors.append(f"参数名重复: {name}")
        names.add(name)
        vtype = var.get("type", "string")
        if vtype not in VARIABLE_TYPES:
            errors.append(f"参数 {name} 类型非法: {vtype}")
        if vtype == "cmdb" and not var.get("model_code"):
            errors.append(f"参数 {name} 为 cmdb 类型，缺少 model_code")
    return errors


def builtin_context(pipeline):
    """执行时由系统注入的内置变量。"""
    return {
        "PIPELINE_ID": pipeline.id,
        "PIPELINE_NAME": pipeline.name,
    }


def resolve_instance(instance_id):
    """把 CMDB 实例 ID 解析为完整属性字典；不存在返回 None。"""
    try:
        inst = AssetInstance.objects.select_related("model").get(pk=instance_id)
    except (AssetInstance.DoesNotExist, ValueError, TypeError):
        return None
    row = {
        "id": inst.id,
        "model": inst.model.code,
        "display_name": inst.display_name,
    }
    fields = inst.model.fields.filter(is_active=True)
    row.update(read_instance_values(inst, fields))
    return row


def build_run_context(pipeline, values=None):
    """组装执行上下文。

    values: 触发时传入的参数覆盖值 {NAME: value}，缺省用参数定义里的 default。
    返回 (context, errors)。context 中：
      - 普通参数：ctx[NAME] = 值
      - cmdb 参数：ctx[NAME] = 实例 display_name，
        ctx[NAME.field] = 实例字段值，完整对象在 ctx["_cmdb"][NAME]
    """
    ctx = builtin_context(pipeline)
    errors = []
    values = values or {}
    for var in pipeline.variables or []:
        name = var.get("name")
        vtype = var.get("type", "string")
        raw = values.get(name, var.get("default"))
        if raw is None or raw == "":
            if var.get("required"):
                errors.append(f"缺少必填参数: {name}")
            continue
        if vtype == "cmdb":
            inst = resolve_instance(raw)
            if inst is None:
                errors.append(f"参数 {name} 引用的 CMDB 实例不存在: {raw}")
                continue
            ctx[name] = inst["display_name"]
            for key, val in inst.items():
                if key not in ("id", "model", "display_name"):
                    ctx[f"{name}.{key}"] = val
            ctx.setdefault("_cmdb", {})[name] = inst
        else:
            ctx[name] = raw
    return ctx, errors


def render_script(script, context):
    """用上下文渲染节点脚本中的 ${VAR} / ${VAR.field} 占位符。"""
    def repl(match):
        key = match.group(1)
        if key not in context:
            return match.group(0)
        val = context[key]
        if isinstance(val, bool):
            return "true" if val else "false"
        if isinstance(val, (dict, list)):
            return json.dumps(val, ensure_ascii=False)
        return str(val)

    return PLACEHOLDER_RE.sub(repl, script or "")
