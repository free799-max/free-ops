import json

from django.db import transaction
from django.db.models import Count, Q
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from .models import (
    AssetInstance,
    AssetModel,
    FieldPermission,
    FieldTemplate,
    HookExecution,
    InstanceChange,
    InstanceRelation,
    InstanceValue,
    ModelField,
    ModelFieldGroup,
    ModelGroup,
    ModelHook,
    ModelPermission,
    ModelRelation,
    ModelRelationBinding,
    ModelSubscription,
    ServiceTree,
)
from .serializers import (
    AssetModelSerializer,
    FieldPermissionSerializer,
    FieldTemplateSerializer,
    InstanceRelationSerializer,
    ModelFieldGroupSerializer,
    ModelFieldSerializer,
    ModelGroupSerializer,
    ModelPermissionSerializer,
    ModelRelationBindingSerializer,
    ModelRelationSerializer,
    ModelSubscriptionSerializer,
    read_instance_values,
    record_change,
    validate_instance_data,
    write_instance_values,
)
from .hooks.serializers import HookExecutionSerializer, ModelHookSerializer
from .hooks.service import (
    TERMINAL_STATUSES,
    dispatch_hook_event,
    fallback_label,
    retry_execution,
    sync_executions_status,
    trigger_test,
)
from .services import permissions as perms_svc
from .services import query as query_svc


def ok(data, message="success", status_code=200):
    return Response({"code": 0, "message": message, "data": data}, status=status_code)


def fail(message, status_code=400, data=None):
    return Response({"code": status_code, "message": message, "data": data},
                    status=status_code)


class ModelGroupViewSet(viewsets.ModelViewSet):
    queryset = ModelGroup.objects.all()
    serializer_class = ModelGroupSerializer
    pagination_class = None

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    @action(detail=False, methods=["post"], url_path="reorder")
    def reorder(self, request):
        """分组拖拽落点后整体提交：{items: [{id, order}]}。"""
        items = request.data.get("items")
        if not isinstance(items, list):
            return fail("缺少 items 参数")
        groups = {g.id: g for g in ModelGroup.objects.all()}
        updates = []
        for item in items:
            group = groups.get(item.get("id"))
            if group is None:
                return fail(f"分组不存在: {item.get('id')}")
            group.order = item.get("order", 0)
            updates.append(group)
        with transaction.atomic():
            ModelGroup.objects.bulk_update(updates, ["order"])
        return ok(None)


def tree_dependency(**lookup):
    names = ServiceTree.objects.filter(
        status=ServiceTree.Status.PUBLISHED, **lookup
    ).values_list("name", flat=True).distinct()
    if names:
        return fail(f"请先停用或修改引用此关联的服务树：{'、'.join(names)}", 409)


class AssetModelViewSet(viewsets.ModelViewSet):
    serializer_class = AssetModelSerializer
    pagination_class = None

    def get_queryset(self):
        qs = (
            AssetModel.objects.select_related("group")
            .prefetch_related("fields__ref_model", "field_groups")
            .annotate(instance_count=Count("instances"))
        )
        if self.action == "list":
            qs = qs.order_by("group__order", "order", "id")
        return qs

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def list(self, request, *args, **kwargs):
        serializer = self.get_serializer(self.get_queryset(), many=True)
        user = request.user
        subscribed = perms_svc.subscribed_model_ids(user)
        view_grants = perms_svc.view_grant_model_ids(user)
        self_sub = set(
            ModelSubscription.objects.filter(user=user)
            .values_list("model_id", flat=True)
        )
        is_super = perms_svc.is_super(user)
        data = serializer.data
        for item in data:
            mid = item["id"]
            item["subscribed"] = subscribed is None or mid in subscribed
            item["view_grant"] = view_grants is None or mid in view_grants
            item["self_subscribed"] = mid in self_sub
            # 可见来源：本人订阅 / 角色订阅 / 超管豁免，未订阅为 None
            if mid in self_sub:
                item["subscribe_source"] = "self"
            elif is_super:
                item["subscribe_source"] = "super"
            elif item["subscribed"]:
                item["subscribe_source"] = "role"
            else:
                item["subscribe_source"] = None
        return ok(data)

    @action(detail=False, methods=["post"], url_path="reorder")
    def reorder(self, request):
        """模型拖拽落点后整体提交：{items: [{id, group, order}]}。

        group 为模型所属分组 id（null 表示未分组），order 为组内排序。
        """
        items = request.data.get("items")
        if not isinstance(items, list):
            return fail("缺少 items 参数")
        models = {m.id: m for m in AssetModel.objects.all()}
        valid_groups = set(ModelGroup.objects.values_list("id", flat=True))
        updates = []
        for item in items:
            model = models.get(item.get("id"))
            if model is None:
                return fail(f"模型不存在: {item.get('id')}")
            group_id = item.get("group")
            if group_id is not None and group_id not in valid_groups:
                return fail(f"分组不存在: {group_id}")
            model.group_id = group_id
            model.order = item.get("order", 0)
            updates.append(model)
        with transaction.atomic():
            AssetModel.objects.bulk_update(updates, ["group", "order"])
        return ok(None)

    def destroy(self, request, *args, **kwargs):
        model = self.get_object()
        bindings = ModelRelationBinding.objects.filter(
            Q(source_model=model) | Q(target_model=model)
        )
        if conflict := tree_dependency(steps__binding__in=bindings):
            return conflict
        force = request.query_params.get("force") == "true"
        if not force:
            field_count = model.fields.count()
            instance_count = model.instances.count()
            if field_count or instance_count:
                return fail(
                    f"模型包含 {field_count} 个字段、{instance_count} 个实例，"
                    "需确认后强制删除",
                    409,
                    data={"field_count": field_count,
                          "instance_count": instance_count},
                )
        return super().destroy(request, *args, **kwargs)


class ModelFieldGroupViewSet(viewsets.ModelViewSet):
    serializer_class = ModelFieldGroupSerializer
    pagination_class = None
    filterset_fields = ["model"]

    def get_queryset(self):
        return ModelFieldGroup.objects.select_related("model")

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    @action(detail=False, methods=["post"], url_path="reorder")
    def reorder(self, request):
        """分组拖拽落点后整体提交：{model: <id>, items: [{id, order}]}。"""
        model_id = request.data.get("model")
        items = request.data.get("items")
        if not model_id or not isinstance(items, list):
            return fail("缺少 model 或 items 参数")
        groups = {g.id: g for g in ModelFieldGroup.objects.filter(model_id=model_id)}
        updates = []
        for item in items:
            group = groups.get(item.get("id"))
            if group is None:
                return fail(f"分组不属于该模型: {item.get('id')}")
            group.order = item.get("order", 0)
            updates.append(group)
        with transaction.atomic():
            ModelFieldGroup.objects.bulk_update(updates, ["order"])
        return ok(None)


class ModelFieldViewSet(viewsets.ModelViewSet):
    serializer_class = ModelFieldSerializer
    pagination_class = None
    filterset_fields = ["model", "group"]

    def get_queryset(self):
        return ModelField.objects.select_related("model", "group", "ref_model")

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def destroy(self, request, *args, **kwargs):
        field = self.get_object()
        field.values.all().delete()
        field.delete()
        return ok(None)

    @action(detail=False, methods=["post"], url_path="reorder")
    def reorder(self, request):
        """拖拽落点后整体提交：{model: <id>, items: [{id, group, order}]}。"""
        model_id = request.data.get("model")
        items = request.data.get("items")
        if not model_id or not isinstance(items, list):
            return fail("缺少 model 或 items 参数")
        fields = {f.id: f for f in ModelField.objects.filter(model_id=model_id)}
        valid_groups = set(
            ModelFieldGroup.objects.filter(model_id=model_id).values_list("id", flat=True)
        )
        updates = []
        for item in items:
            field = fields.get(item.get("id"))
            if field is None:
                return fail(f"字段不属于该模型: {item.get('id')}")
            group_id = item.get("group")
            if group_id is not None and group_id not in valid_groups:
                return fail(f"分组不属于该模型: {group_id}")
            field.group_id = group_id
            field.order = item.get("order", 0)
            updates.append(field)
        with transaction.atomic():
            ModelField.objects.bulk_update(updates, ["group", "order"])
        return ok(None)


class FieldTemplateViewSet(viewsets.ModelViewSet):
    """公共字段库：模板的增删改查，与模型无关。"""
    serializer_class = FieldTemplateSerializer
    pagination_class = None

    def get_queryset(self):
        return FieldTemplate.objects.select_related("ref_model")

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]


class ModelRelationViewSet(viewsets.ModelViewSet):
    """通用关系类型：纯类型字典的增删改查。"""
    serializer_class = ModelRelationSerializer
    pagination_class = None
    queryset = ModelRelation.objects.all()

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def destroy(self, request, *args, **kwargs):
        return (tree_dependency(steps__binding__relation=self.get_object())
                or super().destroy(request, *args, **kwargs))


class ModelRelationBindingViewSet(viewsets.ModelViewSet):
    """模型关联：关系类型在具体模型对之间的绑定。"""
    serializer_class = ModelRelationBindingSerializer
    pagination_class = None
    filterset_fields = ["relation", "source_model", "target_model"]

    def get_queryset(self):
        qs = ModelRelationBinding.objects.select_related(
            "relation", "source_model", "target_model"
        )
        # ?model=<id或code>：与该模型相关的绑定（作为源或目标）
        model_key = self.request.query_params.get("model")
        if model_key:
            if str(model_key).isdigit():
                qs = qs.filter(Q(source_model_id=model_key) |
                               Q(target_model_id=model_key))
            else:
                qs = qs.filter(Q(source_model__code=model_key) |
                               Q(target_model__code=model_key))
        return qs

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def destroy(self, request, *args, **kwargs):
        return (tree_dependency(steps__binding=self.get_object())
                or super().destroy(request, *args, **kwargs))

    def update(self, request, *args, **kwargs):
        obj = self.get_object()
        for key in ("source_model", "target_model", "relation"):
            if key in request.data and str(request.data[key]) != str(getattr(obj, key + "_id")):
                if conflict := tree_dependency(steps__binding=obj):
                    return conflict
        return super().update(request, *args, **kwargs)


class InstanceListMixin:
    """普通资产与服务树共用的筛选、分页和字段序列化。"""

    def _serialize(self, instance, readable):
        row = {
            "id": instance.id,
            "model": instance.model.code,
            "display_name": instance.readable_name(readable),
            "created_at": instance.created_at,
            "updated_at": instance.updated_at,
        }
        row.update(read_instance_values(instance, readable))
        return row

    def _attach_ref_display(self, model, rows):
        """为 ref 字段批量解析目标实例展示名，写入 row["ref_display"][code]。

        一次查询取回所有被引用实例（prefetch 字段值），避免逐字段逐行查库。
        """
        ref_fields = [
            f for f in model.fields.all()
            if f.field_type == "ref" and f.is_active
        ]
        if not ref_fields or not rows:
            return
        ids = {
            row[f.code]
            for row in rows for f in ref_fields
            if row.get(f.code) is not None
        }
        if not ids:
            return
        targets = (
            AssetInstance.objects.filter(id__in=ids)
            .select_related("model")
            .prefetch_related("values__field")
        )
        names = perms_svc.visible_names(self.request.user, targets)
        for row in rows:
            ref_display = {}
            for f in ref_fields:
                v = row.get(f.code)
                if v is not None:
                    ref_display[f.code] = names.get(v, f"#{v}")
            if ref_display:
                row["ref_display"] = ref_display

    def _serialize_many(self, model, instances, readable):
        rows = [self._serialize(inst, readable) for inst in instances]
        self._attach_ref_display(model, rows)
        return rows

    def instance_page(self, request, model, qs, readable, **metadata):
        search = request.query_params.get("search")
        if search:
            if not any(f.code == "name" for f in readable):
                return fail("名称字段不可搜索")
            name_ids = InstanceValue.objects.filter(
                field__model=model, field__code="name", value_char__icontains=search
            ).values("instance_id")
            qs = qs.filter(id__in=name_ids)

        # 组合查询：?query={"logic": "and"|"or", "conditions": [...]}
        query_raw = request.query_params.get("query")
        if query_raw:
            try:
                spec = json.loads(query_raw)
            except json.JSONDecodeError:
                return fail("query 参数不是合法 JSON")
            try:
                qs = qs.filter(query_svc.build_filter_q(model, spec, readable))
            except query_svc.QueryError as e:
                return fail(str(e))

        # 手动分页（与 StandardPagination 格式一致）
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            page_size = min(max(int(request.query_params.get("page_size", 20)), 1), 500)
        except ValueError:
            page, page_size = 1, 20
        total = qs.count()
        items = qs[(page - 1) * page_size: page * page_size]

        return ok({
            **metadata,
            "total": total,
            "list": self._serialize_many(model, items, readable),
        })


class InstanceViewSet(InstanceListMixin, viewsets.ViewSet):
    """资产实例：动态列 + EAV 读写 + 订阅/字段权限。"""

    def _get_model(self, request):
        code = request.query_params.get("model") or request.data.get("model")
        if not code:
            return None, fail("缺少 model 参数")
        try:
            model = AssetModel.objects.prefetch_related("fields").get(code=code)
        except AssetModel.DoesNotExist:
            return None, fail(f"模型不存在: {code}", 404)
        return model, None

    def _check_view(self, request, model):
        if not perms_svc.has_subscription(request.user, model):
            return fail(f"未订阅模型 {model.name}，无法查看数据", 403)
        return None

    def list(self, request):
        model, err = self._get_model(request)
        if err:
            return err
        if (err := self._check_view(request, model)) is not None:
            return err

        qs = model.instances.prefetch_related("values__field")

        readable = perms_svc.readable_field_ids(request.user, model)

        # 动态过滤：?<field_code>=值（精确），search=关键字（模糊匹配 name 字段）
        filters = {
            k: v for k, v in request.query_params.items()
            if k not in ("model", "page", "page_size", "search", "ordering", "query")
        }
        for code, raw in filters.items():
            field = model.fields.filter(code=code, is_active=True).first()
            if field is None:
                continue
            col = field.value_column
            lookup = f"{col}__icontains" if col == "value_char" else col
            try:
                value = int(raw) if col == "value_int" else raw
            except ValueError:
                value = raw
            ids = InstanceValue.objects.filter(
                field=field, **{lookup: value}
            ).values("instance_id")
            qs = qs.filter(id__in=ids)

        return self.instance_page(request, model, qs, readable)

    def retrieve(self, request, pk=None):
        try:
            instance = AssetInstance.objects.select_related("model").get(pk=pk)
        except AssetInstance.DoesNotExist:
            return fail("实例不存在", 404)
        if (err := self._check_view(request, instance.model)) is not None:
            return err
        readable = perms_svc.readable_field_ids(request.user, instance.model)
        row = self._serialize_many(instance.model, [instance], readable)[0]
        if request.user.is_superuser:
            from .models import SyncDiff
            latest = SyncDiff.objects.filter(instance=instance, applied=True).select_related(
                "run__source").order_by("-run_id").first()
            if latest:
                row["_asset_sync"] = {
                    "run": latest.run_id, "source": latest.run.source.name,
                    "external_id": latest.external_id, "last_seen": latest.run.finished_at,
                    "management": latest.attrs if latest.kind == "physical_machine" else {},
                }
        return ok(row)

    def create(self, request):
        model, err = self._get_model(request)
        if err:
            return err
        if not perms_svc.get_model_permission(request.user, model)["can_add"]:
            return fail(f"无模型 {model.name} 的新增权限", 403)
        writable = perms_svc.writable_field_ids(request.user, model)
        data = {k: v for k, v in request.data.items() if k != "model"}
        try:
            cleaned = validate_instance_data(model, data, writable_fields=writable)
        except Exception as e:
            detail = getattr(e, "detail", str(e))
            return fail("校验失败", 400, detail)

        with transaction.atomic():
            instance = AssetInstance.objects.create(model=model, created_by=request.user,
                                                    updated_by=request.user)
            write_instance_values(instance, cleaned)
            record_change(instance, "create", snapshot=cleaned,
                          operator=request.user)
            dispatch_hook_event(model, "create", [{
                "instance_id": instance.pk,
                "data": cleaned,
                "changes": [],
                "display_name": fallback_label(model.name, instance.pk, cleaned),
            }], operator=request.user, source="manual")
        readable = perms_svc.readable_field_ids(request.user, model)
        return ok(self._serialize_many(model, [instance], readable)[0], status_code=201)

    @action(detail=False, methods=["post"], url_path="bulk-create")
    def bulk_create(self, request):
        """批量导入：{model: <code>, rows: [{field_code: value, ...}]}，全量校验，任一失败整体回滚。"""
        model, err = self._get_model(request)
        if err:
            return err
        if not perms_svc.get_model_permission(request.user, model)["can_add"]:
            return fail(f"无模型 {model.name} 的新增权限", 403)
        writable = perms_svc.writable_field_ids(request.user, model)
        rows = request.data.get("rows")
        if not isinstance(rows, list) or not rows:
            return fail("缺少 rows 参数（数组，每行一个实例的字段键值对）")
        if len(rows) > 1000:
            return fail("单次最多导入 1000 行")

        cleaned_rows = []
        row_errors = {}
        for i, row in enumerate(rows):
            if not isinstance(row, dict):
                row_errors[i] = "行必须是对象"
                continue
            data = {k: v for k, v in row.items() if k != "model"}
            try:
                cleaned_rows.append(
                    validate_instance_data(model, data, writable_fields=writable)
                )
            except Exception as e:
                row_errors[i] = getattr(e, "detail", str(e))
        if row_errors:
            return fail("校验失败", 400, {"rows": row_errors})

        fields = {f.code: f for f in model.fields.filter(is_active=True)}
        with transaction.atomic():
            instances = AssetInstance.objects.bulk_create([
                AssetInstance(model=model, created_by=request.user,
                              updated_by=request.user)
                for _ in cleaned_rows
            ])
            values = []
            for inst, cleaned in zip(instances, cleaned_rows):
                for code, value in cleaned.items():
                    if value is None:
                        continue
                    obj = InstanceValue(instance=inst, field=fields[code])
                    obj.value = value
                    values.append(obj)
            InstanceValue.objects.bulk_create(values)
            InstanceChange.objects.bulk_create([
                InstanceChange(instance=inst, model=model, action="create",
                               snapshot=cleaned, operator=request.user)
                for inst, cleaned in zip(instances, cleaned_rows)
            ])
            dispatch_hook_event(model, "create", [
                {
                    "instance_id": inst.pk,
                    "data": cleaned_row,
                    "changes": [],
                    "display_name": fallback_label(model.name, inst.pk, cleaned_row),
                }
                for inst, cleaned_row in zip(instances, cleaned_rows)
            ], operator=request.user, source="manual")
        return ok({"created": len(instances)}, status_code=201)

    def partial_update(self, request, pk=None):
        return self._update(request, pk, partial=True)

    def update(self, request, pk=None):
        return self._update(request, pk, partial=False)

    def _update(self, request, pk, partial):
        try:
            instance = AssetInstance.objects.select_related("model").get(pk=pk)
        except AssetInstance.DoesNotExist:
            return fail("实例不存在", 404)
        if not perms_svc.get_model_permission(request.user, instance.model)["can_change"]:
            return fail(f"无模型 {instance.model.name} 的编辑权限", 403)
        writable = perms_svc.writable_field_ids(request.user, instance.model)
        data = {k: v for k, v in request.data.items() if k != "model"}
        try:
            cleaned = validate_instance_data(
                instance.model, data, partial=partial,
                writable_fields=writable, instance=instance,
            )
        except Exception as e:
            detail = getattr(e, "detail", str(e))
            return fail("校验失败", 400, detail)
        diff = []
        with transaction.atomic():
            write_instance_values(instance, cleaned, diff)
            instance.updated_by = request.user
            instance.save(update_fields=["updated_by", "updated_at"])
            if diff:
                change = record_change(instance, "update", diff=diff, operator=request.user)
                dispatch_hook_event(instance.model, "update", [{
                    "instance_id": instance.pk,
                    "data": read_instance_values(instance),
                    "changes": change.changes,
                    "display_name": instance.display_name,
                }], operator=request.user, source="manual")
        readable = perms_svc.readable_field_ids(request.user, instance.model)
        return ok(self._serialize_many(instance.model, [instance], readable)[0])

    def destroy(self, request, pk=None):
        try:
            instance = AssetInstance.objects.select_related("model").get(pk=pk)
        except AssetInstance.DoesNotExist:
            return fail("实例不存在", 404)
        if not perms_svc.get_model_permission(request.user, instance.model)["can_delete"]:
            return fail(f"无模型 {instance.model.name} 的删除权限", 403)
        snapshot = read_instance_values(instance)
        label = instance.display_name
        instance_id = instance.pk
        with transaction.atomic():
            record_change(instance, "delete", snapshot=snapshot,
                          operator=request.user)
            instance.delete()
            dispatch_hook_event(instance.model, "delete", [{
                "instance_id": instance_id,
                "data": snapshot,
                "changes": [],
                "display_name": label,
            }], operator=request.user, source="manual")
        return ok(None)

    # ---- 变更历史与回退 ----
    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """实例变更历史：?page=&page_size=（默认 1/20，上限 100）。"""
        try:
            instance = AssetInstance.objects.select_related("model").get(pk=pk)
        except AssetInstance.DoesNotExist:
            return fail("实例不存在", 404)
        if (err := self._check_view(request, instance.model)) is not None:
            return err
        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            page_size = min(max(int(request.query_params.get("page_size", 20)), 1), 100)
        except ValueError:
            page, page_size = 1, 20
        qs = instance.changes.select_related("operator")
        total = qs.count()
        items = list(qs[(page - 1) * page_size: page * page_size])

        # ref 字段的 old/new 是目标实例 id，批量解析展示名，避免 N+1
        ref_codes = {
            f.code for f in instance.model.fields.all() if f.field_type == "ref"
        }
        ref_ids = set()
        for ch in items:
            for entry in ch.changes or []:
                if entry.get("field") in ref_codes:
                    for key in ("old", "new"):
                        if isinstance(entry.get(key), int):
                            ref_ids.add(entry[key])
        names = {}
        if ref_ids:
            targets = (
                AssetInstance.objects.filter(id__in=ref_ids)
                .select_related("model")
                .prefetch_related("values__field")
            )
            names = {t.id: t.display_name for t in targets}

        records = []
        for ch in items:
            changes = []
            for entry in ch.changes or []:
                entry = dict(entry)
                if entry.get("field") in ref_codes:
                    for key, disp in (("old", "old_display"), ("new", "new_display")):
                        v = entry.get(key)
                        if isinstance(v, int):
                            entry[disp] = names.get(v, f"#{v}")
                changes.append(entry)
            records.append({
                "id": ch.id,
                "action": ch.action,
                "changes": changes,
                "snapshot": ch.snapshot,
                "operator": ch.operator.username if ch.operator else None,
                "created_at": ch.created_at.isoformat(),
            })
        return ok({"total": total, "list": records})

    @action(detail=True, methods=["post"])
    def rollback(self, request, pk=None):
        """回退某次变更：{change_id}，把该次 update/rollback 涉及的字段改回 old 值。"""
        try:
            instance = AssetInstance.objects.select_related("model").get(pk=pk)
        except AssetInstance.DoesNotExist:
            return fail("实例不存在", 404)
        model = instance.model
        if not perms_svc.get_model_permission(request.user, model)["can_change"]:
            return fail(f"无模型 {model.name} 的编辑权限", 403)
        change = instance.changes.filter(pk=request.data.get("change_id")).first()
        if change is None:
            return fail("变更记录不存在或不属于该实例", 400)
        if change.action not in ("update", "rollback"):
            return fail("仅支持回退 update/rollback 类型的变更记录", 400)

        active_codes = {f.code for f in model.fields.filter(is_active=True)}
        data = {
            entry["field"]: entry.get("old")
            for entry in change.changes or []
            if entry.get("field") in active_codes
        }
        if not data:
            return fail("该记录涉及的字段均已删除或停用，无法回退", 400)
        writable = perms_svc.writable_field_ids(request.user, model)
        try:
            cleaned = validate_instance_data(
                model, data, partial=True,
                writable_fields=writable, instance=instance,
            )
        except Exception as e:
            detail = getattr(e, "detail", str(e))
            return fail("校验失败", 400, detail)

        diff = []
        with transaction.atomic():
            write_instance_values(instance, cleaned, diff)
            instance.updated_by = request.user
            instance.save(update_fields=["updated_by", "updated_at"])
            if diff:
                change = record_change(instance, "rollback", diff=diff,
                                       operator=request.user)
                dispatch_hook_event(model, "update", [{
                    "instance_id": instance.pk,
                    "data": read_instance_values(instance),
                    "changes": change.changes,
                    "display_name": instance.display_name,
                }], operator=request.user, source="manual")
        readable = perms_svc.readable_field_ids(request.user, model)
        return ok(self._serialize_many(model, [instance], readable)[0])

    # ---- 实例关系 ----
    @action(detail=True, methods=["get", "post"], url_path="relations")
    def relations(self, request, pk=None):
        try:
            instance = AssetInstance.objects.select_related("model").get(pk=pk)
        except AssetInstance.DoesNotExist:
            return fail("实例不存在", 404)
        if (err := self._check_view(request, instance.model)) is not None:
            return err

        if request.method == "GET":
            qs = (
                InstanceRelation.objects.filter(Q(source=instance) | Q(target=instance))
                .select_related("relation", "source__model", "target__model")
            )
            subscribed = perms_svc.subscribed_model_ids(request.user)
            if subscribed is not None:
                qs = qs.filter(source__model_id__in=subscribed, target__model_id__in=subscribed)
            qs = qs.prefetch_related("source__values__field", "target__values__field")
            peers = {inst.id: inst for edge in qs for inst in (edge.source, edge.target)}
            names = perms_svc.visible_names(request.user, peers.values())
            return ok(InstanceRelationSerializer(qs, many=True, context={"names": names}).data)

        # POST: 添加关系 {relation: <类型id或code>, target: <instance_id>}
        rel_key = request.data.get("relation")
        target_id = request.data.get("target")
        relation = ModelRelation.objects.filter(code=rel_key).first()
        if relation is None and str(rel_key).isdigit():
            relation = ModelRelation.objects.filter(id=rel_key).first()
        if relation is None:
            return fail(f"关系类型不存在: {rel_key}")
        try:
            target = AssetInstance.objects.select_related("model").get(pk=target_id)
        except (AssetInstance.DoesNotExist, ValueError, TypeError):
            return fail("目标实例不存在")
        # 两个模型之间必须已绑定该关系类型
        binding = ModelRelationBinding.objects.filter(
            relation=relation, source_model=instance.model,
            target_model=target.model
        ).first()
        if binding is None:
            return fail(
                f"模型 {instance.model.name} 与 {target.model.name} 之间"
                f"未定义「{relation.name}」关联"
            )
        # 重复添加同一对实例关系直接返回已存在（不触发基数校验）
        existing = InstanceRelation.objects.filter(
            relation=relation, source=instance, target=target
        ).first()
        if existing is not None:
            return ok(InstanceRelationSerializer(existing).data, "已存在", 200)
        # 基数约束（相对 源 -> 目标）：
        # 源侧为「一」时，该源实例在此绑定下只能关联一个目标实例
        C = ModelRelationBinding.Cardinality
        if binding.cardinality in (C.ONE_TO_ONE, C.MANY_TO_ONE):
            used = InstanceRelation.objects.filter(
                relation=relation, source=instance,
                target__model=binding.target_model
            ).first()
            if used is not None:
                return fail(
                    f"「{relation.name}」为{binding.get_cardinality_display()}关联，"
                    f"{instance.display_name} 已关联 {used.target.display_name}"
                )
        # 目标侧为「一」时，该目标实例在此绑定下只能被一个源实例关联
        if binding.cardinality in (C.ONE_TO_ONE, C.ONE_TO_MANY):
            used = InstanceRelation.objects.filter(
                relation=relation, target=target,
                source__model=binding.source_model
            ).first()
            if used is not None:
                return fail(
                    f"「{relation.name}」为{binding.get_cardinality_display()}关联，"
                    f"{target.display_name} 已被 {used.source.display_name} 关联"
                )
        obj = InstanceRelation.objects.create(
            relation=relation, source=instance, target=target
        )
        return ok(InstanceRelationSerializer(obj).data, "success", 201)

    @action(detail=True, methods=["delete"], url_path=r"relations/(?P<rel_id>\d+)")
    def remove_relation(self, request, pk=None, rel_id=None):
        deleted, _ = InstanceRelation.objects.filter(
            Q(source_id=pk) | Q(target_id=pk), id=rel_id
        ).delete()
        if not deleted:
            return fail("关系不存在", 404)
        return ok(None)


class ModelSubscriptionViewSet(viewsets.ModelViewSet):
    serializer_class = ModelSubscriptionSerializer
    pagination_class = None
    filterset_fields = ["model", "user", "role"]

    def get_queryset(self):
        qs = ModelSubscription.objects.select_related("model", "user", "role")
        user = self.request.user
        if user.is_staff or self.action not in ("list", "retrieve"):
            return qs
        # 普通用户只能看自己的订阅（本人+角色）
        return qs.filter(Q(user=user) | Q(role__users=user))

    def get_permissions(self):
        if self.action in ("list", "retrieve", "subscribe", "unsubscribe"):
            return super().get_permissions()
        return [IsAdminUser()]

    def create(self, request, *args, **kwargs):
        """管理员为角色挂订阅：该角色须先在「权限管理」中被授予查看权限（can_view）。"""
        role_id = request.data.get("role")
        model_id = request.data.get("model")
        if role_id and model_id:
            granted = ModelPermission.objects.filter(
                role_id=role_id, model_id=model_id, can_view=True
            ).exists()
            if not granted:
                return fail(
                    "该角色未被授予此模型的查看权限，请先在「权限管理」中开启查看",
                    403,
                )
        return super().create(request, *args, **kwargs)

    @action(detail=False, methods=["post"], url_path="subscribe")
    def subscribe(self, request):
        """当前用户自助订阅模型。"""
        model_id = request.data.get("model")
        if not model_id:
            return fail("缺少 model")
        try:
            model = AssetModel.objects.get(pk=model_id)
        except AssetModel.DoesNotExist:
            return fail("模型不存在", 404)
        if not perms_svc.has_view_grant(request.user, model):
            return fail("该模型未授予你所在角色的查看权限，无法订阅，请联系管理员", 403)
        obj, created = ModelSubscription.objects.get_or_create(
            model=model, user=request.user
        )
        return ok(ModelSubscriptionSerializer(obj).data,
                  "success" if created else "已订阅",
                  201 if created else 200)

    @action(detail=False, methods=["post"], url_path="unsubscribe")
    def unsubscribe(self, request):
        """当前用户取消本人订阅（角色下发的订阅不可由用户自行取消）。"""
        model_id = request.data.get("model")
        if not model_id:
            return fail("缺少 model")
        deleted, _ = ModelSubscription.objects.filter(
            model_id=model_id, user=request.user
        ).delete()
        if not deleted:
            return fail("未订阅该模型", 404)
        return ok(None)


class ModelPermissionViewSet(viewsets.ModelViewSet):
    queryset = ModelPermission.objects.select_related("role", "model")
    serializer_class = ModelPermissionSerializer
    permission_classes = [IsAdminUser]
    pagination_class = None
    filterset_fields = ["role", "model"]

    @action(detail=False, methods=["post"], url_path="bulk")
    def bulk(self, request):
        """批量设置某角色的模型权限：{role, items: [{model, can_view, can_add, can_change, can_delete}]}。"""
        role_id = request.data.get("role")
        items = request.data.get("items", [])
        if not role_id:
            return fail("缺少 role")
        valid_models = set(AssetModel.objects.values_list("id", flat=True))
        with transaction.atomic():
            for item in items:
                model_id = item.get("model")
                if model_id not in valid_models:
                    continue
                ModelPermission.objects.update_or_create(
                    role_id=role_id,
                    model_id=model_id,
                    defaults={
                        "can_view": item.get("can_view", False),
                        "can_add": item.get("can_add", False),
                        "can_change": item.get("can_change", False),
                        "can_delete": item.get("can_delete", False),
                    },
                )
        qs = self.get_queryset().filter(role_id=role_id)
        return ok(self.get_serializer(qs, many=True).data)


class FieldPermissionViewSet(viewsets.ModelViewSet):
    queryset = FieldPermission.objects.select_related("role", "field__model")
    serializer_class = FieldPermissionSerializer
    permission_classes = [IsAdminUser]
    pagination_class = None
    filterset_fields = ["role", "field", "field__model"]

    @action(detail=False, methods=["post"], url_path="bulk")
    def bulk(self, request):
        """批量设置某角色某模型的字段权限：{role, model, fields: [{field, can_read, can_write}]}。"""
        role_id = request.data.get("role")
        model_id = request.data.get("model")
        items = request.data.get("fields", [])
        if not role_id or not model_id:
            return fail("缺少 role 或 model")
        valid_fields = set(
            ModelField.objects.filter(model_id=model_id).values_list("id", flat=True)
        )
        for item in items:
            field_id = item.get("field")
            if field_id not in valid_fields:
                continue
            FieldPermission.objects.update_or_create(
                role_id=role_id, field_id=field_id,
                defaults={"can_read": item.get("can_read", True),
                          "can_write": item.get("can_write", False)},
            )
        qs = self.get_queryset().filter(role_id=role_id, field__model_id=model_id)
        return ok(self.get_serializer(qs, many=True).data)


class ModelHookViewSet(viewsets.ModelViewSet):
    """模型触发器配置（管理员）。"""

    serializer_class = ModelHookSerializer
    pagination_class = None
    permission_classes = [IsAdminUser]

    def get_queryset(self):
        qs = ModelHook.objects.select_related("model", "template", "template__project").all()
        model_key = self.request.query_params.get("model")
        if model_key:
            if str(model_key).isdigit():
                qs = qs.filter(model_id=model_key)
            else:
                qs = qs.filter(model__code=model_key)
        action_type = self.request.query_params.get("action_type")
        if action_type:
            qs = qs.filter(action_type=action_type)
        return qs

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        hook = self.get_object()
        event = request.data.get("event") or (hook.events[0] if hook.events else "create")
        if event not in ("create", "update", "delete"):
            return fail(f"不支持的测试事件: {event}")
        qs = (
            AssetInstance.objects.filter(model=hook.model)
            .select_related("model").prefetch_related("values__field")
        )
        instance_id = request.data.get("instance_id")
        if instance_id not in (None, ""):
            try:
                instance = qs.get(pk=int(instance_id))
            except (AssetInstance.DoesNotExist, ValueError, TypeError):
                return fail("指定实例不存在或不属于该模型", 404)
        else:
            instance = qs.order_by("-id").first()
            if instance is None:
                return fail(f"模型 {hook.model.name} 下暂无实例，请先创建一条实例后再测试")
        with transaction.atomic():
            exec_row = trigger_test(hook, instance=instance, event=event, operator=request.user)
        return ok(HookExecutionSerializer(exec_row).data, "测试已触发", status_code=202)


class HookExecutionViewSet(viewsets.ReadOnlyModelViewSet):
    """触发器执行记录：实例维度按订阅权限查看，模型维度仅管理员；支持终态重试。"""

    serializer_class = HookExecutionSerializer
    pagination_class = None

    def get_queryset(self):
        return HookExecution.objects.select_related("model", "operator", "task_run").all()

    def list(self, request, *args, **kwargs):
        instance_id = request.query_params.get("instance_id")
        qs = self.get_queryset()
        if instance_id:
            try:
                instance = AssetInstance.objects.select_related("model").get(pk=int(instance_id))
            except (AssetInstance.DoesNotExist, ValueError, TypeError):
                return fail("实例不存在", 404)
            if not perms_svc.has_subscription(request.user, instance.model):
                return fail(f"未订阅模型 {instance.model.name}，无法查看触发记录", 403)
            qs = qs.filter(model_id=instance.model_id, instance_id=instance.pk)
        else:
            if not request.user.is_staff:
                return fail("仅管理员可查看模型级触发记录", 403)
            hook_id = request.query_params.get("hook")
            if hook_id:
                qs = qs.filter(hook_id=hook_id)
            model_key = request.query_params.get("model")
            if model_key:
                if str(model_key).isdigit():
                    qs = qs.filter(model_id=model_key)
                else:
                    qs = qs.filter(model__code=model_key)

        status_param = request.query_params.get("status")
        if status_param:
            qs = qs.filter(status=status_param)
        event = request.query_params.get("event")
        if event in ("create", "update", "delete"):
            qs = qs.filter(event=event)

        try:
            page = max(int(request.query_params.get("page", 1)), 1)
            page_size = min(max(int(request.query_params.get("page_size", 20)), 1), 100)
        except ValueError:
            page, page_size = 1, 20
        total = qs.count()
        items = list(qs[(page - 1) * page_size: page * page_size])
        sync_executions_status(items)
        return ok({"total": total, "list": self.get_serializer(items, many=True).data})

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        log = self.get_object()
        can_change = perms_svc.get_model_permission(request.user, log.model)["can_change"]
        if not (request.user.is_staff or can_change):
            return fail("无该模型的编辑权限，不能重试触发器", 403)
        sync_executions_status([log])
        if log.status not in TERMINAL_STATUSES:
            return fail("执行尚未结束，请等待完成后再重试")
        if not log.request_data:
            return fail("该记录没有可重试的参数快照（参数渲染阶段失败），请修改触发器配置后重新触发或测试")
        new_log = retry_execution(log, operator=request.user)
        return ok(HookExecutionSerializer(new_log).data, "已按原参数重新入队", status_code=202)
