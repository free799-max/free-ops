from django.contrib import admin

from .models import (
    AiModelConfig, AssistantMessage, AssistantPendingAction,
    AssistantSession, AssistantToolCall,
)


@admin.register(AiModelConfig)
class AiModelConfigAdmin(admin.ModelAdmin):
    list_display = ("name", "provider", "model", "base_url", "is_default",
                    "enabled", "last_test_ok", "updated_at")
    list_filter = ("provider", "enabled", "is_default")
    search_fields = ("name", "model", "base_url")


@admin.register(AssistantSession)
class AssistantSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "title", "archived", "updated_at")
    search_fields = ("title", "user__username")
    list_filter = ("archived",)


@admin.register(AssistantMessage)
class AssistantMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "session", "role", "created_at")
    list_filter = ("role",)


@admin.register(AssistantToolCall)
class AssistantToolCallAdmin(admin.ModelAdmin):
    list_display = ("tool_name", "session", "ok", "latency_ms", "created_at")
    list_filter = ("ok", "tool_name")


@admin.register(AssistantPendingAction)
class AssistantPendingActionAdmin(admin.ModelAdmin):
    list_display = ("title", "user", "status", "created_at", "expires_at")
    list_filter = ("status",)
