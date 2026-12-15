from django.db.models import Q
from django.utils import timezone
from rest_framework import generics, status, viewsets
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from .models import ApiKey, ProjectMember, Role, User
from .serializers import (
    ApiKeySerializer,
    LoginSerializer,
    ProjectMemberSerializer,
    RoleSerializer,
    UserInfoSerializer,
    UserSerializer,
)


def ok(data, message="success"):
    return Response({"code": 0, "message": message, "data": data})


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        return ok(
            {
                "accessToken": data["access"],
                "refreshToken": data["refresh"],
                "username": data["user"].username,
                "nickname": data["user"].nickname,
            }
        )


class UserInfoView(APIView):
    def get(self, request):
        return ok(UserInfoSerializer(request.user).data)


class RefreshView(TokenRefreshView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        return ok(
            {
                "accessToken": response.data["access"],
                "refreshToken": response.data.get("refresh", request.data.get("refresh")),
            }
        )


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.prefetch_related("roles").order_by("id")
    serializer_class = UserSerializer
    permission_classes = [IsAdminUser]
    search_fields = ["username", "nickname"]
    filterset_fields = ["is_active"]


class RoleViewSet(viewsets.ModelViewSet):
    queryset = Role.objects.order_by("id")
    serializer_class = RoleSerializer
    permission_classes = [IsAdminUser]
    search_fields = ["code", "name"]

    def destroy(self, request, *args, **kwargs):
        role = self.get_object()
        if role.is_builtin:
            return Response(
                {"code": 400, "message": "内置角色不可删除", "data": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        return super().destroy(request, *args, **kwargs)


class ProjectMemberViewSet(viewsets.ModelViewSet):
    queryset = (
        ProjectMember.objects
        .select_related("user", "project")
        .order_by("project_id", "id")
    )
    serializer_class = ProjectMemberSerializer
    permission_classes = [IsAdminUser]
    filterset_fields = ["project", "user", "can_release"]
    search_fields = ["user__username", "user__nickname"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class ApiKeyViewSet(viewsets.ModelViewSet):
    """API Key 管理：仅支持列表/创建/删除，明文密钥只在创建时返回一次。"""

    MAX_ACTIVE_KEYS = 20

    serializer_class = ApiKeySerializer
    http_method_names = ["get", "post", "delete", "head", "options"]

    def get_queryset(self):
        queryset = ApiKey.objects.select_related("user")
        if self.request.user.is_staff:
            return queryset
        return queryset.filter(user=self.request.user)

    def create(self, request, *args, **kwargs):
        now = timezone.now()
        active_count = request.user.api_keys.filter(
            Q(is_active=True),
            Q(expires_at__isnull=True) | Q(expires_at__gt=now),
        ).count()
        if active_count >= self.MAX_ACTIVE_KEYS:
            return Response(
                {"code": 400, "message": "有效 API Key 数量已达上限（20 个）", "data": None},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        raw_key, prefix, key_hash = ApiKey.generate()
        api_key = serializer.save(user=request.user, prefix=prefix, key_hash=key_hash)
        data = self.get_serializer(api_key).data
        data["key"] = raw_key
        return ok(data, "请立即保存，密钥只显示一次")
