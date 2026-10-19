from rest_framework import serializers

from apps.ticket.services import display_name

from .models import Task, TaskItem


def user_display(user):
    return display_name(user) if user else None


class TaskItemSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display",
                                         read_only=True)

    class Meta:
        model = TaskItem
        fields = ["id", "target", "target_label", "status", "status_label",
                  "changed", "expected", "actual", "diff", "message", "log",
                  "started_at", "finished_at"]


class TaskSerializer(serializers.ModelSerializer):
    task_type_label = serializers.CharField(source="get_task_type_display",
                                            read_only=True)
    target_type_label = serializers.CharField(source="get_target_type_display",
                                              read_only=True)
    status_label = serializers.CharField(source="get_status_display",
                                         read_only=True)
    app_name = serializers.CharField(source="app.name", read_only=True,
                                     default=None)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = ["id", "task_type", "task_type_label", "target_type",
                  "target_type_label", "app", "app_name", "deploy_config",
                  "origin", "env", "status", "status_label", "params",
                  "summary", "message", "created_by", "created_by_name",
                  "created_at", "started_at", "finished_at"]

    def get_created_by_name(self, obj):
        return user_display(obj.created_by)


class TaskDetailSerializer(TaskSerializer):
    items = TaskItemSerializer(many=True, read_only=True)

    class Meta(TaskSerializer.Meta):
        fields = TaskSerializer.Meta.fields + ["items"]
