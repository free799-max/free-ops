from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    ApprovalViewSet,
    StatsViewSet,
    TicketCategoryViewSet,
    TicketNotificationViewSet,
    TicketProcessViewSet,
    TicketViewSet,
)

router = DefaultRouter()
router.register("categories", TicketCategoryViewSet, basename="ticket-category")
router.register("processes", TicketProcessViewSet, basename="ticket-process")
router.register("tickets", TicketViewSet, basename="ticket")
router.register("approvals", ApprovalViewSet, basename="ticket-approval")
router.register("notifications", TicketNotificationViewSet,
                basename="ticket-notification")
router.register("stats", StatsViewSet, basename="ticket-stats")

urlpatterns = [path("", include(router.urls))]
