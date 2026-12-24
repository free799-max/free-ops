import copy

import django_filters
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.decorators import action
from rest_framework.permissions import SAFE_METHODS, IsAdminUser, IsAuthenticated
from rest_framework.response import Response

from apps.users.models import ApiKey

from .models import (
    TaskEnvironment, TaskFlow, TaskFlowRun, TaskFlowVersion, TaskInventory,
    TaskProject, TaskRepository, TaskRun, TaskSchedule, TaskTemplate, WorkPool,
)
from .serializers import (
    TaskEnvironmentSerializer, TaskFlowRunDetailSerializer, TaskFlowRunSerializer,
    TaskFlowSerializer, TaskFlowVersionSerializer, TaskInventorySerializer,
    TaskLogSerializer, TaskProjectSerializer, TaskRepositorySerializer,
    TaskRunCreateSerializer, TaskRunDetailSerializer, TaskRunSerializer,
    TaskScheduleSerializer, TaskTemplateSerializer, WorkPoolSerializer,
)
from .services import flow_engine, queue
from .services.flow_graph import (
    FlowGraphError, ensure_valid_graph, flow_references_for_template,
    graph_hash, validate_flow_graph,
)
from .services.variables import VariableError
from .services import periodic
from .services.workers import OFFLINE_AFTER
from .services.inventory import (
    TargetValidationError, host_options, validate_target_hosts,
)
from .services.logs import read_logs

def ok(data, message="success", status_code=200):
    return Response({"code": 0, "message": message, "data": data},
                    status=status_code)


def fail(message, status_code=400, data=None):
    return Response({"code": status_code, "message": message, "data": data},
                    status=status_code)


class TaskPermissionMixin:
    def get_permissions(self):
        if self.action in ("list", "retrieve", "logs"):
            return [IsAuthenticated()]
        return [IsAdminUser()]


class TaskProjectViewSet(TaskPermissionMixin, viewsets.ModelViewSet):
    queryset = TaskProject.objects.select_related("created_by").all()
    serializer_class = TaskProjectSerializer
    filterset_fields = ["name"]
    search_fields = ["name", "description"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        if instance.templates.exists() or instance.flows.exists():
            raise ValidationError("项目下仍有任务模板或任务流，请先删除或移走后再删除项目")
        instance.delete()


class TaskRepositoryViewSet(TaskPermissionMixin, viewsets.ModelViewSet):
    queryset = TaskRepository.objects.select_related("project").all()
    serializer_class = TaskRepositorySerializer
    filterset_fields = ["project", "provider"]
    search_fields = ["name", "git_url"]

    def perform_destroy(self, instance):
        if instance.templates.exists():
            raise ValidationError("仓库仍被任务模板引用，请先删除相关模板")
        instance.delete()


class TaskEnvironmentViewSet(TaskPermissionMixin, viewsets.ModelViewSet):
    queryset = TaskEnvironment.objects.select_related("project").all()
    serializer_class = TaskEnvironmentSerializer
    filterset_fields = ["project"]
    search_fields = ["name", "description"]


class TaskInventoryViewSet(TaskPermissionMixin, viewsets.ModelViewSet):
    queryset = TaskInventory.objects.select_related("project").all()
    serializer_class = TaskInventorySerializer
    filterset_fields = ["project", "inventory_type"]
    search_fields = ["name"]


class TaskTemplateViewSet(TaskPermissionMixin, viewsets.ModelViewSet):
    queryset = TaskTemplate.objects.select_related(
        "project", "repository", "environment", "created_by",
    ).all()
    serializer_class = TaskTemplateSerializer
    filterset_fields = ["project", "engine", "enabled", "repository"]
    search_fields = ["name", "entrypoint"]

    def get_queryset(self):
        qs = super().get_queryset()
        return qs if self.request.user.is_superuser else qs.exclude(engine="internal")

    def perform_destroy(self, instance):
        if instance.engine == "internal":
            raise ValidationError("内部任务共用此模板，可停用或编辑，不能删除")
        referenced_by = flow_references_for_template(instance.pk)
        if referenced_by:
            names = "、".join(referenced_by[:5])
            raise ValidationError(f"模板仍被任务流引用（{names}），请先在任务流中移除后再删除")
        instance.delete()

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=["get"])
    def host_options(self, request):
        params = request.query_params
        data = host_options(
            request.user,
            search=params.get("search", ""),
            resource=params.get("resource") or None,
            limit=params.get("limit") or 20,
            offset=params.get("offset") or 0,
        )
        return ok(data)

    @action(detail=True, methods=["post"])
    def run(self, request, pk=None):
        template = self.get_object()
        payload = TaskRunCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        try:
            target_hosts = validate_target_hosts(
                payload.validated_data.get("target_hosts"), user=request.user,
                required=template.engine == "ansible")
            run = queue.create_run(
                template,
                inputs=payload.validated_data.get("inputs") or {},
                target_hosts=target_hosts,
                mode=payload.validated_data.get("mode") or "apply",
                user=request.user,
                trigger_type="manual",
                ref=payload.validated_data.get("ref") or None,
                debug=payload.validated_data.get("debug", False),
                rows=request.data.get("rows"),
            )
        except (TargetValidationError, VariableError) as exc:
            return fail(str(exc))
        return ok(TaskRunSerializer(run).data, "任务已入队",
                  status.HTTP_202_ACCEPTED)


class WorkPoolViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = WorkPoolSerializer

    def get_queryset(self):
        qs = WorkPool.objects.order_by("name").prefetch_related("workers").annotate(
            queued=Count("runs", filter=Q(runs__status="queued")),
            running=Count("runs", filter=Q(runs__status__in=queue.ACTIVE_STATUSES)))
        return qs if self.request.user.is_superuser else qs.filter(pk="default")

    def list(self, request):
        pools = self.get_queryset()
        active = TaskRun.objects.filter(pool__in=pools.values("pk"), status__in=queue.ACTIVE_STATUSES)
        tasks = {}
        for pool, worker, pk in active.values_list("pool_id", "worker_id", "pk"):
            tasks.setdefault((pool, worker), []).append(pk)
        data = self.get_serializer(pools, many=True).data
        threshold = (timezone.now() - OFFLINE_AFTER).timestamp()
        for pool, row in zip(pools, data):
            for worker, entry in zip(pool.workers.all(), row["workers"]):
                entry["online"] = not worker.stopped_at and worker.heartbeat_at.timestamp() > threshold
                ids = tasks.get((pool.pk, worker.pk), [])
                entry["run_ids"] = ids
                entry["run_id"] = ids[0] if ids else None
        return ok(data)

    @action(detail=True, methods=["post"], permission_classes=[IsAdminUser])
    def configure(self, request, pk=None):
        serializer = self.get_serializer(self.get_object(), data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return ok({"name": pk})


class TaskRunFilter(django_filters.FilterSet):
    class Meta:
        model = TaskRun
        fields = {
            "project": ["exact"],
            "template": ["exact"],
            "engine": ["exact"],
            "status": ["exact"],
            "trigger_type": ["exact"],
            "pool": ["exact"],
            "worker_id": ["exact"],
        }


class TaskRunViewSet(TaskPermissionMixin, viewsets.ReadOnlyModelViewSet):
    queryset = TaskRun.objects.select_related(
        "project", "template", "triggered_by", "sync_run").all()
    filterset_class = TaskRunFilter
    ordering_fields = ["id", "queued_at", "started_at", "finished_at"]

    def get_queryset(self):
        qs = super().get_queryset()
        return qs if self.request.user.is_superuser else qs.filter(pool_id="default").exclude(engine="internal")

    def get_serializer_class(self):
        if self.action == "retrieve":
            return TaskRunDetailSerializer
        return TaskRunSerializer

    @action(detail=True, methods=["get"])
    def logs(self, request, pk=None):
        run = self.get_object()
        try:
            after = max(0, int(request.query_params.get("after") or 0))
        except ValueError:
            after = 0
        try:
            limit = int(request.query_params.get("limit") or 500)
        except ValueError:
            limit = 500
        rows = read_logs(run.id, after=after, limit=limit)
        next_seq = rows[-1].seq if rows else after
        return ok({
            "items": TaskLogSerializer(rows, many=True).data,
            "next": next_seq,
            "status": run.status,
            "finished": run.is_terminal,
        })

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        run = queue.request_cancel(self.get_object().id)
        if run is None:
            return fail("任务不存在", status.HTTP_404_NOT_FOUND)
        if run.is_terminal and run.status != "canceled":
            return fail(f"任务已结束: {run.get_status_display()}")
        return ok(TaskRunSerializer(run).data, "已请求取消")

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        source = self.get_object()
        if source.flow_node_run_id:
            return fail("该任务由任务流触发，请在任务流执行记录中续跑或重跑")
        if source.engine in periodic.JOBS:
            if not source.is_terminal:
                return fail("请等待任务结束")
            run = periodic.enqueue(source.engine, timezone.now(), retry_of=source, user=request.user)
            if not run:
                return fail("已有同类任务，或当前没有待处理的记录")
            return ok(TaskRunSerializer(run).data, "重试已入队", status.HTTP_202_ACCEPTED)
        sync = hasattr(source, "sync_run")
        if sync and not source.is_terminal:
            return fail("请等待当前采集结束")
        if sync and source.sync_run.source.provider == "inventory" and not request.data.get("rows"):
            return fail("清单原文未保留，请重新上传")
        if source.template is None:
            return fail("任务模板已删除，无法重试")
        try:
            is_hook = source.trigger_type == "hook"
            target_hosts = validate_target_hosts(
                source.target_hosts, user=request.user,
                required=source.template.engine == "ansible" and not is_hook)
            run = queue.create_run(
                source.template,
                inputs=source.inputs or {},
                target_hosts=target_hosts,
                mode="apply" if sync else source.mode,
                user=request.user,
                trigger_type="manual",
                ref=source.ref or None,
                debug=source.debug, retry_of=source, rows=request.data.get("rows"),
                allow_empty_targets=is_hook,
            )
        except (TargetValidationError, VariableError) as exc:
            return fail(str(exc))
        return ok(TaskRunSerializer(run).data, "重试已入队",
                  status.HTTP_202_ACCEPTED)


class TaskScheduleFilter(django_filters.FilterSet):
    source_id = django_filters.NumberFilter(method="filter_source")

    def filter_source(self, qs, name, value):
        from apps.cmdb.sync.tasks import AssetSync
        return qs.filter(template__engine="internal", input_overrides=AssetSync.inputs(int(value)))

    class Meta:
        model = TaskSchedule
        fields = ["template", "flow", "enabled"]


class TaskScheduleViewSet(TaskPermissionMixin, viewsets.ModelViewSet):
    queryset = TaskSchedule.objects.select_related(
        "template", "created_by").all()
    serializer_class = TaskScheduleSerializer
    filterset_class = TaskScheduleFilter
    search_fields = ["name", "cron", "template__name"]

    def get_queryset(self):
        qs = super().get_queryset().select_related("flow", "flow__published_version")
        return qs if self.request.user.is_superuser else qs.filter(
            Q(flow__isnull=False) | ~Q(template__engine="internal"))

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        template = serializer.validated_data.get("template", serializer.instance.template)
        if template.engine == "internal":
            owner = serializer.instance.created_by
            if not owner or not owner.is_active or not owner.is_superuser:
                # 旧执行身份已失效时，由重新保存计划的超级管理员接管。
                serializer.save(created_by=self.request.user)
                return
        serializer.save()

    @action(detail=True, methods=["post"])
    def run_now(self, request, pk=None):
        schedule = self.get_object()
        if schedule.flow_id:
            try:
                flow_run = flow_engine.start_flow(
                    schedule.flow, inputs=schedule.input_overrides or {},
                    user=request.user, trigger_type="manual",
                    overlap_policy=schedule.overlap_policy)
            except (VariableError, ValueError) as exc:
                return fail(str(exc))
            return ok(
                TaskFlowRunDetailSerializer(flow_run).data,
                "任务流已触发", status.HTTP_202_ACCEPTED)
        try:
            target_hosts = validate_target_hosts(
                schedule.target_hosts, user=request.user,
                required=schedule.template.engine == "ansible")
            run = queue.create_run(
                schedule.template,
                inputs=schedule.input_overrides or {},
                target_hosts=target_hosts,
                mode="apply",
                user=request.user,
                trigger_type="manual",
            )
        except (TargetValidationError, VariableError) as exc:
            return fail(str(exc))
        return ok(TaskRunSerializer(run).data, "任务已入队",
                  status.HTTP_202_ACCEPTED)


class TaskFlowViewSet(viewsets.ModelViewSet):
    queryset = TaskFlow.objects.select_related(
        "project", "published_version", "created_by").all()
    serializer_class = TaskFlowSerializer
    filterset_fields = ["project", "enabled", "overlap_policy"]
    search_fields = ["name", "code", "description"]
    ordering_fields = ["id", "name", "updated_at", "created_at"]

    def get_permissions(self):
        if self.request.method in SAFE_METHODS or self.action == "validate":
            return [IsAuthenticated()]
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_destroy(self, instance):
        if instance.runs.exists():
            raise ValidationError("任务流已有执行记录，不能删除，可将其停用")
        instance.delete()

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        with transaction.atomic():
            flow = TaskFlow.objects.select_for_update().select_related("project").get(pk=self.get_object().pk)
            try:
                graph = ensure_valid_graph(
                    flow.graph, flow.input_schema, flow.output_schema,
                    check_templates=True)
            except FlowGraphError as exc:
                return fail("发布校验未通过", 400, {
                    "errors": exc.errors, "warnings": exc.warnings})
            version = TaskFlowVersion.objects.create(
                flow=flow, version=flow.next_version,
                description=str(request.data.get("description") or "")[:255],
                graph=graph, input_schema=copy.deepcopy(flow.input_schema or []),
                output_schema=copy.deepcopy(flow.output_schema or {}),
                graph_hash=graph_hash(graph), published_by=request.user)
            flow.next_version += 1
            flow.published_version = version
            flow.save(update_fields=["next_version", "published_version", "updated_at"])
        return ok(TaskFlowVersionSerializer(version).data, "已发布新版本", status.HTTP_201_CREATED)

    @action(detail=True, methods=["get"])
    def versions(self, request, pk=None):
        flow = self.get_object()
        rows = flow.versions.all()[:100]
        return ok(TaskFlowVersionSerializer(rows, many=True).data)

    @action(detail=True, methods=["post"])
    def restore_version(self, request, pk=None):
        flow = self.get_object()
        version_id = request.data.get("version_id")
        version = flow.versions.filter(pk=version_id).first()
        if version is None:
            return fail("任务流版本不存在", 404)
        flow.graph = copy.deepcopy(version.graph or {})
        flow.input_schema = copy.deepcopy(version.input_schema or [])
        flow.output_schema = copy.deepcopy(version.output_schema or {})
        flow.save(update_fields=["graph", "input_schema", "output_schema", "updated_at"])
        return ok(TaskFlowSerializer(flow).data, "已复制到草稿")

    @action(detail=True, methods=["post"])
    def validate(self, request, pk=None):
        flow = self.get_object()
        graph = request.data.get("graph", flow.graph)
        input_schema = request.data.get("input_schema", flow.input_schema)
        output_schema = request.data.get("output_schema", flow.output_schema)
        result = validate_flow_graph(
            graph, input_schema, output_schema,
            strict=True, check_templates=True)
        return ok(result)

    @action(detail=True, methods=["post"])
    def run(self, request, pk=None):
        flow = self.get_object()
        inputs = request.data.get("inputs") or {}
        if not isinstance(inputs, dict):
            return fail("inputs 应为对象")
        version = None
        version_id = request.data.get("version_id")
        if version_id:
            version = flow.versions.filter(pk=version_id).first()
            if version is None:
                return fail("指定任务流版本不存在", 404)
        idempotency_key = (
            request.data.get("idempotency_key")
            or request.headers.get("Idempotency-Key") or "")
        trigger_type = "api" if isinstance(request.auth, ApiKey) else "manual"
        try:
            flow_run = flow_engine.start_flow(
                flow, inputs=inputs, user=request.user,
                trigger_type=trigger_type, version=version,
                idempotency_key=idempotency_key)
        except (VariableError, ValueError) as exc:
            return fail(str(exc))
        return ok(
            TaskFlowRunDetailSerializer(flow_run).data,
            "任务流已启动" if flow_run.status == "running" else "任务流已排队",
            status.HTTP_202_ACCEPTED)


class TaskFlowVersionViewSet(TaskPermissionMixin, viewsets.ReadOnlyModelViewSet):
    queryset = TaskFlowVersion.objects.select_related("flow").all()
    serializer_class = TaskFlowVersionSerializer
    filterset_fields = ["flow"]


class TaskFlowRunFilter(django_filters.FilterSet):
    class Meta:
        model = TaskFlowRun
        fields = {
            "flow": ["exact"], "flow_version": ["exact"], "status": ["exact"],
            "trigger_type": ["exact"], "triggered_by": ["exact"],
            "retry_of": ["exact"],
        }


class TaskFlowRunViewSet(TaskPermissionMixin, viewsets.ReadOnlyModelViewSet):
    queryset = TaskFlowRun.objects.select_related(
        "flow", "flow_version", "triggered_by").prefetch_related(
        "nodes__task_runs", "nodes__reused_from__task_runs").all()
    filterset_class = TaskFlowRunFilter
    ordering_fields = ["id", "created_at", "started_at", "finished_at"]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return TaskFlowRunDetailSerializer
        return TaskFlowRunSerializer

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        flow_run = flow_engine.request_cancel_flow(self.get_object().pk)
        if flow_run is None:
            return fail("任务流实例不存在", status.HTTP_404_NOT_FOUND)
        return ok(TaskFlowRunDetailSerializer(flow_run).data, "已请求取消")

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        source = self.get_object()
        try:
            flow_run = flow_engine.resume_flow_run(
                source, node_id=request.data.get("node_id") or None,
                user=request.user)
        except (VariableError, ValueError) as exc:
            return fail(str(exc))
        return ok(TaskFlowRunDetailSerializer(flow_run).data, "已创建续跑实例", status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        source = self.get_object()
        inputs = request.data.get("inputs")
        if inputs is not None and not isinstance(inputs, dict):
            return fail("inputs 应为对象")
        try:
            flow_run = flow_engine.retry_flow_run(
                source, inputs=inputs,
                use_latest_version=bool(request.data.get("use_latest_version", False)),
                user=request.user)
        except (VariableError, ValueError) as exc:
            return fail(str(exc))
        return ok(TaskFlowRunDetailSerializer(flow_run).data, "已重新启动任务流", status.HTTP_202_ACCEPTED)
