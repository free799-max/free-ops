from rest_framework import generics, status, viewsets
from rest_framework.permissions import AllowAny, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenRefreshView

from .models import Role, User
from .serializers import LoginSerializer, RoleSerializer, UserInfoSerializer, UserSerializer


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
