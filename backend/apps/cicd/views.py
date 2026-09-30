from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from .models import (
    AppConfig,
    AppDeployConfig,
    AppEnvVar,
    BuildNode,
    BuildRegion,
    BuildRuntime,
    CmdbResourceMapping,
    GitConfig,
    JenkinsAgent,
    JenkinsCloud,
    JenkinsInstance,
    JenkinsJobTemplate,
    JenkinsPodTemplate,
    Pipeline,
    PipelineTemplate,
)
from .serializers import (
    AppConfigDetailSerializer,
    AppConfigSerializer,
    AppDeployConfigSerializer,
    AppEnvVarSerializer,
    BuildNodeSerializer,
    BuildRegionSerializer,
    BuildRuntimeSerializer,
    CmdbResourceMappingSerializer,
    GitConfigSerializer,
    JenkinsAgentSerializer,
    JenkinsCloudSerializer,
    JenkinsInstanceSerializer,
    JenkinsJobTemplateSerializer,
    JenkinsPodTemplateSerializer,
    PipelineSerializer,
    PipelineTemplateSerializer,
)
from .services import build_run_context


def ok(data, message="success", status_code=200):
    return Response({"code": 0, "message": message, "data": data}, status=status_code)


def fail(message, status_code=400, data=None):
    return Response({"code": status_code, "message": message, "data": data},
                    status=status_code)


def validate_graph(graph):
    """编排图基础校验：必须是 {nodes: [], edges: []} 结构。"""
    if not isinstance(graph, dict):
        return False
    return isinstance(graph.get("nodes", []), list) and isinstance(
        graph.get("edges", []), list
    )


class GraphValidateMixin:
    def create(self, request, *args, **kwargs):
        if "graph" in request.data and not validate_graph(request.data["graph"]):
            return fail("graph 结构非法，应为 {nodes: [], edges: []}")
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if "graph" in request.data and not validate_graph(request.data["graph"]):
            return fail("graph 结构非法，应为 {nodes: [], edges: []}")
        return super().update(request, *args, **kwargs)


class PipelineViewSet(GraphValidateMixin, viewsets.ModelViewSet):
    queryset = Pipeline.objects.all()
    serializer_class = PipelineSerializer
    pagination_class = None

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"], url_path="resolve-context")
    def resolve_context(self, request, pk=None):
        """解析执行上下文：{values: {NAME: value}} → 含 CMDB 实例解析的上下文。

        执行引擎触发与前端参数调试共用此入口。
        """
        pipeline = self.get_object()
        values = request.data.get("values") or {}
        if not isinstance(values, dict):
            return fail("values 应为对象 {NAME: value}")
        ctx, errors = build_run_context(pipeline, values)
        if errors:
            return fail("参数校验失败", data={"errors": errors, "context": ctx})
        return ok(ctx)

    @action(detail=True, methods=["post"], url_path="save-as-template")
    def save_as_template(self, request, pk=None):
        """把当前流水线编排保存为应用模板：{name, category?, description?}。"""
        pipeline = self.get_object()
        name = (request.data.get("name") or "").strip() or pipeline.name
        tpl = PipelineTemplate.objects.create(
            name=name,
            category=request.data.get("category", ""),
            description=request.data.get("description") or pipeline.description,
            graph=pipeline.graph,
        )
        return ok(PipelineTemplateSerializer(tpl).data, "已保存为模板",
                  status.HTTP_201_CREATED)


class PipelineTemplateViewSet(GraphValidateMixin, viewsets.ModelViewSet):
    queryset = PipelineTemplate.objects.all()
    serializer_class = PipelineTemplateSerializer
    pagination_class = None

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def destroy(self, request, *args, **kwargs):
        if self.get_object().is_builtin:
            return fail("内置模板不允许删除", status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=["post"], url_path="apply")
    def apply(self, request, pk=None):
        """用模板创建流水线：{name?}。"""
        tpl = self.get_object()
        name = (request.data.get("name") or "").strip() or f"{tpl.name}-副本"
        pipeline = Pipeline.objects.create(
            name=name,
            description=tpl.description,
            graph=tpl.graph,
            created_by=request.user,
        )
        return ok(PipelineSerializer(pipeline).data, "已创建流水线",
                  status.HTTP_201_CREATED)


class AppConfigViewSet(viewsets.ModelViewSet):
    queryset = AppConfig.objects.select_related("template", "created_by")
    serializer_class = AppConfigSerializer
    search_fields = ["name", "project", "system", "git_url"]
    filterset_fields = ["release_type", "dev_language", "dev_stage",
                        "is_offline"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "detail_config"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["get"], url_path="detail-config")
    def detail_config(self, request, pk=None):
        """聚合详情：基础信息 + 全部区域×环境部署配置 + 环境变量。"""
        app = self.get_object()
        data = AppConfigDetailSerializer(app).data
        return ok(data)


class AppDeployConfigViewSet(viewsets.ModelViewSet):
    queryset = AppDeployConfig.objects.all()
    serializer_class = AppDeployConfigSerializer
    pagination_class = None
    filterset_fields = ["app", "origin", "env"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]


class AppEnvVarViewSet(viewsets.ModelViewSet):
    queryset = AppEnvVar.objects.all()
    serializer_class = AppEnvVarSerializer
    pagination_class = None
    filterset_fields = ["app", "origin", "env"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]


class BuildRegionViewSet(viewsets.ModelViewSet):
    queryset = BuildRegion.objects.all()
    serializer_class = BuildRegionSerializer
    search_fields = ["name", "code"]
    filterset_fields = ["is_active"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class JenkinsInstanceViewSet(viewsets.ModelViewSet):
    queryset = JenkinsInstance.objects.all()
    serializer_class = JenkinsInstanceSerializer
    search_fields = ["name", "base_url"]
    filterset_fields = ["is_active", "is_default"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"], url_path="test-connection")
    def test_connection(self, request, pk=None):
        """测试连通性：返回 Jenkins 版本号。"""
        from .jenkins import JenkinsClient, JenkinsError

        try:
            version = JenkinsClient(self.get_object()).test_connection()
        except JenkinsError as e:
            return fail(str(e))
        return ok({"version": version}, f"连接成功，Jenkins 版本 {version}")


class JenkinsSyncViewSetMixin:
    """可同步到 Jenkins 的配置 ViewSet：写操作限管理员 + sync 动作。"""

    sync_method = ""  # JenkinsClient 上的同步方法名

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def sync(self, request, pk=None):
        """同步到 Jenkins：成功/失败均落库 sync_status 等字段。"""
        from django.utils import timezone

        from .jenkins import JenkinsClient, JenkinsError

        obj = self.get_object()
        try:
            message = getattr(JenkinsClient(obj.instance),
                              self.sync_method)(obj)
        except JenkinsError as e:
            obj.sync_status = "failed"
            obj.sync_message = str(e)
            obj.synced_at = timezone.now()
            obj.save(update_fields=["sync_status", "sync_message",
                                    "synced_at", "updated_at"])
            return fail(f"同步失败：{e}", data=self.get_serializer(obj).data)
        obj.sync_status = "success"
        obj.sync_message = message
        obj.synced_at = timezone.now()
        obj.save(update_fields=["sync_status", "sync_message", "synced_at",
                                "updated_at"])
        return ok(self.get_serializer(obj).data, message)


class JenkinsCloudViewSet(JenkinsSyncViewSetMixin, viewsets.ModelViewSet):
    queryset = JenkinsCloud.objects.select_related("instance", "created_by")
    serializer_class = JenkinsCloudSerializer
    search_fields = ["name", "namespace"]
    filterset_fields = ["instance", "is_active", "sync_status"]
    sync_method = "sync_kubernetes_cloud"


class JenkinsAgentViewSet(JenkinsSyncViewSetMixin, viewsets.ModelViewSet):
    queryset = JenkinsAgent.objects.select_related("instance", "created_by")
    serializer_class = JenkinsAgentSerializer
    search_fields = ["name", "labels"]
    filterset_fields = ["instance", "mode", "is_active", "sync_status"]
    sync_method = "sync_node"


class JenkinsJobTemplateViewSet(JenkinsSyncViewSetMixin,
                                viewsets.ModelViewSet):
    queryset = JenkinsJobTemplate.objects.select_related("instance",
                                                         "created_by")
    serializer_class = JenkinsJobTemplateSerializer
    search_fields = ["name", "job_name"]
    filterset_fields = ["instance", "is_active", "sync_status"]
    sync_method = "sync_job"


class JenkinsPodTemplateViewSet(viewsets.ModelViewSet):
    """公共 Pod 模板：按构建环境渲染后批量 upsert 到 Jenkins Cloud。"""

    queryset = JenkinsPodTemplate.objects.select_related(
        "cloud", "cloud__instance", "created_by")
    serializer_class = JenkinsPodTemplateSerializer
    search_fields = ["name"]
    filterset_fields = ["cloud", "is_active", "sync_status"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def sync(self, request, pk=None):
        """渲染所有匹配的构建环境并逐个 upsert，逐条记录结果。"""
        from django.utils import timezone

        from .jenkins import JenkinsClient, JenkinsError, render_pod_template

        obj = self.get_object()
        runtimes = BuildRuntime.objects.filter(
            is_active=True).exclude(image="")
        if obj.categories:
            runtimes = runtimes.filter(category__in=obj.categories)

        def finish(status, message, results):
            obj.sync_status = status
            obj.sync_message = message
            obj.last_results = results
            obj.synced_at = timezone.now()
            obj.save(update_fields=["sync_status", "sync_message",
                                    "last_results", "synced_at",
                                    "updated_at"])
            data = self.get_serializer(obj).data
            if status == "failed":
                return fail(f"同步失败：{message}", data=data)
            return ok(data, message)

        if not runtimes.exists():
            return finish("failed", "没有可同步的构建环境（需启用且已配置构建镜像）",
                          [])
        client = JenkinsClient(obj.cloud.instance)
        try:
            if not client.has_plugin("kubernetes"):
                raise JenkinsError(
                    "Jenkins 未安装 kubernetes 插件，无法同步 Pod 模板")
        except JenkinsError as e:
            return finish("failed", str(e), [])

        results = []
        for runtime in runtimes:
            try:
                payload = render_pod_template(obj, runtime)
                message = client.sync_pod_template(obj.cloud.name, payload)
                results.append({"runtime": runtime.name,
                                "template": payload["name"],
                                "status": "success", "message": message})
            except JenkinsError as e:
                results.append({"runtime": runtime.name,
                                "template": runtime.name,
                                "status": "failed", "message": str(e)})
        failed = [r for r in results if r["status"] == "failed"]
        if failed:
            summary = (f"共 {len(results)} 个构建环境，"
                       f"失败 {len(failed)} 个："
                       f"{failed[0]['runtime']}（{failed[0]['message']}）")
            return finish("failed", summary, results)
        return finish("success",
                      f"已同步 {len(results)} 个 Pod 模板", results)


class GitConfigViewSet(viewsets.ModelViewSet):
    queryset = GitConfig.objects.all()
    serializer_class = GitConfigSerializer
    search_fields = ["name", "base_url"]
    filterset_fields = ["provider", "auth_type", "is_active", "is_default"]

    def get_permissions(self):
        from rest_framework.permissions import AllowAny

        if self.action == "callback":
            return [AllowAny()]
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"], url_path="callback",
            authentication_classes=[])
    def callback(self, request, pk=None):
        """Git Webhook 回调入口：校验密钥并返回收到的事件类型。

        外部系统直接回调，无需登录；密钥放在请求头：
        GitLab/Gitee 为 X-Gitlab-Token，GitHub 为 X-Hub-Signature-256。
        """
        config = self.get_object()
        if not config.is_active or not config.webhook_enabled:
            return fail("该 Git 配置未启用回调", status.HTTP_403_FORBIDDEN)
        if config.webhook_secret:
            token = request.headers.get("X-Gitlab-Token", "")
            signature = request.headers.get("X-Hub-Signature-256", "")
            if token != config.webhook_secret and not (
                    signature and self._valid_github_signature(
                        request, config.webhook_secret, signature)):
                return fail("回调密钥校验失败", status.HTTP_403_FORBIDDEN)
        event = request.headers.get("X-Gitlab-Event") \
            or request.headers.get("X-GitHub-Event") or ""
        return ok({"event": event, "received": True})

    @staticmethod
    def _valid_github_signature(request, secret, signature):
        import hashlib
        import hmac

        digest = hmac.new(secret.encode(), request.body,
                          hashlib.sha256).hexdigest()
        return hmac.compare_digest(f"sha256={digest}", signature)


class BuildNodeViewSet(viewsets.ModelViewSet):
    queryset = BuildNode.objects.select_related("region", "created_by")
    serializer_class = BuildNodeSerializer
    search_fields = ["name", "host", "ssh_user"]
    filterset_fields = ["region", "auth_type", "is_active"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class BuildRuntimeViewSet(viewsets.ModelViewSet):
    queryset = BuildRuntime.objects.all()
    serializer_class = BuildRuntimeSerializer
    search_fields = ["name", "version", "image"]
    filterset_fields = ["category", "is_active", "is_default"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


def resolve_resource_model(key):
    """解析资源类型对应的 (model, value_field)。

    优先取 CmdbResourceMapping 配置；未配置时回退为编码 == key 的模型。
    标识字段缺省取模型的唯一字段（优先 name 之外的标识类字段），
    其次展示字段，最后 name 字段。解析失败返回 (None, None)。
    """
    from apps.cmdb.models import AssetModel

    mapping = CmdbResourceMapping.objects.filter(key=key).select_related(
        "model", "value_field").first()
    model = mapping.model if mapping else None
    if model is None:
        model = AssetModel.objects.filter(code=key).first()
    if model is None:
        return None, None
    value_field = mapping.value_field if mapping else None
    if value_field is None or value_field.model_id != model.id:
        fields = model.fields.filter(is_active=True)
        unique = fields.filter(unique_in_model=True)
        value_field = (
            unique.exclude(code="name").first()
            or unique.first()
            or (model.display_field if model.display_field_id else None)
            or fields.filter(code="name").first()
        )
    return model, value_field


class CmdbResourceMappingViewSet(viewsets.GenericViewSet,
                                 viewsets.mixins.ListModelMixin,
                                 viewsets.mixins.UpdateModelMixin):
    """资源类型 -> CMDB 模型映射。list 恒返回全部资源类型行（含未配置）。"""

    queryset = CmdbResourceMapping.objects.select_related(
        "model", "value_field")
    serializer_class = CmdbResourceMappingSerializer
    pagination_class = None
    lookup_field = "key"
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        if self.action in ("list", "options"):
            return super().get_permissions()
        return [IsAdminUser()]

    def get_object(self):
        obj, _ = CmdbResourceMapping.objects.get_or_create(
            key=self.kwargs[self.lookup_field])
        return obj

    def list(self, request, *args, **kwargs):
        rows = {m.key: m for m in self.get_queryset()}
        data = []
        for key, _label in CmdbResourceMapping.KEY_CHOICES:
            obj = rows.get(key) or CmdbResourceMapping(key=key)
            data.append(self.get_serializer(obj).data)
        return ok(data)

    @action(detail=True, methods=["get"])
    def options(self, request, key=None):
        """资源实例选项：[{id, value, label}]，value 为标识字段值。"""
        model, value_field = resolve_resource_model(key)
        if model is None or value_field is None:
            return fail(f"资源类型 {key} 未配置映射且无可兜底模型，"
                        "请先在资源映射页配置")
        search = (request.query_params.get("search") or "").strip()
        qs = model.instances.prefetch_related("values__field").order_by("-id")
        if search:
            from apps.cmdb.models import InstanceValue
            ids = InstanceValue.objects.filter(
                field__model=model, field__code__in=[value_field.code, "name"],
                value_char__icontains=search,
            ).values("instance_id")
            qs = qs.filter(id__in=ids)
        data = []
        for inst in qs[:50]:
            values = {v.field_id: v.value for v in inst.values.all()}
            value = values.get(value_field.id)
            if value is None or value == "":
                continue
            data.append({
                "id": inst.id,
                "value": str(value),
                "label": inst.display_name,
            })
        return ok(data)
