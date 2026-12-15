from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AiModelConfigViewSet, AssistantHealthView, AssistantSessionViewSet,
    chat_view, confirm_view, sse_probe,
)

router = DefaultRouter()
router.register("models", AiModelConfigViewSet, basename="assistant-model")
router.register("sessions", AssistantSessionViewSet, basename="assistant-session")

urlpatterns = [
    path("", include(router.urls)),
    path("sessions/<uuid:session_id>/chat/", chat_view, name="assistant-chat"),
    path("actions/<uuid:action_id>/confirm/", confirm_view,
         name="assistant-confirm"),
    path("health/", AssistantHealthView.as_view(), name="assistant-health"),
    path("sse-probe/", sse_probe, name="assistant-sse-probe"),
]
