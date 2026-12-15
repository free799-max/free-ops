from django.conf import settings
from django.utils import timezone

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import (
    AllowAny, IsAdminUser, IsAuthenticated,
)
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.cicd.models import AppConfig
from apps.notify.models import NotifyChannel
from apps.notify.senders import notify_send

from . import services
from .clients import MonitorError, get_client
from .evaluator import ack_alert, resolve_alert
from .ingest import handle_alertmanager
from .models import (
    MonitorAlert, MonitorAlertRule, MonitorDatasource, MonitorResource,
    MonitorSilence,
)
from .presets import (
    KIND_LABELS, RULE_TEMPLATES, SCOPE_KINDS, SCOPE_LABELS, SEVERITY_LABELS,
)
from .serializers import (
    MonitorAlertDetailSerializer, MonitorAlertRuleSerializer,
    MonitorAlertSerializer, MonitorDatasourceSerializer,
    MonitorResourceSerializer, MonitorSilenceSerializer,
)

ACTIVE_STATUSES = ("pending", "firing", "acknowledged")
RANGE_KEYS = list(services.RANGES.keys())


class MonitorUnavailable(APIException):
    status_code = 502
    default_detail = "监控数据源不可用"


def ok(data, message="success", status_code=200):
    return Response({"code": 0, "message": message, "data": data},
                    status=status_code)


def fail(message, status_code=400, data=None):
    return Response({"code": status_code, "message": message, "data": data},
                    status=status_code)


class MonitorReadPermissionMixin:
    """读接口所有登录用户可用，写接口仅管理员。"""

    def get_permissions(self):
        if self.action in ("list", "retrieve", "discover", "templates",
                           "preview", "metrics", "export", "stats"):
            return [IsAuthenticated()]
        return [IsAdminUser()]


class MonitorDatasourceViewSet(MonitorReadPermissionMixin,
                               viewsets.ModelViewSet):
    queryset = MonitorDatasource.objects.select_related("created_by")
    serializer_class = MonitorDatasourceSerializer
    filterset_fields = ["kind", "enabled"]
    search_fields = ["name", "base_url", "remark"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        datasource = self.get_object()
        try:
            client = get_client(datasource)
            if datasource.kind == "loki":
                client.ready()
                version = ""
            else:
                info = client.buildinfo() or {}
                version = info.get("version", "") or ""
        except MonitorError as exc:
            return fail(str(exc), status_code=502, data={"ok": False})
        return ok({"ok": True, "version": version,
                   "latency_ms": services.datasource_health(datasource)
                   .get("latency_ms")}, "连接成功")


class MonitorResourceViewSet(MonitorReadPermissionMixin,
                             viewsets.ModelViewSet):
    queryset = MonitorResource.objects.select_related("datasource")
    serializer_class = MonitorResourceSerializer
    filterset_fields = ["scope", "kind", "datasource", "enabled",
                        "last_status", "group"]
    search_fields = ["name", "description", "group"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=["get"])
    def discover(self, request):
        scope = request.query_params.get("scope") or "infra"
        if scope not in SCOPE_LABELS:
            raise ValidationError("未知监控分类")
        try:
            datasource = services.resolve_datasource(
                scope, request.query_params.get("datasource"))
            if datasource is None:
                raise MonitorError("尚未配置数据源")
            items = services.discover_resources(datasource, scope)
        except MonitorError as exc:
            raise MonitorUnavailable(str(exc)) from exc
        existing = {
            (row.scope, row.kind, row.name)
            for row in MonitorResource.objects.filter(scope=scope)
        }
        for item in items:
            item["exists"] = (scope, item["kind"], item["name"]) in existing
        return ok({"items": items, "total": len(items)})

    @action(detail=False, methods=["post"], url_path="import")
    def import_items(self, request):
        scope = request.data.get("scope") or "infra"
        if scope not in SCOPE_LABELS:
            raise ValidationError("未知监控分类")
        items = request.data.get("items") or []
        if not items:
            raise ValidationError("请选择要导入的对象")
        datasource_id = request.data.get("datasource")
        datasource = (
            MonitorDatasource.objects.filter(pk=datasource_id).first()
            if datasource_id else None)
        created = 0
        for item in items:
            name = (item.get("name") or "").strip()
            kind = item.get("kind") or SCOPE_KINDS[scope][0]
            if not name:
                continue
            _, is_created = MonitorResource.objects.get_or_create(
                scope=scope, kind=kind, name=name,
                defaults={
                    "datasource": datasource,
                    "labels": item.get("labels") or {},
                    "log_selector": item.get("log_selector") or "",
                    "created_by": request.user,
                })
            created += 1 if is_created else 0
        return ok({"created": created, "total": len(items)})

    @action(detail=False, methods=["post"], url_path="import-apps")
    def import_apps(self, request):
        datasource = (
            MonitorDatasource.objects.filter(
                pk=request.data.get("datasource")).first()
            if request.data.get("datasource") else None)
        created = 0
        apps = AppConfig.objects.filter(is_offline=False)
        for app in apps:
            _, is_created = MonitorResource.objects.get_or_create(
                scope="application", kind="app", name=app.name,
                defaults={
                    "datasource": datasource,
                    "labels": {"app": app.name},
                    "group": app.project,
                    "description": app.description,
                    "created_by": request.user,
                })
            created += 1 if is_created else 0
        return ok({"created": created, "total": apps.count()})

    @action(detail=False, methods=["post"])
    def refresh(self, request):
        scope = request.data.get("scope") or None
        if scope and scope not in SCOPE_LABELS:
            raise ValidationError("未知监控分类")
        count = services.refresh_resources(scope)
        return ok({"refreshed": count})

    @action(detail=True, methods=["get"])
    def metrics(self, request, pk=None):
        resource = self.get_object()
        try:
            data = services.resource_metrics(
                resource, request.query_params.get("range") or "1h")
        except MonitorError as exc:
            raise MonitorUnavailable(str(exc)) from exc
        return ok(data)


class MonitorOverviewView(APIView):
    def get(self, request):
        scope = request.query_params.get("scope") or "infra"
        if scope not in SCOPE_LABELS:
            raise ValidationError("未知监控分类")
        range_key = request.query_params.get("range") or "1h"
        datasource_id = request.query_params.get("datasource") or None
        with_charts = request.query_params.get("charts", "1") not in (
            "0", "false", "False")
        try:
            data = services.build_overview(
                scope, range_key, datasource_id, with_charts=with_charts)
        except MonitorError as exc:
            raise MonitorUnavailable(str(exc)) from exc
        return ok(data)


class MonitorAlertRuleViewSet(MonitorReadPermissionMixin,
                              viewsets.ModelViewSet):
    queryset = MonitorAlertRule.objects.select_related(
        "datasource", "created_by").prefetch_related("channels")
    serializer_class = MonitorAlertRuleSerializer
    filterset_fields = ["scope", "kind", "severity", "enabled", "datasource"]
    search_fields = ["name", "expr", "description"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=False, methods=["get"])
    def templates(self, request):
        return ok({
            "templates": RULE_TEMPLATES,
            "scopes": SCOPE_LABELS,
            "kinds": KIND_LABELS,
            "severities": SEVERITY_LABELS,
            "ranges": RANGE_KEYS,
        })

    @action(detail=False, methods=["post"])
    def preview(self, request):
        expr = (request.data.get("expr") or "").strip()
        if not expr:
            raise ValidationError("请填写查询表达式")
        kind = request.data.get("kind") or "metric"
        operator = request.data.get("operator") or "gt"
        threshold = request.data.get("threshold", 0)
        try:
            threshold = float(threshold)
        except (TypeError, ValueError):
            raise ValidationError("阈值必须是数字")
        datasource = None
        datasource_id = request.data.get("datasource")
        try:
            datasource = services.resolve_datasource(
                "log" if kind == "log" else "infra", datasource_id)
            if datasource is None:
                raise MonitorError("尚未配置数据源")
            client = get_client(datasource)
            rows = (client.instant_query(expr)
                    if kind == "log" else client.query(expr))
        except MonitorError as exc:
            raise MonitorUnavailable(str(exc)) from exc

        def compare(value):
            table = {
                "gt": value > threshold, "gte": value >= threshold,
                "lt": value < threshold, "lte": value <= threshold,
                "eq": value == threshold, "ne": value != threshold,
            }
            return table.get(operator, False)

        items = []
        for row in rows[:50]:
            value = row.get("value")
            items.append({
                "labels": row.get("labels") or {},
                "value": value,
                "breaching": value is not None and compare(value),
            })
        return ok({"items": items, "total": len(items)})

    @action(detail=True, methods=["post"])
    def test(self, request, pk=None):
        rule = self.get_object()
        channels = list(rule.channels.filter(enabled=True)) or list(
            NotifyChannel.objects.filter(enabled=True))
        if not channels:
            raise ValidationError("没有可用的通知渠道")
        results = notify_send(
            channels, title=f"[测试] {rule.name}",
            content="这是一条监控告警测试消息，仅用于验证通知渠道。",
            source=f"monitor.rule:{rule.id}")
        return ok({"results": results})


class MonitorAlertViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = MonitorAlert.objects.select_related(
        "rule", "acked_by").prefetch_related("timeline")
    serializer_class = MonitorAlertSerializer
    filterset_fields = ["scope", "severity", "status", "source", "rule"]
    search_fields = ["summary", "description"]
    ordering_fields = ["started_at", "last_seen_at", "severity", "status"]

    def get_serializer_class(self):
        if self.action == "retrieve":
            return MonitorAlertDetailSerializer
        return MonitorAlertSerializer

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        if self.request.query_params.get("active") in ("1", "true"):
            queryset = queryset.filter(status__in=ACTIVE_STATUSES)
        return queryset

    @action(detail=True, methods=["post"])
    def ack(self, request, pk=None):
        alert = self.get_object()
        ack_alert(alert, request.user, request.data.get("note", ""))
        fresh = self.get_queryset().get(pk=alert.pk)
        return ok(MonitorAlertDetailSerializer(fresh).data, "已确认")

    @action(detail=False, methods=["post"], url_path="bulk-ack")
    def bulk_ack(self, request):
        ids = request.data.get("ids") or []
        if not ids:
            raise ValidationError("请选择要确认的告警")
        note = request.data.get("note", "")
        updated = 0
        for alert in MonitorAlert.objects.filter(
                pk__in=ids, status__in=("pending", "firing")):
            ack_alert(alert, request.user, note)
            updated += 1
        return ok({"updated": updated})

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        alert = self.get_object()
        resolve_alert(alert, request.user, "人工恢复")
        fresh = self.get_queryset().get(pk=alert.pk)
        return ok(MonitorAlertDetailSerializer(fresh).data, "已恢复")

    @action(detail=False, methods=["get"])
    def stats(self, request):
        active = MonitorAlert.objects.filter(status__in=ACTIVE_STATUSES)
        today = timezone.localdate()
        return ok({
            "active": active.count(),
            "critical": active.filter(severity="critical").count(),
            "warning": active.filter(severity="warning").count(),
            "pending": active.filter(status="pending").count(),
            "firing": active.filter(status="firing").count(),
            "acknowledged": active.filter(status="acknowledged").count(),
            "today_resolved": MonitorAlert.objects.filter(
                status="resolved", resolved_at__date=today).count(),
        })


class MonitorSilenceViewSet(MonitorReadPermissionMixin,
                            viewsets.ModelViewSet):
    queryset = MonitorSilence.objects.select_related("created_by")
    serializer_class = MonitorSilenceSerializer
    filterset_fields = ["scope", "enabled"]
    search_fields = ["name", "reason"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class LogsQueryView(APIView):
    def get(self, request):
        resource = self._resource(request)
        try:
            data = services.query_logs(
                resource,
                keyword=request.query_params.get("keyword", ""),
                range_key=request.query_params.get("range") or "1h",
                limit=int(request.query_params.get("limit") or 200),
                direction=request.query_params.get("direction") or "backward",
            )
        except MonitorError as exc:
            raise MonitorUnavailable(str(exc)) from exc
        return ok(data)

    @staticmethod
    def _resource(request):
        resource_id = request.query_params.get("resource")
        resource = MonitorResource.objects.filter(
            pk=resource_id, scope="log").select_related("datasource").first()
        if resource is None:
            raise ValidationError("请先选择日志源")
        return resource


class LogsStatsView(APIView):
    def get(self, request):
        resource = LogsQueryView._resource(request)
        try:
            data = services.log_stats(
                resource, request.query_params.get("range") or "1h")
        except MonitorError as exc:
            raise MonitorUnavailable(str(exc)) from exc
        return ok(data)


class AlertmanagerIngestView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        token = getattr(settings, "MONITOR_INGEST_TOKEN", "")
        if token:
            if request.headers.get("X-Monitor-Token") != token:
                return fail("token 校验失败", status_code=401)
        elif not getattr(request.user, "is_authenticated", False):
            return fail("未授权：请配置 MONITOR_INGEST_TOKEN "
                        "或在请求头携带登录凭证", status_code=401)
        if not isinstance(request.data, dict):
            raise ValidationError("无效的 Alertmanager payload")
        return ok(handle_alertmanager(request.data))
