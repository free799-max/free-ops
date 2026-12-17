from django.apps import AppConfig


class TicketConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.ticket"
    verbose_name = "工单"

    def ready(self):
        from . import handlers  # noqa: F401 注册工单流程回调
