import re

from django.utils import timezone
from rest_framework import serializers

from apps.secret.models import Secret

import uuid

from .models import (
    TaskArtifact, TaskEnvironment, TaskFlow, TaskFlowNodeRun, TaskFlowRun,
    TaskFlowVersion, TaskInventory, TaskLog, TaskProject,
    TaskRepository, TaskRun, TaskSchedule, TaskStep, TaskTemplate, WorkPool, TaskWorker,
)
from .services import internal
from .services.cron import CronError, next_run_time, validate_cron
from .services.flow_graph import validate_flow_graph
from .services.inventory import (
    TargetValidationError, normalize_target_hosts, validate_target_hosts,
)
from .services.outputs import validate_output_schema
from .services.variables import (
    VariableError, validate_input_values, validate_schema,
)


class TaskProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskProject
        fields = ["id", "name", "description", "created_by", "created_at",
                  "updated_at"]
        read_only_fields = ["created_by", "created_at", "updated_at"]


class TaskRepositorySerializer(serializers.ModelSerializer):
    credential = serializers.PrimaryKeyRelatedField(
        queryset=Secret.objects.all(), required=False, allow_null=True)
    project_name = serializers.CharField(source="project.name", read_only=True)

    class Meta:
        model = TaskRepository
        fields = ["id", "project", "project_name", "name", "description",
                  "git_url", "provider", "credential", "default_branch",
                  "subdir", "sparse_paths", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def validate_sparse_paths(self, value):
        if value in (None, ""):
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError("稀疏检出路径应为数组")
        return value


class TaskEnvironmentSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source="project.name", read_only=True)

    class Meta:
        model = TaskEnvironment
        fields = ["id", "project", "project_name", "name", "description",
                  "variables", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]

    def validate_variables(self, value):
        if value in (None, ""):
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("变量应为对象")
        return value


class TaskInventorySerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source="project.name", read_only=True)

    class Meta:
        model = TaskInventory
        fields = ["id", "project", "project_name", "name", "inventory_type",
                  "content", "cmdb_query", "created_at", "updated_at"]
        read_only_fields = ["created_at", "updated_at"]


class TaskTemplateSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source="project.name", read_only=True)
    repository_name = serializers.CharField(
        source="repository.name", read_only=True, default="")
    internal_actions = serializers.SerializerMethodField()

    def get_internal_actions(self, obj):
        return internal.catalog() if obj.engine == "internal" else []

    environment_name = serializers.SerializerMethodField()

    class Meta:
        model = TaskTemplate
        fields = [
            "id", "project", "project_name", "name", "engine", "repository",
            "internal_actions",
            "repository_name", "ref_policy", "ref", "entrypoint", "workdir",
            "environment", "environment_name", "variable_schema", "output_schema",
            "engine_options", "timeout_seconds", "concurrency_key", "enabled",
            "created_by", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by", "created_at", "updated_at"]

    def get_environment_name(self, obj):
        return obj.environment.name if obj.environment else ""

    def validate_variable_schema(self, value):
        errors = validate_schema(value)
        if errors:
            raise serializers.ValidationError(errors)
        return value or []

    def validate_output_schema(self, value):
        errors = validate_output_schema(value)
        if errors:
            raise serializers.ValidationError(errors)
        return value or []

    def validate_engine_options(self, value):
        if value in (None, ""):
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("引擎参数应为对象")
        return value

    def validate(self, attrs):
        engine = attrs.get("engine", getattr(self.instance, "engine", None))
        repository = attrs.get("repository", getattr(self.instance, "repository", None))
        project = attrs.get("project") or getattr(self.instance, "project", None)
        if "sync_source" in self.initial_data:
            raise serializers.ValidationError("请在运行参数中选择数据源")
        if self.instance and (self.instance.engine == "internal") != (engine == "internal"):
            raise serializers.ValidationError("内部任务与代码模板之间不能切换引擎")
        if engine == "internal":
            if not self.instance:
                raise serializers.ValidationError("请使用已有的通用内部任务模板")
            if set(attrs) - {"project", "name", "enabled", "engine"}:
                raise serializers.ValidationError("内部任务的模块、操作和参数在执行时指定")
            return attrs
        if not repository:
            raise serializers.ValidationError({"repository": "请选择任务仓库"})
        if not attrs.get("entrypoint", getattr(self.instance, "entrypoint", "")):
            raise serializers.ValidationError({"entrypoint": "请填写入口路径"})
        if repository and project and repository.project_id != project.id:
            raise serializers.ValidationError(
                {"repository": "仓库必须属于同一个项目"})
        environment = attrs.get("environment", getattr(self.instance, "environment", None))
        if environment and project and environment.project_id != project.id:
            raise serializers.ValidationError(
                {"environment": "环境变量集必须属于同一个项目"})
        return attrs


class TaskStepSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskStep
        fields = ["id", "phase", "status", "exit_code", "meta", "error",
                  "started_at", "finished_at"]


class TaskArtifactSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskArtifact
        fields = ["id", "kind", "path", "size", "sha256", "expires_at",
                  "created_at"]


class TaskLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskLog
        fields = ["seq", "stream", "content", "created_at"]


class WorkerSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaskWorker
        fields = ["worker_id", "concurrency", "hostname", "started_at", "heartbeat_at", "stopped_at"]


class WorkPoolSerializer(serializers.ModelSerializer):
    workers = WorkerSerializer(many=True, read_only=True)
    queued = serializers.IntegerField(read_only=True)
    running = serializers.IntegerField(read_only=True)
    concurrency_limit = serializers.IntegerField(min_value=0, max_value=32767, required=False)

    class Meta:
        model = WorkPool
        fields = ["name", "title", "paused", "concurrency_limit", "queued", "running", "workers"]
        read_only_fields = ["name", "title"]


PRIVATE_KEY = re.compile(r"password|passwd|secret|token|private[_-]?key|access[_-]?key|api[_-]?key|authorization|credential", re.I)


def public_parameters(value, sensitive):
    if isinstance(value, dict):
        return {key: "***" if key in sensitive or PRIVATE_KEY.search(key)
                else public_parameters(item, sensitive) for key, item in value.items()}
    if isinstance(value, list):
        return [public_parameters(item, sensitive) for item in value]
    # 旧模板会把未声明的嵌套参数转换成字符串，命中敏感键时整项遮盖。
    if isinstance(value, str) and ("secret://" in value.lower() or
                                  ((":" in value or "=" in value) and PRIVATE_KEY.search(value))):
        return "***"
    return value


class TaskRunSerializer(serializers.ModelSerializer):
    sync_run_id = serializers.IntegerField(source="sync_run.pk", read_only=True, default=None)

    def to_representation(self, instance):
        result = super().to_representation(instance)
        schema = instance.template.variable_schema if instance.template_id else []
        sensitive = {item.get("name") for item in schema
                     if item.get("sensitive") or item.get("type") == "secret"}
        for field in ("inputs", "input_snapshot"):
            result[field] = public_parameters(result[field], sensitive)
        return result


    class Meta:
        model = TaskRun
        fields = [
            "id", "project", "template", "template_name", "engine", "mode",
            "status", "trigger_type", "triggered_by", "ref", "commit_sha",
            "inputs", "target_hosts", "input_snapshot", "worker_id", "pool", "retry_of", "sync_run_id",
            "flow_node_run", "flow_attempt", "concurrency_key", "timeout_seconds",
            "cancel_requested", "debug", "exit_code", "summary", "error",
            "queued_at", "started_at", "finished_at",
        ]
        read_only_fields = fields


class TaskRunDetailSerializer(TaskRunSerializer):
    steps = TaskStepSerializer(many=True, read_only=True)
    artifacts = TaskArtifactSerializer(many=True, read_only=True)

    class Meta(TaskRunSerializer.Meta):
        fields = TaskRunSerializer.Meta.fields + ["steps", "artifacts"]


class TaskRunCreateSerializer(serializers.Serializer):
    mode = serializers.ChoiceField(
        choices=[("apply", "执行"), ("plan", "预检/计划")], default="apply")
    inputs = serializers.JSONField(required=False, default=dict)
    target_hosts = serializers.JSONField(required=False, default=list)
    ref = serializers.CharField(required=False, allow_blank=True, default="")
    debug = serializers.BooleanField(required=False, default=False)

    def validate_inputs(self, value):
        if value in (None, ""):
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("inputs 应为对象")
        return value

    def validate_target_hosts(self, value):
        try:
            return normalize_target_hosts(value)
        except TargetValidationError as exc:
            raise serializers.ValidationError(str(exc)) from exc


class TaskScheduleSerializer(serializers.ModelSerializer):
    template_name = serializers.CharField(
        source="template.name", read_only=True, default="")
    flow_name = serializers.CharField(
        source="flow.name", read_only=True, default="")

    class Meta:
        model = TaskSchedule
        fields = ["id", "template", "template_name", "flow", "flow_name", "name", "cron",
                  "timezone", "enabled", "input_overrides", "target_hosts",
                  "overlap_policy", "next_run_at", "last_run_at", "created_by",
                  "created_at", "updated_at"]
        read_only_fields = ["next_run_at", "last_run_at", "created_by",
                            "created_at", "updated_at"]

    def get_fields(self):
        fields = super().get_fields()
        request = self.context.get("request")
        if request and not request.user.is_superuser:
            fields["template"].queryset = TaskTemplate.objects.exclude(engine="internal")
        return fields

    def validate_cron(self, value):
        errors = validate_cron(value)
        if errors:
            raise serializers.ValidationError(errors)
        return value

    def validate_target_hosts(self, value):
        try:
            return normalize_target_hosts(value)
        except TargetValidationError as exc:
            raise serializers.ValidationError(str(exc)) from exc

    def validate(self, attrs):
        template = attrs.get("template", getattr(self.instance, "template", None))
        flow = attrs.get("flow", getattr(self.instance, "flow", None))
        targets = attrs.get(
            "target_hosts", getattr(self.instance, "target_hosts", []))
        if (template is None and flow is None) or (template is not None and flow is not None):
            raise serializers.ValidationError("任务模板和任务流必须且只能选择一项")
        request = self.context.get("request")
        overlap = attrs.get(
            "overlap_policy", getattr(self.instance, "overlap_policy", "skip"))
        if flow is not None:
            if targets:
                raise serializers.ValidationError({"target_hosts": "任务流计划不支持目标主机"})
            if not flow.published_version_id:
                raise serializers.ValidationError({"flow": "请先发布任务流再配置定时任务"})
            params = attrs.get(
                "input_overrides", getattr(self.instance, "input_overrides", {}))
            try:
                validate_input_values(flow.published_version.input_schema, params)
            except VariableError as exc:
                raise serializers.ValidationError({"input_overrides": str(exc)}) from exc
        elif template is not None:
            if template.engine == "internal":
                if not request or not request.user.is_superuser:
                    raise serializers.ValidationError("仅超级管理员可以管理内部任务计划")
                params = attrs.get("input_overrides", getattr(self.instance, "input_overrides", {}))
                try:
                    internal.resolve(params).validate(params, scheduled=True)
                except VariableError as exc:
                    raise serializers.ValidationError({"input_overrides": str(exc)}) from exc
                if targets:
                    raise serializers.ValidationError("内部任务不支持目标主机")
                if overlap in ("queue", "parallel"):
                    raise serializers.ValidationError("内部任务请使用跳过或取消上一次")
            try:
                attrs["target_hosts"] = validate_target_hosts(
                    targets, user=getattr(request, "user", None),
                    required=template.engine == "ansible")
            except TargetValidationError as exc:
                raise serializers.ValidationError({"target_hosts": str(exc)}) from exc
        cron = attrs.get("cron", getattr(self.instance, "cron", ""))
        tz_name = attrs.get(
            "timezone", getattr(self.instance, "timezone", "Asia/Shanghai"))
        enabled = attrs.get("enabled", getattr(self.instance, "enabled", True))
        if not enabled:
            attrs["next_run_at"] = None
        elif cron:
            try:
                attrs["next_run_at"] = next_run_time(
                    cron, timezone.now(), tz_name)
            except CronError as exc:
                raise serializers.ValidationError({"cron": str(exc)}) from exc
        return attrs


class TaskFlowSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source="project.name", read_only=True)
    published_version_number = serializers.SerializerMethodField()

    class Meta:
        model = TaskFlow
        fields = [
            "id", "project", "project_name", "code", "name", "description",
            "graph", "input_schema", "output_schema", "enabled",
            "overlap_policy", "overlap_key", "max_parallel_nodes",
            "timeout_seconds", "cancel_running_on_failure",
            "published_version", "published_version_number", "next_version",
            "created_by", "created_at", "updated_at",
        ]
        read_only_fields = [
            "published_version", "published_version_number", "next_version",
            "created_by", "created_at", "updated_at",
        ]
        extra_kwargs = {"code": {"required": False, "allow_blank": True}}

    def get_published_version_number(self, obj):
        return obj.published_version.version if obj.published_version_id else None

    def validate_code(self, value):
        if not value:
            return value
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(value)):
            raise serializers.ValidationError("编码仅支持字母、数字、下划线和短横线，最长 64 位")
        return value

    def validate_input_schema(self, value):
        errors = validate_schema(value)
        if errors:
            raise serializers.ValidationError(errors)
        return value or []

    def validate_max_parallel_nodes(self, value):
        if not 1 <= value <= 50:
            raise serializers.ValidationError("单实例最大并行节点数应在 1-50 之间")
        return value

    def validate(self, attrs):
        if not self.instance and not attrs.get("code"):
            attrs["code"] = f"flow_{uuid.uuid4().hex[:12]}"
        project = attrs.get("project") or getattr(self.instance, "project", None)
        code = attrs.get("code", getattr(self.instance, "code", None))
        name = attrs.get("name", getattr(self.instance, "name", None))
        if project and code and TaskFlow.objects.filter(
                project=project, code=code).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError({"code": "该项目下任务流编码已存在"})
        if project and name and TaskFlow.objects.filter(
                project=project, name=name).exclude(pk=getattr(self.instance, "pk", None)).exists():
            raise serializers.ValidationError({"name": "该项目下任务流名称已存在"})
        graph = attrs.get("graph", getattr(self.instance, "graph", None))
        if graph is None or graph == {}:
            graph = {
                "nodes": [
                    {"id": "start", "type": "start", "position": {"x": 60, "y": 160}, "data": {"label": "开始"}},
                    {"id": "end", "type": "end", "position": {"x": 420, "y": 160}, "data": {"label": "结束"}},
                ],
                "edges": [
                    {"id": "e_start_end", "type": "custom", "source": "start", "target": "end", "data": {}},
                ],
            }
        input_schema = attrs.get(
            "input_schema", getattr(self.instance, "input_schema", []))
        output_schema = attrs.get(
            "output_schema", getattr(self.instance, "output_schema", {}))
        result = validate_flow_graph(
            graph, input_schema, output_schema, strict=False, check_templates=False)
        if not result["valid"]:
            messages = [item["message"] for item in result["errors"]]
            raise serializers.ValidationError({"graph": "；".join(messages[:5])})
        attrs["graph"] = result["graph"]
        attrs["input_schema"] = input_schema or []
        attrs["output_schema"] = output_schema or {}
        return attrs


class TaskFlowVersionSerializer(serializers.ModelSerializer):
    flow_name = serializers.CharField(source="flow.name", read_only=True)

    class Meta:
        model = TaskFlowVersion
        fields = [
            "id", "flow", "flow_name", "version", "description", "graph",
            "input_schema", "output_schema", "graph_hash",
            "published_by", "published_at", "created_at",
        ]
        read_only_fields = fields


class TaskFlowNodeRunSerializer(serializers.ModelSerializer):
    task_run = serializers.SerializerMethodField()
    attempts = serializers.SerializerMethodField()

    class Meta:
        model = TaskFlowNodeRun
        fields = [
            "id", "node_id", "node_name", "node_type", "status", "config",
            "resolved_inputs", "resolved_targets", "outputs", "attempt",
            "wake_at", "reused_from", "error", "started_at", "finished_at",
            "task_run", "attempts",
        ]

    def get_attempts(self, obj):
        rows = sorted(obj.task_runs.all(), key=lambda item: -item.id)[:10]
        return [
            {
                "id": item.id, "flow_attempt": item.flow_attempt,
                "status": item.status, "error": item.error,
                "commit_sha": item.commit_sha,
                "started_at": item.started_at, "finished_at": item.finished_at,
            }
            for item in rows
        ]

    def get_task_run(self, obj):
        child = getattr(obj, "_display_task_run", None)
        if child is None:
            return None
        data = TaskRunSerializer(child).data
        data["outputs"] = (child.summary or {}).get("outputs") if isinstance(child.summary, dict) else None
        return data


class TaskFlowRunSerializer(serializers.ModelSerializer):
    node_summary = serializers.SerializerMethodField()
    current_nodes = serializers.SerializerMethodField()

    class Meta:
        model = TaskFlowRun
        fields = [
            "id", "flow", "flow_name", "flow_version", "version", "status",
            "stop_reason", "trigger_type", "triggered_by", "overlap_key", "overlap_policy",
            "retry_of", "error", "node_summary", "current_nodes",
            "created_at", "started_at", "finished_at",
        ]

    def _nodes(self, obj):
        return list(obj.nodes.all())

    def get_node_summary(self, obj):
        nodes = self._nodes(obj)
        terminal = {item for item in TaskFlowNodeRun.TERMINAL_STATUSES}
        summary = {"total": len(nodes), "finished": 0, "success": 0,
                   "failed": 0, "skipped": 0, "running": 0}
        for node in nodes:
            if node.status in terminal:
                summary["finished"] += 1
            if node.status == "success":
                summary["success"] += 1
            if node.status in ("failed", "timeout"):
                summary["failed"] += 1
            if node.status == "skipped":
                summary["skipped"] += 1
            if node.status in ("queued", "running", "waiting", "retry_wait"):
                summary["running"] += 1
        return summary

    def get_current_nodes(self, obj):
        return [
            node.node_name for node in self._nodes(obj)
            if node.status in ("queued", "running", "waiting", "retry_wait")
        ][:4]


class TaskFlowRunDetailSerializer(TaskFlowRunSerializer):
    inputs = serializers.SerializerMethodField()
    outputs = serializers.SerializerMethodField()
    graph = serializers.SerializerMethodField()
    nodes = serializers.SerializerMethodField()

    class Meta(TaskFlowRunSerializer.Meta):
        fields = TaskFlowRunSerializer.Meta.fields + [
            "inputs", "outputs", "timeout_seconds", "max_parallel_nodes",
            "deadline_at", "graph", "nodes",
        ]

    def get_inputs(self, obj):
        return public_parameters(obj.inputs or {}, set())

    def get_outputs(self, obj):
        return public_parameters(obj.outputs or {}, set())

    def get_graph(self, obj):
        return obj.flow_version.graph or {"nodes": [], "edges": []}

    def get_nodes(self, obj):
        graph_nodes = (obj.flow_version.graph or {}).get("nodes", [])
        order = {
            item.get("id"): index for index, item in enumerate(graph_nodes)
            if isinstance(item, dict)
        }
        rows = sorted(obj.nodes.all(), key=lambda node: order.get(node.node_id, 9999))
        for node in rows:
            child = None
            candidates = getattr(node, "_prefetched_runs", None)
            if candidates is None:
                candidates = list(node.task_runs.all())
            if node.attempt >= 1 and not node.reused_from_id:
                child = next(
                    (r for r in candidates if r.flow_attempt == node.attempt), None)
            elif node.reused_from_id:
                old_candidates = list(node.reused_from.task_runs.all()) if node.reused_from else []
                old_candidates.sort(key=lambda r: r.id, reverse=True)
                child = old_candidates[0] if old_candidates else None
            else:
                child = candidates[0] if candidates else None
            node._display_task_run = child
        return TaskFlowNodeRunSerializer(rows, many=True).data
