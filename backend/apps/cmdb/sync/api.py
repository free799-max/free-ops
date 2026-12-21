from contextlib import closing
from types import SimpleNamespace

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.db.models.deletion import ProtectedError
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.secret.models import Secret
from apps.task.services.cron import next_run_time, CronError
from ..models import (
    AssetModel, ModelField, SyncSource, SyncPlatformMapping, SyncPlan, SyncRun, SyncDiff, SyncBinding, split_regions, validate_regions,
)
from .catalog import (
    EXTRA_PREFIX, FIELDS, FIELD_LABELS, KEYS, OPTIONAL_FIELDS, PROTECTED, PROVIDER_FIELDS,
    TEXT_TYPES, UNSUPPORTED_TYPES, extra_names,
    SyncError, validate_endpoint, parse_networks, fields_for,
)
from .providers import collect
from .reconcile import confirm
from .worker import authorized, enqueue, safe_message


class SyncAdmin(BasePermission):
    def has_permission(self, request, view):
        return authorized(request.user)


def available_fields():
    return ModelField.objects.filter(model__is_active=True, is_active=True).exclude(
        code__in=PROTECTED).exclude(field_type__in=UNSUPPORTED_TYPES)


def missing_fields(model):
    existing = {field.code for field in model.fields.all()}
    return {code: field_type for code, field_type in OPTIONAL_FIELDS[model.code].items()
            if code not in existing}


class PlatformMappingSerializer(serializers.Serializer):
    provider = serializers.ChoiceField(choices=SyncSource.PROVIDERS)
    target_models = serializers.DictField(child=serializers.SlugField(max_length=64), default=dict)
    mapping = serializers.DictField(child=serializers.DictField(
        child=serializers.CharField(allow_blank=True)))

    def validate(self, attrs):
        provider = attrs["provider"]
        models = attrs["target_models"]
        targets = {}
        for model, code, field_type in available_fields().values_list("model__code", "code", "field_type"):
            targets.setdefault(model, {})[code] = field_type
        for kind in models.keys() | attrs["mapping"].keys():
            rules = attrs["mapping"].get(kind, {})
            fields = fields_for(provider, kind)
            extras = [EXTRA_PREFIX + name for name in extra_names(rules)]
            if not fields or set(rules) - set(fields) - set(extras) or set(extra_names(rules)) & set(fields):
                raise serializers.ValidationError("来源字段无效，请检查平台、资源类型和自定义字段名")
            target = models.get(kind, kind)
            choices = targets.get(target, {})
            key = rules.get(KEYS[kind], KEYS[kind])
            if choices.get(key) not in TEXT_TYPES:
                raise serializers.ValidationError(f"{target} 需要选择可用的文本字段作为匹配标识")
            if set(rules.values()) - {""} - choices.keys():
                raise serializers.ValidationError(f"{target} 映射目标不可用或属于受保护字段")
            destinations = [rules.get(k, k) for k in fields + extras if rules.get(k, k)]
            if len(set(destinations)) != len(destinations):
                raise serializers.ValidationError("禁止多个属性映射到同一字段")
            if kind == "physical_machine":
                bmc = rules.get("bmc_ip", "bmc_ip")
                if not bmc or (bmc in choices and choices[bmc] not in TEXT_TYPES):
                    raise serializers.ValidationError("带外管理地址需保留为独立文本字段")
                if any(v == "bmc_ip" and k != "bmc_ip" for k, v in rules.items()):
                    raise serializers.ValidationError("带外管理地址不能用于其他属性")
        return attrs


class SourceSerializer(serializers.ModelSerializer):
    endpoint = serializers.URLField(default="", allow_blank=True, max_length=200)
    networks = serializers.ListField(child=serializers.CharField(), required=False)
    excluded = serializers.ListField(child=serializers.CharField(), required=False)
    secret_name = serializers.CharField(source="secret.name", read_only=True, default="")

    class Meta:
        model = SyncSource
        fields = ("id", "provider", "name", "account", "region", "endpoint",
                  "secret", "secret_name", "enabled", "networks", "excluded")

    def validate_endpoint(self, value):
        return value.rstrip("/")

    def validate(self, attrs):
        source = self.instance or SyncSource()
        # 平台决定资源语义不可更换；账号、地域、服务地址可在 update 中迁移绑定。
        if self.instance and "provider" in attrs and attrs["provider"] != source.provider:
            raise serializers.ValidationError("接入平台不可更换，请新建数据源")
        if "region" in attrs:
            try:
                validate_regions(attrs["region"])
            except DjangoValidationError as exc:
                raise serializers.ValidationError(exc.message)
            attrs["region"] = ",".join(split_regions(attrs["region"]))
        provider = attrs.get("provider", source.provider)
        secret = attrs.get("secret", source.secret)
        endpoint = attrs.get("endpoint", source.endpoint).rstrip("/")
        if provider in ("openstack", "netbox"):
            try:
                validate_endpoint(endpoint)
            except (SyncError, ValueError) as exc:
                raise serializers.ValidationError(str(exc)) from None
        elif endpoint:
            raise serializers.ValidationError("只有 OpenStack 和 NetBox 可以配置服务地址")
        attrs["endpoint"] = endpoint
        if provider in ("inventory", "netbox"):
            if provider == "netbox" and attrs.get("enabled", source.enabled) and (
                    not secret or secret.secret_type != "api_token"):
                raise serializers.ValidationError("请选择 NetBox API 令牌")
            if provider == "inventory" and secret:
                raise serializers.ValidationError("清单导入不使用云访问密钥")
            if not parse_networks(attrs.get("networks", source.networks)):
                raise serializers.ValidationError("请配置授权管理网段")
            parse_networks(attrs.get("excluded", source.excluded))
        elif (attrs.get("enabled", source.enabled)
              and (not secret or secret.secret_type != "access_key" or not secret.metadata.get("access_key_id"))):
            raise serializers.ValidationError("请选择云访问密钥")
        if "mapping" in self.initial_data:
            raise serializers.ValidationError("字段映射由接入平台统一管理")
        return attrs

    @transaction.atomic
    def update(self, instance, validated_data):
        old_scope = instance.endpoint if instance.provider == "openstack" else instance.account
        old_regions = set(split_regions(instance.region))
        source = super().update(instance, validated_data)
        new_scope = source.endpoint if source.provider == "openstack" else source.account
        new_regions = set(split_regions(source.region))
        if old_scope != new_scope:
            # 账号或服务地址变化：历史绑定身份整体迁移，已存在的目标绑定保留。
            prefix = f"{source.provider}|{old_scope}|"
            for binding in SyncBinding.objects.filter(identity__startswith=prefix):
                target = f"{source.provider}|{new_scope}|" + binding.identity[len(prefix):]
                if SyncBinding.objects.filter(identity=target).exclude(pk=binding.pk).exists():
                    binding.delete()
                else:
                    binding.identity = target
                    binding.save(update_fields=["identity"])
        # 被移除地域/网络域的绑定解除（观察记录级联删除），资产本身保留。
        for region in old_regions - new_regions:
            SyncBinding.objects.filter(
                identity__startswith=f"{source.provider}|{new_scope}|{region}|").delete()
        return source


class PlanSerializer(serializers.ModelSerializer):
    kinds = serializers.ListField(child=serializers.ChoiceField(choices=list(KEYS)), allow_empty=False)
    source_name = serializers.CharField(source="source.name", read_only=True)

    class Meta:
        model = SyncPlan
        fields = ("id", "name", "source", "source_name", "kinds", "cron",
                  "enabled", "auto_update", "next_run")
        read_only_fields = ("next_run",)

    def validate(self, attrs):
        if self.initial_data.get("mapping"):
            raise serializers.ValidationError("请在数据源管理顶部配置字段映射")
        plan = self.instance or SyncPlan()
        source = attrs.get("source") or plan.source
        if self.instance and source.pk != plan.source_id:
            raise serializers.ValidationError("已保存任务不可更换数据源")
        kinds = attrs.get("kinds", plan.kinds)
        cron = attrs.get("cron", plan.cron)
        if source.provider in ("inventory", "netbox"):
            if (kinds != ["physical_machine"] or (cron and source.provider == "inventory")
                    or attrs.get("auto_update", plan.auto_update)):
                raise serializers.ValidationError("物理机清单仅支持人工确认，文件导入不能定时")
        elif "physical_machine" in kinds:
            raise serializers.ValidationError("云数据源不支持物理机清单")
        if len(set(kinds)) != len(kinds):
            raise serializers.ValidationError("资源类型重复")
        try:
            attrs["next_run"] = next_run_time(cron, timezone.now()) if cron else None
        except CronError as exc:
            raise serializers.ValidationError(str(exc))
        return attrs


class RunSerializer(serializers.ModelSerializer):
    target_models = serializers.JSONField(source="revision.target_models", default=dict, read_only=True)
    source_name = serializers.CharField(source="plan.source.name")
    plan_name = serializers.CharField(source="plan.name")
    operator_name = serializers.CharField(source="operator.username", default="")
    reviewer = serializers.CharField(source="confirmed_by.username", default="")

    class Meta:
        model = SyncRun
        fields = ("id", "plan", "source_name", "plan_name", "operator_name", "trigger", "status",
                  "created_at", "finished_at", "confirmed_at", "reviewer", "summary", "error", "target_models")


class DiffSerializer(serializers.ModelSerializer):
    class Meta:
        model = SyncDiff
        fields = ("id", "kind", "region", "external_id", "instance", "action", "attrs", "before",
                  "after", "reason", "applied", "change")


class ConfigViewSet(viewsets.ModelViewSet):
    permission_classes = [SyncAdmin]
    pagination_class = None

    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError:
            raise serializers.ValidationError("已有任务或历史记录，请停用以保留审计信息")


class SourceViewSet(ConfigViewSet):
    queryset = SyncSource.objects.select_related("secret").order_by("-pk")
    serializer_class = SourceSerializer

    @action(detail=False, methods=["get"])
    def catalog(self, request):
        models = (AssetModel.objects.filter(is_active=True).select_related("group")
                  .only("id", "code", "name", "group__name")
                  .order_by(F("group__order").asc(nulls_last=True), "group_id", "order", "id"))
        model_groups = {}
        for model in models:
            group = model_groups.setdefault(model.group_id, {
                "id": model.group_id, "name": model.group.name if model.group else "未分组", "models": [],
            })
            group["models"].append(model.code)
        configs = list(SyncPlatformMapping.objects.all())
        field_types, targets = {}, {}
        for model, code, name, field_type in available_fields().values_list("model__code", "code", "name", "field_type"):
            targets.setdefault(model, {})[code] = name
            field_types.setdefault(model, {})[code] = field_type
        missing = {m.code: OPTIONAL_FIELDS[m.code].copy() for m in models if m.code in OPTIONAL_FIELDS}
        for model, code in ModelField.objects.filter(model__code__in=missing.keys()).values_list("model__code", "code"):
            missing[model].pop(code, None)
        return Response({"fields": FIELDS, "keys": KEYS, "targets": targets,
                         "platform_mappings": {c.provider: c.mapping for c in configs},
                         "platform_targets": {c.provider: c.target_models for c in configs},
                         "model_ids": {m.code: m.pk for m in models},
                         "model_groups": list(model_groups.values()),
                         "target_types": field_types,
                         "protected_fields": sorted(PROTECTED),
                         "kind_names": {m.code: m.name for m in models},
                         "field_labels": FIELD_LABELS,
                         "missing_fields": missing,
                         "providers": dict(SyncSource.PROVIDERS),
                         "provider_fields": {p: {k: fields_for(p, k) for k in kinds}
                                             for p, kinds in PROVIDER_FIELDS.items()},
                         "secrets": list(Secret.objects.filter(secret_type__in=["access_key", "api_token"]).values("id", "name", "secret_type"))})

    @action(detail=False, methods=["post"], url_path="platform-mapping")
    def platform_mapping(self, request):
        serializer = PlatformMappingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        SyncPlatformMapping.objects.update_or_create(
            provider=data["provider"], defaults={"mapping": data["mapping"], "target_models": data["target_models"]})
        return Response(data)

    @action(detail=False, methods=["post"], url_path="complete-fields")
    @transaction.atomic
    def complete_fields(self, request):
        provider = request.data.get("provider")
        if not isinstance(provider, str) or provider not in PROVIDER_FIELDS:
            raise serializers.ValidationError("请选择接入平台")
        kind, codes = request.data.get("kind"), request.data.get("codes")
        if not isinstance(kind, str) or not isinstance(codes, list) or not codes or not all(
                isinstance(code, str) for code in codes):
            raise serializers.ValidationError("请选择需要补齐的模型字段")
        allowed = set(fields_for(provider, kind)) & OPTIONAL_FIELDS.get(kind, {}).keys()
        if not set(codes) <= allowed:
            raise serializers.ValidationError("只能补齐当前平台支持的可选字段")
        model = AssetModel.objects.select_for_update().filter(code=kind, is_active=True).first()
        if not model:
            raise serializers.ValidationError("请先在模型管理中启用该模型")
        missing = missing_fields(model)
        if not set(codes) <= missing.keys():
            raise serializers.ValidationError("模型字段已变更，请刷新后重试")
        group = model.field_groups.filter(name="同步属性").first()
        if group is None:
            group = model.field_groups.create(name="同步属性", order=model.field_groups.count())
        ModelField.objects.bulk_create([
            ModelField(model=model, code=code, name=FIELD_LABELS[code], field_type=missing[code],
                       group=group, order=order)
            for order, code in enumerate(dict.fromkeys(codes), start=group.fields.count())
        ])
        return Response(dict(available_fields().filter(model=model).values_list("code", "name")))

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        source = self.get_object()
        if not source.enabled or source.provider == "inventory":
            raise serializers.ValidationError("仅可测试启用中的云数据源")
        kind = request.data.get("kind", "cloud_vm")
        if source.provider == "netbox":
            kind = "physical_machine"
        elif not isinstance(kind, str) or kind not in KEYS or kind == "physical_machine":
            raise serializers.ValidationError("无效的测试资源类型")
        plan = SimpleNamespace(source=source, kinds=[kind])
        try:
            with closing(collect(SimpleNamespace(
                    plan=plan, pk="test", operator=request.user))) as rows:
                visible = next(rows, None) is not None
        except Exception as exc:
            raise serializers.ValidationError(safe_message(exc))
        return Response({"account": source.account, "region": source.region, "visible": visible})


class PlanViewSet(ConfigViewSet):
    queryset = SyncPlan.objects.select_related("source").order_by("-pk")
    serializer_class = PlanSerializer

    def perform_create(self, serializer):
        serializer.save(operator=self.request.user)

    def perform_update(self, serializer):
        serializer.save(operator=self.request.user)

    @action(detail=True, methods=["post"])
    def preview(self, request, pk=None):
        plan = self.get_object()
        rows = request.data.get("rows") if plan.source.provider == "inventory" else []
        try:
            run = enqueue(plan.pk, request.user, rows=rows)
        except SyncError as exc:
            raise serializers.ValidationError(str(exc))
        return Response(RunSerializer(run).data, status=202)


class RunQuery(serializers.Serializer):
    keyword = serializers.CharField(max_length=120, required=False, allow_blank=True)
    source = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    trigger = serializers.ChoiceField(choices=["manual", "cron"], required=False)
    status = serializers.ChoiceField(
        choices=["queued", "running", "ready", "failed", "cancelled", "applied"], required=False)
    diff = serializers.ChoiceField(
        choices=["create", "link", "update", "unchanged", "conflict"], required=False)
    start = serializers.DateTimeField(required=False)
    end = serializers.DateTimeField(required=False)


class RunViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [SyncAdmin]
    serializer_class = RunSerializer
    queryset = SyncRun.objects.select_related("plan__source", "operator", "confirmed_by").order_by("-pk")

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action != "list":
            return qs
        params = self.request.query_params
        query = RunQuery(data=params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        if params.get("pending") == "1":
            qs = qs.filter(status="ready")
        if params.get("inventory") == "1":
            qs = qs.filter(plan__source__provider__in=["inventory", "netbox"])
        if keyword := filters.get("keyword"):
            match = (Q(plan__name__icontains=keyword) | Q(plan__source__name__icontains=keyword)
                     | Q(operator__username__icontains=keyword))
            number = keyword.removeprefix("#")
            if number.isdecimal() and 0 < int(number) < 2**63:
                match |= Q(pk=int(number))
            qs = qs.filter(match)
        if "source" in filters:
            qs = qs.filter(plan__source_id=filters["source"])
        if "trigger" in filters:
            qs = qs.filter(trigger=filters["trigger"])
        if "status" in filters:
            qs = qs.filter(status=filters["status"])
        if "diff" in filters:
            qs = qs.filter(pk__in=SyncDiff.objects.filter(action=filters["diff"]).values("run_id"))
        if "start" in filters:
            qs = qs.filter(created_at__gte=filters["start"])
        if "end" in filters:
            qs = qs.filter(created_at__lt=filters["end"])
        return qs

    @action(detail=True, methods=["get"])
    def diffs(self, request, pk=None):
        rows = self.get_object().diffs.order_by("pk")
        if request.query_params.get("action"):
            rows = rows.filter(action=request.query_params["action"])
        return self.get_paginated_response(DiffSerializer(self.paginate_queryset(rows), many=True).data)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        run = self.get_object()
        ids = request.data.get("ids")
        if ids is not None:
            ids = serializers.ListField(child=serializers.IntegerField(min_value=1),
                                        allow_empty=False).run_validation(ids)
        try:
            result = confirm(run.pk, request.user, set(ids) if ids else None)
        except SyncError as exc:
            raise serializers.ValidationError(str(exc))
        except IntegrityError:
            raise serializers.ValidationError("资产或关系存在并发冲突，本次写入已回滚")
        return Response(RunSerializer(result).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        run = self.get_object()
        updated = SyncRun.objects.filter(pk=run.pk, status__in=["queued", "running", "ready"]).update(
            status="cancelled", finished_at=timezone.now(), input_rows=[])
        if not updated:
            raise serializers.ValidationError("该批次已结束")
        return Response({"id": run.pk})
