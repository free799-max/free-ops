"""工作流与工单的配置权限辅助。"""

from __future__ import annotations

from django.conf import settings
from rest_framework.permissions import SAFE_METHODS, BasePermission

DEFAULT_ADMIN_ROLE_CODES = {"admin", "ops_admin"}


def is_config_admin(user) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser or user.is_staff:
        return True
    role_codes = set(
        user.roles.values_list("code", flat=True)
    ) if hasattr(user, "roles") else set()
    configured = set(getattr(settings, "WORKFLOW_ADMIN_ROLES", DEFAULT_ADMIN_ROLE_CODES))
    return bool(role_codes & configured)


class IsConfigAdminOrReadOnly(BasePermission):
    message = "只有管理员可以修改该配置"

    def has_permission(self, request, view):
        user = request.user
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        if request.method in SAFE_METHODS:
            return True
        return is_config_admin(user)
