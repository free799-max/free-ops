from rest_framework import serializers

from apps.notify.models import NotifyChannel

from .models import (
    Ticket,
    TicketCategory,
    TicketFlowRecord,
    TicketNotification,
    TicketProcess,
)
from .services import display_name


def user_display(user):
    return display_name(user) if user else None


class TicketCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = TicketCategory
        fields = ["id", "code", "name", "icon", "order", "description",
                  "enabled", "created_at", "updated_at"]


class TicketProcessSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name",
                                          read_only=True, default=None)
    created_by_name = serializers.SerializerMethodField()
    notify_channels = serializers.PrimaryKeyRelatedField(
        many=True, queryset=NotifyChannel.objects.all(), required=False)

    class Meta:
        model = TicketProcess
        fields = ["id", "name", "category", "category_name", "description",
                  "form_fields", "structure", "version", "is_active",
                  "notify_channels", "created_by", "created_by_name",
                  "created_at", "updated_at"]
        read_only_fields = ["created_by", "version"]

    def get_created_by_name(self, obj):
        return user_display(obj.created_by)


class TicketFlowRecordSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source="get_action_display",
                                         read_only=True)

    class Meta:
        model = TicketFlowRecord
        fields = ["id", "node_id", "node_name", "action", "action_label",
                  "operator", "operator_name", "comment", "created_at"]


class TicketListSerializer(serializers.ModelSerializer):
    category_name = serializers.CharField(source="category.name",
                                          read_only=True, default=None)
    priority_label = serializers.CharField(source="get_priority_display",
                                           read_only=True)
    status_label = serializers.CharField(source="get_status_display",
                                         read_only=True)
    current_assignee_names = serializers.SerializerMethodField()
    creator_name = serializers.SerializerMethodField()

    class Meta:
        model = Ticket
        fields = ["id", "sn", "title", "category", "category_name",
                  "process_name", "process_version", "priority",
                  "priority_label", "status", "status_label",
                  "current_node_name", "current_assignee_names",
                  "creator", "creator_name", "created_at", "updated_at",
                  "finished_at"]

    def get_current_assignee_names(self, obj):
        return [display_name(u) for u in obj.current_assignees.all()]

    def get_creator_name(self, obj):
        return user_display(obj.creator)


class TicketDetailSerializer(TicketListSerializer):
    records = TicketFlowRecordSerializer(many=True, read_only=True)
    my_actions = serializers.SerializerMethodField()

    class Meta(TicketListSerializer.Meta):
        fields = TicketListSerializer.Meta.fields + [
            "process", "form_schema", "form_data", "flow_snapshot",
            "records", "my_actions"]

    def get_my_actions(self, obj):
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return []
        user = request.user
        running = obj.status == Ticket.Status.RUNNING
        is_creator = obj.creator_id == user.id
        is_assignee = any(u.pk == user.pk for u in obj.current_assignees.all())
        actions = []
        if running and (is_assignee or user.is_staff):
            actions += ["approve", "reject", "transfer"]
        if running and is_creator:
            actions += ["cancel", "urge"]
        if is_creator or is_assignee or user.is_staff:
            actions.append("comment")
        return actions


class TicketCreateSerializer(serializers.Serializer):
    process = serializers.PrimaryKeyRelatedField(
        queryset=TicketProcess.objects.all())
    title = serializers.CharField(max_length=200)
    priority = serializers.ChoiceField(choices=Ticket.Priority.choices,
                                       default=Ticket.Priority.NORMAL)
    form_data = serializers.JSONField(default=dict)


class TicketNotificationSerializer(serializers.ModelSerializer):
    type_label = serializers.CharField(source="get_type_display",
                                       read_only=True)

    class Meta:
        model = TicketNotification
        fields = ["id", "ticket", "type", "type_label", "title", "content",
                  "is_read", "created_at"]
