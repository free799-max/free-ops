import threading

import django_filters

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from apps.cicd.models import AppDeployConfig

from .models import Task
from .serializers import TaskDetailSerializer, TaskSerializer


def ok(data, message="success", status_code=200):
    return Response({"code": 0, "message": message, "data": data},
                    status=status_code)


def fail(message, status_code=400, data=None):
    return Response({"code": status_code, "message": message, "data": data},
                    status=status_code)


class TaskFilter(django_filters.FilterSet):
    """任务列表过滤：类型/目标类型/状态/应用/区域/环境/创建人 + 时间范围。"""

    created_at_after = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="gte")
    created_at_before = django_filters.IsoDateTimeFilter(
        field_name="created_at", lookup_expr="lte")

    class Meta:
        model = Task
        fields = {"task_type": ["exact"], "target_type": ["exact"],
                  "status": ["exact"], "app": ["exact"],
                  "deploy_config": ["exact"], "origin": ["exact"],
                  "env": ["exact"], "created_by": ["exact"]}


class TaskViewSet(viewsets.GenericViewSet, viewsets.mixins.ListModelMixin,
                  viewsets.mixins.RetrieveModelMixin):
    """任务中心：列表 / 详情 / 创建并启动 / 取消（仅排队中）。"""

    filterset_class = TaskFilter
    search_fields = ["app__name", "app__project", "app__system"]

    def get_queryset(self):
        return (Task.objects
                .select_related("app", "deploy_config", "created_by")
                .prefetch_related("items"))

    def get_serializer_class(self):
        if self.action == "retrieve":
            return TaskDetailSerializer
        return TaskSerializer

    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return super().get_permissions()
        return [IsAdminUser()]

    def create(self, request, *args, **kwargs):
        """创建并启动任务：{task_type, deploy_config_id, targets?}。

        targets 为选定目标快照：server={hosts: [{resource, value, label}],
        config_path}，kube={docs: [{kind, name, namespace?}]}；未传时取发布
        配置全量目标，config_path 缺省按 manage_type 与系统名推导。
        同一发布配置存在排队中/执行中的任务时拒绝创建。
        """
        task_type = request.data.get("task_type") or ""
        if task_type not in dict(Task.TASK_TYPE_CHOICES):
            return fail("task_type 应为 config_compare / config_writeback / "
                        "service_init")
        deploy_config = AppDeployConfig.objects.select_related("app").filter(
            pk=request.data.get("deploy_config_id")).first()
        if deploy_config is None:
            return fail("发布配置不存在或未选择")
        if Task.objects.filter(deploy_config=deploy_config,
                               status__in=("pending", "running")).exists():
            return fail("该发布配置存在排队中/执行中的任务，请等待完成后再发起")
        targets = request.data.get("targets")
        if targets is not None and not isinstance(targets, dict):
            return fail("targets 应为对象：server={hosts, config_path}，"
                        "kube={docs}")
        targets = targets or {}
        app = deploy_config.app
        params = {}
        if app.release_type == "kube":
            params["docs"] = self._resolve_docs(deploy_config,
                                                targets.get("docs"))
            if not params["docs"]:
                return fail("发布配置没有可选的资源清单文档")
        else:
            hosts = self._resolve_hosts(deploy_config, targets.get("hosts"))
            if not hosts:
                return fail("发布配置没有可选的部署主机")
            params["hosts"] = hosts
            from .executors.server import default_config_path
            params["config_path"] = (
                (targets.get("config_path") or "").strip()
                or default_config_path(deploy_config))
        task = Task.objects.create(
            task_type=task_type, target_type=app.release_type, app=app,
            deploy_config=deploy_config, origin=deploy_config.origin,
            env=deploy_config.env, params=params, created_by=request.user)
        threading.Thread(target=self._run, args=(task.id,),
                         daemon=True).start()
        return ok(TaskDetailSerializer(task).data, "任务已创建",
                  status.HTTP_201_CREATED)

    @staticmethod
    def _run(task_id):
        from .executors.base import run_task
        run_task(task_id)

    @staticmethod
    def _resolve_hosts(deploy_config, hosts):
        """选定主机快照；未选定时取发布配置全量部署目标。

        hosts 元素为 {resource, value, label}（或裸 value 字符串），
        仅保留仍存在于 deploy_targets 中的目标。
        """
        available = {str(h.get("value")): h
                     for h in (deploy_config.deploy_targets or [])
                     if h.get("value")}
        if hosts is None:
            selected = list(available.values())
        else:
            if not isinstance(hosts, list):
                return []
            chosen = [str(h.get("value") if isinstance(h, dict) else h)
                      for h in hosts]
            selected = [available[v] for v in chosen if v in available]
        return [{"resource": h.get("resource"), "value": h.get("value"),
                 "label": h.get("label") or h.get("value")}
                for h in selected]

    @staticmethod
    def _resolve_docs(deploy_config, docs):
        """选定资源文档快照；namespace 从文档 yaml 的 metadata 取。

        docs 元素为 {kind, name}；仅保留仍存在于 manifest_docs 中的文档。
        """
        import yaml

        available = {f"{d.get('kind')}/{d.get('name')}": d
                     for d in (deploy_config.manifest_docs or [])
                     if d.get("kind") and d.get("name")}
        if docs is None:
            selected = list(available.values())
        else:
            if not isinstance(docs, list):
                return []
            chosen = [f"{d.get('kind')}/{d.get('name')}"
                      for d in docs if isinstance(d, dict)]
            selected = [available[k] for k in chosen if k in available]
        result = []
        for doc in selected:
            namespace = "default"
            try:
                obj = yaml.safe_load(doc.get("yaml") or "") or {}
                namespace = (obj.get("metadata") or {}).get("namespace") \
                    or "default"
            except yaml.YAMLError:
                pass
            result.append({"kind": doc.get("kind"), "name": doc.get("name"),
                           "namespace": namespace})
        return result

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """取消任务：仅排队中可取消（执行中的线程不可中断）。"""
        task = self.get_object()
        if task.status != "pending":
            return fail("仅排队中的任务可以取消")
        task.status = "failed"
        task.message = f"已由 {request.user.username} 手动取消"
        from django.utils import timezone
        task.finished_at = timezone.now()
        task.save(update_fields=["status", "message", "finished_at"])
        return ok(self.get_serializer(task).data)
