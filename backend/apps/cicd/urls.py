from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AppConfigViewSet,
    AppDeployConfigViewSet,
    AppEnvVarViewSet,
    BuildNodeViewSet,
    BuildRegionViewSet,
    BuildRuntimeViewSet,
    JenkinsInstanceViewSet,
    PipelineTemplateViewSet,
    PipelineViewSet,
)

router = DefaultRouter()
router.register("pipelines", PipelineViewSet, basename="pipeline")
router.register("templates", PipelineTemplateViewSet, basename="pipeline-template")
router.register("app-configs", AppConfigViewSet, basename="app-config")
router.register("deploy-configs", AppDeployConfigViewSet,
                basename="app-deploy-config")
router.register("env-vars", AppEnvVarViewSet, basename="app-env-var")
router.register("build-regions", BuildRegionViewSet, basename="build-region")
router.register("jenkins-instances", JenkinsInstanceViewSet,
                basename="jenkins-instance")
router.register("build-nodes", BuildNodeViewSet, basename="build-node")
router.register("build-runtimes", BuildRuntimeViewSet,
                basename="build-runtime")

urlpatterns = [path("", include(router.urls))]
