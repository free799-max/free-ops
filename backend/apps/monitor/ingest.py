"""Alertmanager Webhook 接收：把外部告警并入统一告警中心。"""

import hashlib

from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import MonitorAlert, MonitorAlertLog

ACTIVE = ("pending", "firing", "acknowledged")


def _fingerprint(item):
    supplied = item.get("fingerprint")
    if supplied:
        raw = str(supplied)
    else:
        labels = item.get("labels") or {}
        raw = "|".join(f"{key}={labels[key]}" for key in sorted(labels))
    return hashlib.md5(f"alertmanager:{raw}".encode("utf-8")).hexdigest()


def _parse_time(raw):
    if not raw:
        return None
    try:
        return parse_datetime(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def handle_alertmanager(payload):
    alerts = payload.get("alerts") or []
    created = 0
    resolved = 0
    now = timezone.now()
    for item in alerts:
        labels = dict(item.get("labels") or {})
        annotations = dict(item.get("annotations") or {})
        fingerprint = _fingerprint(item)
        status = (item.get("status") or "firing").lower()
        severity = labels.get("severity", "warning")
        if severity not in ("critical", "warning", "info"):
            severity = "warning"
        scope = labels.get("scope", "infra")
        if scope not in ("infra", "middleware", "log", "application"):
            scope = "infra"
        summary = annotations.get("summary") or labels.get("alertname") or "外部告警"
        description = annotations.get("description", "")
        existing = MonitorAlert.objects.filter(
            fingerprint=fingerprint, status__in=ACTIVE).first()

        if status == "resolved":
            if existing is None:
                continue
            existing.status = "resolved"
            existing.resolved_at = _parse_time(item.get("endsAt")) or now
            existing.save(update_fields=["status", "resolved_at", "updated_at"])
            MonitorAlertLog.objects.create(
                alert=existing, action="resolved",
                detail="Alertmanager 上报恢复")
            resolved += 1
            continue

        started_at = _parse_time(item.get("startsAt")) or now
        if existing is not None:
            existing.labels = labels
            existing.annotations = annotations
            existing.summary = summary
            existing.description = description
            existing.last_seen_at = now
            existing.save(update_fields=[
                "labels", "annotations", "summary", "description",
                "last_seen_at", "updated_at"])
            continue

        alert = MonitorAlert.objects.create(
            source="alertmanager", fingerprint=fingerprint,
            scope=scope, severity=severity, status="firing",
            labels=labels, annotations=annotations,
            summary=summary, description=description,
            started_at=started_at, last_seen_at=now,
        )
        MonitorAlertLog.objects.create(
            alert=alert, action="fired", detail="Alertmanager 上报")
        created += 1
    return {"total": len(alerts), "created": created, "resolved": resolved}
