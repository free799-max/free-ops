import django_filters
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, transaction
from django.db.models import Count

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.cmdb.models import AssetInstance, AssetModel
from apps.cmdb.services import permissions as cmdb_perms

from .constants import (
    SECRET_TYPE_LABELS,
    SECRET_TYPE_SPECS,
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
from .serializers import (
    CredentialTemplateSerializer,
    CredentialTemplateWriteSerializer,
    SecretAccessLogSerializer,
    SecretBindingSerializer,
    SecretOptionSerializer,
    SecretResourceSerializer,
    SecretSerializer,
    SecretWriteSerializer,
)
from .services import encode_secret_payload, secret_payload


def ok(data, message="success", status_code=200):
    return Response({"code": 0, "message": message, "data": data},
                    status=status_code)


def fail(message, status_code=400, data=None):
    return Response({"code": status_code, "message": message, "data": data},
                    status=status_code)


def log_access(secret, action, operator, source="", detail="",
               secret_name=None):
    SecretAccessLog.objects.create(
        secret=secret, secret_name=secret_name if secret_name is not None
        else (secret.name if secret else ""),
        action=action, operator=operator, source=source, detail=detail)


class CharInFilter(django_filters.BaseInFilter, django_filters.CharFilter):
    pass


class SecretFilter(django_filters.FilterSet):
    secret_type__in = CharInFilter(field_name="secret_type", lookup_expr="in")

    class Meta:
        model = Secret
        fields = {"secret_type": ["exact"], "created_by": ["exact"]}


class SecretViewSet(viewsets.GenericViewSet,
                    viewsets.mixins.ListModelMixin,
                    viewsets.mixins.RetrieveModelMixin):
    """密钥条目：属主管理自己的密钥，管理员（is_staff）可管全部。

    value 只存密文；列表/详情不返回 value，明文仅 reveal 接口返回。
    """

    filterset_class = SecretFilter
    search_fields = ["name", "description", "username"]

    def get_queryset(self):
        qs = Secret.objects.select_related("created_by") \
            .annotate(binding_count=Count("bindings")).order_by("-id")
        user = self.request.user
        if user.is_staff and self.request.query_params.get("all") == "1":
            return qs
        if user.is_staff and self.action == "options":
            return qs
        return qs.filter(created_by=user)

    def get_serializer_class(self):
        if self.action in ("create", "update", "partial_update"):
            return SecretWriteSerializer
        if self.action == "options":
            return SecretOptionSerializer
        return SecretSerializer

    def get_object(self):
        obj = Secret.objects.filter(pk=self.kwargs["pk"]).first()
        if obj is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("密钥不存在")
        user = self.request.user
        if not user.is_staff and obj.created_by_id != user.id:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("无权操作该密钥")
        return obj

    @action(detail=False, methods=["get"])
    def options(self, request):
        """轻量下拉选项 [{id, name, secret_type}]：自己的 + 管理员可见全部。"""
        qs = self.get_queryset()
        secret_type = request.query_params.get("secret_type")
        if secret_type:
            qs = qs.filter(secret_type=secret_type)
        return ok(SecretOptionSerializer(qs, many=True).data)

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        fields = data.get("fields") or {}
        if not fields:
            return fail("创建时密钥内容不能为空")
        try:
            ciphertext = encode_secret_payload(data["secret_type"], fields)
        except ImproperlyConfigured as e:
            return fail(str(e), 500)
        except ValueError as e:
            return fail(str(e))
        try:
            with transaction.atomic():
                secret = Secret.objects.create(
                    name=data["name"], secret_type=data["secret_type"],
                    value=ciphertext,
                    username=data.get("username", ""),
                    metadata=data.get("metadata", {}),
                    description=data["description"],
                    created_by=request.user)
                log_access(secret, "create", request.user, source="ui")
        except IntegrityError:
            return fail(f"已存在同名密钥「{data['name']}」")
        return ok(SecretSerializer(secret).data, "密钥已创建",
                  status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        secret = self.get_object()
        serializer = self.get_serializer(secret, data=request.data,
                                         partial=partial)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        changed = []
        for field in ("name", "description", "username"):
            if field in data and getattr(secret, field) != data[field]:
                setattr(secret, field, data[field])
                changed.append(field)
        if "metadata" in data and secret.metadata != data["metadata"]:
            secret.metadata = data["metadata"]
            changed.append("metadata")
        if "fields" in data:
            try:
                secret.value = encode_secret_payload(
                    secret.secret_type, data["fields"])
            except ImproperlyConfigured as e:
                return fail(str(e), 500)
            except ValueError as e:
                return fail(str(e))
            changed.append("value")
        try:
            with transaction.atomic():
                secret.save()
                if changed:
                    log_access(secret, "update", request.user, source="ui",
                               detail="改动字段: " + ",".join(changed))
        except IntegrityError:
            return fail(f"已存在同名密钥「{secret.name}」")
        return ok(SecretSerializer(secret).data, "密钥已更新")

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        secret = self.get_object()
        binding_count = secret.bindings.count()
        if binding_count and request.query_params.get("force") != "1":
            return fail(
                f"凭证被 {binding_count} 个资源关联，请点击列表中的「关联数」"
                "查看并解绑后再删除",
                409, data={"binding_count": binding_count})
        with transaction.atomic():
            log_access(None, "delete", request.user, source="ui",
                       detail=f"已删除密钥「{secret.name}」",
                       secret_name=secret.name)
            secret.delete()
        return ok(None, "密钥已删除")

    @action(detail=True, methods=["post"])
    def reveal(self, request, pk=None):
        """查看明文：返回 {value, fields} 并写 view 审计（防缓存用 POST）。"""
        secret = self.get_object()
        try:
            fields = secret_payload(secret)
        except ImproperlyConfigured as e:
            return fail(str(e), 500)
        except ValueError as e:
            return fail(str(e), 500)
        spec = SECRET_TYPE_SPECS.get(secret.secret_type) or {}
        primary = spec.get("primary") or "value"
        log_access(secret, "view", request.user, source="ui")
        return ok({
            "value": fields.get(primary, next(iter(fields.values()), "")),
            "fields": fields,
            "secret_type": secret.secret_type,
        })


class SecretAccessLogFilter(django_filters.FilterSet):
    created_at_after = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="gte")
    created_at_before = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="lte")

    class Meta:
        model = SecretAccessLog
        fields = {"secret": ["exact"], "action": ["exact"]}


class SecretAccessLogViewSet(viewsets.GenericViewSet,
                             viewsets.mixins.ListModelMixin):
    """访问审计：普通用户只见自己密钥的日志，管理员可见全部。

    支持 ?search= 模糊匹配凭证名称、?action= 精确匹配动作。
    """

    serializer_class = SecretAccessLogSerializer
    filterset_class = SecretAccessLogFilter
    search_fields = ["secret__name"]

    def get_queryset(self):
        qs = SecretAccessLog.objects.select_related("secret", "operator")
        user = self.request.user
        if user.is_staff:
            return qs
        from django.db.models import Q
        return qs.filter(Q(secret__created_by=user) | Q(operator=user))


def _binding_detail(binding):
    target = binding.instance.display_name if binding.instance_id else "模型默认"
    return f"{binding.model.code}/{target}.{binding.usage}"


class SecretResourceViewSet(viewsets.GenericViewSet,
                            viewsets.mixins.ListModelMixin):
    """资源接入：哪些 CMDB 模型接入密钥管理（接入后才能配置凭证绑定）。

    列表仅展示当前用户已订阅的模型（超管可见全部）；
    接入/移出要求 is_staff 或接入人本人。
    """

    serializer_class = SecretResourceSerializer

    def get_queryset(self):
        qs = SecretResource.objects \
            .select_related("model", "model__group", "created_by") \
            .annotate(
                instance_count=Count("model__instances", distinct=True),
                binding_count=Count("model__secret_bindings", distinct=True))
        # 未订阅的模型不展示（超管可见全部）；空分组自然消失
        subscribed = cmdb_perms.subscribed_model_ids(self.request.user)
        if subscribed is not None:
            qs = qs.filter(model_id__in=subscribed)
        return qs.order_by("model__group__order", "model__group__id",
                           "model__order", "model_id")

    def get_object(self):
        resource = SecretResource.objects.select_related("model") \
            .filter(pk=self.kwargs["pk"]).first()
        if resource is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("接入记录不存在")
        user = self.request.user
        if not user.is_staff and resource.created_by_id != user.id:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("无权操作该接入记录")
        return resource

    def create(self, request):
        """接入单个模型：{model_id}，幂等，已接入返回 200。"""
        model = AssetModel.objects.filter(pk=request.data.get("model_id")).first()
        if model is None:
            return fail("模型不存在", 404)
        resource, created = SecretResource.objects.get_or_create(
            model=model, defaults={"created_by": request.user})
        return ok(SecretResourceSerializer(resource).data,
                  "接入成功" if created else "已接入",
                  status.HTTP_201_CREATED if created else 200)

    @action(detail=False, methods=["post"])
    def batch(self, request):
        """批量接入：{model_ids: [...]}，幂等，已接入的跳过。"""
        model_ids = request.data.get("model_ids")
        if not isinstance(model_ids, list) or not model_ids:
            return fail("缺少 model_ids 参数（模型 id 数组）")
        models = {m.id: m for m in AssetModel.objects.filter(id__in=model_ids)}
        existing = set(SecretResource.objects.values_list("model_id",
                                                          flat=True))
        created, skipped = 0, []
        with transaction.atomic():
            for mid in model_ids:
                if mid not in models:
                    skipped.append({"model_id": mid, "reason": "模型不存在"})
                elif mid in existing:
                    skipped.append({"model_id": mid, "reason": "已接入"})
                else:
                    SecretResource.objects.create(model=models[mid],
                                                  created_by=request.user)
                    existing.add(mid)
                    created += 1
        return ok({"created": created, "skipped": skipped}, "批量接入完成")

    def destroy(self, request, pk=None):
        """移出：该模型下已有绑定（实例级或默认）时须加 ?force=1 一并清除。"""
        resource = self.get_object()
        binding_count = SecretBinding.objects.filter(
            model=resource.model).count()
        if binding_count and request.query_params.get("force") != "1":
            return fail(f"已配置 {binding_count} 个凭证，加 force=1 一并清除",
                        409, data={"binding_count": binding_count})
        with transaction.atomic():
            SecretBinding.objects.filter(model=resource.model).delete()
            resource.delete()
        return ok(None, "已移出")


class SecretBindingViewSet(viewsets.GenericViewSet,
                           viewsets.mixins.ListModelMixin):
    """凭证关联：密钥绑定到 CMDB 模型/实例的凭证用途（usage）。

    绑定/换绑/解绑要求操作者是密钥属主或 is_staff；列表普通用户只见
    自己密钥的绑定，管理员加 ?all=1 见全部。instance 为空 = 模型默认，
    实例级绑定要求实例所属模型已接入密钥管理；同键已存在时创建接口
    自动转为换绑（rebind）。
    """

    serializer_class = SecretBindingSerializer

    def get_queryset(self):
        qs = SecretBinding.objects.select_related(
            "secret", "model", "instance", "created_by")
        user = self.request.user
        if not (user.is_staff
                and self.request.query_params.get("all") == "1"):
            qs = qs.filter(secret__created_by=user)
        params = self.request.query_params
        for key in ("secret_id", "model_id", "instance_id", "usage"):
            if params.get(key):
                qs = qs.filter(**{key: params[key]})
        scope = params.get("scope")
        if scope == "instance":
            qs = qs.filter(instance__isnull=False)
        elif scope == "default":
            qs = qs.filter(instance__isnull=True)
        return qs

    def get_object(self):
        binding = SecretBinding.objects.select_related(
            "secret", "model", "instance") \
            .filter(pk=self.kwargs["pk"]).first()
        if binding is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("绑定不存在")
        user = self.request.user
        if not user.is_staff and binding.secret.created_by_id != user.id:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("无权操作该绑定")
        return binding

    def _get_secret(self, request):
        secret = Secret.objects.filter(pk=request.data.get("secret_id")).first()
        if secret is None:
            return None, fail("密钥不存在", 404)
        user = request.user
        if not user.is_staff and secret.created_by_id != user.id:
            return None, fail("无权操作该密钥", 403)
        return secret, None

    def _get_model_usage(self, request):
        model = AssetModel.objects.filter(pk=request.data.get("model_id")).first()
        if model is None:
            return None, None, fail("模型不存在", 404)
        usage = request.data.get("usage")
        if usage not in USAGE_LABELS:
            return None, None, fail("usage 非法，须为 password/ssh_key/"
                                    "api_token/kubeconfig 之一")
        return model, usage, None

    def _check_usage_type(self, secret, usage):
        """用途与密钥类型匹配校验，避免「密码」被绑到 SSH 私钥槽位。"""
        accepted = USAGE_SECRET_TYPES.get(usage, ())
        if secret.secret_type in accepted:
            return None
        labels = "、".join(SECRET_TYPE_LABELS.get(t, t) for t in accepted)
        return fail(f"「{USAGE_LABELS.get(usage, usage)}」用途只能绑定"
                    f"{labels}类型的密钥，请重新选择")

    def _check_onboard(self, model):
        if not SecretResource.objects.filter(model=model).exists():
            return fail(f"模型 {model.name} 未接入密钥管理，"
                        "请先在资源接入中添加")
        return None

    def _bind(self, secret, model, usage, instance, user, remark=""):
        """upsert 单个绑定并写审计，返回 (binding, 动作)，动作 None 表示无变化。"""
        binding = SecretBinding.objects.filter(
            model=model, instance=instance, usage=usage).first()
        if binding is None:
            binding = SecretBinding.objects.create(
                secret=secret, model=model, instance=instance, usage=usage,
                remark=remark, created_by=user)
            log_access(secret, "bind", user, source="ui",
                       detail=_binding_detail(binding))
            return binding, "bind"
        if binding.secret_id == secret.id:
            return binding, None
        old_name = binding.secret.name
        binding.secret = secret
        binding.created_by = user
        if remark:
            binding.remark = remark
        binding.save()
        log_access(secret, "rebind", user, source="ui",
                   detail=f"{_binding_detail(binding)}（原密钥「{old_name}」）")
        return binding, "rebind"

    def create(self, request):
        """单个绑定：{secret_id, model_id, usage, instance_id?, remark?}，
        instance_id 省略 = 设模型默认；同键已存在则换绑。"""
        secret, err = self._get_secret(request)
        if err:
            return err
        model, usage, err = self._get_model_usage(request)
        if err:
            return err
        if (err := self._check_usage_type(secret, usage)) is not None:
            return err
        instance = None
        instance_id = request.data.get("instance_id")
        if instance_id:
            instance = AssetInstance.objects.filter(
                pk=instance_id, model=model).first()
            if instance is None:
                return fail("实例不存在或不属于该模型")
            if (err := self._check_onboard(model)) is not None:
                return err
        with transaction.atomic():
            binding, action_ = self._bind(secret, model, usage, instance,
                                          request.user,
                                          remark=request.data.get("remark", ""))
        message = {"bind": "绑定成功", "rebind": "已换绑",
                   None: "绑定已存在"}[action_]
        return ok(SecretBindingSerializer(binding).data, message,
                  status.HTTP_201_CREATED if action_ == "bind" else 200)

    @action(detail=False, methods=["post"])
    def batch(self, request):
        """批量绑定：{secret_id, model_id, usage, instance_ids: [...]}，
        逐实例 upsert，返回 {bound, rebound, skipped} 明细。"""
        secret, err = self._get_secret(request)
        if err:
            return err
        model, usage, err = self._get_model_usage(request)
        if err:
            return err
        if (err := self._check_usage_type(secret, usage)) is not None:
            return err
        instance_ids = request.data.get("instance_ids")
        if not isinstance(instance_ids, list) or not instance_ids:
            return fail("缺少 instance_ids 参数（实例 id 数组）")
        instances = {i.id: i for i in AssetInstance.objects.filter(
            id__in=instance_ids, model=model)}
        onboard = SecretResource.objects.filter(model=model).exists()
        result = {"bound": [], "rebound": [], "skipped": []}
        with transaction.atomic():
            for iid in instance_ids:
                instance = instances.get(iid)
                if instance is None:
                    result["skipped"].append(
                        {"instance_id": iid, "reason": "实例不存在或不属于该模型"})
                    continue
                if not onboard:
                    result["skipped"].append(
                        {"instance_id": iid, "reason": "模型未接入密钥管理"})
                    continue
                binding, action_ = self._bind(secret, model, usage, instance,
                                              request.user)
                if action_ is None:
                    result["skipped"].append(
                        {"instance_id": iid, "reason": "已绑定该密钥"})
                else:
                    result[{"bind": "bound", "rebind": "rebound"}[action_]] \
                        .append(binding.id)
        return ok(result, "批量绑定完成")

    def partial_update(self, request, pk=None):
        """换绑/改备注：{secret_id?, remark?}。"""
        binding = self.get_object()
        secret_id = request.data.get("secret_id")
        if secret_id:
            secret, err = self._get_secret(request)
            if err:
                return err
            if (err := self._check_usage_type(secret, binding.usage)) is not None:
                return err
            if secret.id != binding.secret_id:
                old_name = binding.secret.name
                binding.secret = secret
                log_access(secret, "rebind", request.user, source="ui",
                           detail=f"{_binding_detail(binding)}"
                                  f"（原密钥「{old_name}」）")
        if "remark" in request.data:
            binding.remark = str(request.data.get("remark") or "")[:255]
        binding.created_by = request.user
        binding.save()
        return ok(SecretBindingSerializer(binding).data, "已更新")

    def destroy(self, request, pk=None):
        binding = self.get_object()
        with transaction.atomic():
            log_access(binding.secret, "unbind", request.user, source="ui",
                       detail=_binding_detail(binding))
            binding.delete()
        return ok(None, "已解绑")


class CredentialTemplateViewSet(viewsets.GenericViewSet,
                                viewsets.mixins.ListModelMixin,
                                viewsets.mixins.RetrieveModelMixin):
    """凭证模板：自带加密内容，关联一到多个 CMDB 模型。

    模板只服务于模型级缺省（实例未单独绑定时生效），不进入凭证库选择器。
    一个模型同一用途只能关联一个模板，保证执行链路解析结果唯一。
    """

    serializer_class = CredentialTemplateSerializer

    def get_queryset(self):
        qs = CredentialTemplate.objects.select_related("created_by") \
            .prefetch_related("asset_models")
        params = self.request.query_params
        model_id = params.get("model_id")
        if model_id:
            qs = qs.filter(asset_models__id=model_id)
        for key in ("usage", "secret_type"):
            if params.get(key):
                qs = qs.filter(**{key: params[key]})
        if params.get("search"):
            qs = qs.filter(name__icontains=params["search"].strip())
        return qs.distinct()

    def _ensure_admin(self, request):
        if not request.user.is_staff:
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("仅管理员可管理凭证模板")

    def get_object(self):
        self._ensure_admin(self.request)
        template = CredentialTemplate.objects.select_related("created_by") \
            .filter(pk=self.kwargs["pk"]).first()
        if template is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("凭证模板不存在")
        return template

    def list(self, request, *args, **kwargs):
        self._ensure_admin(request)
        return super().list(request, *args, **kwargs)

    def _sync_models(self, template, model_ids, user):
        current = set(template.model_links.values_list("model_id", flat=True))
        CredentialTemplateModel.objects.filter(template=template) \
            .exclude(model_id__in=model_ids).delete()
        for model_id in model_ids:
            if model_id in current:
                continue
            CredentialTemplateModel.objects.create(
                template=template, model_id=model_id, usage=template.usage,
                created_by=user)

    def create(self, request, *args, **kwargs):
        self._ensure_admin(request)
        serializer = CredentialTemplateWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            ciphertext = encode_secret_payload(data["secret_type"],
                                               data.get("fields") or {})
        except ImproperlyConfigured as e:
            return fail(str(e), 500)
        except ValueError as e:
            return fail(str(e))
        try:
            with transaction.atomic():
                template = CredentialTemplate.objects.create(
                    name=data["name"],
                    secret_type=data["secret_type"],
                    usage=data["usage"],
                    value=ciphertext,
                    username=data.get("username", ""),
                    metadata=data.get("metadata", {}),
                    description=data["description"],
                    created_by=request.user)
                self._sync_models(template, data["model_ids"], request.user)
                log_access(None, "create", request.user, source="ui",
                           secret_name=template.name,
                           detail=f"凭证模板，关联 {len(data['model_ids'])} 个模型")
        except IntegrityError:
            return fail(f"已存在同名凭证模板「{data['name']}」")
        return ok(CredentialTemplateSerializer(template).data,
                  "凭证模板已创建", status.HTTP_201_CREATED)

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        template = self.get_object()
        serializer = CredentialTemplateWriteSerializer(
            template, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        changed = []
        for field in ("name", "description", "username"):
            if field in data and getattr(template, field) != data[field]:
                setattr(template, field, data[field])
                changed.append(field)
        if "metadata" in data and template.metadata != data["metadata"]:
            template.metadata = data["metadata"]
            changed.append("metadata")
        if "fields" in data:
            try:
                template.value = encode_secret_payload(
                    template.secret_type, data["fields"])
            except ImproperlyConfigured as e:
                return fail(str(e), 500)
            except ValueError as e:
                return fail(str(e))
            changed.append("value")
        try:
            with transaction.atomic():
                template.save()
                if "model_ids" in data:
                    before = set(template.model_links.values_list(
                        "model_id", flat=True))
                    self._sync_models(template, data["model_ids"],
                                      request.user)
                    after = set(data["model_ids"])
                    if before != after:
                        changed.append("models")
                if changed:
                    log_access(None, "update", request.user, source="ui",
                               secret_name=template.name,
                               detail="改动字段: " + ",".join(changed))
        except IntegrityError:
            return fail(f"已存在同名凭证模板「{template.name}」")
        return ok(CredentialTemplateSerializer(template).data,
                  "凭证模板已更新")

    def destroy(self, request, *args, **kwargs):
        template = self.get_object()
        with transaction.atomic():
            log_access(None, "delete", request.user, source="ui",
                       secret_name=template.name,
                       detail=f"删除凭证模板，关联 "
                              f"{template.model_links.count()} 个模型")
            template.delete()
        return ok(None, "凭证模板已删除")

    @action(detail=True, methods=["post"])
    def reveal(self, request, pk=None):
        self._ensure_admin(request)
        template = CredentialTemplate.objects.filter(pk=pk).first()
        if template is None:
            from rest_framework.exceptions import NotFound
            raise NotFound("凭证模板不存在")
        try:
            fields = secret_payload(template)
        except ImproperlyConfigured as e:
            return fail(str(e), 500)
        except ValueError as e:
            return fail(str(e), 500)
        spec = SECRET_TYPE_SPECS.get(template.secret_type) or {}
        primary = spec.get("primary") or "value"
        log_access(None, "view", request.user, source="ui",
                   secret_name=template.name)
        return ok({
            "value": fields.get(primary,
                                next(iter(fields.values()), "")),
            "fields": fields,
            "secret_type": template.secret_type,
        })
