"""任务流 DAG 图模型、绑定表达式、条件 DSL 与发布校验。"""

import copy
import hashlib
import json
import re
from collections import defaultdict, deque

from jinja2 import Environment, StrictUndefined, TemplateSyntaxError

from apps.workflow.schema import evaluate_condition

from .variables import VAR_NAME_RE, validate_schema

NODE_TYPES = {"start", "task", "condition", "delay", "end"}
NODE_ID_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
CONDITION_OPS = {
    "eq", "ne", "in", "not_in", "gt", "gte", "lt", "lte",
    "contains", "not_contains", "exists", "is_empty",
}
REF_ROOTS = {"inputs", "nodes", "flow_run", "trigger"}
BINDING_KEYS = {"literal", "from", "template"}
JINJA_NODE_REF_RE = re.compile(
    r"nodes\.([A-Za-z_][A-Za-z0-9_]*)(?:\.(outputs|status|task_run_id|commit)(?:\.([A-Za-z_][A-Za-z0-9_]*))?)?")

TASK_DATA_KEYS = {
    "label", "template_id", "template_name", "mode", "ref", "inputs",
    "target_hosts", "timeout_seconds", "concurrency_key", "retry", "on_failure",
}


class FlowGraphError(ValueError):
    def __init__(self, errors, warnings=None, graph=None):
        self.errors = errors
        self.warnings = warnings or []
        self.graph = graph
        super().__init__("; ".join(item.get("message", "") for item in self.errors))


def _error(code, message, node_id=None, edge_id=None):
    item = {"code": code, "message": message}
    if node_id:
        item["node_id"] = node_id
    if edge_id:
        item["edge_id"] = edge_id
    return item


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _json_safe(value):
    try:
        json.dumps(value, ensure_ascii=False)
        return True
    except (TypeError, ValueError):
        return False


def _clean_node_data(ntype, raw):
    data = raw if isinstance(raw, dict) else {}
    label = str(data.get("label") or "").strip()
    clean = {"label": label}
    if ntype == "task":
        clean.update({
            "template_id": data.get("template_id"),
            "template_name": str(data.get("template_name") or ""),
            "mode": data.get("mode") or "apply",
            "ref": str(data.get("ref") or ""),
            "inputs": copy.deepcopy(data.get("inputs") or {}),
            "target_hosts": copy.deepcopy(
                data.get("target_hosts") if data.get("target_hosts") is not None else []),
            "timeout_seconds": data.get("timeout_seconds"),
            "concurrency_key": str(data.get("concurrency_key") or ""),
            "retry": copy.deepcopy(data.get("retry") or {}),
            "on_failure": data.get("on_failure") or "stop",
        })
    elif ntype == "condition":
        branches = data.get("branches") if isinstance(data.get("branches"), list) else []
        clean["branches"] = [
            copy.deepcopy(item) for item in branches if isinstance(item, dict)
        ]
    elif ntype == "delay":
        clean["seconds"] = data.get("seconds")
    elif ntype in ("start", "end") and not clean["label"]:
        clean["label"] = "开始" if ntype == "start" else "结束"
    return clean


def normalize_graph(graph):
    """提取设计器图的业务字段，丢弃 selected 等运行时 UI 状态。"""
    if not isinstance(graph, dict):
        raise FlowGraphError([_error("graph_type", "编排图应为 JSON 对象")])
    raw_nodes = graph.get("nodes")
    raw_edges = graph.get("edges")
    errors = []
    if not isinstance(raw_nodes, list):
        errors.append(_error("nodes_type", "nodes 应为数组"))
    if not isinstance(raw_edges, list):
        errors.append(_error("edges_type", "edges 应为数组"))
    if errors:
        raise FlowGraphError(errors)

    nodes = []
    for raw in raw_nodes:
        if not isinstance(raw, dict):
            errors.append(_error("node_type", "节点格式错误"))
            continue
        node_id = str(raw.get("id") or "")
        ntype = str(raw.get("type") or "")
        position = raw.get("position") if isinstance(raw.get("position"), dict) else {}
        try:
            pos_x = round(float(position.get("x", 0)), 2)
            pos_y = round(float(position.get("y", 0)), 2)
        except (TypeError, ValueError):
            pos_x, pos_y = 0, 0
        node = {
            "id": node_id,
            "type": ntype,
            "position": {"x": pos_x, "y": pos_y},
            "data": _clean_node_data(ntype, raw.get("data")),
        }
        if not _json_safe(node["data"]):
            errors.append(_error("node_json", f"节点 {node_id} 的配置不可 JSON 序列化", node_id or None))
        nodes.append(node)

    edges = []
    for index, raw in enumerate(raw_edges or []):
        if not isinstance(raw, dict):
            errors.append(_error("edge_type", "连线格式错误"))
            continue
        source = str(raw.get("source") or "")
        target = str(raw.get("target") or "")
        edge_id = str(raw.get("id") or f"e_{source}_{target}_{index}")
        data = copy.deepcopy(raw.get("data") or {}) if isinstance(raw.get("data") or {}, dict) else {}
        item = {
            "id": edge_id,
            "type": str(raw.get("type") or "custom"),
            "source": source,
            "target": target,
            "data": data,
        }
        for handle in ("sourceHandle", "targetHandle"):
            if raw.get(handle):
                item[handle] = str(raw[handle])
        edges.append(item)
    if errors:
        raise FlowGraphError(errors)
    return {"nodes": nodes, "edges": edges}


def graph_hash(graph) -> str:
    payload = json.dumps(graph, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_binding_tree(value, label, errors, *, node_id=None, in_list=False):
    if isinstance(value, dict) and (set(value) & BINDING_KEYS):
        keys = set(value) - {"optional"}
        if len(keys) != 1:
            errors.append(_error("binding_keys", f"{label} 的绑定对象只能包含 literal/from/template 之一", node_id))
            return
        key = next(iter(keys))
        if "optional" in value and (key != "from" or not isinstance(value["optional"], bool) or in_list):
            errors.append(_error("binding_optional", f"{label} 的 optional 仅可用于字典值的 from 绑定", node_id))
        if key == "from":
            path = value.get("from")
            if not isinstance(path, str) or not path.strip() or any(not p for p in path.split(".")):
                errors.append(_error("binding_from", f"{label} 的 from 路径非法", node_id))
        elif key == "template":
            text = value.get("template")
            if not isinstance(text, str):
                errors.append(_error("binding_template", f"{label} 的 template 应为字符串", node_id))
            else:
                try:
                    Environment(undefined=StrictUndefined).parse(text)
                except TemplateSyntaxError as exc:
                    errors.append(_error("binding_syntax", f"{label} 模板语法错误: {exc.message}", node_id))
        elif not _json_safe(value.get("literal")):
            errors.append(_error("binding_literal", f"{label} 的 literal 不可 JSON 序列化", node_id))
        return
    if isinstance(value, dict):
        for key, item in value.items():
            validate_binding_tree(item, f"{label}.{key}", errors, node_id=node_id, in_list=False)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            validate_binding_tree(item, f"{label}[{index}]", errors, node_id=node_id, in_list=True)
    elif not _json_safe(value):
        errors.append(_error("binding_json", f"{label} 含不可 JSON 序列化的值", node_id))


def _iter_from_refs(value):
    if isinstance(value, dict) and (set(value) & BINDING_KEYS):
        if isinstance(value.get("from"), str):
            yield value["from"]
        if isinstance(value.get("template"), str):
            for match in JINJA_NODE_REF_RE.finditer(value["template"]):
                node_id, field, out_key = match.groups()
                if field == "outputs" and out_key:
                    yield f"nodes.{node_id}.outputs.{out_key}"
                elif field in ("status", "task_run_id", "commit"):
                    yield f"nodes.{node_id}.{field}"
        return
    if isinstance(value, dict):
        for item in value.values():
            yield from _iter_from_refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _iter_from_refs(item)


def validate_condition_expr(cond, label, errors, *, node_id=None, edge_id=None):
    if cond is None or isinstance(cond, bool):
        return
    if not isinstance(cond, dict):
        errors.append(_error("condition_type", f"{label} 条件格式错误", node_id, edge_id))
        return
    if "all" in cond or "any" in cond:
        key = "all" if "all" in cond else "any"
        items = cond.get(key)
        if not isinstance(items, list) or not items:
            errors.append(_error("condition_items", f"{label} 的 {key} 应为非空数组", node_id, edge_id))
            return
        for item in items:
            validate_condition_expr(item, label, errors, node_id=node_id, edge_id=edge_id)
        return
    if "not" in cond:
        validate_condition_expr(cond["not"], label, errors, node_id=node_id, edge_id=edge_id)
        return
    field = cond.get("field")
    op = str(cond.get("op") or "eq")
    if not isinstance(field, str) or not field.strip() or op not in CONDITION_OPS or not _json_safe(cond.get("value")):
        errors.append(_error("condition_leaf", f"{label} 条件比较项不合法", node_id, edge_id))


def _iter_condition_fields(cond):
    if not isinstance(cond, dict):
        return
    if "all" in cond or "any" in cond:
        for item in cond.get("all") or cond.get("any") or []:
            yield from _iter_condition_fields(item)
    elif "not" in cond:
        yield from _iter_condition_fields(cond["not"])
    elif isinstance(cond.get("field"), str):
        yield cond["field"]


def _ref_error_for_path(path, owner_id, ancestors, node_map, input_names, check_ancestor, errors):
    parts = path.split(".")
    if not parts[0] or parts[0] not in REF_ROOTS:
        errors.append(_error("ref_root", f"上下文引用根名称不支持: {path}", owner_id))
        return
    if parts[0] == "inputs":
        if len(parts) < 2 or (input_names is not None and parts[1] not in input_names):
            errors.append(_error("ref_input", f"引用的流程输入变量不存在: {path}", owner_id))
        return
    if parts[0] != "nodes":
        return
    if len(parts) < 3:
        errors.append(_error("ref_node_path", f"节点上下文引用路径不完整: {path}", owner_id))
        return
    source_id, field = parts[1], parts[2]
    if source_id not in node_map:
        errors.append(_error("ref_node_missing", f"引用的节点不存在: {source_id}", owner_id))
        return
    if check_ancestor and source_id not in ancestors.get(owner_id, set()):
        errors.append(_error(
            "ref_not_ancestor", f"节点 {owner_id} 引用了非上游祖先节点 {source_id} 的数据，请补充控制连线",
            owner_id))
        return
    if field in ("status", "task_run_id", "commit"):
        return
    if field != "outputs" or len(parts) < 4:
        errors.append(_error("ref_output_path", f"节点输出引用需指定输出字段: {path}", owner_id))
        return
    out_key = parts[3]
    source_type = node_map[source_id]["type"]
    if source_type in ("start", "end", "delay"):
        errors.append(_error("ref_no_outputs", f"控制节点 {source_id} 没有业务输出可供引用: {path}", owner_id))
    elif source_type == "condition" and out_key != "selected":
        errors.append(_error("ref_cond_output", f"条件节点仅支持引用 outputs.selected: {path}", owner_id))


def _topological_order(node_map, edges):
    indegree = {nid: 0 for nid in node_map}
    outgoing = defaultdict(list)
    for edge in edges:
        source, target = edge["source"], edge["target"]
        if source in node_map and target in node_map:
            outgoing[source].append(target)
            indegree[target] += 1
    queue = deque(sorted(nid for nid, deg in indegree.items() if deg == 0))
    order = []
    while queue:
        nid = queue.popleft()
        order.append(nid)
        for child in sorted(outgoing[nid]):
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    return order, outgoing


def validate_flow_graph(graph, input_schema=None, output_schema=None,
                        *, strict=False, check_templates=False):
    """返回 {valid, graph, errors, warnings}。strict 用于发布和启动。"""
    input_schema = input_schema or []
    output_schema = output_schema or {}
    errors = []
    warnings = []
    try:
        normalized = normalize_graph(graph)
    except FlowGraphError as exc:
        return {"valid": False, "graph": graph if isinstance(graph, dict) else {"nodes": [], "edges": []},
                "errors": exc.errors, "warnings": []}

    schema_errors = validate_schema(input_schema)
    for item in schema_errors:
        errors.append(_error("input_schema", f"输入变量定义错误: {item}"))
    input_names = {
        item.get("name") for item in input_schema
        if isinstance(item, dict) and item.get("name")
    }

    if not isinstance(output_schema, dict):
        errors.append(_error("output_schema", "流程输出映射应为 JSON 对象"))
        output_schema = {}
    else:
        for key, binding in output_schema.items():
            if not VAR_NAME_RE.match(str(key)):
                errors.append(_error("output_name", f"流程输出变量名非法: {key}"))
            validate_binding_tree({key: binding}, "流程输出", errors)

    if len(normalized["nodes"]) > 100:
        errors.append(_error("node_limit", "任务流节点数不能超过 100 个"))
    if len(normalized["edges"]) > 300:
        errors.append(_error("edge_limit", "任务流连线数不能超过 300 条"))

    node_map = {}
    all_node_ids = {
        item.get("id") for item in normalized["nodes"] if isinstance(item, dict)
    }
    starts, ends = [], []
    for node in normalized["nodes"]:
        node_id, ntype, data = node["id"], node["type"], node["data"]
        if not NODE_ID_RE.match(node_id):
            errors.append(_error("node_id", f"节点标识非法（需字母/下划线开头，仅含字母数字下划线）: {node_id!r}"))
            continue
        if node_id in node_map:
            errors.append(_error("node_duplicate", f"节点标识重复: {node_id}", node_id))
            continue
        if ntype not in NODE_TYPES:
            errors.append(_error("node_type_unknown", f"不支持的节点类型: {ntype}", node_id))
            continue
        node_map[node_id] = node
        if ntype == "start":
            starts.append(node_id)
        elif ntype == "end":
            ends.append(node_id)
        if not data.get("label"):
            data["label"] = node_id

        if ntype == "task":
            template_id = data.get("template_id")
            if strict and not _is_int(template_id) or (template_id is not None and not _is_int(template_id)):
                errors.append(_error("template_required", f"节点 {data['label']} 未选择有效的任务模板", node_id))
            elif template_id is not None and template_id <= 0:
                errors.append(_error("template_required", f"节点 {data['label']} 的任务模板 ID 非法", node_id))
            if data["mode"] not in ("apply", "plan"):
                errors.append(_error("mode", f"节点 {data['label']} 执行模式非法", node_id))
            if data["on_failure"] not in ("stop", "continue"):
                errors.append(_error("on_failure", f"节点 {data['label']} 失败策略非法", node_id))
            if not isinstance(data["inputs"], dict):
                errors.append(_error("inputs_type", f"节点 {data['label']} 的 inputs 应为对象", node_id))
            else:
                for key, binding in data["inputs"].items():
                    validate_binding_tree(binding, f"参数 {key}", errors, node_id=node_id)
            validate_binding_tree(data["target_hosts"], "目标主机", errors, node_id=node_id)
            timeout = data.get("timeout_seconds")
            if timeout is not None and (not _is_int(timeout) or timeout < 1 or timeout > 86400):
                errors.append(_error("node_timeout", f"节点 {data['label']} 超时应在 1-86400 秒之间", node_id))
            if len(data.get("concurrency_key") or "") > 255:
                errors.append(_error("concurrency_len", f"节点 {data['label']} 并发键模板过长", node_id))
            retry = data.get("retry") if isinstance(data.get("retry"), dict) else {}
            max_attempts = retry.get("max_attempts", 1)
            interval = retry.get("interval_seconds", 30)
            if not _is_int(max_attempts) or not 1 <= max_attempts <= 10:
                errors.append(_error("retry_attempts", f"节点 {data['label']} 最大尝试次数应在 1-10 之间", node_id))
            if not _is_int(interval) or not 0 <= interval <= 3600:
                errors.append(_error("retry_interval", f"节点 {data['label']} 重试间隔应在 0-3600 秒之间", node_id))
            data["retry"] = {"max_attempts": max_attempts if _is_int(max_attempts) else 1,
                             "interval_seconds": interval if _is_int(interval) else 30}
        elif ntype == "delay":
            seconds = data.get("seconds")
            if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or not 1 <= seconds <= 86400:
                errors.append(_error("delay_seconds", f"节点 {data['label']} 延迟秒数应在 1-86400 之间", node_id))
        elif ntype == "condition":
            branches = data.get("branches") or []
            if not isinstance(branches, list):
                errors.append(_error("branches_type", f"条件节点 {data['label']} 的分支应为数组", node_id))
            else:
                default_count = 0
                targets = []
                for index, branch in enumerate(branches):
                    target = branch.get("target")
                    if not isinstance(target, str) or not target or (strict and target not in all_node_ids):
                        errors.append(_error("branch_target", f"条件节点 {data['label']} 第 {index + 1} 个分支目标非法", node_id))
                    else:
                        targets.append(target)
                    if branch.get("default"):
                        default_count += 1
                    else:
                        validate_condition_expr(
                            branch.get("when"), f"条件节点 {data['label']} 分支", errors, node_id=node_id)
                if strict and (not branches or default_count != 1):
                    errors.append(_error("branch_default", f"条件节点 {data['label']} 必须有且仅有一个默认分支", node_id))
                if len(targets) != len(set(targets)):
                    errors.append(_error("branch_duplicate", f"条件节点 {data['label']} 的分支目标不能重复", node_id))

    edges = []
    edge_ids, pairs = set(), set()
    for edge in normalized["edges"]:
        edge_id = edge["id"]
        source, target = edge["source"], edge["target"]
        if source not in node_map or target not in node_map:
            if strict or source or target:
                errors.append(_error("edge_endpoint", f"连线端点不存在: {source} -> {target}", edge_id=edge_id))
            continue
        if source == target:
            errors.append(_error("edge_self", "不允许节点连接自身", source, edge_id))
            continue
        if edge_id in edge_ids:
            errors.append(_error("edge_duplicate", f"连线 ID 重复: {edge_id}", edge_id=edge_id))
            continue
        if (source, target) in pairs:
            errors.append(_error("edge_pair", f"两个节点之间只允许一条连线: {source} -> {target}", edge_id=edge_id))
            continue
        edge_ids.add(edge_id)
        pairs.add((source, target))
        data = edge.get("data") or {}
        if data.get("condition") is not None:
            validate_condition_expr(data["condition"], "连线条件", errors, edge_id=edge_id)
        edges.append(edge)
    normalized["edges"] = edges

    order, outgoing = _topological_order(node_map, edges)
    incoming = defaultdict(list)
    for edge in edges:
        incoming[edge["target"]].append(edge["source"])

    if strict:
        if len(starts) != 1:
            errors.append(_error("start_count", "任务流必须有且仅有一个开始节点"))
        if len(ends) != 1:
            errors.append(_error("end_count", "任务流必须有且仅有一个结束节点"))
    if len(order) != len(node_map):
        errors.append(_error("cycle", "任务流存在循环依赖，请检查连线方向（一期仅支持 DAG）"))
    else:
        ancestors = {nid: set() for nid in node_map}
        for nid in order:
            for child in outgoing[nid]:
                ancestors[child].update(ancestors[nid] | {nid})
        if strict and len(starts) == 1 and len(ends) == 1:
            start_id, end_id = starts[0], ends[0]
            if incoming[start_id]:
                errors.append(_error("start_incoming", "开始节点不能有入线", start_id))
            if outgoing[end_id]:
                errors.append(_error("end_outgoing", "结束节点不能有出线", end_id))
            reachable = set()
            queue = deque([start_id])
            while queue:
                current = queue.popleft()
                for child in outgoing[current]:
                    if child not in reachable:
                        reachable.add(child)
                        queue.append(child)
            for nid in sorted(set(node_map) - reachable - {start_id}):
                errors.append(_error("unreachable", f"节点无法从开始节点到达: {nid}", nid))
            can_reach_end = {end_id}
            for nid in reversed(order):
                if any(child in can_reach_end for child in outgoing[nid]):
                    can_reach_end.add(nid)
            for nid in sorted(set(node_map) - can_reach_end):
                errors.append(_error("cannot_reach_end", f"节点没有路径到达结束节点: {nid}", nid))

        check_ancestor = strict and check_templates
        for node_id, node in node_map.items():
            ntype, data = node["type"], node["data"]
            if ntype == "task" and isinstance(data.get("inputs"), dict):
                for path in list(_iter_from_refs(data["inputs"])) + list(_iter_from_refs(data["target_hosts"])):
                    _ref_error_for_path(
                        path, node_id, ancestors, node_map, input_names, check_ancestor, errors)
            if ntype == "condition":
                for branch in data.get("branches") or []:
                    for field in _iter_condition_fields(branch.get("when")):
                        _ref_error_for_path(
                            field, node_id, ancestors, node_map, input_names, check_ancestor, errors)
        for edge in edges:
            for field in _iter_condition_fields((edge.get("data") or {}).get("condition")):
                _ref_error_for_path(
                    field, edge["target"], ancestors, node_map, input_names, check_ancestor, errors)

    # 模板存在性、Ansible 目标与输出白名单校验
    if strict and check_templates:
        from apps.task.models import TaskTemplate

        template_ids = {
            node["data"].get("template_id") for node in node_map.values()
            if node["type"] == "task" and _is_int(node["data"].get("template_id"))
        }
        templates = {
            item["id"]: item for item in TaskTemplate.objects.filter(id__in=template_ids).values(
                "id", "name", "engine", "enabled", "output_schema", "variable_schema")
        }
        template_outputs = {
            tid: item["output_schema"] for tid, item in templates.items()
        }
        # 带模板上下文的引用复核（祖先关系已在上面校验过）
        if not any(item["code"] in ("cycle",) for item in errors):
            for node_id, node in node_map.items():
                if node["type"] != "task":
                    continue
                bindings = []
                if isinstance(node["data"].get("inputs"), dict):
                    bindings += list(_iter_from_refs(node["data"]["inputs"]))
                bindings += list(_iter_from_refs(node["data"].get("target_hosts")))
                for path in bindings:
                    parts = path.split(".")
                    if len(parts) >= 4 and parts[0] == "nodes" and parts[2] == "outputs":
                        source = node_map.get(parts[1])
                        if source and source["type"] == "task":
                            allowed_decl = template_outputs.get(source["data"].get("template_id")) or []
                            if allowed_decl and parts[3] not in {x.get("name") for x in allowed_decl}:
                                errors.append(_error(
                                    "ref_output_undeclared",
                                    f"模板未声明输出 {parts[3]}（被节点 {node_id} 引用）", node_id))

        for node_id, node in node_map.items():
            if node["type"] != "task":
                continue
            data = node["data"]
            template = templates.get(data.get("template_id"))
            if not template:
                errors.append(_error("template_missing", f"节点「{data['label']}」选择的任务模板不存在", node_id))
                continue
            data["template_name"] = template["name"]
            if data["mode"] == "plan" and template["engine"] == "internal":
                errors.append(_error("internal_mode", f"内部任务模板节点「{data['label']}」仅支持执行模式", node_id))
            target_value = data.get("target_hosts")
            static_targets = target_value.get("literal") if isinstance(target_value, dict) and set(target_value) == {"literal"} else target_value
            if template["engine"] == "ansible" and isinstance(static_targets, list) and not static_targets:
                errors.append(_error("ansible_targets", f"Ansible 节点「{data['label']}」必须配置目标主机或上游目标绑定", node_id))
            declared_inputs = {
                item.get("name"): item for item in (template["variable_schema"] or [])
                if isinstance(item, dict) and item.get("name")
            }
            if template["engine"] != "internal" and isinstance(data.get("inputs"), dict):
                for name, item in declared_inputs.items():
                    if item.get("required") and item.get("default") is None and name not in data["inputs"]:
                        warnings.append({
                            "code": "unmapped_required_input",
                            "node_id": node_id,
                            "message": f"节点「{data['label']}」未显式映射必填变量 {name}，将依赖环境变量集或运行时补充",
                        })

        # 补充 output_schema 的节点/字段合法性（流程结束映射允许引用任意节点）
        for binding in output_schema.values() if isinstance(output_schema, dict) else []:
            for path in _iter_from_refs(binding):
                parts = path.split(".")
                if parts[0] == "nodes" and len(parts) >= 3 and parts[1] in node_map:
                    src = node_map[parts[1]]
                    if parts[2] == "outputs" and src["type"] == "task":
                        allowed_decl = template_outputs.get(src["data"].get("template_id")) or []
                        if allowed_decl and len(parts) >= 4 and parts[3] not in {x.get("name") for x in allowed_decl}:
                            errors.append(_error(
                                "flow_output_undeclared",
                                f"流程输出引用了未声明的模板输出: {path}"))

        for node_id, node in node_map.items():
            if node["type"] == "condition":
                out_edges = [e for e in edges if e["source"] == node_id]
                out_targets = {e["target"] for e in out_edges}
                branch_targets = {b.get("target") for b in (node["data"].get("branches") or [])}
                if out_targets != branch_targets or len(out_targets) != len(out_edges):
                    errors.append(_error(
                        "branch_edge_mismatch",
                        f"条件节点「{node['data']['label']}」的分支目标必须与出线一一对应", node_id))

    return {
        "valid": not errors,
        "graph": normalized,
        "errors": errors,
        "warnings": warnings,
    }


def ensure_valid_graph(graph, input_schema=None, output_schema=None, *, check_templates=True):
    result = validate_flow_graph(
        graph, input_schema, output_schema, strict=True, check_templates=check_templates)
    if not result["valid"]:
        raise FlowGraphError(result["errors"], result["warnings"], result["graph"])
    return result["graph"]


def _resolve_path(context, path):
    current = context
    for part in str(path).split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            return None, False
    return current, True


class _Omit:
    pass


_OMIT = _Omit()


def render_binding(value, context):
    """解析 literal/from/template 绑定，保留 from 引用值的原始类型。"""
    if isinstance(value, dict) and (set(value) & BINDING_KEYS):
        keys = set(value) - {"optional"}
        if len(keys) != 1:
            raise ValueError("绑定对象必须且只能包含 literal、from、template 之一")
        if "literal" in value:
            return copy.deepcopy(value["literal"])
        if "from" in value:
            found_value, found = _resolve_path(context, value["from"])
            if not found:
                if value.get("optional"):
                    return _OMIT
                raise ValueError(f"绑定的上下文路径不存在: {value['from']}")
            return copy.deepcopy(found_value)
        from .variables import render_text
        return render_text(str(value["template"]), context)
    if isinstance(value, dict):
        rendered = {}
        for key, item in value.items():
            result = render_binding(item, context)
            if result is not _OMIT:
                rendered[key] = result
        return rendered
    if isinstance(value, list):
        rendered = []
        for item in value:
            result = render_binding(item, context)
            if result is _OMIT:
                raise ValueError("列表元素不支持 optional 省略")
            rendered.append(result)
        return rendered
    return copy.deepcopy(value)


def render_params_mapping(mapping, context):
    """inputs 顶层按变量名遍历，避免变量名恰好叫 from 时被误判为绑定对象。"""
    if not isinstance(mapping, dict):
        raise ValueError("参数映射应为对象")
    rendered = {}
    for key, binding in mapping.items():
        result = render_binding(binding, context)
        if result is not _OMIT:
            rendered[str(key)] = result
    return rendered


def render_target_binding(target_hosts, context):
    if target_hosts is None:
        return []
    if isinstance(target_hosts, list):
        return render_binding(target_hosts, context)
    if isinstance(target_hosts, dict) and (set(target_hosts) & BINDING_KEYS):
        result = render_binding(target_hosts, context)
        return [] if result is _OMIT else result
    raise ValueError("目标主机应为静态数组或 from 绑定对象")


def flow_references_for_template(template_id: int) -> list[str]:
    """返回当前草稿或当前发布版本仍引用某模板的任务流名称（用于删除保护）。"""
    from apps.task.models import TaskFlow

    names = []
    flows = TaskFlow.objects.select_related("published_version").all()
    for flow in flows:
        graphs = [flow.graph]
        if flow.published_version_id:
            graphs.append(flow.published_version.graph)
        found = False
        for graph in graphs:
            for node in (graph or {}).get("nodes") or []:
                if (
                    isinstance(node, dict) and node.get("type") == "task"
                    and isinstance(node.get("data"), dict)
                    and node["data"].get("template_id") == template_id
                ):
                    found = True
                    break
            if found:
                break
        if found:
            names.append(flow.name)
    return names
