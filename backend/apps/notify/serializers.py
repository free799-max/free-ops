from rest_framework import serializers

from .models import NotifyChannel, NotifyRecord

PASSWORD_MASK = "***"


class NotifyChannelSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None)

    class Meta:
        model = NotifyChannel
        fields = [
            "id", "name", "channel_type", "config", "enabled", "remark",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        config = data.get("config")
        if (instance.channel_type == "email" and isinstance(config, dict)
                and config.get("password")):
            data["config"] = {**config, "password": PASSWORD_MASK}
        return data

    def validate(self, attrs):
        channel_type = attrs.get(
            "channel_type",
            self.instance.channel_type if self.instance else None)
        config = attrs.get("config")
        if config is None:
            config = dict(self.instance.config) if self.instance else {}
        else:
            config = dict(config)
            # PATCH 时掩码密码保留原值，避免把 "***" 写回
            if (self.instance and channel_type == "email"
                    and config.get("password") == PASSWORD_MASK):
                config["password"] = (self.instance.config or {}).get(
                    "password", "")
        attrs["config"] = config

        errors = {}
        if channel_type in ("dingtalk", "wecom", "feishu"):
            if not config.get("webhook"):
                errors["config"] = "缺少 webhook"
        elif channel_type == "email":
            missing = [k for k in ("host", "port", "from_addr")
                       if not config.get(k)]
            to_addrs = config.get("to_addrs")
            if not isinstance(to_addrs, list) or not to_addrs:
                missing.append("to_addrs（非空列表）")
            if missing:
                errors["config"] = "缺少 " + ", ".join(missing)
        elif channel_type == "webhook":
            if not config.get("url"):
                errors["config"] = "缺少 url"
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class NotifyRecordSerializer(serializers.ModelSerializer):
    channel_name = serializers.CharField(
        source="channel.name", read_only=True, default=None)

    class Meta:
        model = NotifyRecord
        fields = [
            "id", "channel", "channel_name", "title", "content",
            "status", "error", "source", "created_at",
        ]
        read_only_fields = fields
