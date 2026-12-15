from rest_framework import serializers

from apps.notify.models import NotifyChannel
from apps.secret.services import resolve_secret_ref

from .models import (
    MonitorAlert, MonitorAlertLog, MonitorAlertRule, MonitorDatasource,
    MonitorResource, MonitorSilence,
)


class MonitorDatasourceSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    auth_label = serializers.CharField(
        source="get_auth_type_display", read_only=True)
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None)

    class Meta:
        model = MonitorDatasource
        fields = [
            "id", "name", "kind", "kind_label", "base_url",
            "auth_type", "auth_label", "username", "secret_ref",
            "verify_ssl", "timeout", "is_default", "enabled", "remark",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by", "created_at", "updated_at"]

    def validate_base_url(self, value):
        value = (value or "").strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            raise serializers.ValidationError("地址需以 http:// 或 https:// 开头")
        return value

    def validate_secret_ref(self, value):
        if not value:
            return ""
        if resolve_secret_ref(value) is None:
            raise serializers.ValidationError(
                "请通过密钥选择器绑定密钥（secret://<id>）")
        return value

    def validate(self, attrs):
        auth_type = attrs.get("auth_type",
                              getattr(self.instance, "auth_type", "none"))
        secret_ref = attrs.get("secret_ref",
                               getattr(self.instance, "secret_ref", ""))
        if auth_type != "none" and not secret_ref:
            raise serializers.ValidationError(
                {"secret_ref": "开启认证后必须绑定密钥"})
        return attrs


class MonitorResourceSerializer(serializers.ModelSerializer):
    scope_label = serializers.CharField(source="get_scope_display", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    status_label = serializers.CharField(
        source="get_last_status_display", read_only=True)
    datasource_name = serializers.CharField(
        source="datasource.name", read_only=True, default=None)

    class Meta:
        model = MonitorResource
        fields = [
            "id", "name", "scope", "scope_label", "kind", "kind_label",
            "datasource", "datasource_name", "labels", "log_selector",
            "group", "description", "order", "enabled",
            "last_status", "status_label", "last_checked_at", "last_detail",
            "created_at", "updated_at",
        ]
        read_only_fields = ["last_status", "last_checked_at", "last_detail",
                            "created_at", "updated_at"]

    def validate_labels(self, value):
        if value in (None, ""):
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("匹配标签必须是键值对象")
        return value


class MonitorAlertLogSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source="get_action_display",
                                         read_only=True)
    operator_name = serializers.CharField(
        source="operator.username", read_only=True, default=None)

    class Meta:
        model = MonitorAlertLog
        fields = ["id", "action", "action_label", "detail",
                  "operator_name", "created_at"]


class MonitorAlertRuleSerializer(serializers.ModelSerializer):
    channels = serializers.PrimaryKeyRelatedField(
        many=True, required=False, queryset=NotifyChannel.objects.all())
    channel_names = serializers.SerializerMethodField()
    scope_label = serializers.CharField(source="get_scope_display", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    severity_label = serializers.CharField(
        source="get_severity_display", read_only=True)
    operator_label = serializers.CharField(
        source="get_operator_display", read_only=True)
    datasource_name = serializers.CharField(
        source="datasource.name", read_only=True, default=None)

    class Meta:
        model = MonitorAlertRule
        fields = [
            "id", "name", "scope", "scope_label", "kind", "kind_label",
            "datasource", "datasource_name", "expr", "operator",
            "operator_label", "threshold", "for_seconds", "severity",
            "severity_label", "summary", "description", "labels",
            "channels", "channel_names", "enabled", "notify_resolved",
            "last_eval_at", "last_state", "last_error", "last_value",
            "created_at", "updated_at",
        ]
        read_only_fields = ["last_eval_at", "last_state", "last_error",
                            "last_value", "created_at", "updated_at"]

    def get_channel_names(self, obj):
        return [channel.name for channel in obj.channels.all()]

    def validate_expr(self, value):
        if not (value or "").strip():
            raise serializers.ValidationError("查询表达式不能为空")
        return value.strip()

    def validate(self, attrs):
        kind = attrs.get("kind", getattr(self.instance, "kind", "metric"))
        datasource = attrs.get(
            "datasource", getattr(self.instance, "datasource", None))
        if datasource is not None:
            expected = "loki" if kind == "log" else "prometheus"
            if datasource.kind != expected:
                raise serializers.ValidationError(
                    {"datasource": f"{kind} 规则需要使用 "
                                   f"{expected} 类型的数据源"})
        return attrs


class MonitorAlertSerializer(serializers.ModelSerializer):
    rule_name = serializers.CharField(
        source="rule.name", read_only=True, default=None)
    scope_label = serializers.CharField(source="get_scope_display", read_only=True)
    severity_label = serializers.CharField(
        source="get_severity_display", read_only=True)
    status_label = serializers.CharField(
        source="get_status_display", read_only=True)
    source_label = serializers.CharField(
        source="get_source_display", read_only=True)
    acked_by_name = serializers.CharField(
        source="acked_by.username", read_only=True, default=None)

    class Meta:
        model = MonitorAlert
        fields = [
            "id", "rule", "rule_name", "source", "source_label",
            "fingerprint", "scope", "scope_label", "severity",
            "severity_label", "status", "status_label", "labels",
            "annotations", "value", "summary", "description",
            "started_at", "last_seen_at", "resolved_at",
            "acked_by", "acked_by_name", "acked_at", "note",
            "created_at", "updated_at",
        ]
        read_only_fields = fields


class MonitorAlertDetailSerializer(MonitorAlertSerializer):
    timeline = MonitorAlertLogSerializer(many=True, read_only=True)

    class Meta(MonitorAlertSerializer.Meta):
        fields = MonitorAlertSerializer.Meta.fields + ["timeline"]


class MonitorSilenceSerializer(serializers.ModelSerializer):
    scope_label = serializers.CharField(source="get_scope_display", read_only=True)
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None)
    active = serializers.SerializerMethodField()

    class Meta:
        model = MonitorSilence
        fields = [
            "id", "name", "scope", "scope_label", "matchers",
            "starts_at", "ends_at", "reason", "enabled", "active",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by", "created_at", "updated_at"]

    def get_active(self, obj):
        return obj.is_active()

    def validate_matchers(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("匹配条件必须是数组")
        cleaned = []
        for item in value:
            if not isinstance(item, dict) or not item.get("label"):
                raise serializers.ValidationError(
                    "每项需包含 label（可带 value / regex）")
            cleaned.append({
                "label": str(item["label"]),
                "value": str(item.get("value", "")),
                "regex": bool(item.get("regex", False)),
            })
        return cleaned
