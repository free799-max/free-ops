from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AlertmanagerIngestView, LogsQueryView, LogsStatsView,
    MonitorAlertRuleViewSet, MonitorAlertViewSet, MonitorDatasourceViewSet,
    MonitorOverviewView, MonitorResourceViewSet, MonitorSilenceViewSet,
)

router = DefaultRouter()
router.register("datasources", MonitorDatasourceViewSet,
                basename="monitor-datasource")
router.register("resources", MonitorResourceViewSet,
                basename="monitor-resource")
router.register("alert-rules", MonitorAlertRuleViewSet,
                basename="monitor-alert-rule")
router.register("alerts", MonitorAlertViewSet, basename="monitor-alert")
router.register("silences", MonitorSilenceViewSet,
                basename="monitor-silence")

urlpatterns = [
    path("", include(router.urls)),
    path("overview/", MonitorOverviewView.as_view(), name="monitor-overview"),
    path("logs/query/", LogsQueryView.as_view(), name="monitor-logs-query"),
    path("logs/stats/", LogsStatsView.as_view(), name="monitor-logs-stats"),
    path("ingest/alertmanager/", AlertmanagerIngestView.as_view(),
         name="monitor-ingest-alertmanager"),
]
