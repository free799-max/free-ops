"""服务树只保存模型路径，节点和表格共用实时的关联范围。"""
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Prefetch, Q
from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAdminUser, IsAuthenticated

from .models import (
    AssetInstance, AssetModel, InstanceRelation, InstanceValue, ModelRelationBinding, ServiceTree, ServiceTreeStep,
)
from .services import permissions
from .views import InstanceListMixin, fail, ok

BINDINGS = ModelRelationBinding.objects.select_related("relation", "source_model", "target_model")
TREES = ServiceTree.objects.select_related("root").prefetch_related(Prefetch(
    "steps", queryset=ServiceTreeStep.objects.select_related(
        "binding__relation", "binding__source_model", "binding__target_model"
    )
))


class StepInput(serializers.Serializer):
    binding = serializers.PrimaryKeyRelatedField(queryset=BINDINGS)
    reverse = serializers.BooleanField(default=False)


class PathInput(serializers.Serializer):
    root = serializers.PrimaryKeyRelatedField(queryset=AssetModel.objects.all())
    steps = StepInput(many=True, min_length=1, max_length=16)


class TreeInput(PathInput):
    name = serializers.CharField(max_length=48)
    order = serializers.IntegerField(min_value=0, max_value=2147483647, default=0)
    status = serializers.ChoiceField(choices=ServiceTree.Status.choices)
    version = serializers.IntegerField(required=False)

    def validate_name(self, value):
        if value in ("资产数据", "全部资产"):
            raise ValidationError("请使用区别于默认菜单的名称")
        return value


class ScopeInput(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)
    target = serializers.IntegerField(min_value=1, required=False)
    path = serializers.CharField(max_length=110, allow_blank=True, default="")

    def validate_path(self, value):
        if not value:
            return []
        parts = value.split(",")
        if len(parts) > 5 or any(not x.isdecimal() or not 0 < int(x) < 2**63 for x in parts):
            raise ValidationError("节点路径格式错误")
        return list(map(int, parts))


class TreePath:
    """按配置顺序解析关系。每个子模型只有一个父模型，实例可挂在多条路径下。"""

    def __init__(self, root, steps):
        if not root or not 1 <= len(steps) <= 16:
            raise ValidationError("请选择根模型和 1 至 16 条关联")
        self.root = root
        self.models = {root.pk: root}
        self.steps = steps
        self.parents = {}
        self.children = {}
        self.edges = {}
        depths = {root.pk: 1}
        for step in steps:
            b = step.binding
            if not b:
                raise ValidationError("模型关系已失效，请重新配置")
            parent, child = b.source_model, b.target_model
            if step.reverse:
                parent, child = child, parent
            if parent.pk not in self.models:
                raise ValidationError("模型路径不连续，请检查方向")
            if child.pk in self.models:
                raise ValidationError("一棵树不能重复包含相同模型")
            depths[child.pk] = depths[parent.pk] + 1
            if depths[child.pk] > 5:
                raise ValidationError("服务树最多支持 5 层")
            self.models[child.pk] = child
            self.parents[child.pk] = parent.pk
            self.children.setdefault(parent.pk, []).append(child.pk)
            self.edges[child.pk] = step
        self.max_depth = max(depths.values())

    @classmethod
    def from_input(cls, data):
        return cls(data["root"], [
            ServiceTreeStep(level=i, **s) for i, s in enumerate(data["steps"], 1)
        ])

    def visible(self, subscribed):
        return subscribed is None or set(self.models).issubset(subscribed)

    def linked(self, child, *, parent_ids=None, child_ids=None):
        """两端都按模型限定，避免同一关系类型的其他绑定混入。"""
        step = self.edges[child]
        parent = self.parents[child]
        start, end = ("target", "source") if step.reverse else ("source", "target")
        pairs = [(start, end)]
        if step.binding.relation.is_symmetric:
            pairs.append((end, start))
        edges = InstanceRelation.objects.filter(relation_id=step.binding.relation_id)
        for a, b in pairs:
            qs = edges.filter(**{a+"__model_id": parent, b+"__model_id": child})
            if parent_ids is not None:
                qs = qs.filter(**{a+"_id__in": parent_ids})
            if child_ids is not None:
                qs = qs.filter(**{b+"_id__in": child_ids})
            yield qs, a+"_id", b+"_id"

    def with_children(self, mid, qs):
        match = Q()
        for child in self.children.get(mid, []):
            for edges, start, _ in self.linked(child):
                match |= Q(Exists(edges.filter(**{start: OuterRef("pk")})))
        if not match:
            return qs
        return qs.annotate(expandable=match)

    def roots(self):
        return self.with_children(self.root.pk, self.root.instances.all()).filter(expandable=True)

    def descendants(self, child, parent_ids):
        match = Q()
        for edges, _, end in self.linked(child, parent_ids=parent_ids):
            match |= Q(pk__in=edges.values(end))
        return self.models[child].instances.filter(match)

    def ranges(self, mid=None, pk=None):
        """每个模型只保留一个去重查询，汇总与表格分页使用相同范围。"""
        scopes = {mid: self.models[mid].instances.filter(pk=pk)} if mid else {
            self.root.pk: self.roots()
        }
        for child, parent in self.parents.items():
            if parent in scopes:
                scopes[child] = self.descendants(child, scopes[parent].values("pk"))
        return scopes

    def resolve(self, ids):
        if len(ids) > self.max_depth:
            raise ValidationError("节点层级超出配置")
        if not ids:
            return None
        models = dict(AssetInstance.objects.filter(pk__in=ids).values_list("id", "model_id"))
        if models.get(ids[0]) != self.root.pk or not self.roots().filter(pk=ids[0]).exists():
            return False
        for parent, child in zip(ids, ids[1:]):
            mid = models.get(child)
            if (not mid or self.parents.get(mid) != models[parent]
                    or not self.descendants(mid, [parent]).filter(pk=child).exists()):
                return False
        return models[ids[-1]]

    def samples(self, scopes, mid, items, readable):
        """按层批量查找匹配实例的任一可达路径，避免逐个实例回查。"""
        paths = [[obj.pk] for obj in items]
        names = {obj.pk: obj.readable_name(readable[mid], prefer_name=True) for obj in items}
        while paths and mid in self.parents:
            parent = self.parents[mid]
            previous = {}
            for edges, start, end in self.linked(
                mid, parent_ids=scopes[parent].values("pk"), child_ids=[p[0] for p in paths]
            ):
                for child_id, parent_id in edges.values_list(end, start).order_by(
                    end, start
                ).distinct(end):
                    previous.setdefault(child_id, parent_id)
            paths = [[previous[p[0]], *p] for p in paths if p[0] in previous]
            parents = self.models[parent].instances.filter(pk__in=[p[0] for p in paths])
            for obj in parents.prefetch_related("values__field"):
                names[obj.pk] = obj.readable_name(readable[parent], prefer_name=True)
            mid = parent
        return [{"path": ",".join(map(str, path)), "labels": [names[i] for i in path]}
                for path in paths if all(i in names for i in path)]


def describe(tree):
    steps = list(tree.steps.all())
    error = ""
    try:
        TreePath(tree.root, steps)
    except ValidationError as exc:
        error = str(exc.detail[0])
    return {
        "id": tree.id, "name": tree.name, "order": tree.order,
        "root": tree.root_id, "version": tree.version, "status": tree.status,
        "steps": [{"binding": s.binding_id, "reverse": s.reverse} for s in steps],
        "error": error,
    }


class ServiceTreeViewSet(InstanceListMixin, viewsets.ViewSet):
    lookup_value_regex = r"[1-9][0-9]{0,17}"

    def get_permissions(self):
        if self.action in ("visible", "nodes", "rows", "search"):
            return [IsAuthenticated()]
        return [IsAdminUser()]

    def list(self, request):
        return ok([describe(tree) for tree in TREES.all()])

    def retrieve(self, request, pk=None):
        return ok(describe(get_object_or_404(TREES, pk=pk)))

    def create(self, request):
        return self.save_tree(request)

    def update(self, request, pk=None):
        return self.save_tree(request, pk)

    @transaction.atomic
    def save_tree(self, request, pk=None):
        form = TreeInput(data=request.data)
        form.is_valid(raise_exception=True)
        data = form.validated_data
        path = TreePath.from_input(data)
        tree = ServiceTree()
        if pk:
            tree = get_object_or_404(ServiceTree.objects.select_for_update(), pk=pk)
            if data.get("version") != tree.version:
                return fail("配置已更新，请重新加载后编辑", 409)
            tree.version += 1
        if ServiceTree.objects.exclude(pk=tree.pk).filter(name=data["name"]).exists():
            return fail("服务树名称已存在", 409)
        tree.name, tree.status, tree.order = data["name"], data["status"], data["order"]
        tree.root, tree.updated_by = path.root, request.user
        try:
            with transaction.atomic():
                tree.save()
        except IntegrityError:
            if ServiceTree.objects.exclude(pk=tree.pk).filter(name=tree.name).exists():
                return fail("服务树名称已存在", 409)
            raise
        tree.steps.all().delete()
        for step in path.steps:
            step.tree = tree
        ServiceTreeStep.objects.bulk_create(path.steps)
        return ok(describe(tree), status_code=200 if pk else 201)

    @transaction.atomic
    def destroy(self, request, pk=None):
        tree = get_object_or_404(ServiceTree.objects.select_for_update(), pk=pk)
        if str(tree.version) != request.query_params.get("version"):
            return fail("配置已更新，请刷新后重试", 409)
        tree.delete()
        return ok(None)

    @action(detail=False, methods=["get"])
    def visible(self, request):
        subscribed = permissions.subscribed_model_ids(request.user)
        items = []
        for tree in TREES.filter(status=ServiceTree.Status.PUBLISHED):
            try:
                path = TreePath(tree.root, list(tree.steps.all()))
            except ValidationError:
                continue
            if path.visible(subscribed):
                items.append({"id": tree.pk, "name": tree.name, "version": tree.version,
                              "models": list(path.models), "parents": path.parents})
        return ok({"trees": items, "can_manage": request.user.is_staff})

    @action(detail=False, methods=["post"])
    def preview(self, request):
        form = PathInput(data=request.data)
        form.is_valid(raise_exception=True)
        path = TreePath.from_input(form.validated_data)
        if not path.visible(permissions.subscribed_model_ids(request.user)):
            raise PermissionDenied("请先订阅路径中的所有模型")
        scopes = path.ranges()
        roots = scopes[path.root.pk]
        count = roots.count()
        readable = {k: permissions.readable_field_ids(request.user, m)
                    for k, m in path.models.items()}
        # 优先覆盖不同末端模型，避免新增分支后预览只显示最后一种资源。
        samples, extra = [], []
        leaves = [mid for mid in path.models if mid not in path.children]
        for mid in leaves:
            items = scopes[mid].prefetch_related("values__field")[:3]
            paths = path.samples(scopes, mid, items, readable)
            if paths:
                samples.append(paths[0]["labels"])
                extra.extend(p["labels"] for p in paths[1:])
            if len(samples) == 3:
                break
        samples.extend(extra[:3-len(samples)])
        if count and not samples:
            for mid in reversed(path.children):
                if mid == path.root.pk:
                    continue
                items = scopes[mid].prefetch_related("values__field")[:3]
                samples = [p["labels"] for p in path.samples(scopes, mid, items, readable)]
                if samples:
                    break
        return ok({"linked": count, "unlinked": path.root.instances.count() - count,
                   "samples": samples})

    @action(detail=True, methods=["get"])
    def nodes(self, request, pk=None):
        return self.browse(request, pk)

    @action(detail=True, methods=["get"])
    def rows(self, request, pk=None):
        return self.browse(request, pk)

    @action(detail=True, methods=["get"])
    def search(self, request, pk=None):
        return self.browse(request, pk)

    def search_nodes(self, request, path):
        keyword = request.query_params.get("keyword", "").strip()
        if not keyword or len(keyword) > 100:
            return fail("请输入 1 至 100 个字符")
        scopes = path.ranges()
        readable = {k: permissions.readable_field_ids(request.user, m)
                    for k, m in path.models.items()}
        matches = []
        for mid, qs in scopes.items():
            fields = [f.pk for f in readable[mid] if f.field_type != "password" and (
                f.code == "name" or f.pk == path.models[mid].display_field_id or f.unique_in_model
            )]
            values = InstanceValue.objects.filter(
                field_id__in=fields, value_char__icontains=keyword
            ).values("instance_id")
            match = Q(pk__in=values)
            if keyword.isdecimal() and int(keyword) < 2**63:
                match |= Q(pk=int(keyword))
            items = qs.filter(match).prefetch_related("values__field")[:30-len(matches)]
            matches.extend(path.samples(scopes, mid, items, readable))
            if len(matches) >= 30:
                break
        return ok(matches)

    def browse(self, request, pk):
        scope = ScopeInput(data=request.query_params)
        scope.is_valid(raise_exception=True)
        ids = scope.validated_data["path"]
        tree = get_object_or_404(TREES, pk=pk, status=ServiceTree.Status.PUBLISHED)
        path = TreePath(tree.root, list(tree.steps.all()))
        if not path.visible(permissions.subscribed_model_ids(request.user)):
            raise PermissionDenied("请先订阅路径中的所有模型")
        mid = path.resolve(ids)
        if tree.version != scope.validated_data["version"] or mid is False:
            return fail("服务树或关联已变化，请刷新", 409)
        if self.action == "search":
            return self.search_nodes(request, path)
        direct = path.children.get(mid, []) if mid else [path.root.pk]
        if self.action == "nodes":
            try:
                page = max(1, min(int(request.query_params.get("page", 1)), 10**9))
            except ValueError:
                return fail("页码格式错误")
            skip, total, items = (page-1)*50, 0, []
            for child in direct:
                qs = (path.with_children(child, path.descendants(child, [ids[-1]]))
                      if ids else path.roots())
                count = qs.count()
                total += count
                if skip >= count or len(items) >= 50:
                    skip = max(0, skip-count)
                    continue
                readable = permissions.readable_field_ids(request.user, path.models[child])
                batch = qs.prefetch_related("values__field")[skip:skip+50-len(items)]
                items.extend({
                    "id": obj.pk, "model": child,
                    "name": obj.readable_name(readable, prefer_name=True),
                    "expandable": getattr(obj, "expandable", False),
                } for obj in batch)
                skip = 0
            return ok({"total": total, "list": items})

        scopes = path.ranges(mid, ids[-1]) if ids else {path.root.pk: path.roots()}
        totals = [{"model": k, "count": qs.count()} for k, qs in scopes.items() if k != mid]
        available = [t["model"] for t in totals if t["count"]]
        missing = ""
        if mid and not available:
            target = mid
            missing = "、".join(path.models[k].name for k in direct)
        else:
            target = scope.validated_data.get("target") or (available or direct)[0]
            if target not in scopes or target == mid:
                return fail("所选模型不属于当前分支")
        model = path.models[target]
        readable = permissions.readable_field_ids(request.user, model)
        return self.instance_page(
            request, model, scopes[target].prefetch_related("values__field"), readable,
            model_id=target, missing=missing, totals=totals, fields=[f.pk for f in readable]
        )
