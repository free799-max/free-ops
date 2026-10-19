from rest_framework import serializers

from apps.ticket.services import display_name

from .models import Secret, SecretAccessLog, SecretBinding, SecretResource


def user_display(user):
    return display_name(user) if user else None


class SecretSerializer(serializers.ModelSerializer):
    """列表/详情：不返回 value，has_value 占位表示已设置值。"""

    secret_type_label = serializers.CharField(source="get_secret_type_display",
                                              read_only=True)
    has_value = serializers.SerializerMethodField()
    binding_count = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Secret
        fields = ["id", "name", "secret_type", "secret_type_label",
                  "description", "has_value", "binding_count", "created_by",
                  "created_by_name", "created_at", "updated_at"]

    def get_has_value(self, obj):
        return bool(obj.value)

    def get_binding_count(self, obj):
        count = getattr(obj, "binding_count", None)
        return count if count is not None else obj.bindings.count()

    def get_created_by_name(self, obj):
        return user_display(obj.created_by)


class SecretWriteSerializer(serializers.Serializer):
    """创建/更新入参：value 为明文，由视图加密落库；更新时留空表示不修改。"""

    name = serializers.CharField(max_length=64)
    secret_type = serializers.ChoiceField(choices=Secret.TYPE_CHOICES,
                                          default="password")
    value = serializers.CharField(required=False, allow_blank=True,
                                  default="", write_only=True)
    description = serializers.CharField(max_length=255, required=False,
                                        allow_blank=True, default="")


class SecretOptionSerializer(serializers.ModelSerializer):
    """下拉选项：CMDB/CICD 选择密钥用。"""

    class Meta:
        model = Secret
        fields = ["id", "name", "secret_type"]


class SecretAccessLogSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source="get_action_display",
                                         read_only=True)
    secret_name_display = serializers.SerializerMethodField()
    operator_name = serializers.SerializerMethodField()

    class Meta:
        model = SecretAccessLog
        fields = ["id", "secret", "secret_name", "secret_name_display",
                  "action", "action_label", "operator", "operator_name",
                  "source", "detail", "created_at"]

    def get_secret_name_display(self, obj):
        return obj.secret_name or (obj.secret.name if obj.secret else "")

    def get_operator_name(self, obj):
        return user_display(obj.operator)


class SecretResourceSerializer(serializers.ModelSerializer):
    """已接入密钥管理的资源模型：联表带出模型信息与实例数/绑定数。"""

    model_code = serializers.CharField(source="model.code", read_only=True)
    model_name = serializers.CharField(source="model.name", read_only=True)
    instance_count = serializers.SerializerMethodField()
    binding_count = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SecretResource
        fields = ["id", "model", "model_code", "model_name",
                  "instance_count", "binding_count",
                  "created_by", "created_by_name", "created_at"]

    def get_instance_count(self, obj):
        count = getattr(obj, "instance_count", None)
        return count if count is not None else obj.model.instances.count()

    def get_binding_count(self, obj):
        count = getattr(obj, "binding_count", None)
        return count if count is not None else obj.model.secret_bindings.count()

    def get_created_by_name(self, obj):
        return user_display(obj.created_by)


class SecretBindingSerializer(serializers.ModelSerializer):
    """凭证关联：联表带出密钥/模型/实例的展示信息与用途标签。"""

    scope = serializers.SerializerMethodField()
    secret_name = serializers.CharField(source="secret.name", read_only=True)
    secret_type = serializers.CharField(source="secret.secret_type",
                                        read_only=True)
    model_code = serializers.CharField(source="model.code", read_only=True)
    model_name = serializers.CharField(source="model.name", read_only=True)
    instance_display = serializers.SerializerMethodField()
    usage_label = serializers.CharField(source="get_usage_display",
                                        read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SecretBinding
        fields = ["id", "scope", "secret", "secret_name", "secret_type",
                  "model", "model_code", "model_name",
                  "instance", "instance_display", "usage", "usage_label",
                  "remark", "created_by", "created_by_name",
                  "created_at", "updated_at"]

    def get_scope(self, obj):
        return "default" if obj.instance_id is None else "instance"

    def get_instance_display(self, obj):
        return obj.instance.display_name if obj.instance_id else None

    def get_created_by_name(self, obj):
        return user_display(obj.created_by)
