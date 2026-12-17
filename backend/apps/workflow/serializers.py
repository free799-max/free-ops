"""工作流模块序列化器。"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import (
    FormDefinition,
    ProcessInstance,
    UserGroup,
    UserGroupMember,
    WorkflowCategory,
    WorkflowCc,
    WorkflowDefinition,
    WorkflowOperationLog,
    WorkflowTask,
    WorkflowTaskAssignee,
)
from .schema import validate_form_schema

User = get_user_model()


def user_label(user) -> str:
    if not user:
        return ""
    return user.nickname or user.username


class WorkflowCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkflowCategory
        fields = [
            "id",
            "code",
            "name",
            "sort",
            "enabled",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]


class FormDefinitionSerializer(serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    field_count = serializers.SerializerMethodField()

    class Meta:
        model = FormDefinition
        fields = [
            "id",
            "name",
            "code",
            "description",
            "schema",
            "settings",
            "version",
            "is_active",
            "created_by",
            "created_by_name",
            "field_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_by", "created_at", "updated_at", "version"]

    def get_created_by_name(self, obj):
        return user_label(obj.created_by)

    def get_field_count(self, obj):
        return len((obj.schema or {}).get("fields", []))

    def validate_schema(self, value):
        try:
            return validate_form_schema(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))


class UserGroupSerializer(serializers.ModelSerializer):
    members = serializers.JSONField(required=False)

    class Meta:
        model = UserGroup
        fields = [
            "id",
            "name",
            "code",
            "description",
            "enabled",
            "members",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["members"] = [
            {
                "user_id": member.user_id,
                "username": member.user.username,
                "nickname": member.user.nickname,
                "label": user_label(member.user),
                "is_leader": member.is_leader,
            }
            for member in instance.members.select_related("user").order_by("id")
        ]
        data.pop("members_input", None)
        return data

    def _sync_members(self, group, members):
        if members is None:
            return
        if not isinstance(members, list):
            raise serializers.ValidationError("members 必须是数组")
        normalized = []
        for item in members:
            if isinstance(item, dict):
                uid = item.get("user_id") or item.get("id")
                is_leader = bool(item.get("is_leader", False))
            else:
                uid = item
                is_leader = False
            try:
                uid = int(uid)
            except (TypeError, ValueError):
                raise serializers.ValidationError("members 中包含无效用户 ID")
            if not User.objects.filter(pk=uid, is_active=True).exists():
                raise serializers.ValidationError(f"用户 {uid} 不存在或已禁用")
            if uid not in [row[0] for row in normalized]:
                normalized.append((uid, is_leader))
        group.members.all().delete()
        UserGroupMember.objects.bulk_create(
            [
                UserGroupMember(group=group, user_id=uid, is_leader=is_leader)
                for uid, is_leader in normalized
            ]
        )

    def create(self, validated_data):
        members = validated_data.pop("members", None)
        group = super().create(validated_data)
        self._sync_members(group, members)
        return group

    def update(self, instance, validated_data):
        members = validated_data.pop("members", serializers.empty)
        instance = super().update(instance, validated_data)
        if members is not serializers.empty:
            self._sync_members(instance, members)
        return instance


class WorkflowDefinitionSerializer(serializers.ModelSerializer):
    form_name = serializers.SerializerMethodField()
    category_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowDefinition
        fields = [
            "id",
            "key",
            "name",
            "category",
            "category_name",
            "description",
            "icon",
            "version",
            "status",
            "form",
            "form_name",
            "form_schema_snapshot",
            "flow_model",
            "settings",
            "allow_cancel",
            "allow_withdraw",
            "published_at",
            "created_by",
            "created_by_name",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "version",
            "status",
            "form_schema_snapshot",
            "published_at",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def get_form_name(self, obj):
        return obj.form.name if obj.form_id else ""

    def get_category_name(self, obj):
        return obj.category.name if obj.category_id else ""

    def get_created_by_name(self, obj):
        return user_label(obj.created_by)


class TaskAssigneeSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    nickname = serializers.CharField(source="user.nickname", read_only=True)
    label = serializers.SerializerMethodField()
    delegated_to_name = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowTaskAssignee
        fields = [
            "id",
            "user",
            "username",
            "nickname",
            "label",
            "order",
            "status",
            "kind",
            "action",
            "comment",
            "acted_at",
            "delegated_to",
            "delegated_to_name",
            "source",
            "created_at",
        ]

    def get_label(self, obj):
        return user_label(obj.user)

    def get_delegated_to_name(self, obj):
        return user_label(obj.delegated_to)


class TaskBriefSerializer(serializers.ModelSerializer):
    assignees = TaskAssigneeSerializer(many=True, read_only=True)

    class Meta:
        model = WorkflowTask
        fields = [
            "id",
            "node_id",
            "node_name",
            "approval_mode",
            "status",
            "result",
            "approval_mode",
            "due_at",
            "remind_at",
            "timeout_action",
            "created_at",
            "completed_at",
            "assignees",
        ]


class TaskListSerializer(serializers.ModelSerializer):
    assignees = TaskAssigneeSerializer(many=True, read_only=True)
    instance_title = serializers.CharField(source="instance.title", read_only=True)
    instance_status = serializers.CharField(source="instance.status", read_only=True)
    definition_key = serializers.CharField(source="instance.definition_key", read_only=True)
    business_type = serializers.CharField(source="instance.business_type", read_only=True)
    business_id = serializers.IntegerField(source="instance.business_id", read_only=True)
    business_key = serializers.CharField(source="instance.business_key", read_only=True)
    start_user_name = serializers.SerializerMethodField()
    started_at = serializers.DateTimeField(source="instance.started_at", read_only=True)
    my_assignee_status = serializers.SerializerMethodField()
    my_assignee_id = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowTask
        fields = [
            "id",
            "instance",
            "instance_title",
            "instance_status",
            "definition_key",
            "business_type",
            "business_id",
            "business_key",
            "start_user_name",
            "started_at",
            "node_id",
            "node_name",
            "approval_mode",
            "status",
            "result",
            "candidate_strategy",
            "form_permissions",
            "due_at",
            "remind_at",
            "timeout_action",
            "created_at",
            "completed_at",
            "assignees",
            "my_assignee_status",
            "my_assignee_id",
        ]

    def _current_user(self):
        request = self.context.get("request")
        return getattr(request, "user", None)

    def _my_assignees(self, obj):
        user = self._current_user()
        if not user or not getattr(user, "pk", None):
            return []
        assignees = list(obj.assignees.all())
        return [row for row in assignees if row.user_id == user.id]

    def get_start_user_name(self, obj):
        return user_label(obj.instance.start_user)

    def get_my_assignee_status(self, obj):
        rows = self._my_assignees(obj)
        if not rows:
            return ""
        pending = [row for row in rows if row.status == "pending"]
        return (pending or rows)[0].status

    def get_my_assignee_id(self, obj):
        rows = self._my_assignees(obj)
        if not rows:
            return None
        pending = [row for row in rows if row.status == "pending"]
        return (pending or rows)[0].id


class OperationLogSerializer(serializers.ModelSerializer):
    operator_name = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowOperationLog
        fields = [
            "id",
            "instance",
            "task",
            "node_id",
            "node_name",
            "operator",
            "operator_name",
            "action",
            "comment",
            "detail",
            "created_at",
        ]

    def get_operator_name(self, obj):
        return user_label(obj.operator) or "系统"


class ProcessInstanceListSerializer(serializers.ModelSerializer):
    definition_name = serializers.CharField(source="definition.name", read_only=True)
    start_user_name = serializers.SerializerMethodField()

    class Meta:
        model = ProcessInstance
        fields = [
            "id",
            "definition",
            "definition_name",
            "definition_key",
            "definition_version",
            "business_type",
            "business_id",
            "business_key",
            "title",
            "summary",
            "status",
            "result",
            "start_user",
            "start_user_name",
            "started_at",
            "ended_at",
            "created_at",
            "updated_at",
        ]

    def get_start_user_name(self, obj):
        return user_label(obj.start_user)


class ProcessInstanceDetailSerializer(ProcessInstanceListSerializer):
    form_data = serializers.JSONField(read_only=True)
    form_schema = serializers.SerializerMethodField()
    flow_model = serializers.SerializerMethodField()
    logs = OperationLogSerializer(many=True, read_only=True)
    tasks = serializers.SerializerMethodField()
    active_nodes = serializers.SerializerMethodField()

    class Meta(ProcessInstanceListSerializer.Meta):
        fields = ProcessInstanceListSerializer.Meta.fields + [
            "form_data",
            "form_schema",
            "flow_model",
            "logs",
            "tasks",
            "active_nodes",
        ]

    def get_form_schema(self, obj):
        return obj.definition.form_schema_snapshot or (
            obj.definition.form.schema if obj.definition.form_id else {"fields": []}
        )

    def get_flow_model(self, obj):
        return obj.definition.flow_model or {}

    def get_tasks(self, obj):
        tasks = obj.tasks.prefetch_related("assignees__user").order_by("id")
        return TaskBriefSerializer(tasks, many=True).data

    def get_active_nodes(self, obj):
        return list(
            obj.tokens.filter(status__in=["active", "waiting"]).values(
                "node_id", "node_name", "node_type", "status"
            )
        )


class WorkflowCcSerializer(serializers.ModelSerializer):
    instance_title = serializers.CharField(source="instance.title", read_only=True)
    business_type = serializers.CharField(source="instance.business_type", read_only=True)
    business_id = serializers.IntegerField(source="instance.business_id", read_only=True)
    business_key = serializers.CharField(source="instance.business_key", read_only=True)
    start_user_name = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowCc
        fields = [
            "id",
            "instance",
            "instance_title",
            "business_type",
            "business_id",
            "business_key",
            "node_id",
            "node_name",
            "user",
            "read_at",
            "created_at",
            "start_user_name",
        ]

    def get_start_user_name(self, obj):
        return user_label(obj.instance.start_user)
