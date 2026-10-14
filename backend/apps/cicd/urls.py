from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    AppConfigViewSet,
    AppContainerTemplateViewSet,
    AppDeployConfigViewSet,
    AppEnvVarViewSet,
    AppResourceTemplateViewSet,
    AppTemplateViewSet,
    BuildBaseImageViewSet,
    BuildNodeViewSet,
    BuildRegionViewSet,
    BuildRuntimeViewSet,
    CmdbResourceMappingViewSet,
    GitConfigViewSet,
    JenkinsAgentViewSet,
    JenkinsCloudViewSet,
    JenkinsInstanceViewSet,
    JenkinsJobTemplateViewSet,
    JenkinsPodTemplateViewSet,
    ObjectStorageViewSet,
    PipelineAtomicNodeViewSet,
    PipelineViewSet,
    ReleasePlanViewSet,
    ReleaseRecordViewSet,
)

router = DefaultRouter()
router.register("pipelines", PipelineViewSet, basename="pipeline")
router.register("atomic-nodes", PipelineAtomicNodeViewSet,
                basename="pipeline-atomic-node")
router.register("app-templates", AppTemplateViewSet, basename="app-template")
router.register("container-templates", AppContainerTemplateViewSet,
                basename="container-template")
router.register("resource-templates", AppResourceTemplateViewSet,
                basename="resource-template")
router.register("app-configs", AppConfigViewSet, basename="app-config")
router.register("deploy-configs", AppDeployConfigViewSet,
                basename="app-deploy-config")
router.register("env-vars", AppEnvVarViewSet, basename="app-env-var")
router.register("build-regions", BuildRegionViewSet, basename="build-region")
router.register("jenkins-instances", JenkinsInstanceViewSet,
                basename="jenkins-instance")
router.register("jenkins-clouds", JenkinsCloudViewSet,
                basename="jenkins-cloud")
router.register("jenkins-agents", JenkinsAgentViewSet,
                basename="jenkins-agent")
router.register("jenkins-job-templates", JenkinsJobTemplateViewSet,
                basename="jenkins-job-template")
router.register("jenkins-pod-templates", JenkinsPodTemplateViewSet,
                basename="jenkins-pod-template")
router.register("git-configs", GitConfigViewSet, basename="git-config")
router.register("build-nodes", BuildNodeViewSet, basename="build-node")
router.register("build-runtimes", BuildRuntimeViewSet,
                basename="build-runtime")
router.register("base-images", BuildBaseImageViewSet,
                basename="build-base-image")
router.register("resource-mappings", CmdbResourceMappingViewSet,
                basename="resource-mapping")
router.register("release-plans", ReleasePlanViewSet, basename="release-plan")
router.register("release-records", ReleaseRecordViewSet,
                basename="release-record")
router.register("object-storages", ObjectStorageViewSet,
                basename="object-storage")

urlpatterns = [path("", include(router.urls))]
