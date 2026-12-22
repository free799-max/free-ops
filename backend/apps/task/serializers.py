import re

from django.utils import timezone
from rest_framework import serializers

from apps.secret.models import Secret

from .models import (
    TaskArtifact, TaskEnvironment, TaskInventory, TaskLog, TaskProject,
    TaskRepository, TaskRun, TaskSchedule, TaskStep, TaskTemplate, WorkPool, TaskWorker,
)
from .services import internal
from .services.cron import CronError, next_run_time, validate_cron
from .services.inventory import (
    TargetValidationError, normalize_target_hosts, validate_target_hosts,
)
from .services.variables import VariableError, validate_schema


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
            "environment", "environment_name", "variable_schema",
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
        source="template.name", read_only=True)

    class Meta:
        model = TaskSchedule
        fields = ["id", "template", "template_name", "name", "cron",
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
        template = attrs.get("template") or getattr(self.instance, "template", None)
        targets = attrs.get(
            "target_hosts", getattr(self.instance, "target_hosts", []))
        if template is not None:
            request = self.context.get("request")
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
                if attrs.get("overlap_policy", getattr(self.instance, "overlap_policy", "skip")) == "queue":
                    raise serializers.ValidationError("请使用跳过或取消上一次")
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
