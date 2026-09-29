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
    JenkinsInstance,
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
    JenkinsInstanceSerializer,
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
