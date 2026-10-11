from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import NotifyChannelViewSet, NotifyRecordViewSet

router = DefaultRouter()
router.register("channels", NotifyChannelViewSet)
router.register("records", NotifyRecordViewSet)

urlpatterns = [
    path("", include(router.urls)),
]
