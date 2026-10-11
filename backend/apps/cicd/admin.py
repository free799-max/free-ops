from django.contrib import admin

from .models import Pipeline, PipelineAtomicNode, PipelineTemplate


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


@admin.register(PipelineTemplate)
class PipelineTemplateAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "category", "is_builtin", "updated_at")
    list_filter = ("is_builtin", "category")
    search_fields = ("name", "description")
