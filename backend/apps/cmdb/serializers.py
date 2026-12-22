"""CMDB 序列化器：元数据用常规 ModelSerializer，实例数据用动态构建的 serializer。"""
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from .models import (
    AssetInstance,
    AssetModel,
    FieldPermission,
    FieldTemplate,
    InstanceChange,
    InstanceRelation,
    InstanceValue,
    ModelField,
    ModelFieldGroup,
    ModelGroup,
    ModelPermission,
    ModelRelation,
    ModelRelationBinding,
    ModelSubscription,
)


class ModelGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelGroup
        fields = ["id", "code", "name", "order"]


class ModelFieldGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = ModelFieldGroup
        fields = ["id", "model", "name", "order"]


class ModelFieldSerializer(serializers.ModelSerializer):
    ref_model_code = serializers.CharField(source="ref_model.code", read_only=True,
                                           default=None)

    class Meta:
        model = ModelField
        fields = [
            "id", "model", "group", "code", "name", "field_type", "required",
            "unique_in_model", "default", "options", "ref_model", "ref_model_code",
            "order", "is_active",
        ]

    def validate(self, attrs):
        group = attrs.get("group", getattr(self.instance, "group", None))
        model = attrs.get("model", getattr(self.instance, "model", None))
        if group is not None and model is not None and group.model_id != model.id:
            raise serializers.ValidationError("分组不属于该模型")
        field_type = attrs.get("field_type", getattr(self.instance, "field_type", None))
        options = attrs.get("options", getattr(self.instance, "options", None))
        ref_model = attrs.get("ref_model", getattr(self.instance, "ref_model", None))
        if field_type in ("enum", "enum_multi") and not options:
            raise serializers.ValidationError("枚举类型必须配置 options 选项")
        if field_type == "ref" and not ref_model:
            raise serializers.ValidationError("引用类型必须指定 ref_model")
        return attrs


class FieldTemplateSerializer(serializers.ModelSerializer):
    """公共字段库模板，与模型无关，仅作为新增字段时的复制来源。"""
    ref_model_code = serializers.CharField(source="ref_model.code", read_only=True,
                                           default=None)

    class Meta:
        model = FieldTemplate
        fields = [
            "id", "code", "name", "field_type", "required", "unique_in_model",
            "default", "options", "ref_model", "ref_model_code", "description",
            "order", "created_at",
        ]
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        field_type = attrs.get("field_type", getattr(self.instance, "field_type", None))
        options = attrs.get("options", getattr(self.instance, "options", None))
        ref_model = attrs.get("ref_model", getattr(self.instance, "ref_model", None))
        if field_type in ("enum", "enum_multi") and not options:
            raise serializers.ValidationError("枚举类型必须配置 options 选项")
        if field_type == "ref" and not ref_model:
            raise serializers.ValidationError("引用类型必须指定 ref_model")
        return attrs


class AssetModelSerializer(serializers.ModelSerializer):
    fields = ModelFieldSerializer(many=True, read_only=True)
    field_groups = ModelFieldGroupSerializer(many=True, read_only=True)
    group_name = serializers.CharField(source="group.name", read_only=True, default=None)
    display_field_code = serializers.CharField(source="display_field.code",
                                               read_only=True, default=None)
    instance_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = AssetModel
        fields = [
            "id", "code", "name", "icon", "group", "group_name", "description",
            "display_field", "display_field_code", "default_fields",
            "order", "instance_count", "fields", "field_groups",
            "created_at", "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate_display_field(self, field):
        if field is None:
            return field
        if self.instance is None:
            raise serializers.ValidationError("新建模型尚无字段，请先保存模型再设置展示字段")
        if field.model_id != self.instance.id:
            raise serializers.ValidationError("展示字段必须属于该模型")
        return field

    def validate_default_fields(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("默认展示字段必须是字段编码数组")
        codes = []
        for c in value:
            if not isinstance(c, str):
                raise serializers.ValidationError("默认展示字段必须是字段编码数组")
            if c not in codes:
                codes.append(c)
        if not codes:
            return codes
        if self.instance is None:
            raise serializers.ValidationError("新建模型尚无字段，请先保存模型再设置默认展示字段")
        valid = set(self.instance.fields.values_list("code", flat=True))
        bad = [c for c in codes if c not in valid]
        if bad:
            raise serializers.ValidationError(f"字段不属于该模型: {', '.join(bad)}")
        return codes


class ModelRelationSerializer(serializers.ModelSerializer):
    """通用关系类型：纯类型字典，不含任何模型信息。"""

    class Meta:
        model = ModelRelation
        fields = [
            "id", "code", "name", "inverse_name", "is_symmetric",
            "color", "description",
        ]

    def validate(self, attrs):
        # 对称关系没有方向语义，反向名称无意义
        if attrs.get("is_symmetric", getattr(self.instance, "is_symmetric", False)):
            attrs["inverse_name"] = ""
        return attrs


class ModelRelationBindingSerializer(serializers.ModelSerializer):
    """模型关联：关系类型绑定到具体的 源模型 -> 目标模型。"""

    relation_code = serializers.CharField(source="relation.code", read_only=True)
    relation_name = serializers.CharField(source="relation.name", read_only=True)
    relation_inverse_name = serializers.CharField(source="relation.inverse_name",
                                                  read_only=True)
    relation_is_symmetric = serializers.BooleanField(source="relation.is_symmetric",
                                                     read_only=True)
    color = serializers.CharField(source="relation.color", read_only=True)
    source_model_code = serializers.CharField(source="source_model.code", read_only=True)
    source_model_name = serializers.CharField(source="source_model.name", read_only=True)
    target_model_code = serializers.CharField(source="target_model.code", read_only=True)
    target_model_name = serializers.CharField(source="target_model.name", read_only=True)

    class Meta:
        model = ModelRelationBinding
        fields = [
            "id", "relation", "relation_code", "relation_name",
            "relation_inverse_name", "relation_is_symmetric", "color",
            "cardinality",
            "source_model", "source_model_code", "source_model_name",
            "target_model", "target_model_code", "target_model_name",
        ]


class ModelSubscriptionSerializer(serializers.ModelSerializer):
    model_code = serializers.CharField(source="model.code", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True, default=None)
    role_name = serializers.CharField(source="role.name", read_only=True, default=None)

    class Meta:
        model = ModelSubscription
        fields = ["id", "model", "model_code", "user", "username", "role",
                  "role_name", "created_at"]
        read_only_fields = ["created_at"]

    def validate(self, attrs):
        user = attrs.get("user", getattr(self.instance, "user", None))
        role = attrs.get("role", getattr(self.instance, "role", None))
        if bool(user) == bool(role):
            raise serializers.ValidationError("订阅对象必须且只能为用户或角色之一")
        return attrs


class ModelPermissionSerializer(serializers.ModelSerializer):
    role_name = serializers.CharField(source="role.name", read_only=True)
    model_code = serializers.CharField(source="model.code", read_only=True)

    class Meta:
        model = ModelPermission
        fields = ["id", "role", "role_name", "model", "model_code",
                  "can_view", "can_add", "can_change", "can_delete"]


class FieldPermissionSerializer(serializers.ModelSerializer):
    role_name = serializers.CharField(source="role.name", read_only=True)
    field_code = serializers.CharField(source="field.code", read_only=True)
    field_name = serializers.CharField(source="field.name", read_only=True)
    model_code = serializers.CharField(source="field.model.code", read_only=True)

    class Meta:
        model = FieldPermission
        fields = ["id", "role", "role_name", "field", "field_code", "field_name",
                  "model_code", "can_read", "can_write"]


class InstanceRelationSerializer(serializers.ModelSerializer):
    relation_code = serializers.CharField(source="relation.code", read_only=True)
    relation_name = serializers.CharField(source="relation.name", read_only=True)
    relation_inverse_name = serializers.CharField(source="relation.inverse_name",
                                                  read_only=True)
    relation_is_symmetric = serializers.BooleanField(source="relation.is_symmetric",
                                                     read_only=True)
    color = serializers.CharField(source="relation.color", read_only=True)
    source_display = serializers.SerializerMethodField()
    target_display = serializers.SerializerMethodField()

    def get_source_display(self, obj):
        return self.context["names"][obj.source_id] if "names" in self.context else obj.source.display_name

    def get_target_display(self, obj):
        return self.context["names"][obj.target_id] if "names" in self.context else obj.target.display_name

    source_model_icon = serializers.CharField(source="source.model.icon",
                                              read_only=True)
    target_model_icon = serializers.CharField(source="target.model.icon",
                                              read_only=True)
    source_model_name = serializers.CharField(source="source.model.name",
                                              read_only=True)
    target_model_name = serializers.CharField(source="target.model.name",
                                              read_only=True)
    source_model_code = serializers.CharField(source="source.model.code",
                                              read_only=True)
    target_model_code = serializers.CharField(source="target.model.code",
                                              read_only=True)

    class Meta:
        model = InstanceRelation
        fields = ["id", "relation", "relation_code", "relation_name",
                  "relation_inverse_name", "relation_is_symmetric", "color",
                  "source", "source_display", "target", "target_display",
                  "source_model_icon", "target_model_icon",
                  "source_model_name", "target_model_name",
                  "source_model_code", "target_model_code",
                  "created_at"]
        read_only_fields = ["created_at"]


# ---------------------------------------------------------------------------
# 动态实例序列化
# ---------------------------------------------------------------------------

FIELD_TYPE_CAST = {
    "char": str, "text": str, "enum": str,
    "int": int, "float": float, "bool": bool,
}


def _coerce(field: ModelField, raw):
    """把提交的值按字段类型规整为值列可存储的形式。"""
    if raw is None:
        return None
    t = field.field_type
    try:
        if t in ("char", "text", "password", "url"):
            return str(raw)
        if t == "int":
            return int(raw)
        if t == "float":
            return float(raw)
        if t == "bool":
            if isinstance(raw, str):
                return raw.lower() in ("1", "true", "yes", "on")
            return bool(raw)
        if t == "enum":
            raw = str(raw)
            valid = {str(o.get("value")) for o in (field.options or [])}
            if valid and raw not in valid:
                raise serializers.ValidationError(f"非法枚举值: {raw}")
            return raw
        if t == "enum_multi":
            if not isinstance(raw, (list, tuple)):
                raise serializers.ValidationError("多选枚举需要数组")
            valid = {str(o.get("value")) for o in (field.options or [])}
            values = [str(v) for v in raw]
            bad = [v for v in values if valid and v not in valid]
            if bad:
                raise serializers.ValidationError(f"非法枚举值: {', '.join(bad)}")
            return values
        if t in ("date", "datetime"):
            from django.utils.dateparse import parse_date, parse_datetime

            parsed = parse_datetime(str(raw)) if t == "datetime" else parse_date(str(raw))
            if parsed is None:
                raise serializers.ValidationError(f"非法{t == 'date' and '日期' or '日期时间'}格式: {raw}")
            if t == "date":
                # 存为当天零点的 aware datetime
                return timezone.make_aware(
                    timezone.datetime(parsed.year, parsed.month, parsed.day)
                )
            return timezone.make_aware(parsed) if timezone.is_naive(parsed) else parsed
        if t == "time":
            from django.utils.dateparse import parse_time

            try:
                parsed = parse_time(str(raw))
            except (TypeError, ValueError):
                parsed = None
            if parsed is None:
                raise serializers.ValidationError(f"非法时间格式: {raw}")
            return parsed.strftime("%H:%M:%S")
        if t == "json":
            import json as _json

            if isinstance(raw, (dict, list)):
                return raw
            if isinstance(raw, str):
                try:
                    return _json.loads(raw)
                except ValueError:
                    raise serializers.ValidationError("非法 JSON 格式")
            raise serializers.ValidationError(f"非法 JSON 值: {raw!r}")
        if t == "ref":
            return int(raw)  # 目标实例 id
    except (TypeError, ValueError):
        raise serializers.ValidationError(f"字段 {field.name} 的值格式不正确: {raw}")
    return raw


def read_instance_values(instance: AssetInstance, readable_fields=None,
                         *, mask_secrets=True) -> dict:
    """从 EAV 读出 {field_code: value}。

    password 字段不再存值（认证密钥在密钥管理-资源关联维护），一律返回
    None；mask_secrets 参数为兼容调用方保留，已无实际作用。
    """
    values = instance.values.all()
    if "values" not in getattr(instance, "_prefetched_objects_cache", {}):
        values = values.select_related("field")
    result = {}
    allowed = None if readable_fields is None else {f.id for f in readable_fields}
    for v in values:
        if not v.field.is_active:
            continue
        if allowed is not None and v.field_id not in allowed:
            continue
        result[v.field.code] = (None if v.field.field_type == "password"
                                else v.value)
    return result


def write_instance_values(instance: AssetInstance, data: dict, diff: list | None = None):
    """把 {field_code: value} 写入 EAV，未提交的字段保持不变；提交 None 表示清空。

    password 字段不存值，提交时静默忽略（不报错、不落库）。
    一次性读出已有值，按 新增/更新/删除 分批 bulk 执行，避免逐字段往返。
    无实际变化的字段不写库；diff 非 None 时，对每个实际变化的字段追加
    (field, old_value, new_value) 元组。
    """
    fields = {f.code: f for f in instance.model.fields.filter(is_active=True)}
    coerced = {}
    for code, raw in data.items():
        field = fields.get(code)
        if field is None:
            raise serializers.ValidationError(f"模型 {instance.model.code} 不存在字段 {code}")
        if field.field_type == "password":
            continue
        coerced[code] = (field, _coerce(field, raw))

    existing = {
        v.field_id: v
        for v in InstanceValue.objects.filter(instance=instance, field__in=fields.values())
    }
    to_create, to_update, to_delete = [], [], []
    for field, value in coerced.values():
        obj = existing.get(field.id)
        if value is None:
            if obj is not None:
                to_delete.append(obj.pk)
                if diff is not None:
                    diff.append((field, obj.value, None))
            continue
        if obj is None:
            obj = InstanceValue(instance=instance, field=field)
            obj.value = value
            to_create.append(obj)
            if diff is not None:
                diff.append((field, None, value))
        else:
            old = obj.value
            if old == value:
                continue
            obj.value = value
            to_update.append(obj)
            if diff is not None:
                diff.append((field, old, value))

    with transaction.atomic():
        if to_delete:
            InstanceValue.objects.filter(pk__in=to_delete).delete()
        if to_create:
            InstanceValue.objects.bulk_create(to_create)
        if to_update:
            InstanceValue.objects.bulk_update(
                to_update,
                ["value_char", "value_int", "value_float",
                 "value_bool", "value_datetime", "value_json"],
            )


def record_change(instance: AssetInstance, action: str, *, diff=None, snapshot=None,
                  operator=None) -> InstanceChange:
    """写入一条实例变更记录并返回。

    diff 为 write_instance_values 产出的 (field, old, new) 元组列表；
    snapshot 为 {field_code: value} 全量快照（create/delete 用）。
    password 字段不存值，变更记录与快照中一律跳过。
    """
    password_codes = set(
        instance.model.fields.filter(field_type="password")
        .values_list("code", flat=True))

    changes = [
        {"field": field.code, "field_name": field.name, "old": old, "new": new}
        for field, old, new in (diff or [])
        if field.code not in password_codes
    ]
    if snapshot and password_codes:
        snapshot = {code: value for code, value in snapshot.items()
                    if code not in password_codes}
    return InstanceChange.objects.create(
        instance=instance, model=instance.model, action=action,
        changes=changes, snapshot=snapshot or {}, operator=operator,
    )


def validate_instance_data(model: AssetModel, data: dict, *, partial=False,
                           writable_fields=None, instance=None):
    """按字段元数据校验提交数据，返回规整后的数据。

    password 字段不存值（认证密钥在密钥管理-资源关联维护），提交时静默
    忽略，必填校验也跳过。
    """
    fields = {f.code: f for f in model.fields.filter(is_active=True)}
    writable = None if writable_fields is None else {f.code for f in writable_fields}
    cleaned = {}
    errors = {}

    for code, raw in data.items():
        field = fields.get(code)
        if field is None:
            errors[code] = "字段不存在"
            continue
        if field.field_type == "password":
            continue
        if writable is not None and code not in writable:
            errors[code] = "无该字段的写权限"
            continue
        try:
            cleaned[code] = _coerce(field, raw)
        except serializers.ValidationError as e:
            errors[code] = e.detail[0] if isinstance(e.detail, list) else str(e.detail)

    if not partial:
        for code, field in fields.items():
            if field.field_type == "password":
                continue
            if field.required and code not in cleaned:
                errors.setdefault(code, "必填字段缺失")
            elif field.required and cleaned.get(code) is None:
                errors.setdefault(code, "必填字段不能为空")

    # 引用存在性与模型匹配
    for code, value in cleaned.items():
        field = fields[code]
        if field.field_type == "ref" and value is not None:
            if not AssetInstance.objects.filter(id=value, model=field.ref_model).exists():
                errors[code] = f"引用的 {field.ref_model.name} 实例不存在"

    # 模型内唯一
    for code, field in fields.items():
        if not field.unique_in_model or code not in cleaned or cleaned[code] is None:
            continue
        qs = InstanceValue.objects.filter(
            field=field, **{field.value_column: cleaned[code]},
            instance__model=model,
        )
        if instance is not None:
            qs = qs.exclude(instance=instance)
        if qs.exists():
            errors[code] = "值必须唯一"

    if errors:
        raise serializers.ValidationError(errors)
    return cleaned
