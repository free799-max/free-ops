from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .service_trees import ServiceTreeViewSet
from .sync.api import DiscoveryViewSet, RunViewSet, SourceViewSet
from .views import (
    AssetModelViewSet,
    FieldPermissionViewSet,
    FieldTemplateViewSet,
    InstanceViewSet,
    ModelFieldGroupViewSet,
    ModelFieldViewSet,
    ModelGroupViewSet,
    ModelPermissionViewSet,
    ModelRelationBindingViewSet,
    ModelRelationViewSet,
    ModelSubscriptionViewSet,
)

router = DefaultRouter()
router.register("service-trees", ServiceTreeViewSet, basename="service-tree")
router.register("sync/sources", SourceViewSet, basename="cmdb-sync-source")
router.register("sync/runs", RunViewSet, basename="cmdb-sync-run")
router.register("sync/discoveries", DiscoveryViewSet, basename="cmdb-sync-discovery")
router.register("model-groups", ModelGroupViewSet, basename="model-group")
router.register("models", AssetModelViewSet, basename="asset-model")
router.register("field-groups", ModelFieldGroupViewSet, basename="field-group")
router.register("fields", ModelFieldViewSet, basename="model-field")
router.register("field-templates", FieldTemplateViewSet, basename="field-template")
router.register("relations", ModelRelationViewSet, basename="model-relation")
router.register("relation-bindings", ModelRelationBindingViewSet,
                basename="relation-binding")
router.register("instances", InstanceViewSet, basename="instance")
router.register("subscriptions", ModelSubscriptionViewSet, basename="subscription")
router.register("model-permissions", ModelPermissionViewSet, basename="model-permission")
router.register("field-permissions", FieldPermissionViewSet, basename="field-permission")

urlpatterns = [path("", include(router.urls))]
