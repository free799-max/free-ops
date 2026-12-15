"""CMDB 查询工具（只读）。"""

import asyncio
import json

from .base import (
    Tool, ToolContext, ToolError, api_get, compact_instance,
)

MAX_FIELD_OPTIONS = 30


async def _fetch_models(ctx: ToolContext) -> list[dict]:
    data = await api_get(ctx, "/api/cmdb/models/")
    if isinstance(data, dict):
        return data.get("list") or []
    return data or []


async def list_models(ctx: ToolContext, args: dict) -> dict:
    models = await _fetch_models(ctx)
    keyword = (args.get("keyword") or "").strip().lower()
    rows = []
    for model in models:
        if keyword and keyword not in (
            f"{model.get('code', '')} {model.get('name', '')}".lower()
        ):
            continue
        rows.append({
            "code": model.get("code"),
            "name": model.get("name"),
            "instance_count": model.get("instance_count", 0),
            "subscribed": model.get("subscribed"),
        })
    return {"total": len(rows), "rows": rows[:50],
            "truncated": len(rows) > 50}


async def describe_model(ctx: ToolContext, args: dict) -> dict:
    code = (args.get("model_code") or "").strip()
    if not code:
        raise ToolError("model_code 不能为空")
    models = await _fetch_models(ctx)
    model = next((item for item in models if item.get("code") == code), None)
    if model is None:
        raise ToolError(f"模型 {code} 不存在，请先调用 cmdb_list_models")
    fields = []
    for field in model.get("fields") or []:
        options = field.get("options") or []
        fields.append({
            "code": field.get("code"),
            "name": field.get("name"),
            "field_type": field.get("field_type"),
            "required": field.get("required"),
            "ref_model_code": field.get("ref_model_code"),
            "group": (field.get("group_name") or field.get("group") or ""),
            "options": [
                {"label": opt.get("label"), "value": opt.get("value")}
                for opt in (options if isinstance(options, list) else [])[
                    :MAX_FIELD_OPTIONS
                ]
            ] or None,
        })
    return {
        "code": model.get("code"),
        "name": model.get("name"),
        "instance_count": model.get("instance_count", 0),
        "display_field_code": model.get("display_field_code"),
        "fields": fields,
    }


async def query_instances(ctx: ToolContext, args: dict) -> dict:
    model = (args.get("model_code") or "").strip()
    if not model:
        raise ToolError("model_code 不能为空")

    params: dict = {
        "model": model,
        "page": max(int(args.get("page") or 1), 1),
        "page_size": min(max(int(args.get("page_size") or 20), 1), 50),
    }
    keyword = (args.get("keyword") or "").strip()
    if keyword:
        params["search"] = keyword

    filters = args.get("filters") or {}
    if not isinstance(filters, dict):
        raise ToolError("filters 必须是对象，如 {\"status\": \"running\"}")
    for key, value in filters.items():
        if value is None or value == "":
            continue
        if isinstance(value, bool):
            # 扁平过滤对 bool 不友好，统一交给 query
            continue
        if isinstance(value, (dict, list)):
            raise ToolError(f"filters.{key} 只支持标量，复杂条件请用 query")
        params[str(key)] = value

    conditions = list((args.get("query") or {}).get("conditions") or [])
    for key, value in filters.items():
        if isinstance(value, bool):
            conditions.append({
                "field": key,
                "op": "eq",
                "value": "true" if value else "false",
            })
    if conditions:
        logic = (args.get("query") or {}).get("logic") or "and"
        params["query"] = json.dumps(
            {"logic": logic, "conditions": conditions[:20]},
            ensure_ascii=False,
        )

    data = await api_get(ctx, "/api/cmdb/instances/", params=params)
    rows = data.get("list") if isinstance(data, dict) else data
    return {
        "model": model,
        "total": (data or {}).get("total", len(rows or [])),
        "rows": [compact_instance(row) for row in (rows or [])[:20]],
        "truncated": len(rows or []) > 20,
        "page": params["page"],
        "page_size": params["page_size"],
    }


async def get_instance(ctx: ToolContext, args: dict) -> dict:
    instance_id = args.get("instance_id")
    if not instance_id:
        raise ToolError("instance_id 不能为空")
    data = await api_get(ctx, f"/api/cmdb/instances/{instance_id}/")
    return compact_instance(data or {})


def _relation_row(row: dict, instance_id: int) -> dict:
    inbound = row.get("target") == instance_id
    if inbound and not row.get("relation_is_symmetric"):
        relation_name = row.get("relation_inverse_name") or row.get("relation_name")
    else:
        relation_name = row.get("relation_name")
    return {
        "id": row.get("id"),
        "direction": "inbound" if inbound else "outbound",
        "relation": relation_name,
        "relation_code": row.get("relation_code"),
        "source": row.get("source"),
        "source_display": row.get("source_display"),
        "source_model": row.get("source_model_name"),
        "target": row.get("target"),
        "target_display": row.get("target_display"),
        "target_model": row.get("target_model_name"),
    }


async def instance_relations(ctx: ToolContext, args: dict) -> dict:
    instance_id = args.get("instance_id")
    if not instance_id:
        raise ToolError("instance_id 不能为空")
    data = await api_get(ctx, f"/api/cmdb/instances/{instance_id}/relations/")
    direction = (args.get("direction") or "both").lower()
    rows = [_relation_row(row, instance_id) for row in (data or [])]
    if direction == "outbound":
        rows = [row for row in rows if row["direction"] == "outbound"]
    elif direction == "inbound":
        rows = [row for row in rows if row["direction"] == "inbound"]
    return {"instance_id": instance_id, "total": len(rows),
            "rows": rows[:50], "truncated": len(rows) > 50}


async def relation_graph(ctx: ToolContext, args: dict) -> dict:
    instance_id = args.get("instance_id")
    if not instance_id:
        raise ToolError("instance_id 不能为空")
    depth = min(max(int(args.get("depth") or 1), 1), 2)
    max_nodes = min(max(int(args.get("max_nodes") or 20), 2), 30)

    nodes: dict[int, dict] = {}
    edges: dict[int, dict] = {}
    frontier = [instance_id]
    truncated = False

    async def load(node_id: int):
        try:
            return await api_get(
                ctx, f"/api/cmdb/instances/{node_id}/relations/"
            )
        except ToolError:
            return []

    for level in range(depth):
        if not frontier:
            break
        results = await asyncio.gather(*[load(node_id) for node_id in frontier])
        next_frontier = []
        for node_id, relations in zip(frontier, results):
            for row in relations or []:
                link = _relation_row(row, node_id)
                edges.setdefault(row.get("id"), link)
                for side in ("source", "target"):
                    peer_id = row.get(side)
                    if peer_id and peer_id not in nodes:
                        if len(nodes) >= max_nodes:
                            truncated = True
                            continue
                        nodes[peer_id] = {
                            "id": peer_id,
                            "display_name": row.get(f"{side}_display"),
                            "model": row.get(f"{side}_model_name"),
                        }
                        next_frontier.append(peer_id)
        frontier = next_frontier

    return {
        "root": instance_id,
        "depth": depth,
        "nodes": list(nodes.values()),
        "edges": list(edges.values())[:100],
        "truncated": truncated or len(edges) > 100,
    }


TOOLS = [
    Tool(
        name="cmdb_list_models",
        description=(
            "列出 CMDB 资产模型（主机、项目、系统、数据库等），返回模型 code、名称、"
            "实例数和当前用户是否订阅。查资产前先调用它确认模型是否存在。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "keyword": {"type": "string", "description": "按模型 code/名称模糊过滤"},
            },
        },
        handler=list_models,
    ),
    Tool(
        name="cmdb_describe_model",
        description=(
            "查看某个资产模型的字段定义（字段 code、类型、是否必填、枚举值、引用模型）。"
            "不确定字段名时先调用它，不要猜测。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "model_code": {"type": "string", "description": "模型 code，如 vm、project"},
            },
            "required": ["model_code"],
        },
        handler=describe_model,
    ),
    Tool(
        name="cmdb_query_instances",
        description=(
            "按模型查询资产实例。简单过滤用 filters（字段等值/模糊），复杂条件用 query"
            "（and/or、比较、取反、空值）。keyword 只搜索 name 字段。返回 display_name、"
            "字段值和引用显示名 ref_display。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "model_code": {"type": "string"},
                "keyword": {"type": "string", "description": "按名称模糊搜索"},
                "filters": {
                    "type": "object",
                    "description": "字段等值过滤，如 {\"status\":\"running\"}",
                    "additionalProperties": True,
                },
                "query": {
                    "type": "object",
                    "description": (
                        "组合查询：{logic:'and'|'or', conditions:[{field, op, value}]}，"
                        "op 支持 eq/ne/contains/gt/gte/lt/lte/empty/not_empty 等"
                    ),
                },
                "page": {"type": "integer", "minimum": 1},
                "page_size": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["model_code"],
        },
        handler=query_instances,
    ),
    Tool(
        name="cmdb_get_instance",
        description="按实例 id 查资产详情，包含引用字段的中文显示名 ref_display。",
        parameters={
            "type": "object",
            "properties": {
                "instance_id": {"type": "integer"},
            },
            "required": ["instance_id"],
        },
        handler=get_instance,
    ),
    Tool(
        name="cmdb_instance_relations",
        description=(
            "查询某个资产实例的全部关联关系（出入向）。用于回答"
            "「这台机器关联了哪些系统/主机」。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "instance_id": {"type": "integer"},
                "direction": {
                    "type": "string",
                    "enum": ["both", "outbound", "inbound"],
                    "description": "默认 both",
                },
            },
            "required": ["instance_id"],
        },
        handler=instance_relations,
    ),
    Tool(
        name="cmdb_relation_graph",
        description=(
            "从某个实例出发做 1~2 跳关系遍历，返回节点与边，适合回答"
            "「这个系统下面有哪些主机/数据库」。节点上限 30。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "instance_id": {"type": "integer"},
                "depth": {"type": "integer", "minimum": 1, "maximum": 2},
                "max_nodes": {"type": "integer", "minimum": 2, "maximum": 30},
            },
            "required": ["instance_id"],
        },
        handler=relation_graph,
    ),
]
