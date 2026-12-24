from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    TaskEnvironmentViewSet, TaskFlowRunViewSet, TaskFlowVersionViewSet,
    TaskFlowViewSet, TaskInventoryViewSet, TaskProjectViewSet,
    TaskRepositoryViewSet, TaskRunViewSet, TaskScheduleViewSet,
    TaskTemplateViewSet, WorkPoolViewSet,
)

router = DefaultRouter()
router.register("pools", WorkPoolViewSet, basename="task-pool")
router.register("projects", TaskProjectViewSet, basename="task-project")
router.register("repositories", TaskRepositoryViewSet,
                basename="task-repository")
router.register("environments", TaskEnvironmentViewSet,
                basename="task-environment")
router.register("inventories", TaskInventoryViewSet,
                basename="task-inventory")
router.register("templates", TaskTemplateViewSet, basename="task-template")
router.register("flows", TaskFlowViewSet, basename="task-flow")
router.register("flow-versions", TaskFlowVersionViewSet, basename="task-flow-version")
router.register("flow-runs", TaskFlowRunViewSet, basename="task-flow-run")
router.register("runs", TaskRunViewSet, basename="task-run")
router.register("schedules", TaskScheduleViewSet, basename="task-schedule")

urlpatterns = [path("", include(router.urls))]
