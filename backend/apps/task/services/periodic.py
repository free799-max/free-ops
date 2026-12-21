"""轻量轮询只查数据库。外部请求由领取到任务的 Worker 发起。"""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.cicd.release_logs import collect_due, due_records
from apps.monitor import cycle

from ..models import TaskRun, WorkPool
from . import queue

logger = logging.getLogger(__name__)
# 引擎名、工作池、任务名称和最短调度间隔。
JOBS = {
    "monitor_check": ("monitor", "监控刷新与告警求值", 30),
    "jenkins_logs": ("jenkins", "Jenkins 构建状态与日志归档", 5),
}
HISTORY_LIMIT = 5


@transaction.atomic
def enqueue(engine, now, *, retry_of=None, user=None):
    pool, title, seconds = JOBS[engine]
    params = {"interval_seconds": seconds}
    if engine == "jenkins_logs":
        # 重试沿用当前记录的归档游标，禁止重放已归档或失效的构建。
        if not due_records(now).exists():
            return None
        params["history_limit"] = HISTORY_LIMIT
    elif not cycle.has_work():
        return None
    WorkPool.objects.select_for_update().get(pk=pool)
    runs = TaskRun.objects.filter(pool_id=pool, engine=engine)
    if runs.filter(status__in=("queued", *queue.ACTIVE_STATUSES)).exists():
        return None
    if retry_of is None and runs.filter(queued_at__gt=now - timedelta(seconds=seconds)).exists():
        return None
    return TaskRun.objects.create(
        pool_id=pool, engine=engine, template_name=title,
        trigger_type="manual" if retry_of else "schedule",
        triggered_by=user, retry_of=retry_of, input_snapshot=params,
    )


def schedule(now):
    created = []
    for engine in JOBS:
        try:
            run = enqueue(engine, now)
            if run:
                created.append(run.pk)
        except Exception:
            logger.exception("调度 %s 失败", engine)
    return created


def execute(run):
    def can_continue():
        return queue.can_execute(run.pk, run.worker_id)

    stats = {}
    error = ""
    try:
        if queue.mark_running(run.pk, run.worker_id):
            if run.engine == "monitor_check":
                stats = cycle.evaluate(can_continue=can_continue)
                message = ("刷新 {refreshed} 个对象，检查 {rules} 条规则，"
                           "触发 {fired}，恢复 {resolved}，异常 {errors}")
            else:
                stats = collect_due(history_limit=HISTORY_LIMIT, can_continue=can_continue)
                message = "处理 {processed} 条发布记录，停止归档 {unavailable} 条，临时失败 {errors} 条"
            if can_continue():
                queue.append_system_log(run.pk, message.format(**stats) + "\n")
                if stats["errors"]:
                    error = f"本轮有 {stats['errors']} 项处理失败，请查看服务日志或监控规则"
    except Exception as exc:
        logger.exception("后台任务 #%s 执行失败", run.pk)
        error = f"{run.template_name}失败（{type(exc).__name__}）"
    with transaction.atomic():
        current = TaskRun.objects.select_for_update().filter(
            pk=run.pk, worker_id=run.worker_id, status__in=queue.ACTIVE_STATUSES,
            lease_expires_at__gt=timezone.now()).first()
        if current:
            status = "canceled" if current.cancel_requested else ("failed" if error else "success")
            queue.finish_run(run.pk, status, summary=stats, error=error)
