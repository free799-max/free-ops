from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ApiKeyViewSet, LoginView, ProjectMemberViewSet, RefreshView,
    RoleViewSet, UserInfoView, UserViewSet,
)

router = DefaultRouter()
router.register("users", UserViewSet, basename="user")
router.register("roles", RoleViewSet, basename="role")
router.register("api-keys", ApiKeyViewSet, basename="api-key")
router.register("project-members", ProjectMemberViewSet,
                basename="project-member")

urlpatterns = [
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/refresh/", RefreshView.as_view(), name="token-refresh"),
    path("auth/user-info/", UserInfoView.as_view(), name="user-info"),
    path("", include(router.urls)),
]
