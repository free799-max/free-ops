import json
import re

import django_filters

from django.db.models import Count, Q
from django.shortcuts import get_object_or_404

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from config.pagination import StandardPagination

from . import provision_history
from .permissions import IsAdminOrProjectMember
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
    ObjectStorage,
    Pipeline,
    PipelineAtomicNode,
    ReleasePlan,
    ReleaseRecord,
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
    ObjectStorageManageSerializer,
    ObjectStorageSerializer,
    PipelineAtomicNodeSerializer,
    PipelineSerializer,
    ProvisionRecordDetailSerializer,
    ProvisionRecordSerializer,
    ReleasePlanSerializer,
    ReleaseRecordSerializer,
    normalize_deploy_hosts,
)
from .services import (
    GitRefError,
    TemplateRenderError,
    TriggerValueError,
    build_run_context,
    build_template_context,
    build_trigger_values,
    find_instance_by_value,
    list_git_refs,
    nodes_for_action,
    render_app_template,
    render_kube_manifest,
    resolve_image_registry_url,
    resolve_resource_model,
)
from .services import RELEASE_ACTION_LABELS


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
    """编排图基础校验：{nodes: [], edges: []} 结构，节点 actions 取值合法。"""
    if not isinstance(graph, dict):
        return False
    nodes, edges = graph.get("nodes", []), graph.get("edges", [])
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return False
    from .services import RELEASE_ACTIONS

    for node in nodes:
        if not isinstance(node, dict):
            return False
        actions = (node.get("data") or {}).get("actions")
        if actions is None:
            continue
        if not isinstance(actions, list) or any(
                a not in RELEASE_ACTIONS for a in actions):
            return False
    return True


def trigger_release_action(plan, act, user, *, tag_branch=None,
                           deploy_hosts=None):
    """按发布计划触发一次 Jenkins 构建并落发布记录。

    act 为 build（打包）/ release（发布）/ back（回退）；tag_branch 为本
    次动作选择的版本（缺省用发布计划的版本；生产环境固定用计划版本，
    自动创建内部计划的打包按所选版本构建）；deploy_hosts 为本次动作选定
    的机器，None 表示沿用计划选定的机器。返回 (record, error)：error 非空
    表示未触发（记录可能已按失败落库）。
    """
    from .jenkins import JenkinsClient, JenkinsError
    from .services import attach_step_hooks

    if act not in ("build", "release", "back"):
        return None, "action 仅支持 build（打包）/ release（发布）/ back（回退）"
    is_prod = plan.env == "prod"
    if act == "release" and is_prod and not plan.records.filter(
            action="build", status="success").exists():
        return None, "生产环境发布前需要先完成一次成功的打包"
    version = plan.tag_branch
    if act == "back":
        if not plan.records.filter(action="release",
                                   status="success").exists():
            return None, "回退前需要先完成一次成功的发布"
        version = (tag_branch or "").strip()
        if not version:
            return None, "回退必须选择要回退到的历史版本（tag_branch）"
        if version == plan.tag_branch:
            return None, "回退版本不能与当前版本相同"
    elif not is_prod or (plan.is_auto and act == "build"):
        # 非生产环境每次打包/发布可任选版本；内部计划的打包按所选版本构建
        version = (tag_branch or "").strip() or plan.tag_branch
    try:
        hosts = (plan.deploy_hosts or []) if deploy_hosts is None \
            else normalize_deploy_hosts(deploy_hosts)
    except ValidationError as e:
        detail = e.detail
        return None, (str(detail[0]) if isinstance(detail, list) and detail
                      else str(detail))
    app = plan.app
    # server 型发布/回退必须显式选定机器：空 = 一台都不部署，
    # 不允许再按「全部机器」兜底，防止误发
    if app.release_type == "server" and act in ("release", "back") \
            and not hosts:
        return None, "服务器发布必须选择要部署的机器"
    pipeline = plan.pipeline if plan.pipeline_id else app.pipeline
    if pipeline is None:
        return None, "发布计划未关联流水线，且应用配置也未关联流水线"
    instance = pipeline.jenkins_instance
    if instance is None:
        return None, f"流水线「{pipeline.name}」未选择 Jenkins 接入平台"
    if not instance.is_active:
        return None, f"Jenkins 接入平台「{instance.name}」未启用"
    template = pipeline.job_template
    if template is None:
        return None, f"流水线「{pipeline.name}」未关联 Job 模板，请先在流水线中配置"
    if not template.is_active:
        return None, f"Job 模板「{template.name}」未启用"
    # 按发布动作筛选本次应执行的节点（节点 actions 勾选的动作才执行，
    # 空 = 全跳过；未设置过的老节点 = 全执行），按连线拓扑排序后以
    # PIPELINE_NODES 参数传给 Jenkins，流水线脚本据此按序执行/跳过节点
    graph_nodes = (pipeline.graph or {}).get("nodes") or []
    exec_nodes = nodes_for_action(pipeline.graph, act) if graph_nodes else []
    if graph_nodes and not exec_nodes:
        return None, (f"流水线「{pipeline.name}」中没有"
                      f"「{RELEASE_ACTION_LABELS[act]}」动作可执行的节点，"
                      "请先在设计中检查节点的发布动作标记")
    # 先落发布记录：DEPLOY_ID（记录 ID）要作为触发参数传给 Jenkins，
    # 流水线脚本凭它回查本次发布的应用配置与发布计划
    record = ReleaseRecord.objects.create(
        plan=plan, action=act, tag_branch=version, deploy_hosts=hosts,
        status="pending", triggered_by=user)
    overrides = dict(plan.variables or {})
    overrides["RELEASE_ACTION"] = act
    overrides["DEPLOY_ID"] = str(record.id)
    if version:
        overrides["TAG_BRANCH"] = version
    # 本次动作选定机器以逗号拼接传入
    deploy_host_values = ",".join(
        str(h["value"]) for h in hosts
        if isinstance(h, dict) and str(h.get("value") or "").strip())
    if deploy_host_values:
        overrides["DEPLOY_HOSTS"] = deploy_host_values
    exec_nodes = attach_step_hooks(exec_nodes, app.step_hooks or [], overrides)
    try:
        params = build_trigger_values(template, app, plan.origin,
                                      plan.env, overrides)
    except TriggerValueError as e:
        record.status = "failed"
        record.message = str(e)
        record.save(update_fields=["status", "message"])
        return None, str(e)
    # RELEASE_ACTION / DEPLOY_ID / TAG_BRANCH 是发布语义的固定参数，
    # 无论模板是否声明都传递（Jenkins 会忽略 Job 未定义的参数）；
    # 同时保证 params 非空——参数化 Job 对空提交会报 400
    # "Nothing is submitted"
    params["RELEASE_ACTION"] = act
    params["DEPLOY_ID"] = str(record.id)
    if graph_nodes:
        params["PIPELINE_NODES"] = json.dumps(exec_nodes, ensure_ascii=False)
    if version:
        params["TAG_BRANCH"] = version
    if deploy_host_values:
        params["DEPLOY_HOSTS"] = deploy_host_values
    try:
        queue_url = JenkinsClient(instance).trigger_build(app.name, params)
    except JenkinsError as e:
        record.status = "failed"
        record.params = params
        record.message = str(e)
        record.save(update_fields=["status", "params", "message"])
        return None, f"触发构建失败：{e}"
    record.jenkins_queue_url = queue_url
    record.params = params
    record.save(update_fields=["jenkins_queue_url", "params"])
    if act in ("release", "back"):
        plan.status = "released"
        plan.save(update_fields=["status", "updated_at"])
    return record, None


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
        "jenkins_instance", "created_by").annotate(
            apps_count=Count("app_configs", distinct=True))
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


class AppTemplateViewSet(viewsets.ModelViewSet):
    queryset = AppTemplate.objects.select_related("created_by")
    serializer_class = AppTemplateSerializer
    pagination_class = None
    search_fields = ["name", "description"]
    filterset_fields = ["dev_language", "is_builtin"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "kube_resource_defaults",
                           "validate_template"):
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

    @action(detail=False, methods=["post"], url_path="validate-template")
    def validate_template(self, request):
        """Jinja 模板语法校验：{template} → {error: 错误信息或 None}。"""
        from .services import validate_jinja_source

        template = request.data.get("template")
        if not isinstance(template, str):
            return fail("template 应为字符串")
        return ok({"error": validate_jinja_source(template)})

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
        if self.action in ("list", "retrieve", "detail_config", "servers",
                           "git_refs", "pipeline_nodes"):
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

    @action(detail=True, methods=["get"], url_path="git-refs")
    def git_refs(self, request, pk=None):
        """列出应用 Git 仓库的分支与标签（发布表单「部署版本」下拉用）。"""
        app = self.get_object()
        try:
            return ok(list_git_refs(app.git_url))
        except GitRefError as e:
            return fail(str(e))

    @action(detail=True, methods=["get"], url_path="pipeline-nodes")
    def pipeline_nodes(self, request, pk=None):
        """关联流水线编排图的分层泳道视图（步骤钩子配置界面用）：
        nodes 带拓扑层级 level，edges 为两端都在节点集内的边；
        未关联流水线时返回空的 nodes/edges。"""
        from .services import pipeline_lane_view
        app = self.get_object()
        if not app.pipeline_id:
            return ok({"nodes": [], "edges": []})
        return ok(pipeline_lane_view(app.pipeline.graph))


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
    queryset = AppDeployConfig.objects.select_related("app")
    serializer_class = AppDeployConfigSerializer
    pagination_class = None
    filterset_fields = ["app", "origin", "env"]

    def get_permissions(self):
        if self.action in ("list", "retrieve", "provision_context"):
            return super().get_permissions()
        return [IsAdminUser()]

    @action(detail=True, methods=["get"], url_path="provision-context")
    def provision_context(self, request, pk=None):
        """初始化弹窗上下文：默认服务名/配置文件路径、目标主机或资源清单。"""
        from .provisioning import provision_context

        context = provision_context(self.get_object())
        context["can_view_history"] = request.user.is_staff
        return ok(context)

    @action(detail=True, methods=["get"], url_path="provision-history")
    def history(self, request, pk=None):
        """按部署配置和操作分页，不加载各条记录的日志正文。"""
        records = self.get_object().provision_records.defer("result", "build_log")
        operation = request.query_params.get("action")
        if operation:
            records = records.filter(action=operation)
        pager = StandardPagination()
        page = pager.paginate_queryset(records, request)
        return pager.get_paginated_response(ProvisionRecordSerializer(page, many=True).data)

    @action(detail=True, methods=["get"],
            url_path=r"provision-history/(?P<record_id>[0-9]+)")
    def history_detail(self, request, pk=None, record_id=None):
        entry = get_object_or_404(self.get_object().provision_records, pk=record_id)
        return ok(ProvisionRecordDetailSerializer(entry).data)

    @action(detail=True, methods=["post"])
    def provision(self, request, pk=None):
        """执行配置比对 / 配置回写 / 服务初始化。

        入参 {action, hosts?, docs?, service_name?, config_path?,
        tag_branch?, build_version?, build_record_id?}：
        action 为 config_compare / config_writeback / service_init；
        hosts 为 server 型勾选的主机 [{resource, value}]，缺省全部；
        docs 为 kube 型勾选的资源 [{kind, name}]，缺省全部；
        service_name / config_path 仅 server 型使用，缺省按 manage_type
        与 CMDB 系统名推导；tag_branch 仅 service_init 使用，必填且须为
        同 应用+区域+环境 下已构建成功的发布版本；build_version 为构建
        产物版本号（{分支或tag}_{commit 前八位}），kube 型下发前替换
        业务容器镜像 tag，缺省用 tag_branch。build_record_id 关联本次
        构建与初始化的执行历史。参数/凭证/目标解析失败返回
        400 与中文 message；单目标失败在 data.results 中逐项返回，
        不影响其余目标。
        """
        from .provisioning import ProvisionError, execute

        deploy_config = self.get_object()
        action_name = str(request.data.get("action") or "").strip()
        entry = None
        try:
            entry = provision_history.begin(
                deploy_config, request.user, action_name, request.data)
            data = execute(
                deploy_config,
                action_name,
                hosts=request.data.get("hosts"),
                docs=request.data.get("docs"),
                service_name=request.data.get("service_name"),
                config_path=request.data.get("config_path"),
                tag_branch=request.data.get("tag_branch"),
                build_version=request.data.get("build_version"),
            )
        except ProvisionError as exc:
            if entry:
                provision_history.finish(entry, error=str(exc))
            return fail(str(exc))
        except Exception:
            if entry:
                provision_history.finish(entry, error="执行异常，请检查后端服务日志")
            raise
        provision_history.finish(entry, data=data)
        data["record_id"] = entry.pk
        return ok(data, data.get("message") or "执行完成")

    @action(detail=True, methods=["post"])
    def build(self, request, pk=None):
        """服务初始化用：按所选版本触发打包，不要求预先创建发布计划。

        发布记录必须挂在发布计划下：同 应用+区域+环境 已有计划时复用
        （优先版本一致、正式计划），没有时自动创建一个内部计划（is_auto，
        按本次所选版本构建，不受生产环境发布单版本约束）。返回发布记录，
        前端据此拉取构建日志，成功后再执行服务初始化。
        """
        deploy_config = self.get_object()
        tag_branch = (request.data.get("tag_branch") or "").strip()
        if not tag_branch:
            return fail("请先选择要打包的版本（标签/分支）")
        plans = ReleasePlan.objects.filter(
            app=deploy_config.app, origin=deploy_config.origin,
            env=deploy_config.env)
        plan = (plans.filter(tag_branch=tag_branch)
                .order_by("is_auto", "-id").first()
                or plans.order_by("is_auto", "-id").first())
        if plan is None:
            plan = ReleasePlan.objects.create(
                name=(f"{deploy_config.app.name}-{deploy_config.env}"
                      "-初始化")[:128],
                app=deploy_config.app, origin=deploy_config.origin,
                env=deploy_config.env, tag_branch=tag_branch,
                pipeline=deploy_config.app.pipeline, is_auto=True,
                description="配置初始化打包自动创建")
        elif plan.is_auto and plan.tag_branch != tag_branch:
            plan.tag_branch = tag_branch
            plan.save(update_fields=["tag_branch", "updated_at"])
        entry = deploy_config.provision_records.create(
            action="service_init", operator=request.user.get_username(),
            version=str(request.data.get("build_version") or tag_branch)[:512],
            status="building", message="已触发构建，尚未执行服务初始化")
        try:
            record, error = trigger_release_action(
                plan, "build", request.user, tag_branch=tag_branch)
        except Exception:
            provision_history.finish(entry, error="构建触发异常，请检查后端服务日志")
            raise
        if error:
            provision_history.finish(entry, error=error)
            return fail(error)
        entry.build = record
        entry.save(update_fields=["build"])
        return ok(ReleaseRecordSerializer(record).data, "已触发打包",
                  status.HTTP_201_CREATED)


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
    queryset = BuildRegion.objects.annotate(node_count=Count("nodes"))
    serializer_class = BuildRegionSerializer
    search_fields = ["name", "code"]
    filterset_fields = ["is_active"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class ObjectStorageViewSet(viewsets.ModelViewSet):
    """对象存储配置：按 (origin, env) 维护，发布时下发给发布程序。"""

    queryset = ObjectStorage.objects.all()
    serializer_class = ObjectStorageManageSerializer
    search_fields = ["name", "endpoint", "bucket"]
    filterset_fields = ["origin", "env", "storage_type", "is_active"]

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
    search_fields = ["name"]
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


class ReleasePlanViewSet(viewsets.ModelViewSet):
    """发布计划：标准 CRUD + publish 触发 Jenkins 构建。分页开启。"""

    queryset = ReleasePlan.objects.select_related("app", "pipeline",
                                                  "created_by")
    serializer_class = ReleasePlanSerializer
    search_fields = ["name", "app__name", "app__project", "app__system"]
    filterset_fields = ["app", "origin", "env", "status"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        if self.action in ("create", "execute"):
            return [IsAuthenticated(), IsAdminOrProjectMember()]
        return [IsAdminUser()]

    def perform_create(self, serializer):
        from django.utils import timezone

        pipeline = serializer.validated_data.get("pipeline")
        app = serializer.validated_data["app"]
        if pipeline is None:
            pipeline = app.pipeline
        name = (serializer.validated_data.get("name") or "").strip()
        if not name:
            env = serializer.validated_data.get("env") or ""
            tag = serializer.validated_data.get("tag_branch") or ""
            suffix = f"-{tag}" if tag else ""
            name = (f"{app.name}-{env}{suffix}-"
                    f"{timezone.now():%Y%m%d%H%M%S}")
        serializer.save(created_by=self.request.user, pipeline=pipeline,
                        name=name)

    @action(detail=True, methods=["post"])
    def execute(self, request, pk=None):
        """执行发布动作并生成发布记录（action: build/release/back）。

        版本规则、前置校验与触发参数见 trigger_release_action。
        """
        act = request.data.get("action") or "release"
        record, error = trigger_release_action(
            self.get_object(), act, request.user,
            tag_branch=request.data.get("tag_branch"),
            deploy_hosts=request.data.get("deploy_hosts"))
        if error:
            return fail(error)
        msg = {"build": "已触发打包", "release": "已触发发布",
               "back": "已触发回退"}[act]
        return ok(ReleaseRecordSerializer(record).data, msg,
                  status.HTTP_201_CREATED)


class ReleaseRecordFilter(django_filters.FilterSet):
    """发布记录全局列表过滤：项目/系统/区域/环境/动作/状态/版本/时间范围。"""

    tag_branch = django_filters.CharFilter(lookup_expr="icontains")
    triggered_at_after = django_filters.IsoDateTimeFilter(
        field_name="triggered_at", lookup_expr="gte")
    triggered_at_before = django_filters.IsoDateTimeFilter(
        field_name="triggered_at", lookup_expr="lte")

    class Meta:
        model = ReleaseRecord
        fields = {
            "plan": ["exact"],
            "plan__app": ["exact"],
            "plan__app__project": ["exact"],
            "plan__app__system": ["exact"],
            "plan__origin": ["exact"],
            "plan__env": ["exact"],
            "action": ["exact"],
            "status": ["exact"],
            "triggered_by": ["exact"],
        }


class ReleaseRecordViewSet(viewsets.ReadOnlyModelViewSet):
    """发布记录：全局列表（分页 + 多维过滤）+ 历史版本时间线 + 状态操作。"""

    queryset = ReleaseRecord.objects.select_related(
        "plan", "plan__app", "plan__app__pipeline",
        "plan__app__pipeline__jenkins_instance",
        "plan__pipeline", "plan__pipeline__jenkins_instance",
        "triggered_by",
    ).order_by("-triggered_at")
    serializer_class = ReleaseRecordSerializer
    filterset_class = ReleaseRecordFilter

    def get_permissions(self):
        if self.action in ("list", "retrieve", "log", "deploy_context",
                           "history"):
            return super().get_permissions()
        if self.action in ("cancel", "refresh"):
            return [IsAuthenticated(), IsAdminOrProjectMember()]
        return [IsAdminUser()]

    def list(self, request, *args, **kwargs):
        from django.utils import timezone

        from .jenkins import JenkinsClient, JenkinsError

        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        records = page if page is not None else queryset
        for record in records:
            if record.status not in ("pending", "running"):
                continue
            if not record.jenkins_queue_url and not record.jenkins_build_url:
                continue
            plan = record.plan
            pipeline = plan.pipeline if plan.pipeline_id else plan.app.pipeline
            instance = pipeline.jenkins_instance if pipeline else None
            if instance is None:
                continue
            client = JenkinsClient(instance)
            try:
                if record.jenkins_build_url:
                    self._refresh_build(record, client)
                else:
                    self._refresh_queue(record, client)
            except JenkinsError as e:
                if "HTTP 404" not in str(e):
                    continue
                record.status = "unknown"
                record.message = f"Jenkins 记录不存在：{e}"
            record.finished_at = record.finished_at or (
                timezone.now() if record.status in self.TERMINAL_STATUS
                else None)
            record.save()

        serializer = self.get_serializer(records, many=True)
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """历史版本时间线：同 应用+区域+环境 下，当前记录前后各 10 条记录。

        部署记录只读本页不触碰 Jenkins；时间线完全来自库内记录，
        以 (triggered_at, id) 排序定位当前记录的邻接记录。
        """
        record = self.get_object()
        plan = record.plan
        base = self.get_queryset().filter(
            plan__app_id=plan.app_id, plan__origin=plan.origin,
            plan__env=plan.env)
        before = base.filter(
            Q(triggered_at__lt=record.triggered_at) |
            Q(triggered_at=record.triggered_at, id__lt=record.id)
        ).order_by("-triggered_at", "-id")[:10]
        after = base.filter(
            Q(triggered_at__gt=record.triggered_at) |
            Q(triggered_at=record.triggered_at, id__gt=record.id)
        ).order_by("triggered_at", "id")[:10]
        return ok({
            "current_id": record.id,
            "before": self.get_serializer(before, many=True).data,
            "after": self.get_serializer(after, many=True).data,
        })

    @action(detail=True, methods=["get"], url_path="deploy-context")
    def deploy_context(self, request, pk=None):
        """发布上下文聚合：凭记录 ID 一次拉取发布程序所需的全部信息。

        返回 {record, plan, app, pipeline, object_storage}：record 为发布
        记录本体，plan 为发布计划（origin/env/variables/deploy_hosts），
        app 为应用发布配置聚合（含 deploy_configs/env_vars/step_hooks
        钩子），pipeline 为流水线定义（graph/variables）；计划快照未存
        流水线时回退应用当前关联的流水线，均未关联则为 None。
        deploy_configs 的 image_registry 已由 CMDB 标识解析为仓库地址
        （如 harbor-local -> harbor.cacty.top）。
        object_storage 按计划的 (origin, env) 匹配启用的对象存储配置
        （取最新一条，含 secret_key），无匹配为 None。
        供运行在 Jenkins 节点的发布程序凭 DEPLOY_ID 单次回查。
        """
        record = self.get_object()
        plan = record.plan
        app = plan.app
        pipeline = plan.pipeline if plan.pipeline_id else app.pipeline
        storage = ObjectStorage.objects.filter(
            origin=plan.origin, env=plan.env, is_active=True,
        ).order_by("-id").first()
        app_data = AppConfigDetailSerializer(app).data
        for cfg in app_data.get("deploy_configs") or []:
            slug = (cfg.get("image_registry") or "").strip()
            if not slug:
                continue
            # 部署配置存的是 CMDB 资源标识，发布程序需要可直接拼镜像名的地址
            url = resolve_image_registry_url(slug)
            registry = re.sub(r"^https?://", "", url, flags=re.I).rstrip("/")
            if registry:
                cfg["image_registry"] = registry
        return ok({
            "record": ReleaseRecordSerializer(record).data,
            "plan": ReleasePlanSerializer(plan).data,
            "app": app_data,
            "pipeline": (
                PipelineSerializer(pipeline).data if pipeline else None),
            "object_storage": (
                ObjectStorageSerializer(storage).data if storage else None),
        })

    @action(detail=True, methods=["get"])
    def log(self, request, pk=None):
        """拉取 Jenkins 构建控制台日志（增量轮询）。

        查询参数 start 为日志偏移（响应的 size 字段回传）；排队中尚无
        构建地址时先推进队列状态。返回 {text, size, more, status}，
        拉取日志的同时回查构建状态，前端凭 status/more 停止轮询。
        """
        from django.utils import timezone

        from .jenkins import JenkinsClient, JenkinsError

        record = self.get_object()
        plan = record.plan
        pipeline = plan.pipeline if plan.pipeline_id else plan.app.pipeline
        instance = pipeline.jenkins_instance if pipeline else None
        if instance is None:
            return fail("发布计划未关联 Jenkins 接入平台，无法拉取日志")
        if not record.jenkins_queue_url and not record.jenkins_build_url:
            return fail("该记录缺少 Jenkins 队列/构建地址，无法拉取日志")
        client = JenkinsClient(instance)
        try:
            if not record.jenkins_build_url:
                self._refresh_queue(record, client)
                record.save()
            if not record.jenkins_build_url:
                if record.status in self.TERMINAL_STATUS:
                    provision_history.save_build_progress(record, 0, {})
                return ok({"text": "", "size": 0, "more": True,
                           "status": record.status})
            start = int(request.query_params.get("start") or 0)
            data = client.get_build_log(record.jenkins_build_url, start)
            self._refresh_build(record, client)
        except JenkinsError as e:
            return fail(f"查询 Jenkins 失败：{e}")
        record.finished_at = record.finished_at or (
            timezone.now() if record.status in self.TERMINAL_STATUS
            else None)
        record.save()
        data["status"] = record.status
        provision_history.save_build_progress(record, start, data)
        return ok(data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """取消发布：排队中撤下队列项，执行中终止构建，记录置为失败。"""
        from django.utils import timezone

        from .jenkins import JenkinsClient, JenkinsError

        record = self.get_object()
        if record.status not in ("pending", "running"):
            return fail("仅排队中/执行中的发布可以取消")
        plan = record.plan
        pipeline = plan.pipeline if plan.pipeline_id else plan.app.pipeline
        instance = pipeline.jenkins_instance if pipeline else None
        if instance is None:
            return fail("发布计划未关联 Jenkins 接入平台，无法取消")
        if not record.jenkins_queue_url and not record.jenkins_build_url:
            return fail("该记录缺少 Jenkins 队列/构建地址，无法取消")
        client = JenkinsClient(instance)
        try:
            if record.jenkins_build_url:
                client.stop_build(record.jenkins_build_url)
            else:
                client.cancel_queue_item(record.jenkins_queue_url)
        except JenkinsError as e:
            return fail(f"取消失败：{e}")
        record.status = "failed"
        record.message = f"已由 {request.user.username} 手动取消"
        record.finished_at = timezone.now()
        record.save()
        provision_history.save_build_progress(record, 0, {})
        return ok(self.get_serializer(record).data)

    @action(detail=True, methods=["post"])
    def refresh(self, request, pk=None):
        """回查 Jenkins 状态：排队阶段查队列项，有构建地址后查构建状态。"""
        from django.utils import timezone

        from .jenkins import JenkinsClient, JenkinsError

        record = self.get_object()
        plan = record.plan
        pipeline = plan.pipeline if plan.pipeline_id else plan.app.pipeline
        instance = pipeline.jenkins_instance if pipeline else None
        if instance is None:
            return fail("发布计划未关联 Jenkins 接入平台，无法刷新状态")
        if not record.jenkins_queue_url and not record.jenkins_build_url:
            return fail("该记录缺少 Jenkins 队列/构建地址，无法刷新")
        client = JenkinsClient(instance)
        try:
            if record.jenkins_build_url:
                self._refresh_build(record, client)
            else:
                self._refresh_queue(record, client)
        except JenkinsError as e:
            return fail(f"查询 Jenkins 失败：{e}")
        record.finished_at = record.finished_at or (
            timezone.now() if record.status in self.TERMINAL_STATUS
            else None)
        record.save()
        return ok(self.get_serializer(record).data)

    @staticmethod
    def _refresh_queue(record, client):
        """queue 阶段：取到 executable 则进入执行中，取消则失败。"""
        item = client.get_queue_item(record.jenkins_queue_url)
        if item["cancelled"]:
            record.status = "failed"
            record.message = "构建已在 Jenkins 队列中取消"
        elif item["build_url"]:
            record.jenkins_build_url = item["build_url"]
            record.status = "running"
            match = re.search(r"/(\d+)/?$", item["build_url"])
            if match:
                record.jenkins_build_number = int(match.group(1))

    @staticmethod
    def _refresh_build(record, client):
        """build 阶段：building→执行中，SUCCESS→成功，FAILURE/ABORTED→失败。"""
        st = client.get_build_status(record.jenkins_build_url)
        if st["number"]:
            record.jenkins_build_number = st["number"]
        if st["building"]:
            record.status = "running"
        elif st["result"] == "SUCCESS":
            record.status = "success"
        elif st["result"] in ("FAILURE", "ABORTED"):
            record.status = "failed"
            record.message = f"Jenkins 构建结果: {st['result']}"
        else:
            record.status = "unknown"
            record.message = f"Jenkins 构建结果: {st['result'] or '无'}"

    TERMINAL_STATUS = ("success", "failed", "unknown")
