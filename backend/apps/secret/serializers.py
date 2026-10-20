from rest_framework import serializers

from apps.cmdb.models import AssetModel
from apps.ticket.services import display_name

from .constants import (
    METADATA_FIELD_LABELS,
    SECRET_FIELD_LABELS,
    SECRET_TYPE_SPECS,
    SECRET_TYPE_LABELS,
    USAGE_LABELS,
    USAGE_SECRET_TYPES,
)
from .models import (
    CredentialTemplate,
    CredentialTemplateModel,
    Secret,
    SecretAccessLog,
    SecretBinding,
    SecretResource,
)


def accepted_usages(secret_type):
    """该类型可承担的用途，顺序与 USAGE_SECRET_TYPES 一致。"""
    return [usage for usage, types in USAGE_SECRET_TYPES.items()
            if secret_type in types]


def user_display(user):
    return display_name(user) if user else None


def _secret_field_labels(secret_type, keys):
    labels = []
    for key in keys:
        label = SECRET_FIELD_LABELS.get(key, key)
        if label not in labels:
            labels.append(label)
    return "、".join(labels)


def normalize_secret_fields(secret_type, fields):
    """校验并归一化加密字段：拒绝未知字段，必填项不能为空。"""
    spec = SECRET_TYPE_SPECS.get(secret_type)
    if spec is None:
        raise serializers.ValidationError(
            {"secret_type": f"未知的密钥类型：{secret_type}"})
    if not isinstance(fields, dict):
        raise serializers.ValidationError({"fields": "密钥字段须为对象"})
    allowed = set(spec["secret_fields"])
    unknown = sorted(set(fields) - allowed)
    if unknown:
        raise serializers.ValidationError(
            {"fields": f"类型「{SECRET_TYPE_LABELS[secret_type]}」不支持字段："
                       f"{'、'.join(unknown)}"})
    normalized = {}
    for key, value in fields.items():
        text = "" if value is None else str(value)
        if text:
            normalized[str(key)] = text
    missing = [key for key in spec["required"] if not normalized.get(key)]
    if missing:
        raise serializers.ValidationError(
            {"fields": f"请填写{_secret_field_labels(secret_type, missing)}"})
    return normalized


def normalize_metadata(secret_type, metadata):
    """校验并归一化非敏感元数据：只保留该类型白名单内的字段。"""
    spec = SECRET_TYPE_SPECS.get(secret_type)
    if spec is None:
        raise serializers.ValidationError(
            {"secret_type": f"未知的密钥类型：{secret_type}"})
    if metadata in (None, ""):
        metadata = {}
    if not isinstance(metadata, dict):
        raise serializers.ValidationError({"metadata": "元数据须为对象"})
    allowed = set(spec.get("metadata_fields", ()))
    cleaned = {}
    for key, value in metadata.items():
        if key not in allowed or value in (None, ""):
            continue
        if key == "port":
            try:
                port = int(value)
            except (TypeError, ValueError):
                raise serializers.ValidationError(
                    {"metadata": "端口须为 1-65535 的整数"}) from None
            if not 1 <= port <= 65535:
                raise serializers.ValidationError(
                    {"metadata": "端口须为 1-65535 的整数"})
            cleaned[key] = port
            continue
        text = str(value).strip()
        if not text:
            continue
        if len(text) > 255:
            label = METADATA_FIELD_LABELS.get(key, key)
            raise serializers.ValidationError(
                {"metadata": f"{label}长度不能超过 255 个字符"})
        cleaned[key] = text
    missing = [key for key in spec.get("required_metadata", ())
               if not cleaned.get(key)]
    if missing:
        labels = "、".join(METADATA_FIELD_LABELS.get(k, k) for k in missing)
        raise serializers.ValidationError({"metadata": f"请填写{labels}"})
    return cleaned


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
                  "username", "metadata", "description", "has_value",
                  "binding_count", "created_by", "created_by_name",
                  "created_at", "updated_at"]

    def get_has_value(self, obj):
        return bool(obj.value)

    def get_binding_count(self, obj):
        count = getattr(obj, "binding_count", None)
        return count if count is not None else obj.bindings.count()

    def get_created_by_name(self, obj):
        return user_display(obj.created_by)


class SecretWriteSerializer(serializers.Serializer):
    """创建/更新入参：value/fields 为明文，由视图加密落库。

    新前端优先提交 fields（按类型给出结构化字段）；value 作为兼容入口，
    单字段类型会映射到该类型的主字段。更新时两者都留空表示不改密钥值。
    """

    name = serializers.CharField(max_length=64)
    secret_type = serializers.ChoiceField(choices=Secret.TYPE_CHOICES,
                                          default="password")
    value = serializers.CharField(required=False, allow_blank=True,
                                  default="", write_only=True)
    fields = serializers.DictField(child=serializers.CharField(
        allow_blank=True), required=False, write_only=True)
    username = serializers.CharField(max_length=128, required=False,
                                     allow_blank=True)
    metadata = serializers.JSONField(required=False)
    description = serializers.CharField(max_length=255, required=False,
                                        allow_blank=True, default="")

    def validate(self, attrs):
        instance = self.instance
        secret_type = attrs.get("secret_type") or (
            instance.secret_type if instance else "password")
        if (instance is not None and "secret_type" in attrs
                and attrs["secret_type"] != instance.secret_type):
            raise serializers.ValidationError(
                {"secret_type": "密钥类型创建后不可修改，请新建一条密钥"})
        spec = SECRET_TYPE_SPECS.get(secret_type)
        if spec is None:
            raise serializers.ValidationError(
                {"secret_type": f"未知的密钥类型：{secret_type}"})

        # 认证字段：fields 优先；value 为兼容入口，映射到主字段
        if "fields" in attrs:
            attrs["fields"] = normalize_secret_fields(
                secret_type, attrs.pop("fields"))
        elif attrs.get("value"):
            fields = {spec["primary"]: attrs.pop("value")}
            missing = [key for key in spec["required"]
                       if not fields.get(key)]
            if missing:
                raise serializers.ValidationError(
                    {"value": f"该类型还需填写"
                              f"{_secret_field_labels(secret_type, missing)}，"
                              "请使用结构化字段提交"})
            attrs["fields"] = fields
        else:
            attrs.pop("value", None)

        # 账号：主机账号必填；纯密钥类型不允许写账号
        if "username" in attrs:
            username = (attrs.get("username") or "").strip()
            policy = spec.get("username", "optional")
            if policy == "none" and username:
                raise serializers.ValidationError(
                    {"username": f"类型「{SECRET_TYPE_LABELS[secret_type]}」"
                                 "不使用账号字段"})
            attrs["username"] = username
        elif instance is None and spec.get("username") == "required":
            raise serializers.ValidationError({"username": "请填写账号"})

        # 元数据：只做校验，未提交的字段保持原值
        if "metadata" in attrs:
            attrs["metadata"] = normalize_metadata(
                secret_type, attrs["metadata"])
        elif instance is None:
            attrs["metadata"] = normalize_metadata(secret_type, {})

        if instance is None and not attrs.get("fields"):
            raise serializers.ValidationError(
                {"value": "创建时密钥内容不能为空"})
        return attrs


class SecretOptionSerializer(serializers.ModelSerializer):
    """选择器选项：带账号/元数据等非敏感信息，便于用户判断选的是哪条。"""

    secret_type_label = serializers.CharField(source="get_secret_type_display",
                                              read_only=True)
    has_value = serializers.SerializerMethodField()

    class Meta:
        model = Secret
        fields = ["id", "name", "secret_type", "secret_type_label",
                  "username", "metadata", "description", "has_value",
                  "updated_at"]

    def get_has_value(self, obj):
        return bool(obj.value)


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
    model_icon = serializers.CharField(source="model.icon", read_only=True)
    group_id = serializers.IntegerField(source="model.group_id",
                                        read_only=True)
    group_name = serializers.CharField(source="model.group.name",
                                       read_only=True, default="")
    instance_count = serializers.SerializerMethodField()
    binding_count = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = SecretResource
        fields = ["id", "model", "model_code", "model_name", "model_icon",
                  "group_id", "group_name",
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
    secret_username = serializers.CharField(source="secret.username",
                                            read_only=True)
    secret_metadata = serializers.JSONField(source="secret.metadata",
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
                  "secret_username", "secret_metadata",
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


class CredentialTemplateSerializer(serializers.ModelSerializer):
    """凭证模板列表/详情：不返回密文，只带类型、用途与关联模型。"""

    secret_type_label = serializers.CharField(source="get_secret_type_display",
                                              read_only=True)
    usage_label = serializers.CharField(source="get_usage_display",
                                        read_only=True)
    has_value = serializers.SerializerMethodField()
    models = serializers.SerializerMethodField()
    model_count = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = CredentialTemplate
        fields = ["id", "name", "secret_type", "secret_type_label",
                  "usage", "usage_label", "username", "metadata",
                  "description", "has_value", "models", "model_count",
                  "created_by", "created_by_name",
                  "created_at", "updated_at"]

    def get_has_value(self, obj):
        return bool(obj.value)

    def get_models(self, obj):
        return [{"id": m.id, "code": m.code, "name": m.name, "icon": m.icon}
                for m in obj.asset_models.all()]

    def get_model_count(self, obj):
        return len(obj.asset_models.all())

    def get_created_by_name(self, obj):
        return user_display(obj.created_by)


class CredentialTemplateWriteSerializer(serializers.Serializer):
    """创建/更新凭证模板：字段校验与加密方式与凭证保持一致。

    一个模板必须至少关联一个 CMDB 模型；模型 + 用途唯一，保证解析结果唯一。
    类型与用途创建后不可修改，避免已生效的模型关联突然换语义。
    """

    name = serializers.CharField(max_length=64)
    secret_type = serializers.ChoiceField(
        choices=CredentialTemplate.TYPE_CHOICES, default="password")
    usage = serializers.ChoiceField(choices=CredentialTemplate.USAGE_CHOICES,
                                    required=False)
    value = serializers.CharField(required=False, allow_blank=True,
                                  default="", write_only=True)
    fields = serializers.DictField(child=serializers.CharField(
        allow_blank=True), required=False, write_only=True)
    username = serializers.CharField(max_length=128, required=False,
                                     allow_blank=True)
    metadata = serializers.JSONField(required=False)
    description = serializers.CharField(max_length=255, required=False,
                                        allow_blank=True, default="")
    model_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, write_only=True)

    def validate(self, attrs):
        instance = self.instance
        secret_type = attrs.get("secret_type") or (
            instance.secret_type if instance else "password")
        if (instance is not None and "secret_type" in attrs
                and attrs["secret_type"] != instance.secret_type):
            raise serializers.ValidationError(
                {"secret_type": "凭证模板类型创建后不可修改"})
        spec = SECRET_TYPE_SPECS.get(secret_type)
        if spec is None:
            raise serializers.ValidationError(
                {"secret_type": f"未知的凭证类型：{secret_type}"})

        usage = attrs.get("usage")
        if instance is not None:
            if usage is not None and usage != instance.usage:
                raise serializers.ValidationError(
                    {"usage": "凭证模板用途创建后不可修改"})
            usage = instance.usage
        elif not usage:
            candidates = accepted_usages(secret_type)
            if not candidates:
                raise serializers.ValidationError(
                    {"usage": "该凭证类型没有可用用途"})
            usage = candidates[0]
            attrs["usage"] = usage
        if secret_type not in USAGE_SECRET_TYPES.get(usage, ()):
            labels = "、".join(SECRET_TYPE_LABELS.get(t, t)
                              for t in USAGE_SECRET_TYPES.get(usage, ()))
            raise serializers.ValidationError(
                {"usage": f"「{USAGE_LABELS.get(usage, usage)}」用途只能使用"
                          f"{labels}类型的凭证"})

        if "fields" in attrs:
            attrs["fields"] = normalize_secret_fields(
                secret_type, attrs.pop("fields"))
        elif attrs.get("value"):
            fields = {spec["primary"]: attrs.pop("value")}
            missing = [key for key in spec["required"] if not fields.get(key)]
            if missing:
                raise serializers.ValidationError(
                    {"value": "该类型还需填写"
                              f"{_secret_field_labels(secret_type, missing)}"})
            attrs["fields"] = fields
        else:
            attrs.pop("value", None)

        if "username" in attrs:
            username = (attrs.get("username") or "").strip()
            policy = spec.get("username", "optional")
            if policy == "none" and username:
                raise serializers.ValidationError(
                    {"username": f"类型「{SECRET_TYPE_LABELS[secret_type]}」"
                                 "不使用账号字段"})
            attrs["username"] = username
        elif instance is None and spec.get("username") == "required":
            raise serializers.ValidationError({"username": "请填写账号"})

        if "metadata" in attrs:
            attrs["metadata"] = normalize_metadata(
                secret_type, attrs["metadata"])
        elif instance is None:
            attrs["metadata"] = normalize_metadata(secret_type, {})

        model_ids = attrs.get("model_ids")
        if model_ids is None:
            if instance is None:
                raise serializers.ValidationError(
                    {"model_ids": "请至少关联一个 CMDB 模型"})
        else:
            ids = list(dict.fromkeys(model_ids))
            if not ids:
                raise serializers.ValidationError(
                    {"model_ids": "请至少关联一个 CMDB 模型"})
            found = set(AssetModel.objects.filter(id__in=ids)
                        .values_list("id", flat=True))
            missing = [i for i in ids if i not in found]
            if missing:
                raise serializers.ValidationError(
                    {"model_ids": f"模型不存在：{missing}"})
            conflicts = CredentialTemplateModel.objects.filter(
                model_id__in=ids, usage=usage).select_related(
                    "model", "template")
            if instance is not None:
                conflicts = conflicts.exclude(template_id=instance.id)
            conflict = conflicts.first()
            if conflict is not None:
                raise serializers.ValidationError(
                    {"model_ids": f"模型「{conflict.model.name}」已关联模板"
                                  f"「{conflict.template.name}」"
                                  f"（{USAGE_LABELS.get(usage, usage)}），"
                                  "请先解除该模板的关联"})
            attrs["model_ids"] = ids

        if instance is None and not attrs.get("fields"):
            raise serializers.ValidationError(
                {"fields": "创建凭证模板时内容不能为空"})
        return attrs
