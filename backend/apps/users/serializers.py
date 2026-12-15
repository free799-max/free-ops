from django.contrib.auth import authenticate
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken

from .models import ApiKey, ProjectMember, Role, User


class RoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ["id", "code", "name", "description", "is_builtin", "menu_codes", "created_at"]
        read_only_fields = ["is_builtin", "created_at"]


class UserSerializer(serializers.ModelSerializer):
    roles = serializers.PrimaryKeyRelatedField(
        queryset=Role.objects.all(), many=True, required=False
    )
    role_names = serializers.SerializerMethodField()
    password = serializers.CharField(write_only=True, required=False, allow_blank=False)

    class Meta:
        model = User
        fields = [
            "id", "username", "nickname", "email", "is_active", "is_superuser",
            "roles", "role_names", "password", "date_joined",
        ]
        read_only_fields = ["is_superuser", "date_joined"]

    def get_role_names(self, obj):
        return [r.name for r in obj.roles.all()]

    def create(self, validated_data):
        roles = validated_data.pop("roles", [])
        password = validated_data.pop("password", None) or "123456"
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        user.roles.set(roles)
        return user

    def update(self, instance, validated_data):
        roles = validated_data.pop("roles", None)
        password = validated_data.pop("password", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        if roles is not None:
            instance.roles.set(roles)
        return instance


class ApiKeySerializer(serializers.ModelSerializer):
    class Meta:
        model = ApiKey
        fields = ["id", "name", "prefix", "is_active", "expires_at", "last_used_at", "created_at"]
        read_only_fields = ["prefix", "is_active", "last_used_at", "created_at"]


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        request = self.context.get("request")
        user = authenticate(
            request, username=attrs["username"], password=attrs["password"]
        )
        if user is None:
            raise serializers.ValidationError("用户名或密码错误")
        if not user.is_active:
            raise serializers.ValidationError("账号已被禁用")
        refresh = RefreshToken.for_user(user)
        return {
            "user": user,
            "access": str(refresh.access_token),
            "refresh": str(refresh),
        }


class UserInfoSerializer(serializers.ModelSerializer):
    roles = serializers.SerializerMethodField()
    perms = serializers.SerializerMethodField()
    menus = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "nickname", "roles", "perms", "menus", "is_superuser"]

    def get_roles(self, obj):
        if obj.is_superuser:
            return ["admin"]
        return [r.code for r in obj.roles.all()]

    def get_menus(self, obj):
        if obj.is_superuser:
            return ["*"]
        menus = set()
        for role in obj.roles.all():
            codes = role.menu_codes or []
            if "*" in codes:
                return ["*"]
            menus.update(codes)
        return sorted(menus)

    def get_perms(self, obj):
        from apps.cmdb.services.permissions import get_user_model_permissions

        return get_user_model_permissions(obj)

class ProjectMemberSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    nickname = serializers.CharField(source="user.nickname", read_only=True)
    project_name = serializers.CharField(
        source="project.display_name", read_only=True, default=""
    )

    class Meta:
        model = ProjectMember
        fields = [
            "id", "project", "project_name", "user", "username", "nickname",
            "can_release", "created_at",
        ]
        read_only_fields = ["created_at"]

    def validate_project(self, value):
        if value.model.code != "project":
            raise serializers.ValidationError("只能绑定 CMDB 的项目实例")
        return value
