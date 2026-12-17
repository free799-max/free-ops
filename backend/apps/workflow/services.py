"""流程定义的发布、版本复制、候选人预览等用例服务。"""

from __future__ import annotations

import copy
from types import SimpleNamespace

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .candidates import resolve_candidates, resolve_empty_policy, resolve_strategy
from .models import WorkflowDefinition
from .schema import validate_flow_model, validate_form_schema


def publish_definition(definition: WorkflowDefinition, user=None) -> WorkflowDefinition:
    with transaction.atomic():
        definition = WorkflowDefinition.objects.select_for_update().get(pk=definition.pk)
        if definition.status == "published":
            raise ValueError("流程已发布")
        validate_flow_model(definition.flow_model)
        if definition.form_id:
            schema = validate_form_schema(definition.form.schema)
            definition.form_schema_snapshot = copy.deepcopy(schema)
        else:
            definition.form_schema_snapshot = validate_form_schema(
                definition.form_schema_snapshot or {"fields": []}
            )
        WorkflowDefinition.objects.filter(
            key=definition.key, status="published"
        ).exclude(pk=definition.pk).update(status="disabled", updated_at=timezone.now())
        definition.status = "published"
        definition.published_at = timezone.now()
        if user and getattr(user, "pk", None):
            definition.updated_by = user
        definition.save(
            update_fields=[
                "status",
                "published_at",
                "form_schema_snapshot",
                "updated_by",
                "updated_at",
            ]
        )
        return definition


def disable_definition(definition: WorkflowDefinition, user=None) -> WorkflowDefinition:
    if definition.status not in ("published", "disabled"):
        raise ValueError("只有已发布或已停用的流程可以停用")
    definition.status = "disabled"
    if user and getattr(user, "pk", None):
        definition.updated_by = user
    definition.save(update_fields=["status", "updated_by", "updated_at"])
    return definition


def clone_definition(definition: WorkflowDefinition, user=None) -> WorkflowDefinition:
    with transaction.atomic():
        definition = WorkflowDefinition.objects.select_for_update().get(pk=definition.pk)
        max_version = (
            WorkflowDefinition.objects.filter(key=definition.key).aggregate(
                value=Max("version")
            )["value"]
            or definition.version
        )
        clone = WorkflowDefinition.objects.create(
            key=definition.key,
            name=definition.name,
            category_id=definition.category_id,
            description=definition.description,
            icon=definition.icon,
            version=max_version + 1,
            status="draft",
            form_id=definition.form_id,
            form_schema_snapshot=copy.deepcopy(definition.form_schema_snapshot or {}),
            flow_model=copy.deepcopy(definition.flow_model or {}),
            settings=copy.deepcopy(definition.settings or {}),
            allow_cancel=definition.allow_cancel,
            allow_withdraw=definition.allow_withdraw,
            created_by=user if getattr(user, "pk", None) else None,
            updated_by=user if getattr(user, "pk", None) else None,
        )
        return clone


def preview_candidates(
    definition: WorkflowDefinition,
    node_id: str,
    *,
    user=None,
    form_data: dict | None = None,
    project_id: int | None = None,
    assignee_selections: dict | None = None,
    start_user_id: int | None = None,
) -> dict:
    validate_flow_model(definition.flow_model)
    nodes = {node["id"]: node for node in definition.flow_model.get("nodes", [])}
    node = nodes.get(node_id)
    if node is None:
        raise ValueError("节点不存在")
    if node.get("type") not in ("approval", "cc"):
        raise ValueError("只有审批或抄送节点可以预览候选人")
    ctx = SimpleNamespace(
        form_data=form_data or {},
        variables={
            "project_id": project_id,
            "selected_assignees": assignee_selections or {},
        },
        start_user_id=start_user_id or (getattr(user, "id", None)),
    )
    auto_mode = None
    candidates = resolve_candidates(ctx, node)
    if not candidates:
        auto_mode, candidates = resolve_empty_policy(ctx, node)
    from django.contrib.auth import get_user_model

    User = get_user_model()
    user_map = {
        user.id: user for user in User.objects.filter(id__in=candidates, is_active=True)
    }
    users = [
        {
            "id": uid,
            "username": user_map[uid].username,
            "nickname": user_map[uid].nickname,
            "label": user_map[uid].nickname or user_map[uid].username,
        }
        for uid in candidates
        if uid in user_map
    ]
    return {"node_id": node_id, "node_name": node.get("name", ""), "users": users, "auto_mode": auto_mode}
