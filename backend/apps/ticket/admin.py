from django.contrib import admin

from .models import (
    Ticket,
    TicketCategory,
    TicketFlowRecord,
    TicketNotification,
    TicketProcess,
)


@admin.register(TicketCategory)
class TicketCategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "name", "icon", "order", "enabled",
                    "updated_at")
    list_filter = ("enabled",)
    search_fields = ("code", "name")


@admin.register(TicketProcess)
class TicketProcessAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "category", "version", "is_active",
                    "created_by", "updated_at")
    list_filter = ("is_active", "category")
    search_fields = ("name", "description")


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = ("id", "sn", "title", "category", "process_name",
                    "priority", "status", "current_node_name", "creator",
                    "created_at", "finished_at")
    list_filter = ("status", "priority", "category")
    search_fields = ("sn", "title")


@admin.register(TicketFlowRecord)
class TicketFlowRecordAdmin(admin.ModelAdmin):
    list_display = ("id", "ticket", "node_name", "action", "operator_name",
                    "created_at")
    list_filter = ("action",)
    search_fields = ("ticket__sn", "ticket__title", "operator_name")


@admin.register(TicketNotification)
class TicketNotificationAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "type", "title", "is_read", "created_at")
    list_filter = ("type", "is_read")
    search_fields = ("title", "content")
