from rest_framework import serializers

from .crypto import encrypt
from .providers import PROVIDER_MAP
from .models import (
    AiModelConfig, AssistantMessage, AssistantPendingAction, AssistantSession,
)


class AiModelConfigSerializer(serializers.ModelSerializer):
    has_api_key = serializers.BooleanField(read_only=True)
    api_key_masked = serializers.CharField(read_only=True)
    api_key = serializers.CharField(
        write_only=True, required=False, allow_blank=True, max_length=512,
        trim_whitespace=True,
        help_text="留空表示不修改；创建时留空则视为无 Key",
    )
    clear_api_key = serializers.BooleanField(
        write_only=True, required=False, default=False
    )
    provider_label = serializers.CharField(
        source="get_provider_display", read_only=True
    )

    class Meta:
        model = AiModelConfig
        fields = [
            "id", "name", "provider", "provider_label", "base_url", "model",
            "api_key", "has_api_key", "api_key_masked", "clear_api_key",
            "temperature", "max_tokens", "timeout", "extra_params",
            "is_default", "enabled", "last_test_ok",
            "last_test_latency_ms", "last_test_at", "last_test_error",
            "remark", "created_at", "updated_at",
        ]
        read_only_fields = [
            "last_test_ok", "last_test_latency_ms", "last_test_at",
            "last_test_error",
        ]

    def create(self, validated_data):
        api_key = (validated_data.pop("api_key", "") or "").strip()
        validated_data.pop("clear_api_key", None)
        validated_data["api_key_encrypted"] = encrypt(api_key)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        api_key = (validated_data.pop("api_key", "") or "").strip()
        clear_api_key = validated_data.pop("clear_api_key", False)
        if clear_api_key:
            instance.api_key_encrypted = ""
            instance.secret_ref = ""
        elif api_key:
            instance.api_key_encrypted = encrypt(api_key)
        return super().update(instance, validated_data)

    def validate_provider(self, value):
        if value not in PROVIDER_MAP:
            raise serializers.ValidationError("不支持的供应商")
        return value

    def validate_base_url(self, value):
        value = (value or "").strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            raise serializers.ValidationError("接口地址需以 http:// 或 https:// 开头")
        if "<" in value or ">" in value:
            raise serializers.ValidationError("请把接口地址里的占位符替换为真实值")
        return value

    def validate_model(self, value):
        value = (value or "").strip()
        if not value:
            raise serializers.ValidationError("请填写模型名")
        return value

    def validate_extra_params(self, value):
        if value in (None, ""):
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("高级参数必须是 JSON 对象")
        return value

    def validate(self, attrs):
        provider = attrs.get("provider", getattr(self.instance, "provider", ""))
        extra = attrs.get(
            "extra_params", getattr(self.instance, "extra_params", {}) or {}
        )
        if provider == "azure_openai" and not extra.get("api_version"):
            raise serializers.ValidationError(
                "Azure OpenAI 需要在高级参数里填写 api_version，如 {\"api_version\": \"2024-10-21\"}"
            )
        return attrs


class AssistantSessionSerializer(serializers.ModelSerializer):
    message_count = serializers.SerializerMethodField()

    class Meta:
        model = AssistantSession
        fields = ["id", "title", "archived", "message_count",
                  "created_at", "updated_at"]

    def get_message_count(self, obj):
        return getattr(obj, "message_count", None) or obj.messages.count()


class AssistantMessageSerializer(serializers.ModelSerializer):
    text = serializers.CharField(read_only=True)

    class Meta:
        model = AssistantMessage
        fields = ["id", "role", "content", "text", "created_at"]


class AssistantPendingActionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AssistantPendingAction
        fields = ["id", "tool_name", "title", "payload", "warnings",
                  "status", "result", "created_at", "expires_at",
                  "confirmed_at"]


class ChatInputSerializer(serializers.Serializer):
    message = serializers.CharField(max_length=4000, allow_blank=False)


class ConfirmInputSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["confirm", "cancel"],
                                       default="cancel")
