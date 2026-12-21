import re

from django.utils import timezone
from rest_framework import serializers

from apps.secret.models import Secret

from .models import (
    TaskArtifact, TaskEnvironment, TaskInventory, TaskLog, TaskProject,
    TaskRepository, TaskRun, TaskSchedule, TaskStep, TaskTemplate, WorkPool, TaskWorker,
)
from .services.cron import CronError, next_run_time, validate_cron
from .services.inventory import (
    TargetValidationError, normalize_target_hosts, validate_target_hosts,
)
from .services.variables import validate_schema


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
        source="repository.name", read_only=True)
    environment_name = serializers.SerializerMethodField()

    class Meta:
        model = TaskTemplate
        fields = [
            "id", "project", "project_name", "name", "engine", "repository",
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
        repository = attrs.get("repository") or getattr(
            self.instance, "repository", None)
        project = attrs.get("project") or getattr(self.instance, "project", None)
        if repository and project and repository.project_id != project.id:
            raise serializers.ValidationError(
                {"repository": "仓库必须属于同一个项目"})
        environment = attrs.get("environment") or getattr(
            self.instance, "environment", None)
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
