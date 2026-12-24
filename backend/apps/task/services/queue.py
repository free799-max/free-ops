"""数据库任务队列：入队、领取、租约、取消与并发键。"""

import logging
from datetime import timedelta

from django.db import connection, transaction
from django.utils import timezone

from apps.task.models import TaskLog, TaskRun, TaskTemplate, WorkPool

from . import internal
from .inventory import normalize_target_hosts
from .variables import VariableError, build_context, render_text, snapshot_context

logger = logging.getLogger(__name__)
ACTIVE_STATUSES = ("preparing", "running")


def _notify_flow_node_changed(run_id):
    flow_run_id = TaskRun.objects.filter(pk=run_id).values_list(
        "flow_node_run__flow_run_id", flat=True).first()
    if not flow_run_id:
        return

    def callback():
        try:
            from .flow_engine import safe_advance_flow
            safe_advance_flow(flow_run_id)
        except Exception:
            logger.exception("推进任务流失败 flow_run_id=%s", flow_run_id)

    transaction.on_commit(callback)


@transaction.atomic
def create_run(template, *, inputs=None, target_hosts=None, mode="apply",
               user=None, trigger_type="manual", ref=None, debug=False, retry_of=None,
               rows=None, cron="", allow_empty_targets=False,
               flow_node_run=None, flow_attempt=1, concurrency_key=None,
               timeout_seconds=None):
    if not template.enabled:
        raise VariableError("任务模板已停用")
    if mode not in dict(TaskRun.MODE_CHOICES):
        raise VariableError(f"执行模式非法: {mode}")
    if flow_node_run is not None and int(flow_attempt) < 1:
        raise VariableError("任务流尝试序号必须大于 0")
    if timeout_seconds is not None and int(timeout_seconds) <= 0:
        raise VariableError("超时覆盖必须大于 0")

    target_hosts = normalize_target_hosts(
        target_hosts,
        required=template.engine == "ansible" and not allow_empty_targets)
    inputs = inputs or {}
    pool_id, attach = "default", None
    resolved_concurrency_key = ""
    if template.engine == "internal":
        if not user or not user.is_active or not user.is_superuser:
            raise VariableError("内部任务仅允许有效的超级管理员执行")
        if mode != "apply" or target_hosts or ref or debug:
            raise VariableError("内部任务仅支持按输入参数执行")
        template = TaskTemplate.objects.select_for_update(of=("self",)).select_related("project").filter(
            pk=template.pk, engine="internal", enabled=True).first()
        if not template:
            raise VariableError("任务模板已停用或已删除")
        handler = internal.resolve(inputs)
        pool_id = handler.pool
        snapshot, attach = handler.prepare(inputs, user, trigger_type, rows, cron)
    else:
        builtins = {
            "TASK_PROJECT": template.project.name,
            "TASK_TEMPLATE": template.name,
            "TASK_ENGINE": template.engine,
            "TASK_MODE": mode,
        }
        if flow_node_run is not None:
            builtins["TASK_FLOW_RUN_ID"] = flow_node_run.flow_run_id
            builtins["TASK_FLOW_NODE"] = flow_node_run.node_id
        context, sensitive, errors = build_context(template, inputs, builtins=builtins)
        if errors:
            raise VariableError("; ".join(errors))
        if concurrency_key is not None:
            resolved_concurrency_key = str(concurrency_key).strip()
        elif template.concurrency_key:
            resolved_concurrency_key = render_text(template.concurrency_key, context).strip()
        else:
            resolved_concurrency_key = template.resolved_concurrency_key()
        if len(resolved_concurrency_key) > 255:
            raise VariableError("并发键不能超过 255 个字符")
        snapshot = snapshot_context(context, sensitive)

    run = TaskRun.objects.create(
        pool_id=pool_id,
        retry_of=retry_of,
        project=template.project,
        template=template,
        template_name=template.name,
        engine=template.engine,
        flow_node_run=flow_node_run,
        flow_attempt=int(flow_attempt) if flow_node_run is not None else 1,
        concurrency_key=resolved_concurrency_key,
        timeout_seconds=int(timeout_seconds) if timeout_seconds and template.engine != "internal" else None,
        mode=mode,
        trigger_type=trigger_type,
        triggered_by=user if getattr(user, "is_authenticated", False) else None,
        ref=ref or template.ref,
        inputs=inputs,
        target_hosts=target_hosts,
        input_snapshot=snapshot,
        debug=debug,
    )
    if attach:
        attach(run)
    return run


def claim_next(worker_id: str, *, pool="default", lease_seconds: int = 120):
    now = timezone.now()
    with transaction.atomic():
        # 持锁时间仅覆盖领取，同一池内多个节点不能同时越过并发上限。
        work_pool = WorkPool.objects.select_for_update().get(pk=pool)
        if work_pool.paused:
            return None
        if (work_pool.concurrency_limit and
                work_pool.runs.filter(status__in=ACTIVE_STATUSES).count() >= work_pool.concurrency_limit):
            return None
        run = (
            TaskRun.objects.select_for_update(skip_locked=True, of=("self",))
            .select_related(
                "template", "template__environment",
                "template__repository", "project",
            )
            .filter(pool_id=pool, status="queued", available_at__lte=now)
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
        pk=run_id, worker_id=worker_id, status__in=ACTIVE_STATUSES, lease_expires_at__gt=now,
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


def mark_running(run_id: int, worker_id: str) -> bool:
    now = timezone.now()
    return TaskRun.objects.filter(pk=run_id, worker_id=worker_id, status="preparing",
                                  cancel_requested=False, lease_expires_at__gt=now).update(
        status="running", heartbeat_at=now,
    ) > 0


def finish_run(run_id: int, status: str, *, exit_code=None, summary=None,
               error=""):
    updated = TaskRun.objects.filter(pk=run_id, status__in=ACTIVE_STATUSES).update(
        status=status,
        exit_code=exit_code,
        summary=summary or {},
        error=error or "",
        finished_at=timezone.now(),
        lease_expires_at=None,
        heartbeat_at=timezone.now(),
    )
    if updated:
        _notify_flow_node_changed(run_id)
    return bool(updated)


@transaction.atomic
def request_cancel(run_id: int, reason="已取消采集") -> TaskRun | None:
    run = TaskRun.objects.select_for_update().filter(pk=run_id).first()
    if run is None:
        return None
    if run.is_terminal:
        return run
    now = timezone.now()
    if run.engine == "internal":
        internal.resolve(run.inputs).stop(run, True, reason)
    if run.status == "queued" or run.engine == "internal":
        run.status = "canceled"
        run.cancel_requested = True
        run.finished_at = now
        run.lease_expires_at = None
        run.save(update_fields=["status", "cancel_requested", "finished_at", "lease_expires_at"])
        _notify_flow_node_changed(run.pk)
        return run
    TaskRun.objects.filter(pk=run_id).update(cancel_requested=True)
    run.cancel_requested = True
    return run


def can_execute(run_id: int, worker_id: str) -> bool:
    return TaskRun.objects.filter(
        pk=run_id, worker_id=worker_id, status__in=ACTIVE_STATUSES,
        cancel_requested=False, lease_expires_at__gt=timezone.now(),
    ).exists()


@transaction.atomic
def reap_expired_leases(*, grace_seconds: int = 0) -> int:
    deadline = timezone.now() - timedelta(seconds=grace_seconds)
    expired = TaskRun.objects.select_for_update(skip_locked=True).filter(
        status__in=ACTIVE_STATUSES, lease_expires_at__lt=deadline)
    reason = "Worker 租约过期，请检查节点后重试"
    for run in expired:
        if run.engine == "internal":
            internal.resolve(run.inputs).stop(run, False, reason)
        else:
            run.steps.filter(status="running").update(status="failed", error=reason, finished_at=timezone.now())
        finish_run(run.id, "failed", error=reason)
        append_system_log(run.id, f"[ERROR] {reason}\n")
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
