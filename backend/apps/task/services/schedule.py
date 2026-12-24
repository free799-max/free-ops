"""任务计划：扫描到期计划、处理重叠策略并推进下次执行时间。"""

import logging

from django.db import transaction
from django.utils import timezone

from apps.task.models import TaskRun, TaskSchedule

from . import internal, queue
from .flow_engine import start_flow
from .variables import VariableError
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
                TaskSchedule.objects.select_for_update(skip_locked=True, of=("self",))
                .select_related("template", "template__project")
                .filter(pk=schedule_id)
                .first()
            )
            if schedule is None or not schedule.enabled or schedule.next_run_at is None:
                continue
            if schedule.next_run_at > now:
                continue

            if schedule.flow_id:
                flow = schedule.flow
                if not flow.enabled or not flow.published_version_id:
                    schedule.last_run_at = now
                    _advance(schedule, now)
                    continue
                try:
                    flow_run = start_flow(
                        flow, inputs=schedule.input_overrides or {},
                        user=schedule.created_by, trigger_type="schedule",
                        overlap_policy=schedule.overlap_policy)
                    created.append(flow_run.id)
                except VariableError as exc:
                    logger.warning("任务流计划 %s 本次跳过/未创建: %s", schedule.id, exc)
                except Exception:
                    logger.exception("任务流计划 %s 创建任务流实例失败", schedule.id)
                schedule.last_run_at = now
                _advance(schedule, now)
                continue

            template = schedule.template
            if template is None or not template.enabled:
                _advance(schedule, now)
                continue
            active = _active_runs(template.id)
            if template.engine == "internal":
                params = schedule.input_overrides
                try:
                    user = schedule.created_by
                    if not user or not user.is_active or not user.is_superuser:
                        raise VariableError("执行账号不可用")
                    if not internal.resolve(params).schedule_ready(params):
                        _advance(schedule, now)
                        continue
                except VariableError as exc:
                    schedule.enabled = False
                    schedule.next_run_at = None
                    schedule.save(update_fields=["enabled", "next_run_at"])
                    logger.warning("内部任务计划 %s 已停用，%s", schedule.id, exc)
                    continue
                # 共享模板按实际操作和参数隔离重叠策略。
                active = active.filter(inputs=params)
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
                    trigger_type="schedule", cron=schedule.cron,
                )
            except Exception:
                logger.exception("任务计划 %s 创建任务失败", schedule.id)
                schedule.last_run_at = now
                _advance(schedule, now)
                continue

            created.append(run.id)
            schedule.last_run_at = now
            _advance(schedule, now)
    return created
