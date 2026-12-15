"""Prometheus / Loki HTTP API 客户端。

只做三件事：拼 URL、带上认证、把返回结构归一成
{"labels": {...}, "value": float} / {"labels": {...}, "points": [[ms, float]]}。
所有异常统一抛 MonitorError，由上层转成接口错误或规则上的 last_error。
"""

import math

import requests

from apps.secret.services import resolve_value


class MonitorError(RuntimeError):
    """数据源不可用、认证失败或查询语法错误。"""


def parse_float(raw):
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if math.isnan(value) or math.isinf(value):
        return None
    return value


def escape_label(value) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def label_selector(labels: dict, extra=None) -> str:
    """{instance="10.0.0.1:9100",job="node"}"""
    merged = dict(labels or {})
    merged.update(extra or {})
    parts = []
    for key in sorted(merged):
        value = merged[key]
        if value is None or value == "":
            continue
        parts.append(f'{key}="{escape_label(value)}"')
    return "{" + ",".join(parts) + "}" if parts else ""


class BaseClient:
    def __init__(self, datasource):
        if datasource is None:
            raise MonitorError("未选择监控数据源")
        if not datasource.enabled:
            raise MonitorError(f"数据源「{datasource.name}」已停用")
        self.datasource = datasource
        self.base_url = (datasource.base_url or "").rstrip("/")
        if not self.base_url:
            raise MonitorError(f"数据源「{datasource.name}」地址为空")
        self.timeout = datasource.timeout or 10
        self.session = requests.Session()
        self.session.headers.update({"Accept": "application/json"})
        self._apply_auth()

    def _apply_auth(self):
        auth_type = self.datasource.auth_type
        if auth_type == "none":
            return
        if not self.datasource.secret_ref:
            raise MonitorError("数据源已开启认证，但未绑定密钥")
        token = resolve_value(
            self.datasource.secret_ref,
            source=f"monitor:datasource:{self.datasource.id}")
        if auth_type == "basic":
            self.session.auth = (self.datasource.username or "", token)
        elif auth_type == "bearer":
            self.session.headers["Authorization"] = f"Bearer {token}"

    def request(self, path, params=None):
        url = f"{self.base_url}{path}"
        try:
            resp = self.session.get(
                url, params=params, timeout=self.timeout,
                verify=self.datasource.verify_ssl)
        except requests.RequestException as exc:
            raise MonitorError(
                f"连接数据源「{self.datasource.name}」失败：{exc}") from exc
        if resp.status_code >= 400:
            raise MonitorError(
                f"数据源返回 HTTP {resp.status_code}：{resp.text[:200]}")
        try:
            return resp.json()
        except ValueError as exc:
            raise MonitorError("数据源返回的不是 JSON 响应") from exc

    def ping(self, path):
        url = f"{self.base_url}{path}"
        try:
            resp = self.session.get(
                url, timeout=self.timeout,
                verify=self.datasource.verify_ssl)
        except requests.RequestException as exc:
            raise MonitorError(
                f"连接数据源「{self.datasource.name}」失败：{exc}") from exc
        if resp.status_code >= 400:
            raise MonitorError(
                f"数据源返回 HTTP {resp.status_code}：{resp.text[:200]}")
        return resp


class PrometheusClient(BaseClient):
    def _api(self, path, params=None):
        payload = self.request(f"/api/v1{path}", params)
        if not isinstance(payload, dict) or payload.get("status") != "success":
            error = payload.get("error") if isinstance(payload, dict) else None
            raise MonitorError(error or "Prometheus 查询失败")
        return payload.get("data")

    def buildinfo(self):
        return self._api("/status/buildinfo") or {}

    def query(self, expr, at=None):
        params = {"query": expr}
        if at is not None:
            params["time"] = at
        data = self._api("/query", params) or {}
        series = []
        for item in data.get("result") or []:
            value = parse_float((item.get("value") or [None, None])[1])
            series.append({
                "labels": item.get("metric") or {},
                "value": value,
            })
        return series

    def query_range(self, expr, start, end, step):
        data = self._api("/query_range", {
            "query": expr, "start": start, "end": end, "step": step,
        }) or {}
        result = []
        for item in data.get("result") or []:
            points = []
            for ts, raw in item.get("values") or []:
                value = parse_float(raw)
                if value is None:
                    continue
                points.append([int(float(ts) * 1000), round(value, 4)])
            result.append({
                "labels": item.get("metric") or {},
                "points": points,
            })
        return result

    def series(self, match, start=None, end=None):
        params = {"match[]": match}
        if start is not None:
            params["start"] = start
        if end is not None:
            params["end"] = end
        return self._api("/series", params) or []

    def label_values(self, label):
        return self._api(f"/label/{label}/values") or []


class LokiClient(BaseClient):
    def ready(self):
        self.ping("/ready")
        return True

    def buildinfo(self):
        try:
            payload = self.request("/loki/api/v1/status/buildinfo")
            return payload.get("version") and {"version": payload["version"]} or {}
        except MonitorError:
            return self.ready() and {"version": ""} or {}

    def labels(self):
        payload = self.request("/loki/api/v1/labels")
        return (payload.get("data") or []) if isinstance(payload, dict) else []

    def label_values(self, label, query=None):
        params = {"query": query} if query else None
        payload = self.request(f"/loki/api/v1/label/{label}/values", params)
        return (payload.get("data") or []) if isinstance(payload, dict) else []

    def instant_query(self, query):
        """LogQL 指标查询（count_over_time / rate / sum 等）。"""
        payload = self.request("/loki/api/v1/query", {"query": query})
        if not isinstance(payload, dict) or payload.get("status") != "success":
            raise MonitorError(
                payload.get("error") if isinstance(payload, dict)
                else "Loki 查询失败")
        data = payload.get("data") or {}
        series = []
        for item in data.get("result") or []:
            value = parse_float((item.get("value") or [None, None])[1])
            series.append({
                "labels": item.get("metric") or {},
                "value": value,
            })
        return series

    def query_range(self, query, start, end, limit=200, direction="backward"):
        """start/end 为秒级时间戳，返回按时间排序的日志流。"""
        payload = self.request("/loki/api/v1/query_range", {
            "query": query,
            "start": f"{int(start * 1e9)}",
            "end": f"{int(end * 1e9)}",
            "limit": limit,
            "direction": direction,
        })
        if not isinstance(payload, dict) or payload.get("status") != "success":
            raise MonitorError(
                payload.get("error") if isinstance(payload, dict)
                else "Loki 查询失败")
        data = payload.get("data") or {}
        streams = []
        for stream in data.get("result") or []:
            entries = []
            for ts, line in stream.get("values") or []:
                entries.append({
                    "ts": round(int(ts) / 1e9, 3),
                    "line": line,
                })
            entries.sort(key=lambda item: item["ts"],
                         reverse=(direction == "backward"))
            streams.append({
                "labels": stream.get("stream") or {},
                "entries": entries,
            })
        streams.sort(
            key=lambda item: max(
                (entry["ts"] for entry in item["entries"]), default=0),
            reverse=(direction == "backward"))
        return {"streams": streams, "stats": data.get("stats") or {}}

    def metric_range(self, query, start, end, step):
        """LogQL 指标查询的时间序列。"""
        payload = self.request("/loki/api/v1/query_range", {
            "query": query,
            "start": f"{int(start * 1e9)}",
            "end": f"{int(end * 1e9)}",
            "step": f"{int(step)}s",
            "limit": 1000,
        })
        if not isinstance(payload, dict) or payload.get("status") != "success":
            raise MonitorError(
                payload.get("error") if isinstance(payload, dict)
                else "Loki 查询失败")
        data = payload.get("data") or {}
        result = []
        for item in data.get("result") or []:
            points = []
            for ts, raw in item.get("values") or []:
                value = parse_float(raw)
                if value is None:
                    continue
                points.append([int(float(ts) * 1000), round(value, 4)])
            result.append({
                "labels": item.get("metric") or {},
                "points": points,
            })
        return result


def get_client(datasource):
    if datasource is None:
        raise MonitorError("未选择监控数据源")
    if datasource.kind == "prometheus":
        return PrometheusClient(datasource)
    if datasource.kind == "loki":
        return LokiClient(datasource)
    raise MonitorError(f"暂不支持的数据源类型：{datasource.get_kind_display()}")


def default_datasource(kind):
    from .models import MonitorDatasource

    return (
        MonitorDatasource.objects.filter(kind=kind, enabled=True,
                                         is_default=True).first()
        or MonitorDatasource.objects.filter(kind=kind, enabled=True).first()
    )
