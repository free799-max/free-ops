from collections import Counter
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.task.services.cron import next_run_time, CronError
from ..models import SyncDiff, SyncPlan, SyncRun
from .catalog import SyncError, inventory_rows
from .providers import collect
from .reconcile import confirm, prepare, revision


def authorized(user):
    return bool(user and user.is_active and user.is_superuser)


@transaction.atomic
def enqueue(plan_id, operator, trigger="manual", rows=None):
    plan = SyncPlan.objects.select_for_update().get(pk=plan_id)
    if not plan.enabled or not plan.source.enabled or not authorized(operator):
        raise SyncError("任务、数据源或执行账号不可用")
    snapshot = revision(plan)
    if plan.source.provider == "inventory":
        rows = inventory_rows(plan.source, rows, snapshot.get("mapping", {}).get("physical_machine"))
    if SyncRun.objects.filter(plan=plan, status__in=["queued", "running"]).exists():
        raise SyncError("该任务已有待执行批次")
    return SyncRun.objects.create(plan=plan, operator=operator, trigger=trigger,
                                  input_rows=rows or [], revision=snapshot)


@transaction.atomic
def schedule():
    now = timezone.now()
    for plan in SyncPlan.objects.select_for_update(skip_locked=True, of=("self",)).filter(
            enabled=True, source__enabled=True, next_run__lte=now).exclude(cron=""):
        try:
            enqueue(plan.pk, plan.operator, "cron")
        except SyncError:
            if not authorized(plan.operator):
                plan.enabled = False
        try:
            plan.next_run = next_run_time(plan.cron, now)
        except CronError:
            plan.enabled, plan.next_run = False, None
        plan.save(update_fields=["next_run", "enabled"])


def safe_message(exc):
    if isinstance(exc, SyncError):
        return str(exc)[:500]
    if isinstance(exc, ImportError):
        return "云 SDK 不可用，请安装 requirements-cmdb.txt"
    return f"采集失败（{type(exc).__name__}），请检查服务地址、地域、凭证和读取权限"


def process_one():
    now = timezone.now()
    SyncRun.objects.filter(status="running", heartbeat__lt=now - timedelta(minutes=10)).update(
        status="failed", error="采集超时，请重新执行", finished_at=now, input_rows=[])
    with transaction.atomic():
        run = SyncRun.objects.select_for_update(skip_locked=True).filter(status="queued").order_by("pk").first()
        if not run:
            return False
        run.status, run.heartbeat = "running", now
        run.save(update_fields=["status", "heartbeat"])
    try:
        if (not authorized(run.operator) or not run.plan.enabled or not run.plan.source.enabled
                or run.revision != revision(run.plan)):
            raise SyncError("授权或任务配置发生变化，请重新执行")
        diffs = prepare(run, collect(run))
        with transaction.atomic():
            locked = SyncRun.objects.select_for_update().get(pk=run.pk)
            if locked.status != "running":
                return True
            if locked.revision != revision(locked.plan) or not authorized(locked.operator):
                raise SyncError("采集期间配置或权限发生变化")
            SyncDiff.objects.bulk_create(diffs, batch_size=200)
            locked.status = "ready"
            locked.finished_at = timezone.now()
            locked.input_rows = []
            locked.summary = dict(Counter(d.action for d in diffs), total=len(diffs))
            if not diffs:
                locked.error = "未发现资源，已暂停缺失判断，请核对授权范围"
            locked.save()
        if run.trigger == "cron" and run.plan.auto_update and diffs:
            try:
                confirm(run.pk, run.operator, automatic=True)
            except Exception as exc:
                SyncRun.objects.filter(pk=run.pk, status="ready").update(
                    error=f"自动更新已回滚，请人工复核（{type(exc).__name__}）")
    except Exception as exc:
        SyncRun.objects.filter(pk=run.pk, status="running").update(
            status="failed", finished_at=timezone.now(), input_rows=[], error=safe_message(exc))
    return True
