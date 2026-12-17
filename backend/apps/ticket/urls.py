from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AlertIntakeView,
    AttachmentDownloadView,
    BusinessCalendarViewSet,
    SLAPolicyViewSet,
    TicketAssignmentRuleViewSet,
    TicketNotificationViewSet,
    TicketStatsOverviewView,
    TicketTypeViewSet,
    TicketViewSet,
)

router = DefaultRouter()
router.register("calendars", BusinessCalendarViewSet, basename="ticket-calendar")
router.register("sla-policies", SLAPolicyViewSet, basename="ticket-sla-policy")
router.register("types", TicketTypeViewSet, basename="ticket-type")
router.register(
    "assignment-rules", TicketAssignmentRuleViewSet, basename="ticket-assignment-rule"
)
router.register("tickets", TicketViewSet, basename="ticket")
router.register(
    "notifications", TicketNotificationViewSet, basename="ticket-notification"
)

urlpatterns = [
    path("stats/overview/", TicketStatsOverviewView.as_view(), name="ticket-stats-overview"),
    path("intake/alert/", AlertIntakeView.as_view(), name="ticket-intake-alert"),
    path(
        "attachments/<int:pk>/download/",
        AttachmentDownloadView.as_view(),
        name="ticket-attachment-download",
    ),
    path("", include(router.urls)),
]
