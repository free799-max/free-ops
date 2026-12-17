"""工作流模块 API。"""

from __future__ import annotations

from django.contrib.auth import get_user_model
from django.db.models import Max, Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .candidates import strategy_metadata
from .engine import (
    WorkflowError,
    add_sign,
    approve_task,
    cancel_instance,
    delegate_task,
    get_task_form_context,
    reject_task,
    remove_sign,
    return_task,
    start_process,
    transfer_task,
    withdraw_approval,
)
from .models import (
    FormDefinition,
    ProcessInstance,
    UserGroup,
    WorkflowCategory,
    WorkflowCc,
    WorkflowDefinition,
    WorkflowTask,
)
from .permissions import IsConfigAdminOrReadOnly, is_config_admin
from .schema import validate_form_schema
from .serializers import (
    FormDefinitionSerializer,
    OperationLogSerializer,
    ProcessInstanceDetailSerializer,
    ProcessInstanceListSerializer,
    TaskListSerializer,
    UserGroupSerializer,
    WorkflowCategorySerializer,
    WorkflowCcSerializer,
    WorkflowDefinitionSerializer,
)
from .services import (
    clone_definition,
    disable_definition,
    preview_candidates,
    publish_definition,
)

User = get_user_model()


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = WorkflowCategory.objects.all()
    serializer_class = WorkflowCategorySerializer
    permission_classes = [IsConfigAdminOrReadOnly]
    search_fields = ["code", "name"]
    filterset_fields = ["enabled"]


class FormDefinitionViewSet(viewsets.ModelViewSet):
    queryset = FormDefinition.objects.select_related("created_by").all()
    serializer_class = FormDefinitionSerializer
    permission_classes = [IsConfigAdminOrReadOnly]
    search_fields = ["name", "code", "description"]
    filterset_fields = ["is_active"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    def perform_update(self, serializer):
        instance = serializer.save()
        FormDefinition.objects.filter(pk=instance.pk).update(version=instance.version + 1)


class UserGroupViewSet(viewsets.ModelViewSet):
    queryset = UserGroup.objects.prefetch_related("members__user").all()
    serializer_class = UserGroupSerializer
    permission_classes = [IsConfigAdminOrReadOnly]
    search_fields = ["name", "code", "description"]
    filterset_fields = ["enabled"]


class WorkflowDefinitionViewSet(viewsets.ModelViewSet):
    queryset = WorkflowDefinition.objects.select_related(
        "form", "category", "created_by"
    ).all()
    serializer_class = WorkflowDefinitionSerializer
    permission_classes = [IsConfigAdminOrReadOnly]
    search_fields = ["key", "name", "description"]
    filterset_fields = ["status", "key", "category", "form"]
    ordering_fields = ["id", "updated_at", "version"]

    def perform_create(self, serializer):
        key = serializer.validated_data.get("key")
        max_version = (
            WorkflowDefinition.objects.filter(key=key).aggregate(value=Max("version"))[
                "value"
            ]
            or 0
        )
        serializer.save(
            created_by=self.request.user,
            updated_by=self.request.user,
            version=max_version + 1,
        )

    def perform_update(self, serializer):
        if serializer.instance.status != "draft":
            raise ValidationError("只有草稿状态的流程可以编辑，请复制新版本")
        serializer.save(updated_by=self.request.user)

    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status != "draft":
            raise ValidationError("只有草稿状态的流程可以编辑，请复制新版本")
        return super().update(request, *args, **kwargs)

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        definition = self.get_object()
        try:
            definition = publish_definition(definition, request.user)
        except ValueError as exc:
            raise ValidationError(str(exc))
        return Response(
            WorkflowDefinitionSerializer(definition, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def disable(self, request, pk=None):
        definition = self.get_object()
        try:
            definition = disable_definition(definition, request.user)
        except ValueError as exc:
            raise ValidationError(str(exc))
        return Response(
            WorkflowDefinitionSerializer(definition, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def clone(self, request, pk=None):
        definition = self.get_object()
        clone = clone_definition(definition, request.user)
        return Response(
            WorkflowDefinitionSerializer(clone, context={"request": request}).data
        )

    @action(detail=True, methods=["post"], url_path="candidate_preview")
    def candidate_preview(self, request, pk=None):
        definition = self.get_object()
        data = request.data or {}
        try:
            result = preview_candidates(
                definition,
                data.get("node_id") or "",
                user=request.user,
                form_data=data.get("form_data") or {},
                project_id=data.get("project_id"),
                assignee_selections=data.get("assignee_selections") or {},
                start_user_id=data.get("start_user_id"),
            )
        except ValueError as exc:
            raise ValidationError(str(exc))
        return Response(result)


class ProcessInstanceViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    filterset_fields = ["status", "business_type", "business_id", "definition_key", "start_user"]
    search_fields = ["title", "summary", "business_key"]

    def get_queryset(self):
        user = self.request.user
        qs = ProcessInstance.objects.select_related(
            "definition", "start_user"
        ).prefetch_related("logs__operator", "tasks__assignees__user", "tokens")
        if is_config_admin(user):
            return qs
        return qs.filter(
            Q(start_user=user)
            | Q(tasks__assignees__user=user)
            | Q(ccs__user=user)
        ).distinct()

    def get_serializer_class(self):
        if self.action == "retrieve":
            return ProcessInstanceDetailSerializer
        return ProcessInstanceListSerializer

    @action(detail=False, methods=["post"])
    def start(self, request):
        data = request.data or {}
        definition_id = data.get("definition") or data.get("definition_id")
        definition_key = data.get("definition_key")
        definition = None
        if definition_id:
            definition = WorkflowDefinition.objects.filter(pk=definition_id).first()
        elif definition_key:
            definition = WorkflowDefinition.objects.filter(
                key=definition_key, status="published"
            ).order_by("-version").first()
        if definition is None:
            raise ValidationError("流程定义不存在")
        start_user = request.user
        if data.get("start_user_id") and is_config_admin(request.user):
            start_user = User.objects.filter(pk=data["start_user_id"]).first() or request.user
        try:
            instance = start_process(
                definition=definition,
                start_user=start_user,
                form_data=data.get("form_data") or {},
                business_type=data.get("business_type") or "",
                business_id=data.get("business_id"),
                business_key=data.get("business_key") or "",
                title=data.get("title") or definition.name,
                summary=data.get("summary") or "",
                variables=data.get("variables") or {},
                assignee_selections=data.get("assignee_selections") or {},
            )
        except WorkflowError as exc:
            raise ValidationError(str(exc))
        instance = ProcessInstance.objects.select_related("definition", "start_user").get(
            pk=instance.pk
        )
        return Response(
            ProcessInstanceDetailSerializer(instance, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        instance = self.get_object()
        try:
            instance = cancel_instance(
                instance.pk, request.user, reason=(request.data or {}).get("reason", ""), action="cancel"
            )
        except WorkflowError as exc:
            raise ValidationError(str(exc))
        return Response(
            ProcessInstanceDetailSerializer(instance, context={"request": request}).data
        )

    @action(detail=True, methods=["post"])
    def terminate(self, request, pk=None):
        instance = self.get_object()
        try:
            instance = cancel_instance(
                instance.pk,
                request.user,
                reason=(request.data or {}).get("reason", ""),
                action="terminate",
            )
        except WorkflowError as exc:
            raise ValidationError(str(exc))
        return Response(
            ProcessInstanceDetailSerializer(instance, context={"request": request}).data
        )


class TaskViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = TaskListSerializer
    filterset_fields = ["status", "instance", "node_id"]
    ordering_fields = ["id", "created_at", "due_at"]

    def get_queryset(self):
        user = self.request.user
        qs = WorkflowTask.objects.select_related(
            "instance__definition", "instance__start_user", "token"
        ).prefetch_related("assignees__user", "assignees__delegated_to")
        if self.action == "retrieve":
            if is_config_admin(user):
                return qs
            return qs.filter(
                Q(assignees__user=user)
                | Q(instance__start_user=user)
                | Q(instance__ccs__user=user)
            ).distinct()
        scope = self.request.query_params.get("scope") or "todo"
        if scope == "todo":
            qs = qs.filter(
                status="pending",
                instance__status="running",
                assignees__user=user,
                assignees__status="pending",
            )
        elif scope == "done":
            qs = qs.filter(
                assignees__user=user,
                assignees__status__in=["approved", "rejected"],
                assignees__acted_at__isnull=False,
            )
        elif scope == "created":
            qs = qs.filter(instance__start_user=user)
        elif scope == "cc":
            qs = qs.filter(instance__ccs__user=user)
        elif scope == "all":
            if not is_config_admin(user):
                qs = qs.filter(
                    Q(assignees__user=user) | Q(instance__start_user=user)
                )
        else:
            qs = qs.none()
        business_type = self.request.query_params.get("business_type")
        business_id = self.request.query_params.get("business_id")
        if business_type:
            qs = qs.filter(instance__business_type=business_type)
        if business_id:
            qs = qs.filter(instance__business_id=business_id)
        return qs.distinct()

    def retrieve(self, request, *args, **kwargs):
        task = self.get_object()
        data = TaskListSerializer(task, context={"request": request}).data
        task.instance = ProcessInstance.objects.select_related(
            "definition", "start_user"
        ).prefetch_related(
            "logs__operator", "tasks__assignees__user", "tokens"
        ).get(pk=task.instance_id)
        data["instance"] = ProcessInstanceDetailSerializer(
            task.instance, context={"request": request}
        ).data
        context = get_task_form_context(task)
        context.pop("raw_form_data", None)
        context.pop("full_form_data", None)
        data["form_context"] = context
        data["my_assignees"] = list(
            task.assignees.filter(user=request.user).values(
                "id", "status", "kind", "order"
            )
        )
        return Response(data)

    def _run_action(self, action_fn, *args, **kwargs):
        try:
            task = action_fn(*args, **kwargs)
        except WorkflowTask.DoesNotExist:
            raise NotFound("任务不存在")
        except WorkflowError as exc:
            raise ValidationError(str(exc))
        task = WorkflowTask.objects.select_related(
            "instance__definition", "instance__start_user"
        ).prefetch_related("assignees__user").get(pk=task.pk)
        return Response(
            TaskListSerializer(task, context={"request": self.request}).data
        )

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        data = request.data or {}
        return self._run_action(
            approve_task,
            pk,
            request.user,
            comment=data.get("comment", ""),
            form_data=data.get("form_data"),
            node_assignees=data.get("node_assignees"),
        )

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        data = request.data or {}
        return self._run_action(
            reject_task,
            pk,
            request.user,
            comment=data.get("comment", ""),
            form_data=data.get("form_data"),
        )

    @action(detail=True, methods=["post"], url_path="return")
    def return_to(self, request, pk=None):
        data = request.data or {}
        return self._run_action(
            return_task,
            pk,
            request.user,
            comment=data.get("comment", ""),
            target_node_id=data.get("target_node_id"),
        )

    @action(detail=True, methods=["post"])
    def transfer(self, request, pk=None):
        data = request.data or {}
        if not data.get("target_user_id"):
            raise ValidationError("缺少 target_user_id")
        return self._run_action(
            transfer_task,
            pk,
            request.user,
            int(data["target_user_id"]),
            comment=data.get("comment", ""),
        )

    @action(detail=True, methods=["post"])
    def delegate(self, request, pk=None):
        data = request.data or {}
        if not data.get("target_user_id"):
            raise ValidationError("缺少 target_user_id")
        return self._run_action(
            delegate_task,
            pk,
            request.user,
            int(data["target_user_id"]),
            comment=data.get("comment", ""),
        )

    @action(detail=True, methods=["post"], url_path="add_sign")
    def add_sign_action(self, request, pk=None):
        data = request.data or {}
        user_ids = data.get("user_ids") or []
        if not isinstance(user_ids, list):
            raise ValidationError("user_ids 必须是数组")
        return self._run_action(
            add_sign,
            pk,
            request.user,
            user_ids,
            placement=data.get("placement") or "after",
            comment=data.get("comment", ""),
        )

    @action(detail=True, methods=["post"], url_path="remove_sign")
    def remove_sign_action(self, request, pk=None):
        data = request.data or {}
        if not data.get("assignee_id"):
            raise ValidationError("缺少 assignee_id")
        return self._run_action(
            remove_sign,
            pk,
            request.user,
            int(data["assignee_id"]),
            comment=data.get("comment", ""),
        )

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        data = request.data or {}
        return self._run_action(
            withdraw_approval,
            pk,
            request.user,
            comment=data.get("comment", ""),
        )


class WorkflowCcViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsAuthenticated]
    serializer_class = WorkflowCcSerializer

    def get_queryset(self):
        return (
            WorkflowCc.objects.filter(user=self.request.user)
            .select_related("instance__start_user")
            .order_by("-id")
        )

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        cc = self.get_object()
        if cc.read_at is None:
            cc.read_at = timezone.now()
            cc.save(update_fields=["read_at"])
        return Response(
            WorkflowCcSerializer(cc, context={"request": request}).data
        )


class OptionsUsersView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        search = (request.query_params.get("search") or "").strip()
        queryset = User.objects.filter(is_active=True).order_by("id")
        if search:
            queryset = queryset.filter(
                Q(username__icontains=search) | Q(nickname__icontains=search)
            )
        ids = request.query_params.get("ids")
        if ids:
            try:
                id_list = [int(item) for item in ids.split(",") if item.strip()]
            except ValueError:
                id_list = []
            queryset = queryset.filter(id__in=id_list)
        limit = min(int(request.query_params.get("limit") or 50), 200)
        data = [
            {
                "id": user.id,
                "username": user.username,
                "nickname": user.nickname,
                "label": user.nickname or user.username,
            }
            for user in queryset[:limit]
        ]
        return Response(data)


class OptionsRolesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.users.models import Role

        return Response(
            list(Role.objects.order_by("id").values("id", "code", "name"))
        )


class OptionsGroupsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(
            [
                {
                    "id": group.id,
                    "code": group.code,
                    "name": group.name,
                    "members": [
                        {
                            "user_id": member.user_id,
                            "label": member.user.nickname or member.user.username,
                            "is_leader": member.is_leader,
                        }
                        for member in group.members.select_related("user").all()
                    ],
                }
                for group in UserGroup.objects.filter(enabled=True).prefetch_related(
                    "members__user"
                )
            ]
        )


class OptionsProjectsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.cmdb.models import AssetInstance, AssetModel

        search = (request.query_params.get("search") or "").strip()
        model = AssetModel.objects.filter(code="project").first()
        if model is None:
            return Response([])
        qs = (
            AssetInstance.objects.filter(model=model)
            .select_related("model")
            .prefetch_related("values__field")
            .order_by("-id")
        )
        data = []
        for instance in qs[:500]:
            label = instance.display_name
            if search and search.lower() not in label.lower():
                continue
            data.append({"id": instance.id, "label": label, "model_code": model.code})
            if len(data) >= 100:
                break
        return Response(data)


class OptionsAssetsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        from apps.cmdb.models import AssetInstance

        model_code = (request.query_params.get("model_code") or "").strip()
        search = (request.query_params.get("search") or "").strip()
        if not model_code:
            return Response([])
        qs = (
            AssetInstance.objects.filter(model__code=model_code)
            .select_related("model")
            .prefetch_related("values__field")
            .order_by("-id")
        )
        data = []
        for instance in qs[:500]:
            label = instance.display_name
            if search and search.lower() not in label.lower():
                continue
            data.append(
                {
                    "id": instance.id,
                    "label": label,
                    "model_code": instance.model.code,
                }
            )
            if len(data) >= 100:
                break
        return Response(data)


class CandidateStrategiesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(strategy_metadata())
