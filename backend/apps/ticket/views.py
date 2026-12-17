"""工单模块 API。"""

from __future__ import annotations

from datetime import timedelta

from django.http import FileResponse
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import MethodNotAllowed, NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.workflow.permissions import IsConfigAdminOrReadOnly

from .models import (
    BusinessCalendar,
    SLAPolicy,
    Ticket,
    TicketAssignmentRule,
    TicketNotification,
    TicketType,
)
from .permissions import can_handle_ticket, can_view_ticket, visible_tickets_qs
from .serializers import (
    AssetLinkSerializer,
    BusinessCalendarSerializer,
    CommentCreateSerializer,
    LinkCreateSerializer,
    SLAPolicySerializer,
    TicketAssignmentRuleSerializer,
    TicketAssetSerializer,
    TicketAttachmentSerializer,
    TicketCommentSerializer,
    TicketCreateSerializer,
    TicketDetailSerializer,
    TicketLinkSerializer,
    TicketListSerializer,
    TicketNotificationSerializer,
    TicketTimelineSerializer,
    TicketTypeSerializer,
    TicketUpdateSerializer,
)
from .services import (
    TicketError,
    add_comment,
    assign_ticket,
    cancel_ticket,
    claim_ticket,
    close_ticket,
    create_ticket,
    intake_alert,
    link_asset,
    link_ticket,
    reopen_ticket,
    resolve_ticket,
    resume_ticket,
    set_pending,
    update_ticket,
    upload_attachment,
)


class BusinessCalendarViewSet(viewsets.ModelViewSet):
    queryset = BusinessCalendar.objects.all()
    serializer_class = BusinessCalendarSerializer
    permission_classes = [IsConfigAdminOrReadOnly]
    search_fields = ["name"]
    filterset_fields = ["enabled"]


class SLAPolicyViewSet(viewsets.ModelViewSet):
    queryset = SLAPolicy.objects.select_related("calendar").all()
    serializer_class = SLAPolicySerializer
    permission_classes = [IsConfigAdminOrReadOnly]
    search_fields = ["name", "description"]
    filterset_fields = ["enabled"]


class TicketTypeViewSet(viewsets.ModelViewSet):
    queryset = TicketType.objects.select_related(
        "workflow_definition", "form", "sla_policy"
    ).prefetch_related("notify_channels").all()
    serializer_class = TicketTypeSerializer
    permission_classes = [IsConfigAdminOrReadOnly]
    search_fields = ["code", "name", "description"]
    filterset_fields = ["category", "is_active"]
    ordering_fields = ["id", "sort", "created_at"]


class TicketAssignmentRuleViewSet(viewsets.ModelViewSet):
    queryset = TicketAssignmentRule.objects.select_related(
        "assignee", "assignee_group"
    ).all()
    serializer_class = TicketAssignmentRuleSerializer
    permission_classes = [IsConfigAdminOrReadOnly]
    search_fields = ["name"]
    filterset_fields = ["enabled"]


def _split_param(value: str | None) -> list[str]:
    return [item.strip() for item in (value or "").split(",") if item.strip()]


def compute_ticket_stats(user) -> dict:
    qs = visible_tickets_qs(user)
    now = timezone.now()
    total = qs.count()
    by_status = list(
        qs.values("status").annotate(count=Count("id")).order_by("status")
    )
    by_priority = list(
        qs.values("priority").annotate(count=Count("id")).order_by("priority")
    )
    by_type = list(
        qs.values("type__id", "type__name", "type__category")
        .annotate(count=Count("id"))
        .order_by("-count")[:10]
    )
    active_statuses = ["pending_approval", "open", "in_progress", "pending"]
    overdue_qs = (
        qs.exclude(status__in=["resolved", "closed", "canceled", "rejected"])
        .filter(sla_paused_at__isnull=True)
        .filter(
            Q(response_breached=True)
            | Q(resolve_breached=True)
            | Q(sla_breached=True)
            | Q(response_due_at__lte=now, first_response_at__isnull=True)
            | Q(resolve_due_at__lte=now)
        )
    )
    return {
        "total": total,
        "active": qs.filter(status__in=active_statuses).count(),
        "overdue": overdue_qs.count(),
        "my_assigned": qs.filter(assignee=user, status__in=active_statuses).count(),
        "my_reported": qs.filter(reporter=user, status__in=active_statuses).count(),
        "unassigned": qs.filter(
            assignee__isnull=True, status__in=["open", "pending_approval"]
        ).count(),
        "recent_created": qs.filter(created_at__gte=now - timedelta(days=7)).count(),
        "recent_resolved": qs.filter(resolved_at__gte=now - timedelta(days=7)).count(),
        "by_status": by_status,
        "by_priority": by_priority,
        "by_type": [
            {
                "type_id": item["type__id"],
                "name": item["type__name"],
                "category": item["type__category"],
                "count": item["count"],
            }
            for item in by_type
        ],
    }


class TicketStatsOverviewView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(compute_ticket_stats(request.user))


class TicketViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = TicketListSerializer
    search_fields = ["ticket_no", "title", "description", "form_data"]
    ordering_fields = ["id", "created_at", "updated_at", "priority", "resolve_due_at"]

    def get_queryset(self):
        user = self.request.user
        qs = visible_tickets_qs(user).select_related(
            "type",
            "reporter",
            "assignee",
            "assignee_group",
            "project__model",
            "sla_policy",
            "workflow_instance",
            "alert",
        ).prefetch_related("watchers", "project__values__field")
        if self.action == "retrieve":
            qs = qs.prefetch_related(
                "timeline__actor",
                "comments__author",
                "comments__attachments__uploader",
                "attachments__uploader",
                "links_out__to_ticket",
                "links_out__created_by",
                "ticket_assets__asset__model",
                "ticket_assets__asset__values__field",
            )
        params = self.request.query_params
        status_param = params.get("status")
        if status_param:
            qs = qs.filter(status__in=_split_param(status_param))
        priority = params.get("priority")
        if priority:
            qs = qs.filter(priority__in=_split_param(priority))
        type_id = params.get("type")
        if type_id:
            qs = qs.filter(type_id=type_id)
        category = params.get("category")
        if category:
            qs = qs.filter(type__category=category)
        assignee = params.get("assignee")
        if assignee:
            if assignee == "me":
                qs = qs.filter(assignee=user)
            elif assignee == "none":
                qs = qs.filter(assignee__isnull=True)
            else:
                qs = qs.filter(assignee_id=assignee)
        reporter = params.get("reporter")
        if reporter:
            if reporter == "me":
                qs = qs.filter(reporter=user)
            else:
                qs = qs.filter(reporter_id=reporter)
        group = params.get("group")
        if group:
            qs = qs.filter(assignee_group_id=group)
        project = params.get("project")
        if project:
            qs = qs.filter(project_id=project)
        source = params.get("source")
        if source:
            qs = qs.filter(source=source)
        workflow_status = params.get("workflow_status")
        if workflow_status:
            qs = qs.filter(workflow_status=workflow_status)
        if params.get("unassigned") in ("1", "true", "yes"):
            qs = qs.filter(assignee__isnull=True)
        overdue = params.get("overdue")
        if overdue in ("1", "true", "yes"):
            now = timezone.now()
            qs = (
                qs.exclude(status__in=["resolved", "closed", "canceled", "rejected"])
                .filter(sla_paused_at__isnull=True)
                .filter(
                    Q(response_breached=True)
                    | Q(resolve_breached=True)
                    | Q(sla_breached=True)
                    | Q(response_due_at__lte=now, first_response_at__isnull=True)
                    | Q(resolve_due_at__lte=now)
                )
            )
        created_from = params.get("created_from")
        if created_from:
            qs = qs.filter(created_at__date__gte=created_from)
        created_to = params.get("created_to")
        if created_to:
            qs = qs.filter(created_at__date__lte=created_to)
        return qs.distinct()

    def get_serializer_class(self):
        if self.action == "retrieve":
            return TicketDetailSerializer
        return TicketListSerializer

    def _detail_data(self, ticket: Ticket):
        ticket = self.get_queryset().filter(pk=ticket.pk).first() or ticket
        return TicketDetailSerializer(ticket, context={"request": self.request}).data

    def create(self, request, *args, **kwargs):
        serializer = TicketCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            ticket = create_ticket(
                request.user,
                serializer.validated_data,
                source="web",
                reporter=request.user,
            )
        except TicketError as exc:
            raise ValidationError(str(exc))
        return Response(
            self._detail_data(ticket), status=status.HTTP_201_CREATED
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop("partial", False)
        ticket = self.get_object()
        serializer = TicketUpdateSerializer(
            data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        try:
            ticket = update_ticket(ticket, request.user, serializer.validated_data)
        except TicketError as exc:
            raise ValidationError(str(exc))
        return Response(self._detail_data(ticket))

    def partial_update(self, request, *args, **kwargs):
        kwargs["partial"] = True
        return self.update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        raise MethodNotAllowed("DELETE", detail="工单不支持删除，请使用取消或关闭")

    def _action_call(self, fn, *args, **kwargs):
        try:
            ticket = fn(*args, **kwargs)
        except TicketError as exc:
            raise ValidationError(str(exc))
        return Response(self._detail_data(ticket))

    @action(detail=True, methods=["get", "post"], url_path="comments")
    def comments(self, request, pk=None):
        ticket = self.get_object()
        if request.method == "GET":
            qs = ticket.comments.select_related("author").prefetch_related(
                "attachments__uploader"
            )
            if not can_handle_ticket(request.user, ticket):
                qs = qs.filter(is_internal=False)
            return Response(
                TicketCommentSerializer(qs.order_by("id"), many=True).data
            )
        serializer = CommentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            comment = add_comment(
                ticket,
                request.user,
                serializer.validated_data["content"],
                is_internal=serializer.validated_data.get("is_internal", False),
            )
        except TicketError as exc:
            raise ValidationError(str(exc))
        comment = ticket.comments.select_related("author").prefetch_related(
            "attachments__uploader"
        ).get(pk=comment.pk)
        return Response(
            TicketCommentSerializer(comment).data, status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=["get", "post"], url_path="attachments")
    def attachments(self, request, pk=None):
        ticket = self.get_object()
        if request.method == "GET":
            qs = ticket.attachments.select_related("uploader").order_by("id")
            return Response(TicketAttachmentSerializer(qs, many=True).data)
        file = request.FILES.get("file")
        if file is None:
            raise ValidationError("请上传文件")
        comment_id = request.data.get("comment_id")
        try:
            attachment = upload_attachment(
                ticket,
                request.user,
                file,
                comment_id=int(comment_id) if comment_id else None,
            )
        except TicketError as exc:
            raise ValidationError(str(exc))
        attachment = ticket.attachments.select_related("uploader").get(
            pk=attachment.pk
        )
        return Response(
            TicketAttachmentSerializer(attachment).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["get"], url_path="timeline")
    def timeline(self, request, pk=None):
        ticket = self.get_object()
        qs = ticket.timeline.select_related("actor").order_by("id")
        return Response(TicketTimelineSerializer(qs, many=True).data)

    @action(detail=True, methods=["get", "post"], url_path="links")
    def links(self, request, pk=None):
        ticket = self.get_object()
        if request.method == "GET":
            qs = ticket.links_out.select_related(
                "from_ticket", "to_ticket", "created_by"
            ).order_by("id")
            return Response(TicketLinkSerializer(qs, many=True).data)
        serializer = LinkCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            link = link_ticket(
                ticket,
                serializer.validated_data["to_ticket"],
                serializer.validated_data.get("link_type", "related"),
                request.user,
            )
        except TicketError as exc:
            raise ValidationError(str(exc))
        link = ticket.links_out.select_related(
            "from_ticket", "to_ticket", "created_by"
        ).get(pk=link.pk)
        return Response(
            TicketLinkSerializer(link).data, status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=["get", "post", "delete"], url_path="assets")
    def assets(self, request, pk=None):
        ticket = self.get_object()
        if request.method == "GET":
            qs = ticket.ticket_assets.select_related(
                "asset__model"
            ).prefetch_related("asset__values__field").order_by("id")
            return Response(TicketAssetSerializer(qs, many=True).data)
        if request.method == "DELETE":
            asset_id = request.data.get("asset_id") or request.query_params.get("asset_id")
            relation = request.data.get("relation") or request.query_params.get("relation") or "affected"
            if not asset_id:
                raise ValidationError("缺少 asset_id")
            deleted, _ = ticket.ticket_assets.filter(
                asset_id=asset_id, relation=relation
            ).delete()
            return Response({"deleted": deleted})
        serializer = AssetLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            link = link_asset(
                ticket,
                serializer.validated_data["asset_id"],
                serializer.validated_data.get("relation", "affected"),
                request.user,
            )
        except TicketError as exc:
            raise ValidationError(str(exc))
        link = ticket.ticket_assets.select_related(
            "asset__model"
        ).prefetch_related("asset__values__field").get(pk=link.pk)
        return Response(
            TicketAssetSerializer(link).data, status=status.HTTP_201_CREATED
        )

    @action(detail=True, methods=["post"])
    def claim(self, request, pk=None):
        ticket = self.get_object()
        return self._action_call(claim_ticket, ticket, request.user)

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        ticket = self.get_object()
        data = request.data or {}
        return self._action_call(
            assign_ticket,
            ticket,
            request.user,
            assignee_id=data.get("assignee_id"),
            group_id=data.get("group_id"),
            comment=data.get("comment", ""),
        )

    @action(detail=True, methods=["post"])
    def pending(self, request, pk=None):
        ticket = self.get_object()
        data = request.data or {}
        return self._action_call(
            set_pending,
            ticket,
            request.user,
            reason=data.get("reason", ""),
            note=data.get("note", ""),
        )

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        ticket = self.get_object()
        return self._action_call(resume_ticket, ticket, request.user)

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        ticket = self.get_object()
        data = request.data or {}
        note = data.get("note") or data.get("resolution_note") or ""
        return self._action_call(
            resolve_ticket, ticket, request.user, note=note
        )

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        ticket = self.get_object()
        data = request.data or {}
        return self._action_call(
            close_ticket, ticket, request.user, comment=data.get("comment", "")
        )

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        ticket = self.get_object()
        data = request.data or {}
        return self._action_call(
            reopen_ticket, ticket, request.user, reason=data.get("reason", "")
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        ticket = self.get_object()
        data = request.data or {}
        return self._action_call(
            cancel_ticket, ticket, request.user, reason=data.get("reason", "")
        )

    @action(detail=False, methods=["get"])
    def stats(self, request):
        return Response(compute_ticket_stats(request.user))


class AttachmentDownloadView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        from .models import TicketAttachment

        attachment = (
            TicketAttachment.objects.select_related("ticket", "ticket__type")
            .filter(pk=pk)
            .first()
        )
        if attachment is None:
            raise NotFound("附件不存在")
        if not can_view_ticket(request.user, attachment.ticket):
            raise NotFound("附件不存在")
        try:
            file_obj = attachment.file.open("rb")
        except FileNotFoundError:
            raise NotFound("附件文件不存在")
        return FileResponse(
            file_obj,
            as_attachment=True,
            filename=attachment.original_name or "attachment",
            content_type=attachment.content_type or "application/octet-stream",
        )


class AlertIntakeView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            ticket, created = intake_alert(request.data or {}, user=None)
        except TicketError as exc:
            raise ValidationError(str(exc))
        ticket = (
            Ticket.objects.select_related("type", "reporter", "assignee", "project")
            .filter(pk=ticket.pk)
            .first()
        )
        payload = {
            "created": created,
            "ticket": TicketListSerializer(
                ticket, context={"request": request}
            ).data,
        }
        return Response(
            payload, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )


class TicketNotificationViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = TicketNotificationSerializer

    def get_queryset(self):
        return TicketNotification.objects.filter(user=self.request.user).select_related(
            "ticket"
        )

    @action(detail=False, methods=["get"], url_path="unread_count")
    def unread_count(self, request):
        count = TicketNotification.objects.filter(
            user=request.user, is_read=False
        ).count()
        return Response({"count": count})

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        notification = self.get_object()
        if not notification.is_read:
            notification.is_read = True
            notification.read_at = timezone.now()
            notification.save(update_fields=["is_read", "read_at"])
        return Response(
            TicketNotificationSerializer(notification, context={"request": request}).data
        )

    @action(detail=False, methods=["post"], url_path="read_all")
    def read_all(self, request):
        TicketNotification.objects.filter(user=request.user, is_read=False).update(
            is_read=True, read_at=timezone.now()
        )
        return Response({"ok": True})
