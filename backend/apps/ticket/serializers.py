"""工单模块序列化器。"""

from __future__ import annotations

from rest_framework import serializers

from apps.notify.models import NotifyChannel
from apps.workflow.models import ProcessInstance, UserGroup

from .models import (
    PRIORITY_CHOICES,
    BusinessCalendar,
    SLAPolicy,
    Ticket,
    TicketAsset,
    TicketAssignmentRule,
    TicketAttachment,
    TicketComment,
    TicketLink,
    TicketNotification,
    TicketTimeline,
    TicketType,
)


def user_display(user) -> str:
    if not user:
        return ""
    return user.nickname or user.username


class BusinessCalendarSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessCalendar
        fields = [
            "id",
            "name",
            "timezone",
            "workdays",
            "work_hours",
            "holidays",
            "enabled",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]


class SLAPolicySerializer(serializers.ModelSerializer):
    calendar_name = serializers.CharField(source="calendar.name", read_only=True)

    class Meta:
        model = SLAPolicy
        fields = [
            "id",
            "name",
            "description",
            "calendar",
            "calendar_name",
            "response_rules",
            "resolve_rules",
            "pause_statuses",
            "escalation_rules",
            "enabled",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]


class TicketTypeSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    priority_label = serializers.CharField(
        source="get_default_priority_display", read_only=True
    )
    workflow_name = serializers.SerializerMethodField()
    workflow_version = serializers.SerializerMethodField()
    workflow_status = serializers.SerializerMethodField()
    form_name = serializers.CharField(source="form.name", read_only=True)
    sla_name = serializers.CharField(source="sla_policy.name", read_only=True)
    notify_channels = serializers.PrimaryKeyRelatedField(
        many=True, queryset=NotifyChannel.objects.all(), required=False
    )
    notify_channel_names = serializers.SerializerMethodField()
    assignee_group_name = serializers.SerializerMethodField()
    assignee_name = serializers.SerializerMethodField()
    form_schema = serializers.SerializerMethodField()
    start_select_nodes = serializers.SerializerMethodField()

    class Meta:
        model = TicketType
        fields = [
            "id",
            "code",
            "name",
            "category",
            "category_label",
            "description",
            "icon",
            "workflow_definition",
            "workflow_name",
            "workflow_version",
            "workflow_status",
            "form",
            "form_name",
            "sla_policy",
            "sla_name",
            "default_priority",
            "priority_label",
            "assignment_config",
            "assignee_group_name",
            "assignee_name",
            "handler_role_codes",
            "notify_channels",
            "notify_channel_names",
            "form_schema",
            "start_select_nodes",
            "is_active",
            "sort",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def _assignment_ids(self, obj):
        config = obj.assignment_config or {}
        return config.get("assignee_group_id"), config.get("assignee_id")

    def get_workflow_name(self, obj):
        return obj.workflow_definition.name if obj.workflow_definition_id else ""

    def get_workflow_version(self, obj):
        return obj.workflow_definition.version if obj.workflow_definition_id else None

    def get_workflow_status(self, obj):
        return obj.workflow_definition.status if obj.workflow_definition_id else ""

    def get_notify_channel_names(self, obj):
        return [channel.name for channel in obj.notify_channels.all()]

    def get_form_schema(self, obj):
        from .services import get_ticket_form_schema

        return get_ticket_form_schema(obj)

    def get_start_select_nodes(self, obj):
        workflow = obj.workflow_definition
        if workflow is None or workflow.status != "published":
            return []
        nodes = []
        for node in (workflow.flow_model or {}).get("nodes", []):
            if node.get("type") != "approval":
                continue
            candidate = node.get("candidate") or {}
            if str(candidate.get("strategy") or "").upper() == "START_USER_SELECT":
                nodes.append({"id": node.get("id"), "name": node.get("name") or node.get("id")})
        return nodes

    def get_assignee_group_name(self, obj):
        group_id, _ = self._assignment_ids(obj)
        if not group_id:
            return ""
        group = UserGroup.objects.filter(pk=group_id).first()
        return group.name if group else ""

    def get_assignee_name(self, obj):
        _, user_id = self._assignment_ids(obj)
        if not user_id:
            return ""
        from django.contrib.auth import get_user_model

        user = get_user_model().objects.filter(pk=user_id).first()
        return user_display(user)

    def validate_workflow_definition(self, value):
        if value is not None and value.status != "published":
            raise serializers.ValidationError("只能绑定已发布的流程定义")
        return value

    def validate_handler_role_codes(self, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise serializers.ValidationError("handler_role_codes 必须是数组")
        return [str(item) for item in value]

    def validate_assignment_config(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("assignment_config 必须是对象")
        return value


class TicketAssignmentRuleSerializer(serializers.ModelSerializer):
    assignee_name = serializers.SerializerMethodField()
    assignee_group_name = serializers.CharField(
        source="assignee_group.name", read_only=True
    )

    class Meta:
        model = TicketAssignmentRule
        fields = [
            "id",
            "name",
            "sort",
            "conditions",
            "assignee",
            "assignee_name",
            "assignee_group",
            "assignee_group_name",
            "enabled",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def get_assignee_name(self, obj):
        return user_display(obj.assignee)

    def validate_conditions(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("conditions 必须是对象")
        return value


class TicketListSerializer(serializers.ModelSerializer):
    type_name = serializers.CharField(source="type.name", read_only=True)
    type_category = serializers.CharField(source="type.category", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    priority_label = serializers.CharField(source="get_priority_display", read_only=True)
    reporter_name = serializers.SerializerMethodField()
    assignee_name = serializers.SerializerMethodField()
    assignee_group_name = serializers.SerializerMethodField()
    project_name = serializers.SerializerMethodField()
    is_overdue = serializers.BooleanField(read_only=True)
    workflow_instance_status = serializers.CharField(
        source="workflow_instance.status", read_only=True
    )

    class Meta:
        model = Ticket
        fields = [
            "id",
            "ticket_no",
            "type",
            "type_name",
            "type_category",
            "title",
            "status",
            "status_label",
            "priority",
            "priority_label",
            "impact",
            "urgency",
            "source",
            "reporter",
            "reporter_name",
            "assignee",
            "assignee_name",
            "assignee_group",
            "assignee_group_name",
            "project",
            "project_name",
            "alert",
            "workflow_instance",
            "workflow_instance_status",
            "workflow_status",
            "sla_policy",
            "response_due_at",
            "resolve_due_at",
            "first_response_at",
            "resolved_at",
            "closed_at",
            "response_breached",
            "resolve_breached",
            "sla_breached",
            "is_overdue",
            "created_at",
            "updated_at",
        ]

    def get_reporter_name(self, obj):
        return user_display(obj.reporter)

    def get_assignee_name(self, obj):
        return user_display(obj.assignee)

    def get_assignee_group_name(self, obj):
        return obj.assignee_group.name if obj.assignee_group_id else ""

    def get_project_name(self, obj):
        if not obj.project_id:
            return ""
        return obj.project.display_name


class TicketTimelineSerializer(serializers.ModelSerializer):
    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = TicketTimeline
        fields = [
            "id",
            "ticket",
            "actor",
            "actor_name",
            "event_type",
            "summary",
            "detail",
            "created_at",
        ]

    def get_actor_name(self, obj):
        return user_display(obj.actor) or "系统"


class TicketAttachmentSerializer(serializers.ModelSerializer):
    uploader_name = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = TicketAttachment
        fields = [
            "id",
            "ticket",
            "comment",
            "uploader",
            "uploader_name",
            "original_name",
            "content_type",
            "size",
            "download_url",
            "created_at",
        ]

    def get_uploader_name(self, obj):
        return user_display(obj.uploader)

    def get_download_url(self, obj):
        return f"/api/ticket/attachments/{obj.id}/download/"


class TicketCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    attachments = TicketAttachmentSerializer(many=True, read_only=True)

    class Meta:
        model = TicketComment
        fields = [
            "id",
            "ticket",
            "author",
            "author_name",
            "content",
            "is_internal",
            "attachments",
            "created_at",
            "updated_at",
        ]

    def get_author_name(self, obj):
        return user_display(obj.author)


class TicketLinkSerializer(serializers.ModelSerializer):
    from_ticket_no = serializers.CharField(source="from_ticket.ticket_no", read_only=True)
    to_ticket_no = serializers.CharField(source="to_ticket.ticket_no", read_only=True)
    to_ticket_title = serializers.CharField(source="to_ticket.title", read_only=True)
    to_ticket_status = serializers.CharField(source="to_ticket.status", read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = TicketLink
        fields = [
            "id",
            "from_ticket",
            "from_ticket_no",
            "to_ticket",
            "to_ticket_no",
            "to_ticket_title",
            "to_ticket_status",
            "link_type",
            "created_by",
            "created_by_name",
            "created_at",
        ]

    def get_created_by_name(self, obj):
        return user_display(obj.created_by)


class TicketAssetSerializer(serializers.ModelSerializer):
    asset_name = serializers.SerializerMethodField()
    model_code = serializers.CharField(source="asset.model.code", read_only=True)

    class Meta:
        model = TicketAsset
        fields = [
            "id",
            "ticket",
            "asset",
            "asset_name",
            "model_code",
            "relation",
            "created_at",
        ]

    def get_asset_name(self, obj):
        return obj.asset.display_name


class TicketDetailSerializer(TicketListSerializer):
    timeline = TicketTimelineSerializer(many=True, read_only=True)
    comments = serializers.SerializerMethodField()
    attachments = TicketAttachmentSerializer(many=True, read_only=True)
    links = TicketLinkSerializer(source="links_out", many=True, read_only=True)
    ticket_assets = TicketAssetSerializer(many=True, read_only=True)
    allowed_actions = serializers.SerializerMethodField()
    description = serializers.CharField(read_only=True)
    form_data = serializers.JSONField(read_only=True)
    form_schema_snapshot = serializers.JSONField(read_only=True)
    source_key = serializers.CharField(read_only=True)
    source_payload = serializers.JSONField(read_only=True)
    pending_reason = serializers.CharField(read_only=True)
    pending_note = serializers.CharField(read_only=True)
    sla_paused_at = serializers.DateTimeField(read_only=True)
    sla_paused_seconds = serializers.IntegerField(read_only=True)
    reopen_count = serializers.IntegerField(read_only=True)
    satisfaction_score = serializers.IntegerField(read_only=True)
    satisfaction_comment = serializers.CharField(read_only=True)
    closed_by_name = serializers.SerializerMethodField()

    class Meta(TicketListSerializer.Meta):
        fields = TicketListSerializer.Meta.fields + [
            "description",
            "form_data",
            "form_schema_snapshot",
            "source_key",
            "source_payload",
            "pending_reason",
            "pending_note",
            "sla_paused_at",
            "sla_paused_seconds",
            "reopen_count",
            "satisfaction_score",
            "satisfaction_comment",
            "closed_by_name",
            "timeline",
            "comments",
            "attachments",
            "links",
            "ticket_assets",
            "allowed_actions",
        ]

    def get_closed_by_name(self, obj):
        return user_display(obj.closed_by)

    def _request_user(self):
        request = self.context.get("request")
        return getattr(request, "user", None)

    def get_comments(self, obj):
        from .permissions import can_handle_ticket

        user = self._request_user()
        queryset = obj.comments.select_related("author").prefetch_related(
            "attachments__uploader"
        )
        if not user or not can_handle_ticket(user, obj):
            queryset = queryset.filter(is_internal=False)
        return TicketCommentSerializer(queryset.order_by("id"), many=True).data

    def get_allowed_actions(self, obj):
        from .permissions import can_handle_ticket, is_config_admin

        user = self._request_user()
        if not user or not getattr(user, "is_authenticated", False):
            return {}
        admin = is_config_admin(user)
        is_reporter = obj.reporter_id == getattr(user, "id", None)
        handle = can_handle_ticket(user, obj)
        not_closed = obj.status not in ("closed", "canceled")
        dispatchable = obj.status in ("open", "in_progress", "pending")
        return {
            "can_handle": handle,
            "can_edit": (admin or is_reporter or handle) and not_closed,
            "can_claim": handle and dispatchable and obj.assignee_id != user.id,
            "can_assign": handle and dispatchable,
            "can_pending": handle and obj.status in ("open", "in_progress"),
            "can_resume": handle and obj.status == "pending",
            "can_resolve": handle and obj.status in ("open", "in_progress", "pending"),
            "can_close": (admin or handle or is_reporter) and obj.status == "resolved",
            "can_reopen": (admin or handle or is_reporter)
            and obj.status in ("resolved", "closed"),
            "can_cancel": (admin or is_reporter)
            and obj.status not in ("closed", "canceled"),
        }


class TicketCreateSerializer(serializers.Serializer):
    type_id = serializers.IntegerField()
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True, default="")
    priority = serializers.ChoiceField(
        choices=[item[0] for item in PRIORITY_CHOICES], required=False
    )
    impact = serializers.CharField(required=False, allow_blank=True, default="")
    urgency = serializers.CharField(required=False, allow_blank=True, default="")
    form_data = serializers.JSONField(required=False, default=dict)
    project_id = serializers.IntegerField(required=False, allow_null=True)
    asset_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list
    )
    watcher_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list
    )
    assignee_selections = serializers.JSONField(required=False, default=dict)
    alert_id = serializers.IntegerField(required=False, allow_null=True)


class TicketUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    priority = serializers.ChoiceField(
        choices=[item[0] for item in PRIORITY_CHOICES], required=False
    )
    impact = serializers.CharField(required=False, allow_blank=True)
    urgency = serializers.CharField(required=False, allow_blank=True)
    form_data = serializers.JSONField(required=False)


class CommentCreateSerializer(serializers.Serializer):
    content = serializers.CharField()
    is_internal = serializers.BooleanField(required=False, default=False)


class LinkCreateSerializer(serializers.Serializer):
    to_ticket = serializers.IntegerField()
    link_type = serializers.ChoiceField(
        choices=[item[0] for item in TicketLink.LINK_TYPES], required=False, default="related"
    )


class AssetLinkSerializer(serializers.Serializer):
    asset_id = serializers.IntegerField()
    relation = serializers.ChoiceField(
        choices=[item[0] for item in TicketAsset.RELATION_CHOICES],
        required=False,
        default="affected",
    )


class TicketNotificationSerializer(serializers.ModelSerializer):
    ticket_no = serializers.CharField(source="ticket.ticket_no", read_only=True)

    class Meta:
        model = TicketNotification
        fields = [
            "id",
            "title",
            "content",
            "type",
            "ticket",
            "ticket_no",
            "task_id",
            "is_read",
            "created_at",
        ]
