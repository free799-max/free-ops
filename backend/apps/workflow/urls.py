from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CandidateStrategiesView,
    CategoryViewSet,
    FormDefinitionViewSet,
    OptionsAssetsView,
    OptionsGroupsView,
    OptionsProjectsView,
    OptionsRolesView,
    OptionsUsersView,
    ProcessInstanceViewSet,
    TaskViewSet,
    UserGroupViewSet,
    WorkflowCcViewSet,
    WorkflowDefinitionViewSet,
)

router = DefaultRouter()
router.register("categories", CategoryViewSet, basename="workflow-category")
router.register("forms", FormDefinitionViewSet, basename="workflow-form")
router.register("definitions", WorkflowDefinitionViewSet, basename="workflow-definition")
router.register("user-groups", UserGroupViewSet, basename="workflow-user-group")
router.register("instances", ProcessInstanceViewSet, basename="workflow-instance")
router.register("tasks", TaskViewSet, basename="workflow-task")
router.register("ccs", WorkflowCcViewSet, basename="workflow-cc")

urlpatterns = [
    path("options/users/", OptionsUsersView.as_view(), name="workflow-options-users"),
    path("options/roles/", OptionsRolesView.as_view(), name="workflow-options-roles"),
    path("options/groups/", OptionsGroupsView.as_view(), name="workflow-options-groups"),
    path("options/projects/", OptionsProjectsView.as_view(), name="workflow-options-projects"),
    path("options/assets/", OptionsAssetsView.as_view(), name="workflow-options-assets"),
    path(
        "candidate-strategies/",
        CandidateStrategiesView.as_view(),
        name="workflow-candidate-strategies",
    ),
    path("", include(router.urls)),
]
