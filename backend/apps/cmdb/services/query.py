"""组合查询：把前端传来的平铺条件列表翻译为 Q 对象（基于 EAV 子查询）。

spec 形如：
{
    "logic": "and" | "or",
    "conditions": [
        {"field": "name", "op": "contains", "value": "web", "not": false,
         "logic": "and"},
        ...
    ]
}

每个条件可带 logic（与上一个条件的连接关系），缺省用顶层 logic；
整体按顺序从左到右组合。
"""
from django.db.models import Q

from ..models import InstanceValue

MAX_CONDITIONS = 20

TEXT_OPS = {"contains", "not_contains", "eq", "ne", "starts", "ends",
            "empty", "not_empty"}
NUM_OPS = {"eq", "ne", "gt", "gte", "lt", "lte", "empty", "not_empty"}
DATE_OPS = {"eq", "ne", "gt", "gte", "lt", "lte", "empty", "not_empty"}
BOOL_OPS = {"eq", "empty", "not_empty"}
ENUM_OPS = {"eq", "ne", "empty", "not_empty"}
ENUM_MULTI_OPS = {"contains", "not_contains", "empty", "not_empty"}

TEXT_TYPES = {"char", "text", "url", "time", "password"}
NUM_TYPES = {"int", "float", "ref"}
DATE_TYPES_SET = {"date", "datetime"}

# 取反类操作符统一改写为「正向操作符 + 取反」
_NEGATED = {"not_contains": "contains", "ne": "eq"}

_CHAR_LOOKUP = {
    "contains": "icontains", "eq": "iexact",
    "starts": "istartswith", "ends": "iendswith",
}
_CMP_LOOKUP = {"eq": "exact", "gt": "gt", "gte": "gte", "lt": "lt", "lte": "lte"}


class QueryError(ValueError):
    """查询条件不合法，消息可直接返回给前端。"""


def _ops_for(field):
    ft = field.field_type
    if ft in TEXT_TYPES:
        return TEXT_OPS
    if ft in NUM_TYPES:
        return NUM_OPS
    if ft in DATE_TYPES_SET:
        return DATE_OPS
    if ft == "bool":
        return BOOL_OPS
    if ft == "enum":
        return ENUM_OPS
    if ft == "enum_multi":
        return ENUM_MULTI_OPS
    return set()  # json 等类型不支持筛选


def _nonempty_ids(field):
    """该字段有非空值的实例 id 子查询。"""
    col = field.value_column
    qs = InstanceValue.objects.filter(field=field).exclude(
        **{f"{col}__isnull": True}
    )
    if col == "value_char":
        qs = qs.exclude(value_char="")
    return qs.values("instance_id")


def _coerce(field, value):
    col = field.value_column
    if col == "value_int":
        try:
            return int(value)
        except (TypeError, ValueError):
            raise QueryError(f"字段「{field.name}」需要整数")
    if col == "value_float":
        try:
            return float(value)
        except (TypeError, ValueError):
            raise QueryError(f"字段「{field.name}」需要数字")
    if col == "value_bool":
        if isinstance(value, str):
            return value.strip().lower() in ("true", "1", "yes", "是")
        return bool(value)
    if field.field_type == "enum_multi":
        # JSONField contains 需要一个列表
        return [value]
    return value


def _lookup_key(field, op, value):
    col = field.value_column
    if col == "value_char":
        return f"{col}__{_CHAR_LOOKUP[op]}"
    if col == "value_json":
        return f"{col}__contains"
    if col == "value_datetime":
        # 只给日期（YYYY-MM-DD）时按「天」比较
        base = f"{col}__date" if isinstance(value, str) and len(value) == 10 else col
        suffix = _CMP_LOOKUP[op]
        return base if suffix == "exact" else f"{base}__{suffix}"
    suffix = _CMP_LOOKUP[op]
    return col if suffix == "exact" else f"{col}__{suffix}"


def _condition_q(field, cond):
    op = cond.get("op")
    if op not in _ops_for(field):
        raise QueryError(f"字段「{field.name}」不支持操作符 {op!r}")

    if op in ("empty", "not_empty"):
        ids = _nonempty_ids(field)
        q = Q(id__in=ids) if op == "not_empty" else ~Q(id__in=ids)
    else:
        value = cond.get("value")
        if value is None or (isinstance(value, str) and not value.strip()):
            raise QueryError(f"字段「{field.name}」缺少比较值")
        value = _coerce(field, value)
        positive = _NEGATED.get(op, op)
        key = _lookup_key(field, positive, value)
        q = Q(id__in=InstanceValue.objects.filter(
            field=field, **{key: value}
        ).values("instance_id"))
        if op in _NEGATED:
            q = ~q

    if cond.get("not"):
        q = ~q
    return q


def build_filter_q(model, spec, readable_fields):
    """把组合查询 spec 翻译成 Q。readable_fields：用户可读的 ModelField 列表，
    只允许对可读字段筛选，防止借过滤探测无权限字段的值。

    每个条件可带 logic（and/or，表示与上一个条件的连接关系），
    缺省时用 spec 顶层的 logic；整体按顺序从左到右组合。"""
    if not isinstance(spec, dict):
        raise QueryError("query 必须是 JSON 对象")
    default_logic = spec.get("logic", "and")
    if default_logic not in ("and", "or"):
        raise QueryError("logic 只能是 and / or")
    conditions = spec.get("conditions")
    if not isinstance(conditions, list) or not conditions:
        raise QueryError("conditions 必须是非空数组")
    if len(conditions) > MAX_CONDITIONS:
        raise QueryError(f"条件最多 {MAX_CONDITIONS} 条")

    fields = {f.code: f for f in readable_fields}
    q = None
    for cond in conditions:
        if not isinstance(cond, dict):
            raise QueryError("条件格式错误")
        field = fields.get(cond.get("field"))
        if field is None:
            raise QueryError(f"字段不可用于筛选: {cond.get('field')}")
        cq = _condition_q(field, cond)
        if q is None:
            q = cq
            continue
        connector = cond.get("logic", default_logic)
        if connector not in ("and", "or"):
            raise QueryError("条件的 logic 只能是 and / or")
        q = q & cq if connector == "and" else q | cq
    return q if q is not None else Q()
