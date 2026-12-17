"""轻量工作流引擎：令牌驱动、节点处理、审批动作、超时与事件队列。"""

from __future__ import annotations

from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.db.models import Q
from django.utils import timezone

from .business import dispatch_business
from .candidates import resolve_candidates, resolve_empty_policy
from .models import (
    FormDefinition,
    ProcessInstance,
    ProcessToken,
    WorkflowCc,
    WorkflowDefinition,
    WorkflowOperationLog,
    WorkflowOutboxEvent,
    WorkflowTask,
    WorkflowTaskAssignee,
)
from .schema import (
    evaluate_condition,
    field_permission_map,
    filter_form_data,
    filter_form_schema,
    validate_flow_model,
    validate_form_data,
)


class WorkflowError(ValueError):
    pass


def _get_nodes(instance: ProcessInstance) -> dict[str, dict]:
    model = instance.definition.flow_model
    validate_flow_model(model)
    return {node["id"]: node for node in model.get("nodes", [])}


def _get_start_node(instance: ProcessInstance) -> dict:
    for node in _get_nodes(instance).values():
        if node.get("type") == "start":
            return node
    raise WorkflowError("流程缺少开始节点")


def _context(instance: ProcessInstance) -> dict:
    context = {}
    context.update(instance.form_data or {})
    context.update(instance.variables or {})
    context.update(
        {
            "form_data": instance.form_data or {},
            "variables": instance.variables or {},
            "start_user_id": instance.start_user_id,
            "business_type": instance.business_type,
            "business_id": instance.business_id,
        }
    )
    return context


def _log(
    instance: ProcessInstance,
    action: str,
    *,
    operator=None,
    task: WorkflowTask | None = None,
    node: dict | None = None,
    comment: str = "",
    detail: dict | None = None,
) -> WorkflowOperationLog:
    return WorkflowOperationLog.objects.create(
        instance=instance,
        task=task,
        node_id=(node or {}).get("id", ""),
        node_name=(node or {}).get("name", ""),
        operator=operator if getattr(operator, "pk", None) else None,
        action=action,
        comment=comment or "",
        detail=detail or {},
    )


def enqueue_notify(
    *,
    channel_ids: list[int] | None,
    title: str,
    content: str,
    source: str = "workflow",
    aggregate_type: str = "",
    aggregate_id: int | None = None,
) -> WorkflowOutboxEvent:
    return WorkflowOutboxEvent.objects.create(
        event_type="notify",
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload={
            "channel_ids": [int(cid) for cid in (channel_ids or [])],
            "title": title,
            "content": content,
            "source": source,
        },
    )


def _cancel_active(instance: ProcessInstance, exclude_task_id: int | None = None) -> None:
    now = timezone.now()
    tasks = WorkflowTask.objects.filter(instance=instance, status="pending")
    if exclude_task_id:
        tasks = tasks.exclude(pk=exclude_task_id)
    task_ids = list(tasks.values_list("id", flat=True))
    if task_ids:
        WorkflowTaskAssignee.objects.filter(
            task_id__in=task_ids, status__in=["pending", "waiting", "delegated"]
        ).update(status="canceled")
        WorkflowTask.objects.filter(id__in=task_ids).update(
            status="canceled", result="cancel", completed_at=now
        )
    ProcessToken.objects.filter(
        instance=instance, status__in=["active", "waiting"]
    ).update(status="canceled", left_at=now)


def _finish_instance(
    instance: ProcessInstance,
    status: str,
    *,
    operator=None,
    comment: str = "",
) -> None:
    if instance.status != "running":
        return
    if status != "approved":
        _cancel_active(instance)
    else:
        ProcessToken.objects.filter(
            instance=instance, status__in=["active", "waiting"]
        ).update(status="completed", left_at=timezone.now())
    instance.status = status
    instance.result = status
    instance.ended_at = timezone.now()
    instance.save(update_fields=["status", "result", "ended_at", "updated_at"])
    _log(instance, "instance_finished", operator=operator, comment=comment, detail={"status": status})
    dispatch_business(instance, "on_instance_finished", status)


def _move_token(token: ProcessToken, node_id: str) -> None:
    token.node_id = node_id
    token.status = "active"
    token.entered_at = timezone.now()
    token.left_at = None
    token.wake_at = None
    token.payload = {}
    token.save(
        update_fields=[
            "node_id",
            "status",
            "entered_at",
            "left_at",
            "wake_at",
            "payload",
            "updated_at",
        ]
    )


def _run_token(instance: ProcessInstance, token: ProcessToken, max_steps: int = 100) -> None:
    nodes = _get_nodes(instance)
    for _ in range(max_steps):
        if instance.status != "running":
            return
        token.refresh_from_db()
        if token.status != "active":
            return
        node = nodes.get(token.node_id)
        if node is None:
            raise WorkflowError(f"流程节点不存在：{token.node_id}")
        token.node_type = node.get("type", "")
        token.node_name = node.get("name", "")
        token.save(update_fields=["node_type", "node_name", "updated_at"])

        node_type = node.get("type")
        if node_type == "start":
            nxt = node.get("next")
            if not nxt:
                _finish_instance(instance, "approved")
                return
            _move_token(token, nxt)
            continue
        if node_type == "approval":
            outcome = _enter_approval(instance, token, node)
            if outcome == "continue":
                continue
            return
        if node_type == "cc":
            _handle_cc(instance, token, node)
            nxt = node.get("next")
            if not nxt:
                token.status = "completed"
                token.left_at = timezone.now()
                token.save(update_fields=["status", "left_at", "updated_at"])
                if not ProcessToken.objects.filter(
                    instance=instance, status__in=["active", "waiting"]
                ).exists():
                    _finish_instance(instance, "approved")
                return
            _move_token(token, nxt)
            continue
        if node_type == "condition":
            target = _eval_condition_node(instance, node)
            if not target:
                _log(instance, "condition_no_match", node=node, comment="条件分支无匹配")
                _finish_instance(instance, "rejected", comment="条件分支无匹配")
                return
            _move_token(token, target)
            continue
        if node_type == "delay":
            seconds = float(node.get("seconds") or 0)
            token.status = "waiting"
            token.wake_at = timezone.now() + timedelta(seconds=max(seconds, 1))
            token.payload = {"delay_next": node.get("next")}
            token.save(update_fields=["status", "wake_at", "payload", "updated_at"])
            return
        if node_type == "end":
            token.status = "completed"
            token.left_at = timezone.now()
            token.save(update_fields=["status", "left_at", "updated_at"])
            if not ProcessToken.objects.filter(
                instance=instance, status__in=["active", "waiting"]
            ).exists():
                _finish_instance(instance, "approved")
            return
        raise WorkflowError(f"不支持的节点类型：{node_type}")
    raise WorkflowError("流程执行步骤过多，可能存在死循环")


def _enter_approval(instance: ProcessInstance, token: ProcessToken, node: dict) -> str:
    try:
        users = resolve_candidates(instance, node)
    except ValueError as exc:
        raise WorkflowError(str(exc))
    if not users:
        mode, fallback = resolve_empty_policy(instance, node)
        if mode == "auto_approve":
            _log(instance, "auto_approve", node=node, comment="审批人为空，自动通过")
            nxt = node.get("next")
            if nxt:
                _move_token(token, nxt)
                return "continue"
            _finish_instance(instance, "approved", comment="审批人为空，自动通过")
            return "stop"
        if mode == "auto_reject":
            _log(instance, "auto_reject", node=node, comment="审批人为空，自动驳回")
            _finish_instance(instance, "rejected", comment="审批人为空，自动驳回")
            return "stop"
        users = fallback
    users = [uid for uid in users if uid]
    if not users:
        _log(instance, "auto_reject", node=node, comment="审批人为空，无法分配")
        _finish_instance(instance, "rejected", comment="审批人为空，无法分配")
        return "stop"

    now = timezone.now()
    mode = node.get("approval_mode") or "any"
    due_at = None
    remind_at = None
    remind_repeat_minutes = None
    timeout_action = ""
    timeout_cfg = node.get("timeout") or {}
    if isinstance(timeout_cfg, dict) and timeout_cfg.get("minutes"):
        action = str(timeout_cfg.get("action") or "remind")
        target_time = now + timedelta(minutes=float(timeout_cfg["minutes"]))
        if action == "remind":
            remind_at = target_time
            if timeout_cfg.get("repeat_minutes"):
                remind_repeat_minutes = int(timeout_cfg["repeat_minutes"])
        elif action in ("approve", "auto_approve"):
            due_at = target_time
            timeout_action = "approve"
        elif action in ("reject", "auto_reject"):
            due_at = target_time
            timeout_action = "reject"
    remind_cfg = node.get("remind") or {}
    if isinstance(remind_cfg, dict) and remind_cfg.get("minutes") and remind_at is None:
        remind_at = now + timedelta(minutes=float(remind_cfg["minutes"]))
        if remind_cfg.get("repeat_minutes"):
            remind_repeat_minutes = int(remind_cfg["repeat_minutes"])

    candidate = node.get("candidate") or {}
    task = WorkflowTask.objects.create(
        instance=instance,
        token=token,
        node_id=node["id"],
        node_name=node.get("name") or node["id"],
        approval_mode=mode,
        candidate_strategy=str(candidate.get("strategy") or ""),
        candidate_param=candidate.get("param") or {},
        form_permissions=node.get("form_permissions") or {},
        status="pending",
        due_at=due_at,
        remind_at=remind_at,
        remind_repeat_minutes=remind_repeat_minutes,
        timeout_action=timeout_action,
        config=dict(node),
    )
    for index, user_id in enumerate(users):
        if mode == "sequential":
            status = "pending" if index == 0 else "waiting"
        else:
            status = "pending"
        WorkflowTaskAssignee.objects.create(
            task=task, user_id=user_id, order=index, status=status
        )
    token.status = "waiting"
    token.save(update_fields=["status", "updated_at"])
    dispatch_business(instance, "on_task_created", task)
    return "stop"


def _handle_cc(instance: ProcessInstance, token: ProcessToken, node: dict) -> None:
    try:
        users = resolve_candidates(instance, node)
    except ValueError:
        users = []
    created_users = []
    for uid in users:
        _, created = WorkflowCc.objects.get_or_create(
            instance=instance,
            node_id=node["id"],
            user_id=uid,
            defaults={"node_name": node.get("name", "")},
        )
        if created:
            created_users.append(uid)
    _log(
        instance,
        "cc",
        node=node,
        detail={"node_id": node["id"], "user_ids": users},
    )
    if created_users:
        dispatch_business(instance, "on_cc_created", node, created_users)


def _eval_condition_node(instance: ProcessInstance, node: dict) -> str | None:
    context = _context(instance)
    for branch in node.get("branches") or []:
        if branch.get("default"):
            return branch.get("next")
        if evaluate_condition(branch.get("when"), context):
            return branch.get("next")
    return None


@transaction.atomic
def start_process(
    *,
    definition: WorkflowDefinition,
    start_user,
    form_data: dict | None = None,
    business_type: str = "",
    business_id: int | None = None,
    business_key: str = "",
    title: str = "",
    summary: str = "",
    variables: dict | None = None,
    assignee_selections: dict | None = None,
) -> ProcessInstance:
    definition = WorkflowDefinition.objects.select_for_update().get(pk=definition.pk)
    if definition.status != "published":
        raise WorkflowError("流程定义未发布，无法发起")
    validate_flow_model(definition.flow_model)
    schema = definition.form_schema_snapshot or (
        definition.form.schema if definition.form_id else {"fields": []}
    )
    try:
        cleaned = validate_form_data(schema, form_data or {}, partial=False)
    except ValueError as exc:
        raise WorkflowError(str(exc))
    selections = {}
    if assignee_selections:
        if not isinstance(assignee_selections, dict):
            raise WorkflowError("assignee_selections 必须是对象")
        for node_id, user_ids in assignee_selections.items():
            if isinstance(user_ids, (int, float)):
                user_ids = [user_ids]
            if not isinstance(user_ids, list):
                raise WorkflowError(f"节点 {node_id} 的自选审批人必须是数组")
            selections[str(node_id)] = [int(uid) for uid in user_ids]
    merged_variables = dict(variables or {})
    merged_variables["selected_assignees"] = selections

    start_node = None
    for node in definition.flow_model.get("nodes", []):
        if node.get("type") == "start":
            start_node = node
            break
    if start_node is None:
        raise WorkflowError("流程缺少开始节点")

    instance = ProcessInstance.objects.create(
        definition=definition,
        definition_key=definition.key,
        definition_version=definition.version,
        business_type=business_type or "",
        business_id=business_id,
        business_key=business_key or "",
        title=(title or definition.name)[:255],
        summary=(summary or "")[:512],
        form_data=cleaned,
        variables=merged_variables,
        status="running",
        start_user=start_user if getattr(start_user, "pk", None) else None,
        result="",
    )
    token = ProcessToken.objects.create(
        instance=instance,
        node_id=start_node["id"],
        node_type="start",
        node_name=start_node.get("name", ""),
        status="active",
        entered_at=timezone.now(),
    )
    _log(instance, "submit", operator=start_user, node=start_node, comment="发起流程")
    _run_token(instance, token)
    instance.refresh_from_db()
    dispatch_business(instance, "on_started")
    return instance


def _lock_task(task_id: int) -> tuple[WorkflowTask, ProcessInstance, dict, dict]:
    task = (
        WorkflowTask.objects.select_for_update(of=("self",))
        .select_related("instance")
        .get(pk=task_id)
    )
    instance = ProcessInstance.objects.select_for_update().get(pk=task.instance_id)
    task.instance = instance
    nodes = _get_nodes(instance)
    node = nodes.get(task.node_id)
    if node is None:
        raise WorkflowError("任务节点不存在")
    return task, instance, node, nodes


def _find_pending_assignee(task: WorkflowTask, user) -> WorkflowTaskAssignee | None:
    if user is None or not getattr(user, "pk", None):
        return None
    return (
        task.assignees.select_for_update()
        .filter(user=user, status="pending")
        .order_by("order", "id")
        .first()
    )


def _task_schema(instance: ProcessInstance, task: WorkflowTask, node: dict) -> dict:
    schema = instance.definition.form_schema_snapshot or (
        instance.definition.form.schema if instance.definition.form_id else {"fields": []}
    )
    permissions = task.form_permissions or node.get("form_permissions") or {}
    if not permissions and node.get("type") == "start":
        permissions = {"*": "edit"}
    return schema, permissions


def _apply_form_patch(
    instance: ProcessInstance,
    task: WorkflowTask,
    node: dict,
    patch: dict | None,
    user,
) -> dict | None:
    if patch is None:
        return None
    schema, permissions = _task_schema(instance, task, node)
    if not schema.get("fields"):
        if patch:
            raise WorkflowError("当前流程未配置表单字段")
        return None
    perm_map = field_permission_map({**node, "form_permissions": permissions}, schema)
    editable = {key for key, mode in perm_map.items() if mode == "edit"}
    existing = instance.form_data or {}
    field_keys = {field.get("key") for field in schema.get("fields", [])}
    changed = {
        key: value
        for key, value in (patch or {}).items()
        if key in field_keys and existing.get(key) != value
    }
    if not changed:
        return existing
    try:
        merged = validate_form_data(
            schema,
            changed,
            existing=existing,
            partial=True,
            editable_keys=editable,
        )
    except ValueError as exc:
        raise WorkflowError(str(exc))
    instance.form_data = merged
    instance.save(update_fields=["form_data", "updated_at"])
    dispatch_business(instance, "on_task_submitted", task, user, changed, merged)
    return merged


def _merge_selections(instance: ProcessInstance, node_assignees: dict | None) -> None:
    if not node_assignees:
        return
    if not isinstance(node_assignees, dict):
        raise WorkflowError("node_assignees 必须是对象")
    variables = dict(instance.variables or {})
    selections = dict(variables.get("selected_assignees") or {})
    for node_id, user_ids in node_assignees.items():
        if isinstance(user_ids, (int, float)):
            user_ids = [user_ids]
        if not isinstance(user_ids, list):
            raise WorkflowError(f"节点 {node_id} 的审批人必须是数组")
        selections[str(node_id)] = [int(uid) for uid in user_ids]
    variables["selected_assignees"] = selections
    instance.variables = variables
    instance.save(update_fields=["variables", "updated_at"])


def _advance_token_from_node(instance: ProcessInstance, token: ProcessToken | None, node: dict) -> None:
    if token is None or instance.status != "running":
        return
    token.refresh_from_db()
    nxt = node.get("next")
    if nxt:
        _move_token(token, nxt)
        _run_token(instance, token)
    else:
        token.status = "completed"
        token.left_at = timezone.now()
        token.save(update_fields=["status", "left_at", "updated_at"])
        if not ProcessToken.objects.filter(
            instance=instance, status__in=["active", "waiting"]
        ).exists():
            _finish_instance(instance, "approved")


def _complete_task(
    instance: ProcessInstance,
    task: WorkflowTask,
    node: dict,
    result: str,
    *,
    operator=None,
    comment: str = "",
) -> None:
    now = timezone.now()
    task.status = "approved" if result == "approve" else (
        "rejected" if result == "reject" else "returned"
    )
    task.result = result
    task.completed_at = now
    task.save(update_fields=["status", "result", "completed_at"])
    task.assignees.filter(status__in=["pending", "waiting", "delegated"]).update(
        status="canceled"
    )
    dispatch_business(instance, "on_task_completed", task, result, operator, comment)


@transaction.atomic
def approve_task(
    task_id: int,
    user,
    *,
    comment: str = "",
    form_data: dict | None = None,
    node_assignees: dict | None = None,
) -> WorkflowTask:
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running":
        raise WorkflowError("流程已结束")
    if task.status != "pending":
        raise WorkflowError("任务已处理")
    assignee = _find_pending_assignee(task, user)
    if assignee is None:
        raise WorkflowError("无权处理该任务")
    _apply_form_patch(instance, task, node, form_data, user)
    _merge_selections(instance, node_assignees)

    now = timezone.now()
    if assignee.kind == "delegate":
        assignee.status = "approved"
        assignee.action = "approve"
        assignee.comment = comment or ""
        assignee.acted_at = now
        assignee.save(update_fields=["status", "action", "comment", "acted_at"])
        source = assignee.source
        if source:
            source.status = "pending"
            source.save(update_fields=["status"])
        _log(
            instance,
            "delegate_done",
            operator=user,
            task=task,
            node=node,
            comment=comment,
            detail={
                "assignee_id": assignee.id,
                "source_assignee_id": source.id if source else None,
            },
        )
        dispatch_business(
            instance, "on_delegate_done", task, source.user if source else None, user, comment
        )
        task.refresh_from_db()
        return task

    assignee.status = "approved"
    assignee.action = "approve"
    assignee.comment = comment or ""
    assignee.acted_at = now
    assignee.save(update_fields=["status", "action", "comment", "acted_at"])
    _log(
        instance,
        "approve",
        operator=user,
        task=task,
        node=node,
        comment=comment,
        detail={"assignee_id": assignee.id, "mode": task.approval_mode},
    )

    if task.approval_mode == "any":
        _complete_task(instance, task, node, "approve", operator=user, comment=comment)
        _advance_token_from_node(instance, task.token, node)
    elif task.approval_mode == "all":
        remaining = task.assignees.filter(
            status__in=["pending", "waiting", "delegated"]
        ).exists()
        if not remaining:
            _complete_task(instance, task, node, "approve", operator=user, comment=comment)
            _advance_token_from_node(instance, task.token, node)
    else:
        next_assignee = (
            task.assignees.select_for_update()
            .filter(status="waiting")
            .order_by("order", "id")
            .first()
        )
        if next_assignee:
            next_assignee.status = "pending"
            next_assignee.save(update_fields=["status"])
            dispatch_business(instance, "on_task_assignee_activated", task, next_assignee.user)
        else:
            still_delegated = task.assignees.filter(status="delegated").exists()
            if not still_delegated:
                _complete_task(instance, task, node, "approve", operator=user, comment=comment)
                _advance_token_from_node(instance, task.token, node)
    task.refresh_from_db()
    return task


def _parse_reject_policy(node: dict) -> tuple[str, str | None]:
    policy = node.get("reject_policy") or "terminate"
    if isinstance(policy, str):
        if policy == "return_start":
            return "return_node", "start"
        return "terminate", None
    if isinstance(policy, dict):
        policy_type = policy.get("type") or "terminate"
        if policy_type == "return_start":
            return "return_node", "start"
        if policy_type == "return_node":
            return "return_node", policy.get("target") or "start"
    return "terminate", None


@transaction.atomic
def reject_task(
    task_id: int,
    user,
    *,
    comment: str = "",
    form_data: dict | None = None,
) -> WorkflowTask:
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running":
        raise WorkflowError("流程已结束")
    if task.status != "pending":
        raise WorkflowError("任务已处理")
    assignee = _find_pending_assignee(task, user)
    if assignee is None:
        raise WorkflowError("无权处理该任务")
    _apply_form_patch(instance, task, node, form_data, user)

    now = timezone.now()
    if assignee.kind == "delegate":
        assignee.status = "rejected"
        assignee.action = "reject"
        assignee.comment = comment or ""
        assignee.acted_at = now
        assignee.save(update_fields=["status", "action", "comment", "acted_at"])
        source = assignee.source
        if source:
            source.status = "pending"
            source.save(update_fields=["status"])
        _log(
            instance,
            "delegate_done",
            operator=user,
            task=task,
            node=node,
            comment=comment,
            detail={"assignee_id": assignee.id, "result": "reject"},
        )
        dispatch_business(
            instance, "on_delegate_done", task, source.user if source else None, user, comment
        )
        task.refresh_from_db()
        return task

    assignee.status = "rejected"
    assignee.action = "reject"
    assignee.comment = comment or ""
    assignee.acted_at = now
    assignee.save(update_fields=["status", "action", "comment", "acted_at"])
    _log(
        instance,
        "reject",
        operator=user,
        task=task,
        node=node,
        comment=comment,
        detail={"assignee_id": assignee.id},
    )
    task.assignees.filter(status__in=["pending", "waiting", "delegated"]).update(
        status="canceled"
    )
    task.status = "rejected"
    task.result = "reject"
    task.completed_at = now
    task.save(update_fields=["status", "result", "completed_at"])
    dispatch_business(instance, "on_task_completed", task, "reject", user, comment)

    policy_type, target = _parse_reject_policy(node)
    if policy_type == "return_node":
        _return_to_node(
            instance,
            target or "start",
            operator=user,
            reason=comment,
            source_task=task,
            action="reject_return",
        )
    else:
        _finish_instance(instance, "rejected", operator=user, comment=comment)
    task.refresh_from_db()
    return task


@transaction.atomic
def return_task(
    task_id: int,
    user,
    *,
    comment: str = "",
    target_node_id: str | None = None,
) -> WorkflowTask:
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running":
        raise WorkflowError("流程已结束")
    if task.status != "pending":
        raise WorkflowError("任务已处理")
    assignee = _find_pending_assignee(task, user)
    if assignee is None or assignee.kind == "delegate":
        raise WorkflowError("无权处理该任务")
    target = target_node_id
    if not target:
        policy_type, policy_target = _parse_reject_policy(node)
        if policy_type == "return_node":
            target = policy_target
        else:
            target = "start"
    now = timezone.now()
    assignee.status = "rejected"
    assignee.action = "return"
    assignee.comment = comment or ""
    assignee.acted_at = now
    assignee.save(update_fields=["status", "action", "comment", "acted_at"])
    task.assignees.filter(status__in=["pending", "waiting", "delegated"]).update(
        status="canceled"
    )
    task.status = "returned"
    task.result = "return"
    task.completed_at = now
    task.save(update_fields=["status", "result", "completed_at"])
    _log(
        instance,
        "return",
        operator=user,
        task=task,
        node=node,
        comment=comment,
        detail={"target": target},
    )
    dispatch_business(instance, "on_task_completed", task, "return", user, comment)
    _return_to_node(
        instance,
        target,
        operator=user,
        reason=comment,
        source_task=task,
        action="return",
    )
    task.refresh_from_db()
    return task


def _return_to_node(
    instance: ProcessInstance,
    target: str,
    *,
    operator=None,
    reason: str = "",
    source_task: WorkflowTask | None = None,
    action: str = "return",
) -> ProcessInstance:
    if instance.status != "running":
        raise WorkflowError("流程已结束")
    nodes = _get_nodes(instance)
    start_node = _get_start_node(instance)
    if target in ("start", "start_node", "start_event"):
        target = start_node["id"]
    node = nodes.get(target)
    if node is None:
        raise WorkflowError(f"退回目标节点不存在：{target}")
    if node.get("type") == "end":
        raise WorkflowError("不能退回到结束节点")

    _cancel_active(instance, exclude_task_id=source_task.id if source_task else None)
    token = ProcessToken.objects.create(
        instance=instance,
        node_id=target,
        node_type=node.get("type", ""),
        node_name=node.get("name", ""),
        status="active",
        entered_at=timezone.now(),
    )
    _log(
        instance,
        action,
        operator=operator,
        node=node,
        comment=reason,
        detail={"target": target},
    )
    if node.get("type") == "start":
        if not instance.start_user_id:
            raise WorkflowError("流程未设置发起人，无法退回")
        task = WorkflowTask.objects.create(
            instance=instance,
            token=token,
            node_id=target,
            node_name="重新提交",
            approval_mode="any",
            candidate_strategy="START_USER",
            form_permissions={"*": "edit"},
            status="pending",
            config={**node, "from_start": True},
        )
        WorkflowTaskAssignee.objects.create(
            task=task, user_id=instance.start_user_id, order=0, status="pending"
        )
        token.status = "waiting"
        token.save(update_fields=["status", "updated_at"])
        dispatch_business(instance, "on_task_created", task)
    else:
        _run_token(instance, token)
    dispatch_business(instance, "on_returned", target, operator, reason)
    return instance


@transaction.atomic
def transfer_task(
    task_id: int, user, target_user_id: int, comment: str = ""
) -> WorkflowTask:
    from django.contrib.auth import get_user_model

    User = get_user_model()
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running" or task.status != "pending":
        raise WorkflowError("任务不可转办")
    assignee = _find_pending_assignee(task, user)
    if assignee is None or assignee.kind == "delegate":
        raise WorkflowError("无权转办该任务")
    if int(target_user_id) == assignee.user_id:
        raise WorkflowError("不能转办给自己")
    target = User.objects.filter(pk=target_user_id, is_active=True).first()
    if target is None:
        raise WorkflowError("目标用户不存在或已禁用")
    old_user_id = assignee.user_id
    assignee.user = target
    assignee.save(update_fields=["user"])
    _log(
        instance,
        "transfer",
        operator=user,
        task=task,
        node=node,
        comment=comment,
        detail={"from_user_id": old_user_id, "to_user_id": target.id},
    )
    dispatch_business(instance, "on_task_assignee_activated", task, target)
    task.refresh_from_db()
    return task


@transaction.atomic
def delegate_task(
    task_id: int, user, target_user_id: int, comment: str = ""
) -> WorkflowTask:
    from django.contrib.auth import get_user_model

    User = get_user_model()
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running" or task.status != "pending":
        raise WorkflowError("任务不可委派")
    assignee = _find_pending_assignee(task, user)
    if assignee is None or assignee.kind == "delegate":
        raise WorkflowError("无权委派该任务")
    if int(target_user_id) == assignee.user_id:
        raise WorkflowError("不能委派给自己")
    target = User.objects.filter(pk=target_user_id, is_active=True).first()
    if target is None:
        raise WorkflowError("目标用户不存在或已禁用")
    assignee.status = "delegated"
    assignee.delegated_to = target
    assignee.save(update_fields=["status", "delegated_to"])
    WorkflowTaskAssignee.objects.create(
        task=task,
        user=target,
        order=assignee.order,
        status="pending",
        kind="delegate",
        source=assignee,
    )
    _log(
        instance,
        "delegate",
        operator=user,
        task=task,
        node=node,
        comment=comment,
        detail={"from_user_id": user.id, "to_user_id": target.id},
    )
    dispatch_business(instance, "on_task_assignee_activated", task, target)
    task.refresh_from_db()
    return task


@transaction.atomic
def add_sign(
    task_id: int,
    user,
    target_user_ids: list[int],
    *,
    placement: str = "after",
    comment: str = "",
) -> WorkflowTask:
    from django.contrib.auth import get_user_model

    User = get_user_model()
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running" or task.status != "pending":
        raise WorkflowError("任务不可加签")
    actor = _find_pending_assignee(task, user)
    if actor is None or actor.kind == "delegate":
        raise WorkflowError("无权加签该任务")
    if placement not in ("before", "after"):
        raise WorkflowError("加签位置只能是 before 或 after")
    target_ids = []
    seen = set()
    for uid in target_user_ids or []:
        try:
            uid = int(uid)
        except (TypeError, ValueError):
            continue
        if uid in seen or uid == user.id:
            continue
        if not User.objects.filter(pk=uid, is_active=True).exists():
            continue
        seen.add(uid)
        target_ids.append(uid)
    if not target_ids:
        raise WorkflowError("请选择有效的加签用户")

    rows = list(task.assignees.select_for_update().order_by("order", "id"))
    actor_row = next((row for row in rows if row.id == actor.id), None)
    if actor_row is None:
        raise WorkflowError("当前审批人记录不存在")
    new_rows: list[WorkflowTaskAssignee] = []
    if task.approval_mode == "sequential":
        ordered: list[WorkflowTaskAssignee] = []
        inserted = False
        for row in rows:
            if row.id == actor.id and placement == "before":
                for index, uid in enumerate(target_ids):
                    new_row = WorkflowTaskAssignee.objects.create(
                        task=task,
                        user_id=uid,
                        order=row.order,
                        status="pending" if index == 0 else "waiting",
                    )
                    new_rows.append(new_row)
                    ordered.append(new_row)
                inserted = True
                row.status = "waiting"
                row.save(update_fields=["status"])
                ordered.append(row)
            elif row.id == actor.id and placement == "after":
                ordered.append(row)
                for uid in target_ids:
                    new_row = WorkflowTaskAssignee.objects.create(
                        task=task, user_id=uid, order=row.order, status="waiting"
                    )
                    new_rows.append(new_row)
                    ordered.append(new_row)
            else:
                ordered.append(row)
        if not inserted and placement == "before":
            raise WorkflowError("当前审批人记录不存在")
        for index, row in enumerate(ordered):
            if row.order != index + 1:
                row.order = index + 1
                row.save(update_fields=["order"])
    else:
        if placement == "before":
            next_order = actor.order
            task.assignees.filter(order__gte=next_order).update(
                order=F("order") + len(target_ids)
            )
        else:
            next_order = actor.order + 1
            task.assignees.filter(order__gte=next_order).update(
                order=F("order") + len(target_ids)
            )
        for index, uid in enumerate(target_ids):
            new_row = WorkflowTaskAssignee.objects.create(
                task=task,
                user_id=uid,
                order=next_order + index,
                status="pending",
            )
            new_rows.append(new_row)
    _log(
        instance,
        "add_sign",
        operator=user,
        task=task,
        node=node,
        comment=comment,
        detail={"user_ids": target_ids, "placement": placement},
    )
    for row in new_rows:
        dispatch_business(instance, "on_task_assignee_activated", task, row.user)
    task.refresh_from_db()
    return task


@transaction.atomic
def remove_sign(
    task_id: int, user, assignee_id: int, comment: str = ""
) -> WorkflowTask:
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running" or task.status != "pending":
        raise WorkflowError("任务不可减签")
    actor = _find_pending_assignee(task, user)
    if actor is None or actor.kind == "delegate":
        raise WorkflowError("无权减签该任务")
    target = task.assignees.select_for_update().filter(pk=assignee_id).first()
    if target is None:
        raise WorkflowError("被减签的审批人不存在")
    if target.id == actor.id:
        raise WorkflowError("不能移除自己")
    if target.status not in ("pending", "waiting"):
        raise WorkflowError("该审批人已处理，无法移除")
    target.status = "canceled"
    target.save(update_fields=["status"])
    if task.approval_mode == "sequential" and not task.assignees.filter(
        status__in=["pending", "waiting", "delegated"]
    ).exists():
        raise WorkflowError("任务至少保留一名审批人")
    if task.approval_mode == "sequential" and not task.assignees.filter(status="pending").exists():
        next_assignee = (
            task.assignees.select_for_update()
            .filter(status="waiting")
            .order_by("order", "id")
            .first()
        )
        if next_assignee:
            next_assignee.status = "pending"
            next_assignee.save(update_fields=["status"])
    _log(
        instance,
        "remove_sign",
        operator=user,
        task=task,
        node=node,
        comment=comment,
        detail={"assignee_id": assignee_id, "user_id": target.user_id},
    )
    task.refresh_from_db()
    return task


@transaction.atomic
def withdraw_approval(task_id: int, user, comment: str = "") -> WorkflowTask:
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running":
        raise WorkflowError("流程已结束")
    if task.status != "pending":
        raise WorkflowError("当前任务已完成，无法撤回")
    assignee = (
        task.assignees.select_for_update()
        .filter(user=user, status="approved")
        .order_by("-id")
        .first()
    )
    if assignee is None:
        raise WorkflowError("没有可撤回的审批记录")
    assignee.status = "pending"
    assignee.action = ""
    assignee.acted_at = None
    assignee.comment = ""
    assignee.save(update_fields=["status", "action", "acted_at", "comment"])
    _log(
        instance,
        "withdraw_approval",
        operator=user,
        task=task,
        node=node,
        comment=comment,
        detail={"assignee_id": assignee.id},
    )
    dispatch_business(instance, "on_task_assignee_activated", task, user)
    task.refresh_from_db()
    return task


def _is_admin(user) -> bool:
    return bool(
        user
        and getattr(user, "is_authenticated", False)
        and (user.is_staff or user.is_superuser)
    )


@transaction.atomic
def cancel_instance(instance_id: int, user, reason: str = "", action: str = "cancel") -> ProcessInstance:
    instance = ProcessInstance.objects.select_for_update().select_related("definition").get(pk=instance_id)
    if instance.status != "running":
        raise WorkflowError("流程已结束")
    admin = _is_admin(user)
    if action == "terminate":
        if not admin:
            raise WorkflowError("只有管理员可以终止流程")
    elif action == "cancel":
        if not admin and instance.start_user_id != getattr(user, "id", None):
            raise WorkflowError("只有发起人或管理员可以撤销流程")
        if not instance.definition.allow_cancel and not admin:
            raise WorkflowError("该流程不允许发起人撤销")
    else:
        raise WorkflowError("不支持的操作")
    _log(instance, action, operator=user, comment=reason)
    _finish_instance(
        instance,
        "canceled" if action == "cancel" else "terminated",
        operator=user,
        comment=reason,
    )
    instance.refresh_from_db()
    return instance


@transaction.atomic
def timeout_task(task_id: int, action: str) -> WorkflowTask | None:
    task, instance, node, _ = _lock_task(task_id)
    if instance.status != "running" or task.status != "pending":
        return None
    now = timezone.now()
    task.assignees.filter(status__in=["pending", "waiting", "delegated"]).update(
        status="canceled"
    )
    if action == "approve":
        task.status = "approved"
        task.result = "approve"
        task.completed_at = now
        task.save(update_fields=["status", "result", "completed_at"])
        _log(instance, "timeout_approve", task=task, node=node, comment="超时自动通过")
        dispatch_business(instance, "on_task_completed", task, "approve", None, "超时自动通过")
        _advance_token_from_node(instance, task.token, node)
    else:
        task.status = "rejected"
        task.result = "reject"
        task.completed_at = now
        task.save(update_fields=["status", "result", "completed_at"])
        _log(instance, "timeout_reject", task=task, node=node, comment="超时自动驳回")
        dispatch_business(instance, "on_task_completed", task, "reject", None, "超时自动驳回")
        policy_type, target = _parse_reject_policy(node)
        if policy_type == "return_node":
            _return_to_node(
                instance,
                target or "start",
                operator=None,
                reason="超时自动驳回",
                source_task=task,
                action="timeout_return",
            )
        else:
            _finish_instance(instance, "rejected", comment="超时自动驳回")
    task.refresh_from_db()
    return task


def process_timeouts_and_reminders() -> dict:
    now = timezone.now()
    stats = {"timeouts": 0, "reminders": 0, "errors": 0}
    task_ids = list(
        WorkflowTask.objects.filter(
            status="pending",
            due_at__isnull=False,
            due_at__lte=now,
            timeout_action__in=["approve", "reject"],
        )
        .order_by("id")
        .values_list("id", flat=True)[:100]
    )
    for task_id in task_ids:
        try:
            if timeout_task(task_id, WorkflowTask.objects.get(pk=task_id).timeout_action):
                stats["timeouts"] += 1
        except Exception:  # noqa: BLE001 单任务失败不影响其他任务
            stats["errors"] += 1

    remind_ids = list(
        WorkflowTask.objects.filter(
            status="pending", remind_at__isnull=False, remind_at__lte=now
        )
        .order_by("id")
        .values_list("id", flat=True)[:100]
    )
    for task_id in remind_ids:
        try:
            with transaction.atomic():
                task = (
                    WorkflowTask.objects.select_for_update()
                    .select_related("instance")
                    .get(pk=task_id)
                )
                if task.status != "pending" or task.remind_at is None or task.remind_at > now:
                    continue
                dispatch_business(task.instance, "on_task_reminded", task)
                _log(
                    task.instance,
                    "remind",
                    task=task,
                    node=task.config,
                    comment="超时提醒",
                )
                task.remind_count += 1
                if task.remind_repeat_minutes:
                    task.remind_at = now + timedelta(minutes=task.remind_repeat_minutes)
                else:
                    task.remind_at = None
                task.save(update_fields=["remind_count", "remind_at"])
                stats["reminders"] += 1
        except Exception:  # noqa: BLE001
            stats["errors"] += 1
    return stats


def wake_delay_tokens() -> dict:
    now = timezone.now()
    stats = {"woken": 0, "errors": 0}
    token_ids = list(
        ProcessToken.objects.filter(
            status="waiting",
            node_type="delay",
            wake_at__isnull=False,
            wake_at__lte=now,
        )
        .order_by("id")
        .values_list("id", flat=True)[:100]
    )
    for token_id in token_ids:
        try:
            with transaction.atomic():
                token = (
                    ProcessToken.objects.select_for_update()
                    .select_related("instance__definition")
                    .get(pk=token_id)
                )
                if token.status != "waiting" or token.wake_at is None or token.wake_at > now:
                    continue
                instance = ProcessInstance.objects.select_for_update().get(pk=token.instance_id)
                if instance.status != "running":
                    token.status = "canceled"
                    token.left_at = now
                    token.save(update_fields=["status", "left_at", "updated_at"])
                    continue
                nxt = (token.payload or {}).get("delay_next")
                if not nxt:
                    token.status = "completed"
                    token.left_at = now
                    token.save(update_fields=["status", "left_at", "updated_at"])
                    if not ProcessToken.objects.filter(
                        instance=instance, status__in=["active", "waiting"]
                    ).exists():
                        _finish_instance(instance, "approved")
                    continue
                _move_token(token, nxt)
                _run_token(instance, token)
                stats["woken"] += 1
        except Exception:  # noqa: BLE001
            stats["errors"] += 1
    return stats


def process_outbox_once(limit: int = 50) -> dict:
    from apps.notify.models import NotifyChannel
    from apps.notify.senders import notify_send

    stats = {"processed": 0, "failed": 0}
    event_ids = list(
        WorkflowOutboxEvent.objects.filter(
            status="pending", available_at__lte=timezone.now()
        )
        .order_by("id")
        .values_list("id", flat=True)[:limit]
    )
    for event_id in event_ids:
        try:
            with transaction.atomic():
                event = (
                    WorkflowOutboxEvent.objects.select_for_update(skip_locked=True)
                    .filter(pk=event_id, status="pending")
                    .first()
                )
                if event is None:
                    continue
                event.status = "processing"
                event.attempts += 1
                event.locked_at = timezone.now()
                event.save(update_fields=["status", "attempts", "locked_at"])
                try:
                    if event.event_type == "notify":
                        payload = event.payload or {}
                        channel_ids = payload.get("channel_ids") or []
                        if channel_ids:
                            channels = NotifyChannel.objects.filter(
                                id__in=channel_ids, enabled=True
                            )
                            notify_send(
                                channels,
                                payload.get("title") or "流程通知",
                                payload.get("content") or "",
                                source=payload.get("source") or "workflow",
                            )
                    event.status = "done"
                    event.processed_at = timezone.now()
                    event.last_error = ""
                except Exception as exc:  # noqa: BLE001
                    event.status = "pending" if event.attempts < 3 else "failed"
                    event.available_at = timezone.now() + timedelta(
                        seconds=30 * event.attempts
                    )
                    event.last_error = str(exc)
                    stats["failed"] += 1
                event.save(
                    update_fields=[
                        "status",
                        "processed_at",
                        "available_at",
                        "last_error",
                        "locked_at",
                    ]
                )
                if event.status == "done":
                    stats["processed"] += 1
        except Exception:  # noqa: BLE001
            stats["failed"] += 1
    return stats


def get_task_form_context(task: WorkflowTask) -> dict:
    instance = task.instance
    schema = instance.definition.form_schema_snapshot or (
        instance.definition.form.schema if instance.definition.form_id else {"fields": []}
    )
    node = dict(task.config or {})
    node["id"] = task.node_id
    if not node.get("type"):
        node["type"] = "approval"
    permissions = task.form_permissions or node.get("form_permissions") or {}
    if node.get("from_start") or node.get("type") == "start":
        permissions = permissions or {"*": "edit"}
    node["form_permissions"] = permissions
    perm_map = field_permission_map(node, schema)
    return {
        "schema": filter_form_schema(schema, perm_map),
        "permissions": perm_map,
        "form_data": filter_form_data(schema, instance.form_data or {}, perm_map),
        "full_form_data": instance.form_data or {},
        "raw_form_data": instance.form_data or {},
    }
