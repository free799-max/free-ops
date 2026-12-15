"""监控查询与聚合服务。

页面首屏走 overview（15 秒缓存）；列表页读资源的状态快照（由
monitor_worker 定时刷新）；打开详情抽屉再按需查单个实例的时序数据。
"""

import re
import time

from django.core.cache import cache
from django.utils import timezone

from .clients import (
    MonitorError, PrometheusClient, escape_label, get_client, parse_float,
)
from .models import MonitorAlert, MonitorDatasource, MonitorResource
from .presets import KIND_CHARTS, SCOPE_CHARTS

RANGES = {
    "15m": 900,
    "1h": 3600,
    "6h": 21600,
    "24h": 86400,
    "7d": 604800,
}

ACTIVE_STATUSES = ("pending", "firing", "acknowledged")


def parse_range(raw):
    """返回 (秒, 步长秒)。"""
    seconds = RANGES.get(raw or "1h", 3600)
    if seconds <= 3600:
        step = 60
    elif seconds <= 21600:
        step = 300
    elif seconds <= 86400:
        step = 900
    else:
        step = 3600
    return seconds, step


def matcher_fragment(labels):
    parts = []
    for key in sorted(labels or {}):
        value = labels[key]
        if value is None or value == "":
            continue
        parts.append(f'{key}="{escape_label(value)}"')
    return ("," + ",".join(parts)) if parts else ""


MATCH_RE = re.compile(r"\{\{match\}\}")


def render_expr(expr: str, labels=None) -> str:
    """把 {{match}} 替换成标签过滤。

    - ``metric{{match}}``              → ``metric{instance="x"}``
    - ``metric{a="b"{{match}}}``       → ``metric{a="b",instance="x"}``
    - 没有标签时两者都替换成空串（表达式仍然合法）。
    """
    fragment = matcher_fragment(labels or {})
    text = expr or ""

    def repl(match):
        prefix = text[:match.start()]
        if prefix.count("{") > prefix.count("}"):
            return fragment
        return "{%s}" % fragment[1:] if fragment else ""

    return MATCH_RE.sub(repl, text)


def _series_name(labels):
    for key in ("instance", "pod", "app", "job", "name"):
        value = (labels or {}).get(key)
        if value:
            return str(value)
    return "series"


def _matches(series_labels, resource_labels):
    for key, value in (resource_labels or {}).items():
        if value in (None, ""):
            continue
        if str((series_labels or {}).get(key)) != str(value):
            return False
    return True


def resolve_datasource(scope, datasource_id=None):
    if datasource_id:
        datasource = MonitorDatasource.objects.filter(pk=datasource_id).first()
        if datasource is None:
            raise MonitorError("数据源不存在")
        return datasource
    return _default_datasource("loki" if scope == "log" else "prometheus")


def _default_datasource(kind):
    return (
        MonitorDatasource.objects.filter(
            kind=kind, enabled=True, is_default=True).first()
        or MonitorDatasource.objects.filter(kind=kind, enabled=True).first()
    )


def datasource_health(datasource):
    key = f"monitor:datasource:health:{datasource.id}"
    cached = cache.get(key)
    if cached is not None:
        return cached
    started = time.monotonic()
    payload = {
        "id": datasource.id, "name": datasource.name,
        "kind": datasource.kind, "base_url": datasource.base_url,
    }
    try:
        client = get_client(datasource)
        if datasource.kind == "loki":
            client.ready()
            info = {"version": ""}
        else:
            info = client.buildinfo() or {}
        payload.update({
            "ok": True, "error": "",
            "version": info.get("version", "") or "",
            "latency_ms": int((time.monotonic() - started) * 1000),
        })
    except MonitorError as exc:
        payload.update({"ok": False, "error": str(exc), "latency_ms": None})
    cache.set(key, payload, 30)
    return payload


def _instant_value(client, expr, labels=None):
    try:
        series = client.query(render_expr(expr, labels))
    except MonitorError:
        return None
    for item in series:
        if item.get("value") is not None:
            return round(item["value"], 2)
    return None


def _charts(client, scope, start, end, step, labels=None, limit=8):
    charts = []
    errors = []
    for definition in SCOPE_CHARTS.get(scope, []):
        try:
            series = client.query_range(
                render_expr(definition["expr"], labels), start, end, step)
        except MonitorError as exc:
            errors.append(f"{definition['title']}: {exc}")
            continue
        rendered = []
        for item in series[:limit]:
            if not item["points"]:
                continue
            rendered.append({
                "name": _series_name(item["labels"]),
                "points": item["points"],
            })
        if not rendered:
            continue
        charts.append({
            "key": definition["key"], "title": definition["title"],
            "unit": definition["unit"], "kind": definition["kind"],
            "description": definition.get("description", ""),
            "series": rendered,
        })
    return charts, errors


def _resource_cards(scope):
    queryset = MonitorResource.objects.filter(scope=scope, enabled=True)
    total = queryset.count()
    up = queryset.filter(last_status="up").count()
    down = queryset.filter(last_status="down").count()
    active = MonitorAlert.objects.filter(scope=scope, status__in=ACTIVE_STATUSES)
    return {
        "total": total, "up": up, "down": down,
        "unknown": max(total - up - down, 0),
        "alerts": active.count(),
        "critical": active.filter(severity="critical").count(),
    }


def _alerts_payload(scope, limit=10):
    order = {"critical": 0, "warning": 1, "info": 2}
    rows = list(MonitorAlert.objects.filter(
        scope=scope, status__in=ACTIVE_STATUSES)
        .select_related("rule")[:200])
    rows.sort(key=lambda row: (order.get(row.severity, 9), -row.started_at.timestamp()))
    return [
        {
            "id": row.id,
            "summary": row.summary or (row.rule.name if row.rule else ""),
            "severity": row.severity,
            "status": row.status,
            "labels": row.labels,
            "value": row.value,
            "started_at": row.started_at,
            "rule_name": row.rule.name if row.rule else "",
        }
        for row in rows[:limit]
    ]


def build_overview(scope, range_key="1h", datasource_id=None,
                   with_charts=True):
    seconds, step = parse_range(range_key)
    end = time.time()
    start = end - seconds
    datasource = resolve_datasource(scope, datasource_id)
    cache_key = (
        f"monitor:overview:{datasource.id if datasource else 0}:"
        f"{scope}:{range_key}:{'charts' if with_charts else 'cards'}")
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    counts = _resource_cards(scope)
    cards = []
    charts = []
    errors = []
    health = None

    up_status = "up" if counts["up"] else (
        "down" if counts["total"] else None)

    if scope == "infra":
        cards = [
            {"key": "total", "label": "主机总数", "value": counts["total"], "unit": "台"},
            {"key": "up", "label": "在线", "value": counts["up"], "unit": "台",
             "status": up_status},
            {"key": "down", "label": "离线", "value": counts["down"], "unit": "台",
             "status": "down" if counts["down"] else "up"},
        ]
    elif scope == "middleware":
        cards = [
            {"key": "total", "label": "实例总数", "value": counts["total"], "unit": "个"},
            {"key": "up", "label": "正常", "value": counts["up"], "unit": "个",
             "status": up_status},
            {"key": "down", "label": "异常", "value": counts["down"], "unit": "个",
             "status": "down" if counts["down"] else "up"},
        ]
    elif scope == "application":
        cards = [
            {"key": "total", "label": "应用总数", "value": counts["total"], "unit": "个"},
            {"key": "up", "label": "可用", "value": counts["up"], "unit": "个",
             "status": up_status},
        ]
    else:
        cards = [
            {"key": "total", "label": "日志源", "value": counts["total"], "unit": "个"},
        ]

    if datasource is None:
        errors.append("尚未配置数据源，请先在「数据源」中添加 Prometheus")
    else:
        health = datasource_health(datasource)
        if not health.get("ok"):
            errors.append(health.get("error") or "数据源不可用")
        elif scope != "log":
            client = get_client(datasource)
            if scope == "infra":
                cpu = _instant_value(
                    client, SCOPE_CHARTS["infra"][0]["expr"])
                memory = _instant_value(
                    client, SCOPE_CHARTS["infra"][1]["expr"])
                cards.extend([
                    {"key": "cpu", "label": "平均 CPU", "value": cpu, "unit": "%"},
                    {"key": "memory", "label": "平均内存", "value": memory, "unit": "%"},
                ])
            elif scope == "application":
                qps = _instant_value(client, "sum(rate(http_requests_total[5m]))")
                rate = _instant_value(
                    client,
                    'sum(rate(http_requests_total{status=~"5.."}[5m])) '
                    "/ sum(rate(http_requests_total[5m])) * 100")
                cards.extend([
                    {"key": "qps", "label": "QPS", "value": qps, "unit": "次/s"},
                    {"key": "errors", "label": "5xx 错误率", "value": rate, "unit": "%"},
                ])
            if with_charts:
                charts, chart_errors = _charts(client, scope, start, end, step)
                errors.extend(chart_errors)

    cards.append({
        "key": "alerts", "label": "活跃告警", "value": counts["alerts"],
        "unit": "条", "status": "down" if counts["critical"] else None,
    })

    payload = {
        "scope": scope,
        "range": range_key,
        "datasource": health,
        "cards": cards,
        "charts": charts,
        "alerts": _alerts_payload(scope),
        "errors": errors,
        "updated_at": timezone.now(),
    }
    cache.set(cache_key, payload, 15)
    return payload


def resource_metrics(resource: MonitorResource, range_key="1h"):
    seconds, step = parse_range(range_key)
    end = time.time()
    start = end - seconds
    if resource.scope == "log":
        return {"charts": [], "errors": []}
    datasource = resource.datasource or _default_datasource("prometheus")
    if datasource is None:
        raise MonitorError("尚未配置 Prometheus 数据源")
    client = get_client(datasource)
    charts = []
    errors = []
    for definition in KIND_CHARTS.get(resource.kind, []):
        try:
            series = client.query_range(
                render_expr(definition["expr"], resource.labels),
                start, end, step)
        except MonitorError as exc:
            errors.append(f"{definition['title']}: {exc}")
            continue
        rendered = []
        for item in series[:6]:
            if item["points"]:
                rendered.append({
                    "name": _series_name(item["labels"]),
                    "points": item["points"],
                })
        if rendered:
            charts.append({
                "key": definition["key"], "title": definition["title"],
                "unit": definition["unit"], "kind": definition["kind"],
                "series": rendered,
            })
    return {"charts": charts, "errors": errors}


def refresh_resources(scope=None):
    """刷新资源状态快照：按数据源批量查询，避免逐个资源打接口。"""
    queryset = MonitorResource.objects.filter(enabled=True).select_related(
        "datasource")
    if scope:
        queryset = queryset.filter(scope=scope)
    groups = {}
    for resource in queryset:
        datasource = resource.datasource or _default_datasource(
            "loki" if resource.scope == "log" else "prometheus")
        if datasource is None:
            continue
        groups.setdefault(datasource.id, (datasource, []))[1].append(resource)

    refreshed = 0
    for datasource, resources in groups.values():
        try:
            client = get_client(datasource)
        except MonitorError:
            continue
        if datasource.kind == "loki":
            try:
                client.ready()
                status, detail = "up", {}
            except MonitorError:
                status, detail = "down", {}
            now = timezone.now()
            for resource in resources:
                resource.last_status = status
                resource.last_detail = detail
                resource.last_checked_at = now
            MonitorResource.objects.bulk_update(
                resources, ["last_status", "last_detail", "last_checked_at"])
            refreshed += len(resources)
            continue

        try:
            up_series = client.query("up")
        except MonitorError:
            continue
        up_values = [item for item in up_series if item.get("value") is not None]

        kinds = {resource.kind for resource in resources}
        detail_series = {}
        for kind in kinds:
            for definition in KIND_CHARTS.get(kind, [])[:3]:
                try:
                    detail_series[(kind, definition["key"])] = client.query(
                        render_expr(definition["expr"]))
                except MonitorError:
                    continue

        now = timezone.now()
        for resource in resources:
            if not resource.labels:
                resource.last_status = "unknown"
                resource.last_detail = {}
                resource.last_checked_at = now
                continue
            matched_up = next(
                (item for item in up_values
                 if _matches(item["labels"], resource.labels)), None)
            if matched_up is None:
                resource.last_status = "unknown"
            else:
                resource.last_status = (
                    "up" if matched_up["value"] and matched_up["value"] > 0
                    else "down")
            detail = {}
            for (kind, key), series in detail_series.items():
                if kind != resource.kind:
                    continue
                match = next(
                    (item for item in series
                     if item.get("value") is not None
                     and _matches(item["labels"], resource.labels)), None)
                if match is not None:
                    detail[key] = round(match["value"], 2)
            resource.last_detail = detail
            resource.last_checked_at = now

        MonitorResource.objects.bulk_update(
            resources, ["last_status", "last_detail", "last_checked_at"])
        refreshed += len(resources)
    return refreshed


def _guess_kind(job: str) -> str:
    lowered = (job or "").lower()
    mapping = [
        ("mysqld", "mysql"), ("mysql", "mysql"),
        ("postgres", "postgresql"), ("pg", "postgresql"),
        ("redis", "redis"),
        ("mongo", "mongodb"),
        ("nginx", "nginx"),
        ("kafka", "kafka"),
        ("rabbit", "rabbitmq"),
        ("elastic", "elasticsearch"),
        ("kube", "kubernetes"),
        ("node", "host"),
        ("app", "app"),
    ]
    for keyword, kind in mapping:
        if keyword in lowered:
            return kind
    return "host"


def discover_resources(datasource, scope):
    """从数据源发现可导入的对象。"""
    client = get_client(datasource)
    if scope == "log":
        apps = []
        try:
            apps = client.label_values("app")
        except MonitorError:
            apps = []
        return [
            {
                "name": app,
                "kind": "log_source",
                "labels": {"app": app},
                "log_selector": '{app="%s"}' % escape_label(app),
                "status": "unknown",
            }
            for app in apps
        ]

    series = client.query("up")
    seen = set()
    rows = []
    for item in series:
        labels = item.get("labels") or {}
        job = labels.get("job", "")
        instance = labels.get("instance", "")
        kind = _guess_kind(job)
        if scope == "infra":
            kind = "host"
        elif scope == "application":
            kind = "app"
        name = instance or labels.get("app") or job
        key = (kind, name)
        if not name or key in seen:
            continue
        seen.add(key)
        rows.append({
            "name": name,
            "kind": kind,
            "labels": {k: v for k, v in labels.items()
                       if k in ("instance", "job", "app", "namespace", "pod")},
            "status": "up" if (item.get("value") or 0) > 0 else "down",
        })
    rows.sort(key=lambda row: row["name"])
    return rows


def _log_selector(resource):
    return (resource.log_selector or "").strip() or "{}"


def _log_query(selector, keyword):
    if not keyword:
        return selector
    escaped = keyword.replace("\\", "\\\\").replace('"', '\\"')
    return f'{selector} |~ "(?i){escaped}"'


def query_logs(resource, keyword="", range_key="1h", limit=200,
               direction="backward"):
    datasource = resource.datasource or _default_datasource("loki")
    if datasource is None:
        raise MonitorError("尚未配置 Loki 数据源")
    seconds, _ = parse_range(range_key)
    end = time.time()
    start = end - seconds
    selector = _log_selector(resource)
    client = get_client(datasource)
    result = client.query_range(
        _log_query(selector, keyword), start, end,
        limit=min(max(int(limit or 200), 1), 1000), direction=direction)
    lines = []
    for stream in result["streams"]:
        labels = stream["labels"]
        for entry in stream["entries"]:
            lines.append({
                "ts": entry["ts"],
                "labels": labels,
                "line": entry["line"],
            })
    lines.sort(key=lambda item: item["ts"], reverse=(direction == "backward"))
    return {
        "selector": selector,
        "query": _log_query(selector, keyword),
        "count": len(lines),
        "lines": lines[:limit],
    }


def log_stats(resource, range_key="1h"):
    datasource = resource.datasource or _default_datasource("loki")
    if datasource is None:
        raise MonitorError("尚未配置 Loki 数据源")
    seconds, step = parse_range(range_key)
    end = time.time()
    start = end - seconds
    selector = _log_selector(resource)
    client = get_client(datasource)
    definitions = [
        ("total", "日志总量", f"sum(count_over_time({selector} [5m]))", "条/s"),
        ("error", "ERROR 趋势",
         f'sum(count_over_time({selector} |~ "(?i)error|fatal|exception" [5m]))',
         "条/s"),
        ("warn", "WARN 趋势",
         f'sum(count_over_time({selector} |~ "(?i)warn" [5m]))', "条/s"),
    ]
    charts = []
    errors = []
    for key, title, expr, unit in definitions:
        try:
            series = client.metric_range(expr, start, end, step)
        except MonitorError as exc:
            errors.append(f"{title}: {exc}")
            continue
        points = [
            {"name": _series_name(item["labels"]), "points": item["points"]}
            for item in series if item["points"]
        ]
        if not points:
            continue
        charts.append({
            "key": key, "title": title, "unit": unit, "kind": "line",
            "series": points,
        })
    return {"charts": charts, "errors": errors}
