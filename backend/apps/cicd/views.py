from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from .models import (
    AppConfig,
    AppContainerTemplate,
    AppDeployConfig,
    AppEnvVar,
    AppResourceTemplate,
    AppTemplate,
    BuildBaseImage,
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
    PipelineAtomicNode,
    PipelineTemplate,
)
from .serializers import (
    AppConfigDetailSerializer,
    AppConfigSerializer,
    AppContainerTemplateSerializer,
    AppDeployConfigSerializer,
    AppEnvVarSerializer,
    AppResourceTemplateSerializer,
    AppTemplateSerializer,
    BuildBaseImageSerializer,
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
    PipelineAtomicNodeSerializer,
    PipelineSerializer,
    PipelineTemplateSerializer,
)
from .services import (
    TemplateRenderError,
    build_run_context,
    build_template_context,
    find_instance_by_value,
    render_app_template,
    render_kube_manifest,
    resolve_resource_model,
)


def template_param_defaults(template):
    """模板参数定义的默认值字典（跳过 None 默认值）。

    空字符串默认值保留：已声明参数始终进入渲染上下文，避免配置里
    残留未渲染的 ${VAR} 字面量。
    """
    return {
        v["name"]: v["default"]
        for v in template.variables or []
        if v.get("name") and v.get("default") is not None
    }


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
    queryset = Pipeline.objects.select_related(
        "jenkins_instance", "created_by")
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


class PipelineAtomicNodeViewSet(viewsets.ModelViewSet):
    """原子节点类型维护：列表所有人可读，写操作限管理员。"""
    queryset = PipelineAtomicNode.objects.select_related("created_by")
    serializer_class = PipelineAtomicNodeSerializer
    pagination_class = None
    search_fields = ["code", "name"]
    filterset_fields = ["is_active"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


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


class AppTemplateViewSet(viewsets.ModelViewSet):
    queryset = AppTemplate.objects.select_related("created_by")
    serializer_class = AppTemplateSerializer
    pagination_class = None
    search_fields = ["name", "description"]
    filterset_fields = ["dev_language", "is_builtin"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "kube_resource_defaults"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        if self.get_object().is_builtin:
            return fail("内置模板不允许删除", status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    @action(detail=False, methods=["get"], url_path="kube-resource-defaults")
    def kube_resource_defaults(self, request):
        """6 种资源的有效默认模板 {kind: 模板文本}，供前端查看、复制修改。

        平台级自定义（AppResourceTemplate）优先于内置默认模板。
        """
        from .default_manifests import DEFAULT_MANIFESTS, RESOURCE_KIND_ORDER
        overrides = dict(
            AppResourceTemplate.objects.values_list("kind", "template"))
        return ok({kind: overrides.get(kind) or DEFAULT_MANIFESTS[kind]
                   for kind in RESOURCE_KIND_ORDER})

    @action(detail=True, methods=["post"], url_path="preview")
    def preview(self, request, pk=None):
        """渲染调试：{release_type, params?, context?} → 渲染后的配置。

        server 型直接返回渲染后的配置 dict；kube 型返回
        {config: {…标量…}, manifest_yaml, documents}。
        """
        tpl = self.get_object()
        release_type = request.data.get("release_type") or "server"
        if release_type not in ("server", "kube"):
            return fail("release_type 应为 server 或 kube")
        params = request.data.get("params") or {}
        extra = request.data.get("context") or {}
        if not isinstance(params, dict) or not isinstance(extra, dict):
            return fail("params / context 应为对象 {NAME: value}")
        ctx = {**template_param_defaults(tpl), **extra, **params}
        try:
            rendered = render_app_template(tpl, release_type, ctx)
            if release_type == "kube":
                result = render_kube_manifest(
                    tpl.kube_config or {}, rendered, ctx)
                return ok({
                    "config": rendered,
                    "manifest_yaml": result["manifest_yaml"],
                    "documents": result["documents"],
                })
            return ok(rendered)
        except TemplateRenderError as e:
            return fail(f"模板渲染失败: {e}")


class AppContainerTemplateViewSet(viewsets.ModelViewSet):
    """容器模板：附加容器（init/sidecar）的可复用容器 spec 库。"""

    queryset = AppContainerTemplate.objects.select_related("created_by")
    serializer_class = AppContainerTemplateSerializer
    pagination_class = None
    search_fields = ["name", "description"]
    filterset_fields = ["category", "is_builtin"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def destroy(self, request, *args, **kwargs):
        if self.get_object().is_builtin:
            return fail("内置容器模板不允许删除", status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)


class AppResourceTemplateViewSet(viewsets.ModelViewSet):
    """资源模板：6 种 K8s 资源的平台级默认模板维护（按 kind 寻址）。

    list 返回全部 6 种资源的有效模板：有平台级自定义（is_custom）用
    自定义内容，否则为内置默认模板；PUT/PATCH /{kind}/ 保存自定义；
    DELETE /{kind}/ 恢复内置默认。渲染优先级：应用模板自定义 >
    平台级模板 > 内置默认模板。
    """

    queryset = AppResourceTemplate.objects.select_related("updated_by")
    serializer_class = AppResourceTemplateSerializer
    pagination_class = None
    lookup_field = "kind"

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def list(self, request, *args, **kwargs):
        from .default_manifests import DEFAULT_MANIFESTS, RESOURCE_KIND_ORDER
        labels = dict(AppResourceTemplate.KIND_CHOICES)
        objs = {o.kind: o for o in self.get_queryset()}
        data = []
        for kind in RESOURCE_KIND_ORDER:
            obj = objs.get(kind)
            item = (AppResourceTemplateSerializer(obj).data if obj else {
                "id": None, "kind": kind, "kind_label": labels[kind],
                "updated_by": None, "updated_by_name": None,
                "created_at": None, "updated_at": None,
            })
            item["template"] = obj.template if obj else DEFAULT_MANIFESTS[kind]
            item["is_custom"] = obj is not None
            data.append(item)
        return Response(data)

    def update(self, request, *args, **kwargs):
        return self._save_override(request)

    def partial_update(self, request, *args, **kwargs):
        return self._save_override(request)

    def _save_override(self, request):
        """按 kind 创建或更新平台级自定义模板。"""
        from .default_manifests import RESOURCE_KIND_ORDER
        kind = self.kwargs[self.lookup_field]
        if kind not in RESOURCE_KIND_ORDER:
            return fail(f"未知资源类型: {kind}", status.HTTP_404_NOT_FOUND)
        serializer = AppResourceTemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        obj, _ = AppResourceTemplate.objects.update_or_create(
            kind=kind,
            defaults={
                "template": serializer.validated_data["template"],
                "updated_by": request.user,
            },
        )
        data = AppResourceTemplateSerializer(obj).data
        data["is_custom"] = True
        return ok(data)

    def destroy(self, request, *args, **kwargs):
        """删除平台级自定义，恢复内置默认模板（幂等）。"""
        self.get_queryset().filter(kind=kwargs[self.lookup_field]).delete()
        return ok(None)


class AppConfigViewSet(viewsets.ModelViewSet):
    queryset = AppConfig.objects.select_related(
        "pipeline", "pipeline__jenkins_instance", "created_by")
    serializer_class = AppConfigSerializer
    search_fields = ["name", "project", "system", "git_url"]
    filterset_fields = ["release_type", "dev_language", "dev_stage",
                        "is_offline"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "detail_config", "servers"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        from .services import sync_app_jenkins_job

        app = serializer.save(created_by=self.request.user)
        sync_app_jenkins_job(app)

    def perform_update(self, serializer):
        from .services import sync_app_jenkins_job

        old_name = self.get_object().name
        app = serializer.save()
        sync_app_jenkins_job(app, old_name=old_name)

    @action(detail=True, methods=["post"], url_path="sync-jenkins")
    def sync_jenkins(self, request, pk=None):
        """手动重新同步 Jenkins Job（同步失败时重试用）。"""
        from .services import sync_app_jenkins_job

        app = self.get_object()
        succeeded, message = sync_app_jenkins_job(app)
        data = self.get_serializer(app).data
        if not app.pipeline_id or not app.pipeline.jenkins_instance_id:
            return fail("关联流水线未选择 Jenkins 接入平台，未同步", data=data)
        if not succeeded:
            return fail(f"同步失败：{message}", data=data)
        return ok(data, message)

    @action(detail=True, methods=["get"], url_path="detail-config")
    def detail_config(self, request, pk=None):
        """聚合详情：基础信息 + 全部区域×环境部署配置 + 环境变量。"""
        app = self.get_object()
        data = AppConfigDetailSerializer(app).data
        return ok(data)

    @action(detail=True, methods=["get"])
    def servers(self, request, pk=None):
        """按 CMDB 系统关联推导的主机分组表格数据（server 型配置用）。"""
        from .services import resolve_system_server_groups
        app = self.get_object()
        return ok(resolve_system_server_groups(app.system))

    @action(detail=True, methods=["post"], url_path="apply-template")
    def apply_template(self, request, pk=None):
        """从模板创建/重新渲染指定 (origin, env) 的部署配置。

        入参 {template_id, origin, env, params?, preview?, overwrite?}：
        模板需与应用开发语言一致，且适用区域/环境（空=不限）匹配；
        preview=true 只返回渲染结果不落库（kube 含 manifest_docs/
        documents，server 为 config）。该区域环境已有发布配置时报错，
        除非 overwrite=true（按模板重新渲染，deploy_targets 保留）。
        """
        app = self.get_object()
        tpl = AppTemplate.objects.filter(
            pk=request.data.get("template_id")).first()
        if tpl is None:
            return fail("应用模板不存在或未选择")
        if tpl.dev_language != app.dev_language:
            return fail(f"模板「{tpl.name}」适用语言为 {tpl.dev_language}，"
                        f"与开发语言不一致")
        origin = (request.data.get("origin") or "").strip()
        env = (request.data.get("env") or "").strip()
        if not origin or not env:
            return fail("origin 与 env 必填")
        if tpl.origin and origin != tpl.origin:
            return fail(f"模板「{tpl.name}」不适用于区域 {origin}")
        if tpl.env and env != tpl.env:
            return fail(f"模板「{tpl.name}」不适用于环境 {env}")
        params = request.data.get("params") or {}
        if not isinstance(params, dict):
            return fail("params 应为对象 {NAME: value}")
        merged = {**template_param_defaults(tpl), **params}
        ctx = build_template_context(app, origin, env, merged)
        try:
            rendered = render_app_template(tpl, app.release_type, ctx)
            manifest = None
            if app.release_type == "kube":
                env_vars = {
                    v.env_key: v.env_value
                    for v in AppEnvVar.objects.filter(
                        app=app, origin=origin, env=env, var_type="text")
                }
                manifest = render_kube_manifest(
                    tpl.kube_config or {}, rendered, ctx, env_vars)
        except TemplateRenderError as e:
            return fail(f"模板渲染失败: {e}")
        if request.data.get("preview"):
            data = {"config": rendered}
            if manifest is not None:
                data["manifest_docs"] = manifest["docs"]
                data["documents"] = manifest["documents"]
            return ok(data)
        config = AppDeployConfig.objects.filter(
            app=app, origin=origin, env=env).first()
        if config is not None and not request.data.get("overwrite"):
            return fail(f"区域 {origin} 环境 {env} 已存在发布配置，"
                        f"不能覆盖；如需按模板重建，请先删除原配置")
        if config is None:
            config = AppDeployConfig(app=app, origin=origin, env=env)
        for key, value in rendered.items():
            if key == "deploy_targets" or not hasattr(config, key):
                continue
            setattr(config, key, value)
        if manifest is not None:
            config.manifest_docs = manifest["docs"]
        config.save()
        return ok(AppDeployConfigSerializer(config).data, "已按模板渲染")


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
        "cloud", "cloud__instance", "cloud__build_region", "created_by")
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


class BuildBaseImageViewSet(viewsets.ModelViewSet):
    queryset = BuildBaseImage.objects.all()
    serializer_class = BuildBaseImageSerializer
    search_fields = ["name", "image"]
    filterset_fields = ["category", "is_active"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class CmdbResourceMappingViewSet(viewsets.GenericViewSet,
                                 viewsets.mixins.ListModelMixin,
                                 viewsets.mixins.UpdateModelMixin):
    """资源类型 -> CMDB 模型映射。list 恒返回全部资源类型行（含未配置）。"""

    queryset = CmdbResourceMapping.objects.select_related(
        "model", "value_field", "name_field")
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
        """资源实例选项：[{id, value, label}]。

        value 为标识字段值（存库用），label 为名称字段值（展示用，
        缺省回退实例展示名）。
        可选参数 parent_key/parent_value：只返回与指定父资源实例
        （如项目）存在 CMDB 双向关联的实例（如系统）。
        """
        model, value_field, name_field = resolve_resource_model(key)
        if model is None or value_field is None:
            return fail(f"资源类型 {key} 未配置映射且无可兜底模型，"
                        "请先在资源映射页配置")
        search = (request.query_params.get("search") or "").strip()
        qs = model.instances.prefetch_related("values__field").order_by("-id")
        if search:
            from apps.cmdb.models import InstanceValue
            codes = {value_field.code, "name"}
            if name_field is not None:
                codes.add(name_field.code)
            ids = InstanceValue.objects.filter(
                field__model=model, field__code__in=list(codes),
                value_char__icontains=search,
            ).values("instance_id")
            qs = qs.filter(id__in=ids)
        parent_key = (request.query_params.get("parent_key") or "").strip()
        parent_value = (request.query_params.get("parent_value") or ""
                        ).strip()
        if parent_key and parent_value:
            qs = qs.filter(id__in=self._related_instance_ids(
                model, parent_key, parent_value))
        data = []
        for inst in qs[:50]:
            values = {v.field_id: v.value for v in inst.values.all()}
            value = values.get(value_field.id)
            if value is None or value == "":
                continue
            label = None
            if name_field is not None:
                label = values.get(name_field.id)
            if label is None or label == "":
                label = inst.display_name
            data.append({
                "id": inst.id,
                "value": str(value),
                "label": str(label),
            })
        return ok(data)

    @staticmethod
    def _related_instance_ids(model, parent_key, parent_value):
        """与父资源实例存在双向关联的本模型实例 id 列表。"""
        from django.db.models import Q

        from apps.cmdb.models import InstanceRelation

        p_model, p_value_field, _ = resolve_resource_model(parent_key)
        if p_model is None or p_value_field is None:
            return []
        parent_id = find_instance_by_value(p_model, p_value_field,
                                           parent_value)
        if parent_id is None:
            return []
        rels = InstanceRelation.objects.filter(
            Q(source_id=parent_id, target__model=model)
            | Q(target_id=parent_id, source__model=model))
        ids = []
        for rel in rels:
            ids.append(rel.target_id if rel.source_id == parent_id
                       else rel.source_id)
        return ids
