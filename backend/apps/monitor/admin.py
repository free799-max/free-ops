from django.contrib import admin

from .models import (
    MonitorAlert, MonitorAlertLog, MonitorAlertRule, MonitorDatasource,
    MonitorResource, MonitorSilence,
)


@admin.register(MonitorDatasource)
class MonitorDatasourceAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "base_url", "enabled", "is_default")
    list_filter = ("kind", "enabled")


@admin.register(MonitorResource)
class MonitorResourceAdmin(admin.ModelAdmin):
    list_display = ("name", "scope", "kind", "last_status", "enabled")
    list_filter = ("scope", "kind", "last_status", "enabled")
    search_fields = ("name",)


@admin.register(MonitorAlertRule)
class MonitorAlertRuleAdmin(admin.ModelAdmin):
    list_display = ("name", "scope", "kind", "severity",
                    "enabled", "last_state")
    list_filter = ("scope", "kind", "severity", "enabled", "last_state")


@admin.register(MonitorAlert)
class MonitorAlertAdmin(admin.ModelAdmin):
    list_display = ("summary", "severity", "status", "scope", "started_at")
    list_filter = ("status", "severity", "scope", "source")


@admin.register(MonitorAlertLog)
class MonitorAlertLogAdmin(admin.ModelAdmin):
    list_display = ("alert", "action", "detail", "created_at")
    list_filter = ("action",)


@admin.register(MonitorSilence)
class MonitorSilenceAdmin(admin.ModelAdmin):
    list_display = ("name", "scope", "starts_at", "ends_at", "enabled")
    list_filter = ("enabled", "scope")
