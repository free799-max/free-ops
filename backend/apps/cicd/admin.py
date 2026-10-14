from django.contrib import admin

from .models import ObjectStorage, Pipeline, PipelineAtomicNode


@admin.register(Pipeline)
class PipelineAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "is_active", "created_by", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("name", "description")


@admin.register(PipelineAtomicNode)
class PipelineAtomicNodeAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "name", "sort", "is_active", "updated_at")
    list_filter = ("is_active",)
    search_fields = ("code", "name", "description")


@admin.register(ObjectStorage)
class ObjectStorageAdmin(admin.ModelAdmin):
    # secret_key 不出现在列表页，仅在编辑页维护
    list_display = ("id", "name", "origin", "env", "endpoint", "bucket",
                    "is_active")
    list_filter = ("storage_type", "is_active")
    search_fields = ("name", "endpoint", "bucket")
