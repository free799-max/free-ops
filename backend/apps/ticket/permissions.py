"""工单权限判定：查看范围、处理资格、配置权限。"""

from __future__ import annotations

from django.db.models import Q

from apps.workflow.permissions import is_config_admin

from .models import Ticket, TicketType


def user_role_codes(user) -> set[str]:
    if not user or not getattr(user, "is_authenticated", False):
        return set()
    if not hasattr(user, "roles"):
        return set()
    return set(user.roles.values_list("code", flat=True))


def is_group_member(user, group_id) -> bool:
    if not group_id or not user or not getattr(user, "pk", None):
        return False
    from apps.workflow.models import UserGroupMember

    return UserGroupMember.objects.filter(group_id=group_id, user=user).exists()


def can_handle_ticket(user, ticket: Ticket) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if is_config_admin(user):
        return True
    if ticket.assignee_id == user.id:
        return True
    if ticket.assignee_group_id and is_group_member(user, ticket.assignee_group_id):
        return True
    role_codes = user_role_codes(user)
    handler_codes = set(ticket.type.handler_role_codes or [])
    if handler_codes and (role_codes & handler_codes):
        return True
    if not handler_codes and not ticket.assignee_group_id and not ticket.assignee_id:
        return True
    return False


def visible_tickets_qs(user):
    if user is None or not getattr(user, "is_authenticated", False):
        return Ticket.objects.none()
    qs = Ticket.objects.all()
    if is_config_admin(user):
        return qs
    role_codes = user_role_codes(user)
    type_ids = []
    if role_codes:
        for type_id, codes in TicketType.objects.values_list("id", "handler_role_codes"):
            if set(codes or []) & role_codes:
                type_ids.append(type_id)
    condition = (
        Q(reporter=user)
        | Q(assignee=user)
        | Q(watchers=user)
        | Q(assignee_group__members__user=user)
        | Q(workflow_instance__tasks__assignees__user=user)
        | Q(workflow_instance__ccs__user=user)
        | Q(project__project_members__user=user)
        | Q(assignee_group__isnull=True, type__handler_role_codes=[])
    )
    if type_ids:
        condition |= Q(type_id__in=type_ids)
    return qs.filter(condition).distinct()


def can_view_ticket(user, ticket: Ticket) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if is_config_admin(user):
        return True
    return visible_tickets_qs(user).filter(pk=ticket.pk).exists()
