"""任务流运行引擎：基于 TaskRun 的 DAG 推进、重试、取消与对账。

推进函数只做短数据库事务；外部命令、Ansible/Terraform 与 HTTP 调用全部由
子 TaskRun 在 Worker 中执行。节点状态始终以当前尝试的 TaskRun.status 对账。
"""

import copy
import hashlib
import json
import logging
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.workflow.schema import evaluate_condition

from ..models import TaskFlow, TaskFlowNodeRun, TaskFlowRun, TaskFlowVersion, TaskRun, TaskTemplate
from . import queue
from .flow_graph import (
    ensure_valid_graph, render_params_mapping, render_target_binding,
)
from .inventory import validate_target_hosts
from .variables import VariableError, render_text, validate_input_values

logger = logging.getLogger(__name__)

FLOW_ACTIVE_STATUSES = ("queued", "running")
NODE_NONTERMINAL = ("pending", "waiting", "retry_wait", "queued", "running")
NODE_TERMINAL = set(TaskFlowNodeRun.TERMINAL_STATUSES)


def _update_node(node, **changes):
    for key, value in changes.items():
        setattr(node, key, value)
    node.save(update_fields=list(changes.keys()) + ["updated_at"])


def _set_stop(flow_run, reason):
    if not flow_run.stop_reason and reason:
        flow_run.stop_reason = reason
        flow_run.save(update_fields=["stop_reason", "updated_at"])


def _retry_config(config):
    retry = config.get("retry") if isinstance(config.get("retry"), dict) else {}
    return int(retry.get("max_attempts", 1)), int(retry.get("interval_seconds", 30))


def _child_summary_outputs(run):
    summary = run.summary if isinstance(run.summary, dict) else {}
    outputs = summary.get("outputs")
    return copy.deepcopy(outputs) if isinstance(outputs, dict) else {}


def _request_child_cancel(flow_run, reason):
    active_ids = list(TaskRun.objects.filter(
        flow_node_run__flow_run_id=flow_run.pk,
        status__in=("queued", "preparing", "running"),
    ).values_list("id", flat=True))
    for run_id in active_ids:
        queue.request_cancel(run_id, reason=reason)


def _sync_nodes_from_children(flow_run, node_map, runs_by_attempt, now):
    for node in node_map.values():
        if node.status not in ("queued", "running") or node.attempt < 1:
            continue
        child = runs_by_attempt.get((node.pk, node.attempt))
        if child is None:
            continue
        if child.status in ("queued", "preparing", "running"):
            mapped = "queued" if child.status == "queued" else "running"
            if node.status != mapped:
                _update_node(
                    node, status=mapped,
                    started_at=node.started_at or child.started_at or now)
            continue

        status = child.status
        outputs = _child_summary_outputs(child)
        finished_at = child.finished_at or now
        if status in ("failed", "timeout"):
            max_attempts, interval = _retry_config(node.config or {})
            if (
                not flow_run.stop_reason
                and node.attempt < max_attempts
            ):
                _update_node(
                    node, status="retry_wait",
                    wake_at=now + timedelta(seconds=interval),
                    finished_at=None, error=child.error or "",
                    outputs=outputs)
                continue
            _update_node(
                node, status=status, finished_at=finished_at,
                wake_at=None, error=child.error or "", outputs=outputs)
            if (node.config or {}).get("on_failure", "stop") == "stop":
                _set_stop(flow_run, "timeout" if status == "timeout" else "failed")
        elif status == "canceled":
            _update_node(
                node, status="canceled", finished_at=finished_at,
                wake_at=None, error=child.error or "任务已取消", outputs=outputs)
            _set_stop(flow_run, "cancel")
        else:
            _update_node(
                node, status=status, finished_at=finished_at,
                wake_at=None, error="", outputs=outputs)


def _build_context(flow_run, node_map, current_child_by_node):
    nodes_ctx = {}
    for nid, node in node_map.items():
        child = current_child_by_node.get(nid)
        nodes_ctx[nid] = {
            "status": node.status,
            "outputs": copy.deepcopy(node.outputs or {}),
            "task_run_id": child.id if child else None,
            "commit": child.commit_sha if child else "",
        }
    return {
        "inputs": copy.deepcopy(flow_run.inputs or {}),
        "nodes": nodes_ctx,
        "flow_run": {
            "id": flow_run.id,
            "flow_id": flow_run.flow_id,
            "name": flow_run.flow_name,
            "version": flow_run.version,
        },
        "trigger": {
            "type": flow_run.trigger_type,
            "triggered_by": flow_run.triggered_by_id,
        },
    }


def _context_node(node, child):
    return {
        "status": node.status,
        "outputs": copy.deepcopy(node.outputs or {}),
        "task_run_id": child.id if child else None,
        "commit": child.commit_sha if child else "",
    }


def _dispatch_task_node(flow_run, node, context, child_map):
    now = timezone.now()
    config = node.config or {}
    node.attempt += 1
    template_id = config.get("template_id")
    template = (
        TaskTemplate.objects.select_related("project", "environment")
        .filter(pk=template_id).first()
        if isinstance(template_id, int) and not isinstance(template_id, bool) else None
    )
    if template is None:
        raise ValueError("任务模板不存在或已删除")
    inputs = render_params_mapping(config.get("inputs") or {}, context)
    targets_raw = render_target_binding(config.get("target_hosts"), context)
    targets = validate_target_hosts(
        targets_raw, user=flow_run.triggered_by,
        required=template.engine == "ansible")
    concurrency_key = None
    if config.get("concurrency_key"):
        concurrency_key = render_text(config["concurrency_key"], context).strip()
        if len(concurrency_key) > 255:
            raise ValueError("渲染后的并发键不能超过 255 个字符")
    previous_child = child_map.get((node.pk, node.attempt - 1))
    child = queue.create_run(
        template,
        inputs=inputs,
        target_hosts=targets,
        mode=config.get("mode") or "apply",
        user=flow_run.triggered_by,
        trigger_type="flow",
        ref=config.get("ref") or None,
        retry_of=previous_child,
        flow_node_run=node,
        flow_attempt=node.attempt,
        concurrency_key=concurrency_key,
        timeout_seconds=config.get("timeout_seconds") or None,
    )
    child_map[(node.pk, node.attempt)] = child
    _update_node(
        node, status="queued", attempt=node.attempt,
        resolved_inputs=inputs,
        resolved_targets=targets, error="", wake_at=None,
        started_at=node.started_at or now, finished_at=None)
    return child


def _record_dispatch_error(flow_run, node, exc, now):
    message = str(exc) or type(exc).__name__
    max_attempts, interval = _retry_config(node.config or {})
    if not flow_run.stop_reason and node.attempt < max_attempts:
        _update_node(
            node, status="retry_wait", attempt=node.attempt,
            wake_at=now + timedelta(seconds=interval),
            finished_at=None, error=message)
        return
    status = "failed"
    _update_node(
        node, status=status, attempt=node.attempt,
        finished_at=now, wake_at=None, error=message)
    if (node.config or {}).get("on_failure", "stop") == "stop":
        _set_stop(flow_run, "failed")


@transaction.atomic
def advance_flow(flow_run_id: int):
    flow_run = (
        TaskFlowRun.objects.select_for_update()
        .select_related("flow", "flow_version")
        .filter(pk=flow_run_id).first()
    )
    if flow_run is None or flow_run.is_terminal or flow_run.status == "queued":
        return None

    graph = flow_run.flow_version.graph or {}
    node_rows = list(
        TaskFlowNodeRun.objects.select_for_update()
        .filter(flow_run_id=flow_run.pk).order_by("id")
    )
    node_map = {node.node_id: node for node in node_rows}
    graph_nodes = {
        item["id"]: item for item in graph.get("nodes", [])
        if isinstance(item, dict) and item.get("id") in node_map
    }
    graph_edges = [
        item for item in graph.get("edges", [])
        if isinstance(item, dict)
    ]
    incoming = {nid: [] for nid in node_map}
    for edge in graph_edges:
        if edge.get("source") in node_map and edge.get("target") in node_map:
            incoming[edge["target"]].append(edge)

    now = timezone.now()
    all_child_ids = set(node_map_node.pk for node_map_node in node_rows)
    reused_ids = {n.reused_from_id for n in node_rows if n.reused_from_id}
    query_ids = all_child_ids | reused_ids
    all_children = list(TaskRun.objects.filter(flow_node_run_id__in=query_ids).order_by("id"))
    runs_by_attempt = {
        (run.flow_node_run_id, run.flow_attempt): run for run in all_children
    }
    latest_child_by_node = {}
    for run in all_children:
        latest_child_by_node[run.flow_node_run_id] = run

    def child_for(node):
        if node.attempt >= 1 and not node.reused_from_id:
            return runs_by_attempt.get((node.pk, node.attempt))
        if node.reused_from_id:
            return latest_child_by_node.get(node.reused_from_id)
        return None

    def current_child_map():
        return {nid: child_for(node) for nid, node in node_map.items()}

    # 1. 对账子任务真实状态，并处理流程超时与停机请求。
    _sync_nodes_from_children(flow_run, node_map, runs_by_attempt, now)
    if (
        not flow_run.stop_reason
        and flow_run.deadline_at is not None
        and flow_run.deadline_at <= now
    ):
        _set_stop(flow_run, "timeout")
    if flow_run.stop_reason in ("cancel", "timeout") or (
        flow_run.stop_reason == "failed" and flow_run.cancel_running_on_failure
    ):
        label = {
            "cancel": "任务流已取消", "timeout": "任务流超时",
            "failed": "任务流失败停止",
        }[flow_run.stop_reason]
        _request_child_cancel(flow_run, label)
        all_children = list(TaskRun.objects.filter(
            flow_node_run_id__in=query_ids).order_by("id"))
        runs_by_attempt = {
            (run.flow_node_run_id, run.flow_attempt): run for run in all_children
        }
        for run in all_children:
            latest_child_by_node[run.flow_node_run_id] = run
        _sync_nodes_from_children(flow_run, node_map, runs_by_attempt, now)

    context = _build_context(flow_run, node_map, current_child_map())

    def edge_state(edge):
        src = node_map[edge["source"]]
        status = src.status
        if status in NODE_NONTERMINAL:
            return "pending"
        if status == "skipped":
            return "inactive"
        if src.node_type == "condition":
            selected = (src.outputs or {}).get("selected")
            return "matched" if status == "success" and selected == edge["target"] else "inactive"
        condition = (edge.get("data") or {}).get("condition")
        matched = bool(evaluate_condition(condition, context))
        if status == "success":
            return "matched" if matched else "inactive"
        if status in ("failed", "timeout") and (src.config or {}).get("on_failure", "stop") == "continue":
            return "matched" if matched else "inactive"
        return "blocked"

    # 2. 拓扑顺序内传播控制节点、跳过与派发执行节点。
    ordered_ids = sorted(
        node_map, key=lambda nid: (
            0 if node_map[nid].node_type == "start" else 1, node_map[nid].id))
    for _ in range(len(node_map) + 1):
        changed = False
        # 优先处理 start，其余按节点创建顺序（图校验另做拓扑祖先保证）。
        for nid in ordered_ids:
            node = node_map[nid]
            graph_node = graph_nodes.get(nid) or {"data": node.config or {}}
            config = node.config or graph_node.get("data") or {}

            if node.status == "retry_wait":
                if flow_run.stop_reason:
                    _update_node(
                        node, status="canceled" if flow_run.stop_reason == "cancel" else "skipped",
                        finished_at=now, wake_at=None)
                    context["nodes"][nid] = _context_node(node, child_for(node))
                    changed = True
                elif node.wake_at is not None and node.wake_at <= now:
                    try:
                        child = _dispatch_task_node(flow_run, node, context, runs_by_attempt)
                        context["nodes"][nid] = _context_node(node, child)
                    except ValueError as exc:
                        _record_dispatch_error(flow_run, node, exc, now)
                        context["nodes"][nid] = _context_node(node, child_for(node))
                    changed = True
                continue

            if node.status == "waiting":
                if flow_run.stop_reason:
                    _update_node(
                        node, status="canceled" if flow_run.stop_reason == "cancel" else "skipped",
                        finished_at=now, wake_at=None)
                    context["nodes"][nid] = _context_node(node, None)
                    changed = True
                elif node.wake_at is not None and node.wake_at <= now:
                    _update_node(
                        node, status="success", wake_at=None, finished_at=now)
                    context["nodes"][nid] = _context_node(node, None)
                    changed = True
                continue

            if node.status != "pending":
                continue

            edges_in = incoming[nid]
            states = [edge_state(edge) for edge in edges_in]
            if flow_run.stop_reason or "blocked" in states:
                _update_node(
                    node, status="canceled" if flow_run.stop_reason == "cancel" else "skipped",
                    finished_at=now, wake_at=None)
                context["nodes"][nid] = _context_node(node, None)
                changed = True
                continue
            if "pending" in states:
                continue
            if states and "matched" not in states:
                _update_node(node, status="skipped", finished_at=now, wake_at=None)
                context["nodes"][nid] = _context_node(node, None)
                changed = True
                continue

            ntype = node.node_type
            if ntype in ("start", "end"):
                _update_node(
                    node, status="success", started_at=node.started_at or now,
                    finished_at=now)
                context["nodes"][nid] = _context_node(node, None)
                changed = True
                continue

            if ntype == "condition":
                branches = config.get("branches") or []
                default_target = next(
                    (b.get("target") for b in branches if b.get("default")), None)
                chosen = default_target
                for branch in branches:
                    if branch.get("default"):
                        continue
                    if evaluate_condition(branch.get("when"), context):
                        chosen = branch.get("target")
                        break
                if not chosen:
                    _update_node(
                        node, status="failed", error="条件分支无有效目标",
                        started_at=node.started_at or now, finished_at=now)
                    _set_stop(flow_run, "failed")
                    context["nodes"][nid] = _context_node(node, None)
                else:
                    _update_node(
                        node, status="success", outputs={"selected": chosen},
                        started_at=node.started_at or now, finished_at=now)
                    context["nodes"][nid] = _context_node(node, None)
                changed = True
                continue

            if ntype == "delay":
                seconds = config.get("seconds") or 1
                _update_node(
                    node, status="waiting",
                    wake_at=now + timedelta(seconds=float(seconds)),
                    started_at=node.started_at or now)
                changed = True
                continue

            if ntype == "task":
                active_count = sum(
                    1 for item in node_map.values()
                    if item.status in ("queued", "running")
                )
                if active_count >= max(1, flow_run.max_parallel_nodes):
                    continue
                try:
                    child = _dispatch_task_node(flow_run, node, context, runs_by_attempt)
                    context["nodes"][nid] = _context_node(node, child)
                except ValueError as exc:
                    _record_dispatch_error(flow_run, node, exc, now)
                    context["nodes"][nid] = _context_node(node, child_for(node))
                changed = True
                continue

        if not changed:
            break

    # 3. 全部节点终态后收口流程。
    if all(node.status in NODE_TERMINAL for node in node_map.values()):
        stop_reason = flow_run.stop_reason
        node_statuses = [node.status for node in node_map.values()]
        end_nodes = [
            node for node in node_map.values() if node.node_type == "end"
        ]
        end_ok = bool(end_nodes) and all(node.status == "success" for node in end_nodes)
        outputs = {}
        flow_error = ""

        if stop_reason == "cancel":
            status = "canceled"
        elif stop_reason == "timeout":
            status = "timeout"
        elif stop_reason == "failed":
            status = "failed"
        elif any(s in ("failed", "timeout") for s in node_statuses):
            status = "partial_success"
        elif end_ok:
            status = "success"
        else:
            status = "failed"
            flow_error = "流程未到达结束节点"

        try:
            flow_outputs = render_params_mapping(
                flow_run.flow_version.output_schema or {}, context)
            outputs = flow_outputs
        except ValueError as exc:
            if status in ("success", "partial_success"):
                status = "failed"
                flow_error = f"流程输出映射失败: {exc}"

        if not flow_error:
            problem_node = next(
                (node for node in node_map.values()
                 if node.status in ("failed", "timeout", "canceled") and node.error),
                None)
            if problem_node and status != "success":
                flow_error = f"节点「{problem_node.node_name}」{problem_node.error}"[:2000]

        flow_run.status = status
        flow_run.outputs = outputs
        flow_run.error = flow_error
        flow_run.finished_at = now
        flow_run.save(update_fields=[
            "status", "outputs", "error", "finished_at", "updated_at"])
    elif flow_run.stop_reason:
        # 保存 stop_reason 导致的 updated_at 变化已由 _set_stop 落库
        pass
    return flow_run


def safe_advance_flow(flow_run_id: int):
    try:
        return advance_flow(flow_run_id)
    except Exception:
        logger.exception("推进任务流失败 flow_run_id=%s", flow_run_id)
        return None


def _flow_context_for_start(flow, version, inputs, trigger_type, user):
    return {
        "inputs": copy.deepcopy(inputs or {}),
        "flow": {"id": flow.id, "code": flow.code, "name": flow.name, "version": version.version},
        "trigger": {
            "type": trigger_type,
            "triggered_by": user.id if getattr(user, "is_authenticated", False) else None,
        },
    }


def _create_flow_records(flow, version, inputs, *, user=None, trigger_type="manual",
                         overlap_policy=None, idempotency_key="", retry_of=None):
    """在事务内锁流程行创建实例与节点行，不做首次推进。"""
    flow = TaskFlow.objects.select_for_update(of=("self",)).select_related("published_version").get(pk=flow.pk)
    if not flow.enabled:
        raise VariableError("任务流已停用")
    if version is None:
        version = flow.published_version
    if version is None or version.flow_id != flow.id:
        raise VariableError("任务流尚未发布所选版本")

    request_payload = json.dumps(
        {"flow": flow.id, "version": version.id, "inputs": inputs or {}},
        sort_keys=True, ensure_ascii=False, default=str)
    request_hash = hashlib.sha256(request_payload.encode("utf-8")).hexdigest()
    idempotency_key = (idempotency_key or "").strip()[:128]
    if idempotency_key:
        existing = TaskFlowRun.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            if existing.request_hash != request_hash:
                raise VariableError("幂等键已被不同参数的请求使用")
            return existing, False

    graph = ensure_valid_graph(
        version.graph, version.input_schema, version.output_schema, check_templates=True)
    clean_inputs, _ = validate_input_values(version.input_schema, inputs or {})

    policy = overlap_policy or flow.overlap_policy
    if policy not in dict(TaskFlow.OVERLAP_CHOICES):
        raise VariableError("重叠策略非法")
    start_ctx = _flow_context_for_start(flow, version, clean_inputs, trigger_type, user)
    overlap_template = flow.overlap_key or "task-flow:{{ flow.id }}"
    overlap_key = render_text(overlap_template, start_ctx).strip()[:255] or f"task-flow:{flow.id}"

    now = timezone.now()
    has_blocking_active = False
    if policy != "parallel":
        active = TaskFlowRun.objects.filter(
            flow_id=flow.id, overlap_key=overlap_key, status__in=FLOW_ACTIVE_STATUSES)
        if policy == "skip" and active.exists():
            raise VariableError("相同分组已有进行中或排队中的任务流实例（当前策略：跳过）")
        if policy == "cancel_previous":
            for old in active.select_for_update().order_by("id"):
                _cancel_locked(old, now, reason="被新的任务流实例取消")
            has_blocking_active = active.exists()
        elif policy == "queue":
            has_blocking_active = active.filter(status="running").exists()

    initial_status = "queued" if has_blocking_active else "running"
    started_at = now if initial_status == "running" else None
    deadline_at = (
        now + timedelta(seconds=flow.timeout_seconds)
        if initial_status == "running" and flow.timeout_seconds else None
    )
    authenticated_user = user if getattr(user, "is_authenticated", False) and getattr(user, "pk", None) else None
    flow_run = TaskFlowRun.objects.create(
        flow_id=flow.id, flow_version=version,
        flow_name=flow.name, version=version.version,
        status=initial_status, trigger_type=trigger_type,
        triggered_by=authenticated_user,
        inputs=clean_inputs, overlap_key=overlap_key,
        overlap_policy=policy, timeout_seconds=flow.timeout_seconds,
        max_parallel_nodes=max(1, flow.max_parallel_nodes or 10),
        cancel_running_on_failure=bool(flow.cancel_running_on_failure),
        idempotency_key=idempotency_key, request_hash=request_hash,
        deadline_at=deadline_at, retry_of=retry_of,
        started_at=started_at,
    )
    node_rows = []
    for raw_node in graph.get("nodes", []):
        data = raw_node.get("data") or {}
        node_rows.append(TaskFlowNodeRun(
            flow_run=flow_run, node_id=raw_node["id"],
            node_name=(data.get("label") or raw_node["id"])[:128],
            node_type=raw_node["type"], config=copy.deepcopy(data),
        ))
    TaskFlowNodeRun.objects.bulk_create(node_rows)
    return flow_run, True


def start_flow(flow, *, inputs=None, user=None, trigger_type="manual", version=None,
               overlap_policy=None, idempotency_key="", retry_of=None):
    if trigger_type not in dict(TaskFlowRun.TRIGGER_CHOICES):
        raise VariableError("任务流触发方式非法")
    try:
        with transaction.atomic():
            flow_run, created = _create_flow_records(
                flow, version, inputs or {}, user=user, trigger_type=trigger_type,
                overlap_policy=overlap_policy, idempotency_key=idempotency_key,
                retry_of=retry_of)
    except IntegrityError:
        if idempotency_key:
            existing = TaskFlowRun.objects.filter(idempotency_key=idempotency_key).first()
            if existing:
                return existing
        raise
    if created and flow_run.status == "running":
        safe_advance_flow(flow_run.id)
    return TaskFlowRun.objects.get(pk=flow_run.pk)


def _cancel_queued_locked(flow_run, now):
    flow_run.status = "canceled"
    flow_run.stop_reason = "cancel"
    flow_run.finished_at = now
    flow_run.save(update_fields=["status", "stop_reason", "finished_at", "updated_at"])
    TaskFlowNodeRun.objects.filter(
        flow_run=flow_run, status__in=NODE_NONTERMINAL).update(
        status="canceled", finished_at=now, updated_at=now)


def _cancel_locked(flow_run, now, reason):
    flow_run.stop_reason = "cancel"
    if flow_run.status == "queued":
        _cancel_queued_locked(flow_run, now)
    else:
        flow_run.save(update_fields=["stop_reason", "updated_at"])
        TaskFlowNodeRun.objects.filter(
            flow_run=flow_run,
            status__in=("pending", "waiting", "retry_wait")).update(
            status="canceled", finished_at=now, updated_at=now)
    _request_child_cancel(flow_run, reason)


def request_cancel_flow(flow_run_id: int, reason="任务流已取消"):
    now = timezone.now()
    with transaction.atomic():
        flow_run = TaskFlowRun.objects.select_for_update().filter(pk=flow_run_id).first()
        if flow_run is None:
            return None
        if not flow_run.is_terminal:
            _cancel_locked(flow_run, now, reason)
    return safe_advance_flow(flow_run_id) or TaskFlowRun.objects.get(pk=flow_run_id)


def resume_flow_run(source, *, node_id=None, user=None):
    source = TaskFlowRun.objects.get(pk=source.pk)
    if not source.is_terminal:
        raise VariableError("任务流仍在运行，请等待结束后再续跑")
    if TaskRun.objects.filter(
            flow_node_run__flow_run_id=source.pk,
            status__in=("queued", "preparing", "running")).exists():
        raise VariableError("仍有未结束的子任务，请等待全部子任务结束后再续跑")

    graph = source.flow_version.graph or {}
    graph_nodes = {n["id"]: n for n in graph.get("nodes", [])}
    adj = {nid: [] for nid in graph_nodes}
    for edge in graph.get("edges", []):
        if edge.get("source") in adj and edge.get("target") in graph_nodes:
            adj[edge["source"]].append(edge["target"])

    source_nodes = {n.node_id: n for n in source.nodes.all()}
    if node_id:
        if node_id not in graph_nodes:
            raise VariableError("指定的续跑节点不存在")
        node_status = source_nodes.get(node_id).status if source_nodes.get(node_id) else ""
        if node_status not in ("failed", "timeout", "canceled"):
            raise VariableError("只能从失败、超时或已取消的节点发起续跑")
        roots = [node_id]
    else:
        roots = [
            nid for nid, item in source_nodes.items()
            if item.status in ("failed", "timeout", "canceled")
        ]
        if not roots:
            raise VariableError("该实例没有失败、超时或已取消的节点可供续跑")

    rerun_set = set(roots)
    stack = list(roots)
    while stack:
        current = stack.pop()
        for child in adj.get(current, []):
            if child not in rerun_set:
                rerun_set.add(child)
                stack.append(child)

    with transaction.atomic():
        flow_run, created = _create_flow_records(
            source.flow, source.flow_version, source.inputs or {},
            user=user, trigger_type="manual", retry_of=source)
        if created:
            now = timezone.now()
            new_nodes = list(TaskFlowNodeRun.objects.filter(flow_run=flow_run))
            old_nodes = {
                n.node_id: n for n in TaskFlowNodeRun.objects.filter(flow_run=source)
            }
            to_update = []
            for item in new_nodes:
                old = old_nodes.get(item.node_id)
                if (
                    old is not None and item.node_id not in rerun_set
                    and old.status in ("success", "skipped")
                ):
                    item.status = old.status
                    item.outputs = copy.deepcopy(old.outputs or {})
                    item.resolved_inputs = copy.deepcopy(old.resolved_inputs or {})
                    item.resolved_targets = copy.deepcopy(old.resolved_targets or [])
                    item.reused_from = old
                    item.started_at = old.started_at
                    item.finished_at = now
                    item.error = ""
                    item.updated_at = now
                    to_update.append(item)
            if to_update:
                TaskFlowNodeRun.objects.bulk_update(
                    to_update,
                    ["status", "outputs", "resolved_inputs", "resolved_targets",
                     "reused_from", "started_at", "finished_at", "error", "updated_at"])
    if created and flow_run.status == "running":
        safe_advance_flow(flow_run.id)
    return TaskFlowRun.objects.get(pk=flow_run.pk)


def retry_flow_run(source, *, inputs=None, use_latest_version=False, user=None):
    version = source.flow.published_version if use_latest_version else source.flow_version
    return start_flow(
        source.flow,
        inputs=source.inputs if inputs is None else inputs,
        user=user, trigger_type="manual", version=version, retry_of=source)


def process_due(now=None, *, limit: int = 200):
    """由 run_schedules 周期调用：推进重叠排队实例并对账活动实例。"""
    now = now or timezone.now()
    started_ids = []

    queued_ids = list(TaskFlowRun.objects.filter(
        status="queued", available_at__lte=now,
    ).order_by("available_at", "id").values_list("id", flat=True)[:50])
    for run_id in queued_ids:
        promoted = False
        with transaction.atomic():
            item = TaskFlowRun.objects.select_for_update().filter(pk=run_id, status="queued").first()
            if item is None:
                continue
            if item.stop_reason:
                _cancel_queued_locked(item, now)
                continue
            if TaskFlowRun.objects.filter(
                    flow_id=item.flow_id, overlap_key=item.overlap_key,
                    status="running").exists():
                continue
            item.status = "running"
            item.started_at = now
            item.deadline_at = (
                now + timedelta(seconds=item.timeout_seconds)
                if item.timeout_seconds else None
            )
            item.save(update_fields=[
                "status", "started_at", "deadline_at", "updated_at"])
            promoted = True
        if promoted:
            started_ids.append(run_id)

    active_ids = list(TaskFlowRun.objects.filter(
        status="running").order_by("updated_at", "id").values_list("id", flat=True)[:limit])
    for run_id in active_ids:
        safe_advance_flow(run_id)
    return started_ids
