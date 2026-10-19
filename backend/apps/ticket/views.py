from datetime import timedelta

import django_filters

from django.db.models import Avg, Count, DurationField, ExpressionWrapper, F
from django.db.models.functions import TruncDate
from django.utils import timezone

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from apps.users.models import User

from .models import (
    Ticket,
    TicketCategory,
    TicketFlowRecord,
    TicketNotification,
    TicketProcess,
)
from .serializers import (
    TicketCategorySerializer,
    TicketCreateSerializer,
    TicketDetailSerializer,
    TicketListSerializer,
    TicketNotificationSerializer,
    TicketProcessSerializer,
)
from .services import TicketError, act, create_ticket, validate_structure


def ok(data, message="success", status_code=200):
    return Response({"code": 0, "message": message, "data": data},
                    status=status_code)


def fail(message, status_code=400, data=None):
    return Response({"code": status_code, "message": message, "data": data},
                    status=status_code)


class TicketCategoryViewSet(viewsets.ModelViewSet):
    """工单分类：全量列表（按 order），写操作限管理员。"""

    queryset = TicketCategory.objects.all()
    serializer_class = TicketCategorySerializer
    pagination_class = None
    filterset_fields = ["enabled"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]


class TicketProcessViewSet(viewsets.ModelViewSet):
    """流程定义：CRUD + 结构校验，写操作限管理员；保存即升版本。"""

    queryset = TicketProcess.objects.select_related("category", "created_by")
    serializer_class = TicketProcessSerializer
    filterset_fields = ["category", "is_active"]
    search_fields = ["name", "description"]

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def create(self, request, *args, **kwargs):
        errors = validate_structure(request.data.get("structure"))
        if errors:
            return fail("流程结构校验失败：" + "；".join(errors))
        return super().create(request, *args, **kwargs)

    def update(self, request, *args, **kwargs):
        if "structure" in request.data:
            errors = validate_structure(request.data["structure"])
            if errors:
                return fail("流程结构校验失败：" + "；".join(errors))
        return super().update(request, *args, **kwargs)

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, version=1)

    def perform_update(self, serializer):
        serializer.save(version=self.get_object().version + 1)

    @action(detail=True, methods=["post"])
    def validate(self, request, pk=None):
        """校验流程结构：body 可带 {structure}（缺省用库里的）。"""
        process = self.get_object()
        structure = request.data.get("structure", process.structure)
        errors = validate_structure(structure)
        return ok({"valid": not errors, "errors": errors})


class TicketFilter(django_filters.FilterSet):
    """工单列表过滤：状态/分类/优先级 + 创建时间范围。"""

    created_after = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="gte")
    created_before = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="lte")

    class Meta:
        model = Ticket
        fields = {"status": ["exact"], "category": ["exact"],
                  "priority": ["exact"]}


class TicketViewSet(viewsets.ModelViewSet):
    """工单：scope 列表 / 创建 / 详情 / 审批动作。"""

    filterset_class = TicketFilter
    search_fields = ["title", "sn"]
    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        return (Ticket.objects
                .select_related("category", "process", "creator")
                .prefetch_related("current_assignees", "records__operator"))

    def get_serializer_class(self):
        if self.action == "retrieve":
            return TicketDetailSerializer
        return TicketListSerializer

    def list(self, request, *args, **kwargs):
        """scope=mine（默认，我发起的）|done（我处理过）|cc（抄送我）|manage（全部，管理员）。"""
        user = request.user
        scope = request.query_params.get("scope", "mine")
        qs = self.get_queryset()
        if scope == "mine":
            qs = qs.filter(creator=user)
        elif scope == "done":
            qs = qs.filter(
                records__operator=user,
                records__action__in=(TicketFlowRecord.Action.APPROVE,
                                     TicketFlowRecord.Action.REJECT,
                                     TicketFlowRecord.Action.TRANSFER),
            ).distinct()
        elif scope == "cc":
            qs = qs.filter(id__in=TicketNotification.objects.filter(
                user=user, type=TicketNotification.Type.CC
            ).values("ticket_id"))
        elif scope == "manage":
            if not user.is_staff:
                return fail("需要管理员权限", status.HTTP_403_FORBIDDEN)
        else:
            return fail(f"未知 scope: {scope}")
        qs = self.filter_queryset(qs)
        page = self.paginate_queryset(qs)
        serializer = TicketListSerializer(
            page if page is not None else qs, many=True,
            context={"request": request})
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return ok(serializer.data)

    def create(self, request, *args, **kwargs):
        serializer = TicketCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            ticket = create_ticket(
                request.user,
                process=data["process"],
                title=data["title"],
                priority=data["priority"],
                form_data=data["form_data"],
            )
        except TicketError as e:
            return fail(e.message, e.status)
        return ok(TicketDetailSerializer(ticket, context={"request": request}
                                         ).data,
                  "已提交", status.HTTP_201_CREATED)

    def _act(self, request, pk, action, **kwargs):
        ticket = self.get_object()
        try:
            act(ticket, request.user, action,
                comment=request.data.get("comment") or "", **kwargs)
        except TicketError as e:
            return fail(e.message, e.status)
        ticket.refresh_from_db()
        return ok(TicketDetailSerializer(ticket, context={"request": request}
                                         ).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._act(request, pk, TicketFlowRecord.Action.APPROVE)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._act(request, pk, TicketFlowRecord.Action.REJECT)

    @action(detail=True, methods=["post"])
    def transfer(self, request, pk=None):
        target = None
        target_id = request.data.get("target_user")
        if target_id is not None:
            target = User.objects.filter(pk=target_id).first()
        return self._act(request, pk, TicketFlowRecord.Action.TRANSFER,
                         target_user=target)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._act(request, pk, TicketFlowRecord.Action.CANCEL)

    @action(detail=True, methods=["post"])
    def urge(self, request, pk=None):
        return self._act(request, pk, TicketFlowRecord.Action.URGE)

    @action(detail=True, methods=["post"])
    def comment(self, request, pk=None):
        return self._act(request, pk, TicketFlowRecord.Action.COMMENT)


def _paginate_list(view, qs, request):
    qs = view.filter_queryset(qs)
    page = view.paginate_queryset(qs)
    serializer = TicketListSerializer(
        page if page is not None else qs, many=True,
        context={"request": request})
    if page is not None:
        return view.get_paginated_response(serializer.data)
    return ok(serializer.data)


class ApprovalViewSet(viewsets.GenericViewSet):
    """我的审批：todo 待我审批 / done 我审批、拒绝、转交过的。"""

    serializer_class = TicketListSerializer

    def get_queryset(self):
        return (Ticket.objects
                .select_related("category", "process", "creator")
                .prefetch_related("current_assignees"))

    @action(detail=False, methods=["get"])
    def todo(self, request):
        qs = self.get_queryset().filter(status=Ticket.Status.RUNNING,
                                        current_assignees=request.user)
        return _paginate_list(self, qs, request)

    @action(detail=False, methods=["get"])
    def done(self, request):
        qs = self.get_queryset().filter(
            records__operator=request.user,
            records__action__in=(TicketFlowRecord.Action.APPROVE,
                                 TicketFlowRecord.Action.REJECT,
                                 TicketFlowRecord.Action.TRANSFER),
        ).distinct()
        return _paginate_list(self, qs, request)


class TicketNotificationViewSet(viewsets.GenericViewSet,
                                viewsets.mixins.ListModelMixin):
    """我的站内信：列表 / 未读数 / 标记已读 / 全部已读。"""

    serializer_class = TicketNotificationSerializer
    filterset_fields = ["is_read"]

    def get_queryset(self):
        return TicketNotification.objects.filter(user=self.request.user)

    @action(detail=False, methods=["get"], url_path="unread-count")
    def unread_count(self, request):
        count = self.get_queryset().filter(is_read=False).count()
        return ok({"count": count})

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        notice = self.get_object()
        if not notice.is_read:
            notice.is_read = True
            notice.save(update_fields=["is_read"])
        return ok(self.get_serializer(notice).data)

    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        count = self.get_queryset().filter(is_read=False).update(is_read=True)
        return ok({"count": count})


class StatsViewSet(viewsets.GenericViewSet):
    """工单统计总览：所有登录用户可读。"""

    @action(detail=False, methods=["get"])
    def overview(self, request):
        qs = Ticket.objects.all()
        status_counts = dict(
            qs.values_list("status").annotate(c=Count("id")))
        today = timezone.localdate()
        duration = ExpressionWrapper(F("finished_at") - F("created_at"),
                                     output_field=DurationField())
        avg = (qs.filter(status=Ticket.Status.COMPLETED,
                         finished_at__isnull=False)
               .aggregate(avg=Avg(duration))["avg"])
        avg_hours = round(avg.total_seconds() / 3600, 1) if avg else 0.0

        status_labels = dict(Ticket.Status.choices)
        by_status = [{"status": s, "label": label,
                      "count": status_counts.get(s, 0)}
                     for s, label in Ticket.Status.choices]
        by_category = [
            {"name": row["category__name"] or "未分类", "count": row["c"]}
            for row in qs.values("category__name").annotate(c=Count("id"))
        ]
        by_priority = [
            {"priority": row["priority"],
             "label": dict(Ticket.Priority.choices).get(row["priority"],
                                                        row["priority"]),
             "count": row["c"]}
            for row in qs.values("priority").annotate(c=Count("id"))
        ]

        start = today - timedelta(days=29)
        created_map = {
            row["d"].isoformat(): row["c"]
            for row in qs.filter(created_at__date__gte=start)
            .annotate(d=TruncDate("created_at")).values("d")
            .annotate(c=Count("id"))
        }
        done_map = {
            row["d"].isoformat(): row["c"]
            for row in qs.filter(finished_at__date__gte=start)
            .annotate(d=TruncDate("finished_at")).values("d")
            .annotate(c=Count("id"))
        }
        trend = []
        for i in range(30):
            day = (start + timedelta(days=i)).isoformat()
            trend.append({"date": day, "created": created_map.get(day, 0),
                          "completed": done_map.get(day, 0)})

        top_handlers = list(
            TicketFlowRecord.objects
            .filter(action=TicketFlowRecord.Action.APPROVE,
                    operator__isnull=False)
            .values("operator_name").annotate(count=Count("id"))
            .order_by("-count")[:10]
            .values(name=F("operator_name"), count=F("count")))

        return ok({
            "total": qs.count(),
            "running": status_counts.get(Ticket.Status.RUNNING, 0),
            "completed": status_counts.get(Ticket.Status.COMPLETED, 0),
            "rejected": status_counts.get(Ticket.Status.REJECTED, 0),
            "canceled": status_counts.get(Ticket.Status.CANCELED, 0),
            "today_created": qs.filter(created_at__date=today).count(),
            "avg_hours": avg_hours,
            "by_status": by_status,
            "by_category": by_category,
            "by_priority": by_priority,
            "trend": trend,
            "top_handlers": top_handlers,
        })
