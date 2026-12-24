from django.contrib import admin

from .models import (
    TaskArtifact, TaskEnvironment, TaskFlow, TaskFlowRun, TaskFlowVersion,
    TaskInventory, TaskLog, TaskProject,
    TaskRepository, TaskRun, TaskSchedule, TaskStep, TaskTemplate,
)


@admin.register(TaskFlow)
class TaskFlowAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "project", "enabled", "published_version")
    list_filter = ("project", "enabled")


@admin.register(TaskFlowVersion)
class TaskFlowVersionAdmin(admin.ModelAdmin):
    list_display = ("flow", "version", "published_by", "published_at")


@admin.register(TaskFlowRun)
class TaskFlowRunAdmin(admin.ModelAdmin):
    list_display = ("id", "flow_name", "version", "status", "trigger_type", "created_at")
    list_filter = ("status", "trigger_type")


@admin.register(TaskProject)
class TaskProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "description", "created_at")


@admin.register(TaskRepository)
class TaskRepositoryAdmin(admin.ModelAdmin):
    list_display = ("name", "project", "provider", "git_url")
    list_filter = ("provider", "project")


@admin.register(TaskEnvironment)
class TaskEnvironmentAdmin(admin.ModelAdmin):
    list_display = ("name", "project", "updated_at")
    list_filter = ("project",)


@admin.register(TaskInventory)
class TaskInventoryAdmin(admin.ModelAdmin):
    list_display = ("name", "project", "inventory_type")
    list_filter = ("inventory_type", "project")


@admin.register(TaskTemplate)
class TaskTemplateAdmin(admin.ModelAdmin):
    list_display = ("name", "project", "engine", "repository", "enabled")
    list_filter = ("engine", "enabled", "project")


@admin.register(TaskRun)
class TaskRunAdmin(admin.ModelAdmin):
    list_display = ("id", "template_name", "engine", "status", "mode",
                    "trigger_type", "queued_at", "finished_at")
    list_filter = ("status", "engine", "mode", "trigger_type")
    search_fields = ("template_name", "commit_sha")


@admin.register(TaskStep)
class TaskStepAdmin(admin.ModelAdmin):
    list_display = ("run", "phase", "status", "started_at", "finished_at")
    list_filter = ("phase", "status")


@admin.register(TaskLog)
class TaskLogAdmin(admin.ModelAdmin):
    list_display = ("run", "seq", "stream", "created_at")
    list_filter = ("stream",)


@admin.register(TaskArtifact)
class TaskArtifactAdmin(admin.ModelAdmin):
    list_display = ("run", "kind", "path", "size", "created_at")


@admin.register(TaskSchedule)
class TaskScheduleAdmin(admin.ModelAdmin):
    list_display = ("name", "template", "cron", "enabled", "next_run_at")
    list_filter = ("enabled", "overlap_policy")
