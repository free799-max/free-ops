from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from .models import NotifyChannel, NotifyRecord
from .senders import notify_send
from .serializers import NotifyChannelSerializer, NotifyRecordSerializer


class NotifyChannelViewSet(viewsets.ModelViewSet):
    queryset = NotifyChannel.objects.select_related("created_by")
    serializer_class = NotifyChannelSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        channel = self.get_object()
        now = timezone.localtime(timezone.now())
        results = notify_send(
            [channel],
            title="测试消息",
            content=(f"渠道「{channel.name}」连通性测试\n"
                     f"时间: {now:%Y-%m-%d %H:%M:%S}"),
            source="notify.test")
        return Response({"code": 0, "message": "success", "data": results})


class NotifyRecordViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = NotifyRecord.objects.select_related("channel")
    serializer_class = NotifyRecordSerializer
    filterset_fields = ["channel", "status"]
