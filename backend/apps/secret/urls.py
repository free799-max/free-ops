from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    CredentialTemplateViewSet,
    SecretAccessLogViewSet,
    SecretBindingViewSet,
    SecretResourceViewSet,
    SecretViewSet,
)

router = DefaultRouter()
router.register("secrets", SecretViewSet, basename="secret")
router.register("resources", SecretResourceViewSet,
                basename="secret-resource")
router.register("bindings", SecretBindingViewSet, basename="secret-binding")
router.register("templates", CredentialTemplateViewSet,
                basename="credential-template")
router.register("access-logs", SecretAccessLogViewSet,
                basename="secret-access-log")

urlpatterns = [path("", include(router.urls))]
