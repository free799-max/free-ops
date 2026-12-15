"""数据库任务队列：入队、领取、租约、取消与并发键。"""

from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone

from apps.task.models import TaskLog, TaskRun

from .inventory import normalize_target_hosts
from .variables import VariableError, build_context, snapshot_context

ACTIVE_STATUSES = ("preparing", "running")


def create_run(template, *, inputs=None, target_hosts=None, mode="apply",
               user=None, trigger_type="manual", ref=None, debug=False):
    if not template.enabled:
        raise VariableError("任务模板已停用")
    if mode not in dict(TaskRun.MODE_CHOICES):
        raise VariableError(f"执行模式非法: {mode}")

    target_hosts = normalize_target_hosts(
        target_hosts, required=template.engine == "ansible")
    inputs = inputs or {}
    builtins = {
        "TASK_PROJECT": template.project.name,
        "TASK_TEMPLATE": template.name,
        "TASK_ENGINE": template.engine,
        "TASK_MODE": mode,
    }
    context, sensitive, errors = build_context(
        template, inputs, builtins=builtins)
    if errors:
        raise VariableError("; ".join(errors))

    run = TaskRun.objects.create(
        project=template.project,
        template=template,
        template_name=template.name,
        engine=template.engine,
        mode=mode,
        trigger_type=trigger_type,
        triggered_by=user if getattr(user, "is_authenticated", False) else None,
        ref=ref or template.ref,
        inputs=inputs,
        target_hosts=target_hosts,
        input_snapshot=snapshot_context(context, sensitive),
        debug=debug,
    )
    return run


def claim_next(worker_id: str, *, lease_seconds: int = 120):
    now = timezone.now()
    with transaction.atomic():
        run = (
            TaskRun.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related(
                "template", "template__environment",
                "template__repository", "project",
            )
            .filter(status="queued", available_at__lte=now)
            .order_by("available_at", "id")
            .first()
        )
        if run is None:
            return None
        run.status = "preparing"
        run.worker_id = worker_id
        run.started_at = run.started_at or now
        run.heartbeat_at = now
        run.lease_expires_at = now + timedelta(seconds=lease_seconds)
        run.save(update_fields=[
            "status", "worker_id", "started_at", "heartbeat_at",
            "lease_expires_at",
        ])
        return run


def heartbeat(run_id: int, worker_id: str, *, lease_seconds: int = 120) -> bool:
    now = timezone.now()
    return TaskRun.objects.filter(
        pk=run_id, worker_id=worker_id, status__in=ACTIVE_STATUSES,
    ).update(
        heartbeat_at=now,
        lease_expires_at=now + timedelta(seconds=lease_seconds),
    ) > 0


def reschedule(run_id: int, *, delay_seconds: int = 30, reason: str = ""):
    now = timezone.now()
    TaskRun.objects.filter(pk=run_id, status__in=("queued", "preparing")).update(
        status="queued",
        worker_id="",
        lease_expires_at=None,
        heartbeat_at=None,
        started_at=None,
        available_at=now + timedelta(seconds=delay_seconds),
    )
    if reason:
        append_system_log(run_id, f"重新排队：{reason}\n")


def mark_running(run_id: int, worker_id: str) -> None:
    now = timezone.now()
    TaskRun.objects.filter(pk=run_id, worker_id=worker_id).update(
        status="running", heartbeat_at=now,
    )


def finish_run(run_id: int, status: str, *, exit_code=None, summary=None,
               error=""):
    TaskRun.objects.filter(pk=run_id).update(
        status=status,
        exit_code=exit_code,
        summary=summary or {},
        error=error or "",
        finished_at=timezone.now(),
        lease_expires_at=None,
        heartbeat_at=timezone.now(),
    )


def request_cancel(run_id: int) -> TaskRun | None:
    run = TaskRun.objects.filter(pk=run_id).first()
    if run is None:
        return None
    if run.is_terminal:
        return run
    now = timezone.now()
    if run.status == "queued":
        run.status = "canceled"
        run.cancel_requested = True
        run.finished_at = now
        run.save(update_fields=["status", "cancel_requested", "finished_at"])
        return run
    TaskRun.objects.filter(pk=run_id).update(cancel_requested=True)
    run.cancel_requested = True
    return run


def cancel_requested(run_id: int) -> bool:
    return bool(
        TaskRun.objects.filter(pk=run_id)
        .values_list("cancel_requested", flat=True).first()
    )


def reap_expired_leases(*, grace_seconds: int = 0) -> int:
    deadline = timezone.now() - timedelta(seconds=grace_seconds)
    expired = list(
        TaskRun.objects.filter(
            status__in=ACTIVE_STATUSES, lease_expires_at__lt=deadline,
        ).values_list("id", flat=True)
    )
    for run_id in expired:
        TaskRun.objects.filter(pk=run_id).update(
            status="failed",
            error="Worker 租约过期，任务被回收；请检查 Worker 日志后重试",
            finished_at=timezone.now(),
            lease_expires_at=None,
        )
        append_system_log(run_id, "[ERROR] Worker 租约过期，任务被标记失败\n")
    return len(expired)


def append_system_log(run_id: int, text: str) -> None:
    from django.db.models import Max

    value = (
        TaskLog.objects.filter(run_id=run_id)
        .aggregate(value=Max("seq"))["value"]
    ) or 0
    TaskLog.objects.create(
        run_id=run_id, seq=value + 1, stream="system", content=text)


def acquire_concurrency_lock(key: str) -> bool:
    if connection.vendor != "postgresql":
        return True
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))", [key])
        return bool(cursor.fetchone()[0])


def release_concurrency_lock(key: str) -> None:
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_unlock(hashtextextended(%s, 0))", [key])
