"""告警求值与状态机。

一次 run_once() 遍历所有启用规则：
    查询数据源 → 与阈值比较 → 更新 MonitorAlert 状态 → 需要时发通知。

状态流转：
    pending（条件满足但未到 for_seconds）
        → firing（持续达标，发通知）
        → acknowledged（人工确认，不再重复通知）
        → resolved（条件不再满足，可选恢复通知）
"""

import hashlib

from django.utils import timezone

from apps.notify.models import NotifyChannel
from apps.notify.senders import notify_send

from .clients import get_client, default_datasource
from .models import (
    MonitorAlert, MonitorAlertLog, MonitorAlertRule, MonitorSilence,
)
from .presets import SCOPE_LABELS, SEVERITY_LABELS
from .services import render_expr

ACTIVE_STATUSES = ("pending", "firing", "acknowledged")


def fingerprint(rule_id, labels):
    raw = "|".join(f"{key}={labels[key]}" for key in sorted(labels or {}))
    return hashlib.md5(f"{rule_id}:{raw}".encode("utf-8")).hexdigest()


def _labels_text(labels):
    return ", ".join(
        f"{key}={value}" for key, value in (labels or {}).items()
        if key != "__name__")


def active_silences(now=None):
    now = now or timezone.now()
    return [item for item in MonitorSilence.objects.filter(enabled=True)
            if item.is_active(now)]


def rule_series(rule: MonitorAlertRule):
    datasource = rule.datasource or default_datasource(
        "loki" if rule.kind == "log" else "prometheus")
    client = get_client(datasource)
    expr = render_expr(rule.expr)
    if rule.kind == "log":
        return client.instant_query(expr)
    return client.query(expr)


def breaching_series(rule: MonitorAlertRule):
    rows = []
    for item in rule_series(rule):
        value = item.get("value")
        if value is None:
            continue
        if rule.compare(value):
            labels = {key: val for key, val in (item.get("labels") or {}).items()
                      if key != "__name__"}
            rows.append({"labels": labels, "value": round(value, 2)})
    return rows


def _channels(rule):
    channels = list(rule.channels.filter(enabled=True))
    if channels:
        return channels
    return list(NotifyChannel.objects.filter(enabled=True))


def _alert_content(rule, alert):
    value = "-" if alert.value is None else alert.value
    return "\n".join([
        f"**级别**: {SEVERITY_LABELS.get(rule.severity, rule.severity)}",
        f"**分类**: {SCOPE_LABELS.get(rule.scope, rule.scope)}",
        f"**对象**: {_labels_text(alert.labels) or '-'}",
        f"**当前值**: {value}（阈值 {rule.operator} {rule.threshold}）",
        f"**开始时间**: {timezone.localtime(alert.started_at):%Y-%m-%d %H:%M:%S}",
        f"**说明**: {alert.description or rule.description or '-'}",
    ])


def notify_alert(rule, alert, state="firing"):
    channels = _channels(rule)
    if not channels:
        return []
    severity = SEVERITY_LABELS.get(rule.severity, rule.severity)
    title = alert.summary or rule.name
    if state == "firing":
        message = _alert_content(rule, alert)
        title = f"[{severity}] {title}"
    else:
        message = "\n".join([
            f"**对象**: {_labels_text(alert.labels) or '-'}",
            f"**恢复时间**: "
            f"{timezone.localtime(alert.resolved_at or timezone.now()):%Y-%m-%d %H:%M:%S}",
        ])
        title = f"[恢复] {title}"
    results = notify_send(
        channels, title=title, content=message,
        source=f"monitor.rule:{rule.id}")
    MonitorAlertLog.objects.create(
        alert=alert, action="notified",
        detail=f"{state} 通知已发送 {len(results)} 个渠道")
    return results


def _create_alert(rule, item, now):
    status = "firing" if rule.for_seconds == 0 else "pending"
    alert = MonitorAlert.objects.create(
        rule=rule,
        source="rule",
        fingerprint=fingerprint(rule.id, item["labels"]),
        scope=rule.scope,
        severity=rule.severity,
        status=status,
        labels=item["labels"],
        value=item["value"],
        summary=rule.summary or rule.name,
        description=rule.description,
        started_at=now,
        last_seen_at=now,
    )
    MonitorAlertLog.objects.create(
        alert=alert, action="fired",
        detail="触发告警" if status == "firing" else
        f"条件满足，等待 {rule.for_seconds}s 后触发")
    return alert


def sync_rule(rule, rows, now, silences=None):
    """把一次求值结果同步到告警表，返回 (新触发数, 恢复数)。"""
    silences = silences or []
    active = {
        alert.fingerprint: alert
        for alert in MonitorAlert.objects.filter(
            rule=rule, status__in=ACTIVE_STATUSES)
    }
    seen = set()
    fired = 0

    for item in rows:
        key = fingerprint(rule.id, item["labels"])
        seen.add(key)
        alert = active.get(key)
        silenced = any(silence.matches(rule.scope, item["labels"])
                       for silence in silences)

        if alert is None:
            if silenced:
                continue
            alert = _create_alert(rule, item, now)
            if alert.status == "firing":
                notify_alert(rule, alert, "firing")
                fired += 1
            continue

        was = alert.status
        alert.value = item["value"]
        alert.last_seen_at = now
        if was == "pending":
            elapsed = (now - alert.started_at).total_seconds()
            if elapsed >= rule.for_seconds:
                alert.status = "firing"
                MonitorAlertLog.objects.create(
                    alert=alert, action="fired", detail="持续达标，触发告警")
                notify_alert(rule, alert, "firing")
                fired += 1
        alert.save(update_fields=[
            "value", "last_seen_at", "status", "updated_at"])

    resolved = 0
    for key, alert in active.items():
        if key in seen:
            continue
        was = alert.status
        alert.status = "resolved"
        alert.resolved_at = now
        alert.save(update_fields=["status", "resolved_at", "updated_at"])
        MonitorAlertLog.objects.create(
            alert=alert, action="resolved", detail="条件已恢复")
        if rule.notify_resolved and was in ("firing", "acknowledged"):
            notify_alert(rule, alert, "resolved")
        resolved += 1
    return fired, resolved


def evaluate_rule(rule, now=None):
    now = now or timezone.now()
    rows = breaching_series(rule)
    silences = active_silences(now)
    fired, resolved = sync_rule(rule, rows, now, silences)
    rule.last_eval_at = now
    rule.last_state = "firing" if rows else "ok"
    rule.last_error = ""
    rule.last_value = max((item["value"] for item in rows), default=None)
    rule.save(update_fields=[
        "last_eval_at", "last_state", "last_error", "last_value",
        "updated_at"])
    return {"fired": fired, "resolved": resolved, "breaching": len(rows)}


def run_once(stdout=None):
    now = timezone.now()
    stats = {"rules": 0, "fired": 0, "resolved": 0, "errors": 0}
    lines = []
    rules = MonitorAlertRule.objects.filter(enabled=True).prefetch_related(
        "channels")
    for rule in rules:
        stats["rules"] += 1
        try:
            result = evaluate_rule(rule, now)
        except Exception as exc:  # 数据源连不上、表达式写错等都只记在规则上
            stats["errors"] += 1
            message = f"{type(exc).__name__}: {exc}"[:500]
            if rule.last_error != message:
                lines.append(f"[ERROR] 规则「{rule.name}」求值失败：{message}")
            rule.last_eval_at = now
            rule.last_state = "error"
            rule.last_error = message
            rule.save(update_fields=[
                "last_eval_at", "last_state", "last_error", "updated_at"])
            continue
        stats["fired"] += result["fired"]
        stats["resolved"] += result["resolved"]
        if result["fired"] or result["resolved"]:
            lines.append(
                f"[OK] 规则「{rule.name}」触发 {result['fired']} 条，"
                f"恢复 {result['resolved']} 条")
    if stdout:
        for line in lines:
            stdout.write(line)
    return stats


def ack_alert(alert, user, note=""):
    now = timezone.now()
    alert.acked_by = user
    alert.acked_at = now
    alert.note = note or alert.note
    if alert.status in ("pending", "firing"):
        alert.status = "acknowledged"
    alert.save(update_fields=[
        "acked_by", "acked_at", "note", "status", "updated_at"])
    MonitorAlertLog.objects.create(
        alert=alert, action="acked", operator=user,
        detail=note or "人工确认")
    return alert


def resolve_alert(alert, user=None, detail="人工恢复"):
    now = timezone.now()
    alert.status = "resolved"
    alert.resolved_at = now
    alert.save(update_fields=["status", "resolved_at", "updated_at"])
    MonitorAlertLog.objects.create(
        alert=alert, action="resolved", operator=user, detail=detail)
    return alert
