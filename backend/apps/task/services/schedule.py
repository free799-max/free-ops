"""任务计划：扫描到期计划、处理重叠策略并推进下次执行时间。"""

import logging

from django.db import transaction
from django.utils import timezone

from apps.task.models import TaskRun, TaskSchedule

from . import queue
from .cron import CronError, next_run_time
from .inventory import validate_target_hosts

logger = logging.getLogger(__name__)


def _active_runs(template_id: int):
    return TaskRun.objects.filter(
        template_id=template_id,
        status__in=("queued", "preparing", "running"),
    )


def _advance(schedule: TaskSchedule, now) -> None:
    try:
        schedule.next_run_at = next_run_time(
            schedule.cron, now, schedule.timezone)
    except CronError:
        schedule.enabled = False
        schedule.next_run_at = None
        logger.exception("任务计划 %s 的 cron 非法，已停用", schedule.id)
    schedule.save(update_fields=["enabled", "next_run_at", "last_run_at"])


def process_due(now=None, *, limit: int = 50) -> list[int]:
    now = now or timezone.now()
    created = []
    due_ids = list(
        TaskSchedule.objects.filter(
            enabled=True, next_run_at__isnull=False, next_run_at__lte=now,
        ).order_by("next_run_at").values_list("id", flat=True)[:limit]
    )
    for schedule_id in due_ids:
        with transaction.atomic():
            schedule = (
                TaskSchedule.objects.select_for_update(skip_locked=True)
                .select_related("template", "template__project")
                .filter(pk=schedule_id)
                .first()
            )
            if schedule is None or schedule.next_run_at is None:
                continue
            if schedule.next_run_at > now:
                continue

            template = schedule.template
            if not template.enabled:
                _advance(schedule, now)
                continue

            active = _active_runs(template.id)
            if active.exists() and schedule.overlap_policy == "skip":
                schedule.last_run_at = now
                _advance(schedule, now)
                continue
            if schedule.overlap_policy == "cancel_previous":
                for run in active:
                    queue.request_cancel(run.id)

            try:
                target_hosts = validate_target_hosts(
                    schedule.target_hosts, user=schedule.created_by,
                    required=template.engine == "ansible")
                run = queue.create_run(
                    template,
                    inputs=schedule.input_overrides or {},
                    target_hosts=target_hosts,
                    mode="apply",
                    user=schedule.created_by,
                    trigger_type="schedule",
                )
            except Exception:
                logger.exception("任务计划 %s 创建任务失败", schedule.id)
                schedule.last_run_at = now
                _advance(schedule, now)
                continue

            created.append(run.id)
            schedule.last_run_at = now
            _advance(schedule, now)
    from apps.cmdb.sync.worker import schedule as schedule_sources
    created.extend(schedule_sources(now))
    return created
