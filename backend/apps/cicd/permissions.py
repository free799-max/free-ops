"""CI/CD 发布权限：管理员或项目成员。"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import AppConfig
from .services import find_instance_by_value, resolve_resource_model


def resolve_project_instance_id(app) -> int | None:
    """把 AppConfig.project（CMDB 资源标识值）解析回项目实例 id。"""
    model, value_field, name_field = resolve_resource_model("project")
    if model is None or value_field is None:
        return None
    instance_id = find_instance_by_value(model, value_field, app.project)
    if instance_id is None and name_field is not None:
        instance_id = find_instance_by_value(model, name_field, app.project)
    return instance_id


def user_can_release(user, app) -> bool:
    if user is None or not getattr(user, "is_authenticated", False):
        return False
    if user.is_superuser or user.is_staff:
        return True
    from apps.users.models import ProjectMember

    instance_id = resolve_project_instance_id(app)
    if not instance_id:
        return False
    return ProjectMember.objects.filter(
        project_id=instance_id, user=user, can_release=True
    ).exists()


class IsAdminOrProjectMember(BasePermission):
    """写操作：管理员直接放行；普通用户必须是该应用所属项目的成员。"""

    message = "只有项目成员可以执行发布操作"

    def has_permission(self, request, view):
        user = request.user
        if user is None or not getattr(user, "is_authenticated", False):
            return False
        if user.is_superuser or user.is_staff:
            return True
        if request.method in SAFE_METHODS:
            return True
        action = getattr(view, "action", None)
        if action in ("create", "build"):
            app_id = (request.data or {}).get("app")
            app = AppConfig.objects.filter(pk=app_id).first() if app_id else None
            return bool(app and user_can_release(user, app))
        # detail action 交给 has_object_permission
        return True

    def has_object_permission(self, request, view, obj):
        user = request.user
        if user.is_superuser or user.is_staff:
            return True
        app = getattr(obj, "app", None)
        if app is None:
            app = getattr(getattr(obj, "plan", None), "app", None)
        return bool(app and user_can_release(user, app))
