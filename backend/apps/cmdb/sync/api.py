from contextlib import closing
from types import SimpleNamespace

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import F, OuterRef, Q, Subquery
from django.db.models.deletion import ProtectedError
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.secret.models import Secret
from apps.task.models import TaskSchedule, TaskTemplate
from apps.task.services.queue import create_run, request_cancel
from apps.task.services.variables import VariableError
from apps.task.services.cron import next_run_time, CronError
from ..models import (
    AssetModel, ModelField, SyncSource, SyncPlatformMapping, SyncRun, SyncDiff, SyncBinding, split_regions, validate_regions,
)
from .catalog import (
    EXTRA_PREFIX, FIELDS, FIELD_LABELS, KEYS, OPTIONAL_FIELDS, PROTECTED, PROVIDER_FIELDS,
    TEXT_TYPES, UNSUPPORTED_TYPES, extra_names,
    SyncError, validate_endpoint, parse_networks, fields_for,
)
from .providers import collect
from .reconcile import confirm
from .tasks import AssetSync, authorized
from .worker import safe_message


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
    kinds = serializers.ListField(child=serializers.CharField(), allow_empty=False, required=False)
    cron = serializers.CharField(max_length=100, allow_blank=True, required=False, write_only=True)
    secret_name = serializers.CharField(source="secret.name", read_only=True, default="")

    class Meta:
        model = SyncSource
        fields = ("id", "provider", "name", "account", "region", "endpoint",
                  "secret", "secret_name", "enabled", "networks", "excluded",
                  "kinds", "cron", "auto_update")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        template = self.context["internal_template"]
        data.update(task_template=template.pk, template_name=template.name,
                    template_enabled=template.enabled, project_name=template.project.name)
        return data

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
        allowed = PROVIDER_FIELDS[provider]
        kinds = attrs.setdefault("kinds", source.kinds or [next(iter(allowed))])
        if len(set(kinds)) != len(kinds) or not set(kinds).issubset(allowed):
            raise serializers.ValidationError("请选择当前平台支持的同步范围，资源类型不可重复")
        if "task_project" in self.initial_data:
            raise serializers.ValidationError("请在任务模板中修改所属项目")
        if self.instance and "cron" in attrs:
            raise serializers.ValidationError("请在任务平台的定时任务中修改执行计划")
        if not self.instance:
            cron = attrs.setdefault("cron", "" if provider == "inventory" else "0 3 * * *")
            if provider == "inventory" and cron:
                raise serializers.ValidationError("机房清单仅支持手动导入")
            try:
                attrs["next_run"] = next_run_time(cron, timezone.now()) if cron else None
            except CronError as exc:
                raise serializers.ValidationError(str(exc))
        if attrs.get("auto_update"):
            if provider in ("inventory", "netbox"):
                raise serializers.ValidationError("该数据源不支持自动更新已绑定资产")
            if self.instance and not TaskSchedule.objects.filter(
                    template__engine="internal", input_overrides=AssetSync.inputs(source.pk),
                    enabled=True).exists():
                raise serializers.ValidationError("手动执行模式不能开启自动更新，请先启用定时采集")
        attrs["operator"] = self.context["request"].user
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        cron = validated_data.pop("cron")
        next_run = validated_data.pop("next_run")
        source = super().create(validated_data)
        if cron:
            TaskSchedule.objects.create(
                template=self.context["internal_template"], input_overrides=AssetSync.inputs(source.pk),
                name=f"{source.get_provider_display()} · {source.name}", cron=cron, timezone="Asia/Shanghai",
                next_run_at=next_run, created_by=source.operator)
        return source

    @transaction.atomic
    def update(self, instance, validated_data):
        old_scope = instance.endpoint if instance.provider == "openstack" else instance.account
        old_regions = set(split_regions(instance.region))
        source = super().update(instance, validated_data)
        if not source.enabled:
            for task_id in SyncRun.objects.filter(source=source, status__in=["queued", "running"]).values_list(
                    "task_run_id", flat=True):
                request_cancel(task_id, "数据源已停用")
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


class RunSerializer(serializers.ModelSerializer):
    target_models = serializers.JSONField(source="revision.target_models", default=dict, read_only=True)
    source_name = serializers.CharField(source="source.name")
    provider = serializers.CharField(source="source.provider", read_only=True)
    operator_name = serializers.CharField(source="operator.username", default="")
    reviewer = serializers.CharField(source="confirmed_by.username", default="")

    class Meta:
        model = SyncRun
        fields = ("id", "task_run", "source", "source_name", "provider", "operator_name", "trigger", "status",
                  "created_at", "finished_at", "confirmed_at", "reviewer", "summary", "error", "target_models")


class DiffSerializer(serializers.ModelSerializer):
    class Meta:
        model = SyncDiff
        fields = ("id", "kind", "region", "external_id", "instance", "action", "attrs", "before",
                  "after", "reason", "applied", "change")


def pending_discoveries():
    """最新批次中尚未写入 CMDB 的新资源，已存在的资产由同步自动更新。"""
    latest = SyncRun.objects.filter(
        source_id=OuterRef("run__source_id"), status__in=["ready", "applied"],
    ).order_by("-pk").values("pk")[:1]
    return SyncDiff.objects.filter(
        run_id=Subquery(latest), action="create", applied=False,
        run__status="ready", run__source__enabled=True,
    ).select_related("run", "run__source")


class DiscoverySerializer(serializers.ModelSerializer):
    run = serializers.IntegerField(source="run_id")
    source = serializers.IntegerField(source="run.source_id")
    source_name = serializers.CharField(source="run.source.name")
    provider = serializers.CharField(source="run.source.provider")
    collected_at = serializers.DateTimeField(source="run.finished_at")
    target_model = serializers.SerializerMethodField()

    class Meta:
        model = SyncDiff
        fields = ("id", "run", "source", "source_name", "provider", "kind", "region",
                  "external_id", "attrs", "after", "reason", "target_model", "collected_at")

    def get_target_model(self, obj):
        return obj.run.revision.get("target_models", {}).get(obj.kind, obj.kind)


class DiscoveryQuery(serializers.Serializer):
    keyword = serializers.CharField(max_length=120, required=False, allow_blank=True)
    kind = serializers.ChoiceField(choices=list(KEYS), required=False)
    source = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    provider = serializers.ChoiceField(choices=SyncSource.PROVIDERS, required=False)


class DiscoveryViewSet(viewsets.GenericViewSet):
    permission_classes = [SyncAdmin]
    serializer_class = DiscoverySerializer

    def get_queryset(self):
        qs = pending_discoveries().order_by("-run_id", "pk")
        if self.action == "list":
            query = DiscoveryQuery(data=self.request.query_params)
            query.is_valid(raise_exception=True)
            filters = query.validated_data
            if keyword := filters.get("keyword"):
                qs = qs.filter(Q(external_id__icontains=keyword) | Q(kind__icontains=keyword)
                               | Q(run__source__name__icontains=keyword))
            if "kind" in filters:
                qs = qs.filter(kind=filters["kind"])
            if "source" in filters:
                qs = qs.filter(run__source_id=filters["source"])
            if "provider" in filters:
                qs = qs.filter(run__source__provider=filters["provider"])
        return qs

    def list(self, request):
        page = self.paginate_queryset(self.get_queryset())
        if page is not None:
            return self.get_paginated_response(self.get_serializer(page, many=True).data)
        return Response(self.get_serializer(self.get_queryset(), many=True).data)

    @action(detail=False, methods=["post"], url_path="import")
    def import_(self, request):
        raw_ids = request.data.get("ids")
        if raw_ids is not None:
            ids = serializers.ListField(child=serializers.IntegerField(min_value=1),
                                        allow_empty=False).run_validation(raw_ids)
            if len(set(ids)) != len(ids):
                raise serializers.ValidationError("导入记录重复")
            selected = list(pending_discoveries().filter(pk__in=ids).values_list("pk", "run_id"))
            if len(selected) != len(ids):
                raise serializers.ValidationError("部分记录已导入、已失效或不在最新批次中，请刷新后重试")
        else:
            selected = list(pending_discoveries().values_list("pk", "run_id"))
        if not selected:
            raise serializers.ValidationError("暂无可导入的新发现资源")
        groups = {}
        for diff_id, run_id in selected:
            groups.setdefault(run_id, []).append(diff_id)
        imported, failed = 0, []
        for run_id in sorted(groups):
            ids = groups[run_id]
            try:
                confirm(run_id, request.user, selected=set(ids))
                imported += len(ids)
            except IntegrityError:
                failed.append({"run": run_id, "error": "资产或关系存在并发冲突，本批次已回滚"})
            except SyncError as exc:
                failed.append({"run": run_id, "error": str(exc)})
            except serializers.ValidationError as exc:
                failed.append({"run": run_id, "error": str(exc.detail)})
            except Exception as exc:
                failed.append({"run": run_id, "error": f"导入失败（{type(exc).__name__}）"})
        return Response({"imported": imported, "failed": failed})


class SourceViewSet(viewsets.ModelViewSet):
    queryset = SyncSource.objects.select_related("secret").order_by("-pk")
    serializer_class = SourceSerializer
    permission_classes = [SyncAdmin]
    pagination_class = None

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["internal_template"] = TaskTemplate.objects.select_related("project").get(engine="internal")
        return context

    @transaction.atomic
    def perform_destroy(self, instance):
        try:
            TaskSchedule.objects.filter(template__engine="internal",
                                        input_overrides=AssetSync.inputs(instance.pk)).delete()
            instance.delete()
        except ProtectedError:
            raise serializers.ValidationError("已有同步记录，请停用以保留审计信息")

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.queryset = self.queryset.select_for_update(of=("self",))
        return super().update(request, *args, **kwargs)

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
        if source.provider == "inventory":
            raise serializers.ValidationError("手动导入清单无需测试连接")
        kind = request.data.get("kind", source.kinds[0])
        if source.provider == "netbox":
            kind = "physical_machine"
        elif not isinstance(kind, str) or kind not in KEYS or kind == "physical_machine":
            raise serializers.ValidationError("无效的测试资源类型")
        source.kinds = [kind]
        try:
            with closing(collect(SimpleNamespace(
                    source=source, pk="test", operator=request.user))) as rows:
                visible = next(rows, None) is not None
        except Exception as exc:
            raise serializers.ValidationError(safe_message(exc))
        return Response({"account": source.account, "region": source.region, "visible": visible})

    @action(detail=True, methods=["post"])
    def preview(self, request, pk=None):
        source = self.get_object()
        rows = request.data.get("rows") if source.provider == "inventory" else []
        try:
            task = create_run(TaskTemplate.objects.get(engine="internal"), inputs=AssetSync.inputs(source.pk),
                              user=request.user, rows=rows)
        except VariableError as exc:
            raise serializers.ValidationError(str(exc))
        return Response(RunSerializer(task.sync_run).data, status=202)


class RunQuery(serializers.Serializer):
    keyword = serializers.CharField(max_length=120, required=False, allow_blank=True)
    source = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    trigger = serializers.ChoiceField(choices=["manual", "cron"], required=False)
    status = serializers.ChoiceField(
        choices=["queued", "running", "ready", "failed", "cancelled", "applied"], required=False)
    start = serializers.DateTimeField(required=False)
    end = serializers.DateTimeField(required=False)


class RunViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [SyncAdmin]
    serializer_class = RunSerializer
    queryset = SyncRun.objects.select_related("source", "operator", "confirmed_by").order_by("-pk")

    def get_queryset(self):
        qs = super().get_queryset()
        if self.action != "list":
            return qs
        params = self.request.query_params
        query = RunQuery(data=params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        if params.get("inventory") == "1":
            qs = qs.filter(source__provider__in=["inventory", "netbox"])
        if keyword := filters.get("keyword"):
            match = (Q(source__name__icontains=keyword)
                     | Q(operator__username__icontains=keyword))
            number = keyword.removeprefix("#")
            if number.isdecimal() and 0 < int(number) < 2**63:
                match |= Q(pk=int(number))
            qs = qs.filter(match)
        if "source" in filters:
            qs = qs.filter(source_id=filters["source"])
        if "trigger" in filters:
            qs = qs.filter(trigger=filters["trigger"])
        if "status" in filters:
            qs = qs.filter(status=filters["status"])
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
    def cancel(self, request, pk=None):
        run = self.get_object()
        if run.status in ("queued", "running") and run.task_run_id:
            task = request_cancel(run.task_run_id)
            if task and task.status == "canceled":
                return Response({"id": run.pk})
            raise serializers.ValidationError("批次已结束，请刷新")
        updated = SyncRun.objects.filter(pk=run.pk, status="ready").update(
            status="cancelled", finished_at=timezone.now(), input_rows=[])
        if not updated:
            raise serializers.ValidationError("该批次已结束")
        return Response({"id": run.pk})
