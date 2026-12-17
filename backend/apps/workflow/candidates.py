"""审批人候选策略：配置校验、运行时解析、空候选兜底。"""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model

from .models import UserGroup, UserGroupMember

User = get_user_model()


def _dedupe(values) -> list[int]:
    result: list[int] = []
    seen: set[int] = set()
    for value in values or []:
        try:
            uid = int(value)
        except (TypeError, ValueError):
            continue
        if uid not in seen:
            seen.add(uid)
            result.append(uid)
    return result


def _active_users(ids) -> list[int]:
    ids = _dedupe(ids)
    if not ids:
        return []
    existing = set(
        User.objects.filter(id__in=ids, is_active=True).values_list("id", flat=True)
    )
    return [uid for uid in ids if uid in existing]


def _as_id_list(value: Any) -> list[int]:
    if value is None:
        return []
    if isinstance(value, bool):
        return []
    if isinstance(value, (int, float)):
        return _dedupe([value])
    if isinstance(value, str):
        parts = [part.strip() for part in value.replace(";", ",").split(",")]
        return _dedupe([part for part in parts if part])
    if isinstance(value, list):
        return _dedupe(value)
    if isinstance(value, dict):
        for key in ("id", "value", "user_id"):
            if key in value:
                return _as_id_list(value[key])
    return []


def _require_list_param(param: dict, key: str) -> list:
    value = param.get(key) if isinstance(param, dict) else None
    if not isinstance(value, list) or not value:
        raise ValueError(f"参数 {key} 必须是非空数组")
    return value


class CandidateStrategy:
    code = ""
    label = ""
    description = ""
    requires_param = True

    def validate_param(self, param: dict) -> None:
        if self.requires_param and not isinstance(param, dict):
            raise ValueError(f"策略 {self.code} 参数必须是对象")

    def resolve(self, ctx, param: dict, node: dict | None = None) -> list[int]:
        raise NotImplementedError


class UserStrategy(CandidateStrategy):
    code = "USER"
    label = "指定用户"
    description = "参数 user_ids：用户 ID 数组"

    def validate_param(self, param):
        _require_list_param(param, "user_ids")

    def resolve(self, ctx, param, node=None):
        return _active_users(param.get("user_ids") or [])


class RoleStrategy(CandidateStrategy):
    code = "ROLE"
    label = "角色"
    description = "参数 role_codes 或 role_ids"

    def validate_param(self, param):
        if not param.get("role_codes") and not param.get("role_ids"):
            raise ValueError("ROLE 策略需要 role_codes 或 role_ids")

    def resolve(self, ctx, param, node=None):
        from apps.users.models import Role

        role_ids = _dedupe(param.get("role_ids") or [])
        role_codes = param.get("role_codes") or []
        query = User.objects.filter(is_active=True, roles__in=Role.objects.all())
        if role_ids:
            query = query.filter(roles__id__in=role_ids)
        if role_codes:
            query = query.filter(roles__code__in=role_codes)
        return _active_users(query.values_list("id", flat=True).distinct())


class UserGroupStrategy(CandidateStrategy):
    code = "USER_GROUP"
    label = "用户组成员"
    description = "参数 group_ids：用户组 ID 数组"

    def validate_param(self, param):
        _require_list_param(param, "group_ids")

    def resolve(self, ctx, param, node=None):
        group_ids = _dedupe(param.get("group_ids") or [])
        ids = UserGroupMember.objects.filter(
            group_id__in=group_ids, group__enabled=True, user__is_active=True
        ).values_list("user_id", flat=True)
        return _active_users(ids)


class GroupLeaderStrategy(CandidateStrategy):
    code = "GROUP_LEADER"
    label = "用户组负责人"
    description = "参数 group_ids：用户组 ID 数组，仅取负责人"

    def validate_param(self, param):
        _require_list_param(param, "group_ids")

    def resolve(self, ctx, param, node=None):
        group_ids = _dedupe(param.get("group_ids") or [])
        ids = UserGroupMember.objects.filter(
            group_id__in=group_ids,
            group__enabled=True,
            is_leader=True,
            user__is_active=True,
        ).values_list("user_id", flat=True)
        return _active_users(ids)


class ProjectMemberStrategy(CandidateStrategy):
    code = "PROJECT_MEMBER"
    label = "项目成员"
    description = "取流程变量 project_id（或表单 project_id）对应项目成员，可选 can_release"

    requires_param = False

    def resolve(self, ctx, param, node=None):
        from apps.users.models import ProjectMember

        param = param or {}
        project_id = param.get("project_id") or getattr(ctx, "variables", {}).get("project_id")
        if not project_id:
            project_id = (getattr(ctx, "form_data", {}) or {}).get("project_id")
        if not project_id:
            return []
        query = ProjectMember.objects.filter(project_id=project_id, user__is_active=True)
        if param.get("can_release"):
            query = query.filter(can_release=True)
        return _active_users(query.values_list("user_id", flat=True))


class FormUserStrategy(CandidateStrategy):
    code = "FORM_USER"
    label = "表单内用户字段"
    description = "参数 field：表单字段 key，值为用户 ID 或数组"

    def validate_param(self, param):
        if not isinstance(param, dict) or not param.get("field"):
            raise ValueError("FORM_USER 策略需要 field 参数")

    def resolve(self, ctx, param, node=None):
        field = param.get("field")
        data = getattr(ctx, "form_data", {}) or {}
        return _active_users(_as_id_list(data.get(field)))


class StartUserStrategy(CandidateStrategy):
    code = "START_USER"
    label = "发起人本人"
    description = "无需参数"

    requires_param = False

    def resolve(self, ctx, param, node=None):
        start_user_id = getattr(ctx, "start_user_id", None)
        return _active_users([start_user_id] if start_user_id else [])


class SelectedAssigneeStrategy(CandidateStrategy):
    code = "START_USER_SELECT"
    label = "发起人自选"
    description = "无需参数，发起时在 selected_assignees 中传入节点审批人"

    requires_param = False

    def resolve(self, ctx, param, node=None):
        return _resolve_selected(ctx, node)


class ApproveUserSelectStrategy(SelectedAssigneeStrategy):
    code = "APPROVE_USER_SELECT"
    label = "审批人自选"
    description = "无需参数，上一节点审批时指定下一节点审批人"


def _resolve_selected(ctx, node) -> list[int]:
    node_id = (node or {}).get("id")
    if not node_id:
        return []
    variables = getattr(ctx, "variables", {}) or {}
    selections = variables.get("selected_assignees") or {}
    if not isinstance(selections, dict):
        return []
    return _active_users(_as_id_list(selections.get(node_id)))


class ExpressionStrategy(CandidateStrategy):
    code = "EXPRESSION"
    label = "流程变量"
    description = "参数 variable：从流程变量或表单数据读取用户 ID / 数组"

    def validate_param(self, param):
        if not isinstance(param, dict) or not param.get("variable"):
            raise ValueError("EXPRESSION 策略需要 variable 参数")

    def resolve(self, ctx, param, node=None):
        variable = param.get("variable")
        if variable in (getattr(ctx, "variables", {}) or {}):
            value = ctx.variables.get(variable)
        else:
            value = (getattr(ctx, "form_data", {}) or {}).get(variable)
        return _active_users(_as_id_list(value))


STRATEGIES: dict[str, CandidateStrategy] = {
    strategy.code: strategy
    for strategy in (
        UserStrategy(),
        RoleStrategy(),
        UserGroupStrategy(),
        GroupLeaderStrategy(),
        ProjectMemberStrategy(),
        FormUserStrategy(),
        StartUserStrategy(),
        SelectedAssigneeStrategy(),
        ApproveUserSelectStrategy(),
        ExpressionStrategy(),
    )
}


def get_strategy(code: str) -> CandidateStrategy | None:
    if not code:
        return None
    return STRATEGIES.get(str(code).upper())


def validate_strategy_config(strategy: CandidateStrategy, param: Any) -> None:
    if param is None:
        param = {}
    if not isinstance(param, dict):
        raise ValueError("审批人策略参数必须是 JSON 对象")
    strategy.validate_param(param)


def resolve_strategy(
    code: str, ctx, param: dict | None = None, node: dict | None = None
) -> list[int]:
    strategy = get_strategy(code)
    if strategy is None:
        raise ValueError(f"未知的审批人策略：{code}")
    param = param or {}
    strategy.validate_param(param)
    return _active_users(strategy.resolve(ctx, param, node=node))


def resolve_candidates(ctx, node: dict) -> list[int]:
    candidate = node.get("candidate") or {}
    strategy_code = str(candidate.get("strategy") or "")
    param = candidate.get("param") or {}
    users = resolve_strategy(strategy_code, ctx, param, node=node)
    if node.get("skip_start_user"):
        start_user_id = getattr(ctx, "start_user_id", None)
        if len(users) > 1 and start_user_id in users:
            users = [uid for uid in users if uid != start_user_id]
    return users


def resolve_empty_policy(ctx, node: dict) -> tuple[str, list[int]]:
    """候选人为空时返回 (auto_approve/auto_reject/users, 用户列表)。"""
    policy = node.get("empty_policy") or {}
    strategy_code = str(policy.get("strategy") or "").upper()
    param = policy.get("param") or {}
    if strategy_code == "AUTO_APPROVE":
        return "auto_approve", []
    if strategy_code == "AUTO_REJECT":
        return "auto_reject", []
    if strategy_code in STRATEGIES:
        try:
            users = resolve_strategy(strategy_code, ctx, param, node=node)
        except ValueError:
            users = []
        if users:
            return "users", users
    staff_ids = User.objects.filter(
        is_active=True, is_staff=True
    ).values_list("id", flat=True)
    staff = _active_users(staff_ids)
    if staff:
        return "users", staff
    start_user_id = getattr(ctx, "start_user_id", None)
    start_user = _active_users([start_user_id] if start_user_id else [])
    if start_user:
        return "users", start_user
    return "auto_approve", []


def strategy_metadata() -> list[dict]:
    return [
        {
            "code": strategy.code,
            "label": strategy.label,
            "description": strategy.description,
            "requires_param": strategy.requires_param,
        }
        for strategy in STRATEGIES.values()
    ]
