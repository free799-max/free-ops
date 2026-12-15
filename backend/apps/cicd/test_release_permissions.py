from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase

from apps.cmdb.models import AssetInstance, AssetModel
from apps.users.models import ProjectMember, User

from .permissions import IsAdminOrProjectMember, user_can_release


class ReleasePermissionTests(TestCase):
    def setUp(self):
        self.model = AssetModel.objects.create(code="project", name="项目")
        self.instance = AssetInstance.objects.create(model=self.model)
        self.user = User.objects.create_user(username="dev", password="x")
        self.app = SimpleNamespace(project="demo-project")

    def _can(self):
        with patch(
            "apps.cicd.permissions.resolve_project_instance_id",
            return_value=self.instance.id,
        ):
            return user_can_release(self.user, self.app)

    def test_admin_always_allowed(self):
        self.user.is_staff = True
        self.user.save(update_fields=["is_staff"])
        self.assertTrue(user_can_release(self.user, self.app))

    def test_non_member_denied(self):
        self.assertFalse(self._can())

    def test_member_allowed(self):
        ProjectMember.objects.create(project=self.instance, user=self.user)
        self.assertTrue(self._can())

    def test_member_without_release_flag_denied(self):
        ProjectMember.objects.create(
            project=self.instance, user=self.user, can_release=False
        )
        self.assertFalse(self._can())

    def test_object_permission_uses_plan_app(self):
        ProjectMember.objects.create(project=self.instance, user=self.user)
        request = SimpleNamespace(user=self.user, method="POST")
        plan = SimpleNamespace(app=self.app)
        permission = IsAdminOrProjectMember()
        with patch(
            "apps.cicd.permissions.resolve_project_instance_id",
            return_value=self.instance.id,
        ):
            self.assertTrue(
                permission.has_object_permission(request, None, plan)
            )
        self.assertFalse(
            permission.has_object_permission(request, None, SimpleNamespace(app=None))
        )
