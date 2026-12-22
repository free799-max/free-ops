from collections import Counter

from django.db import transaction
from django.utils import timezone

from apps.task.models import TaskRun, TaskStep
from apps.task.services import queue
from ..models import SyncDiff, SyncSource, SyncRun
from .catalog import SyncError
from .providers import collect
from .reconcile import confirm, prepare, revision
from .tasks import AssetSync, authorized


def safe_message(exc):
    if isinstance(exc, SyncError):
        return str(exc)[:500]
    if isinstance(exc, ImportError):
        return "云 SDK 不可用，请安装 requirements-cmdb.txt"
    return f"采集失败（{type(exc).__name__}），请检查服务地址、地域、凭证和读取权限"


def _own_task(task):
    return TaskRun.objects.select_for_update().filter(
        pk=task.pk, worker_id=task.worker_id, status="running",
        cancel_requested=False, lease_expires_at__gt=timezone.now()).exists()


def execute_sync(task):
    """只执行 Worker 领取的指定批次。完成时按数据源、任务、批次的顺序加锁。"""
    with transaction.atomic():
        if not queue.mark_running(task.pk, task.worker_id):
            return
        run = SyncRun.objects.select_for_update().filter(task_run=task, status="queued").first()
        if not run:
            queue.finish_run(task.pk, "failed", error="同步批次不存在或已结束")
            return
        run.status, run.heartbeat = "running", timezone.now()
        run.save(update_fields=["status", "heartbeat"])
        step = TaskStep.objects.create(run=task, phase="plan")
        queue.append_system_log(task.pk, f"开始采集 CMDB 批次 #{run.pk}，准备比对资源。\n")
    try:
        if (not task.template or task.inputs != AssetSync.inputs(run.source_id)
                or not authorized(run.operator) or not run.source.enabled
                or run.revision != revision(run.source)):
            raise SyncError("授权或数据源配置发生变化，请重新执行")
        diffs = prepare(run, collect(run))
        with transaction.atomic():
            source = SyncSource.objects.select_for_update().get(pk=run.source_id)
            if not _own_task(task):
                return
            locked = SyncRun.objects.select_for_update().get(pk=run.pk)
            if (locked.status != "running" or not source.enabled or locked.revision != revision(source)
                    or not authorized(locked.operator)):
                raise SyncError("采集期间配置或权限发生变化")
            SyncDiff.objects.bulk_create(diffs, batch_size=200)
            locked.status = "ready"
            locked.finished_at = timezone.now()
            locked.input_rows = []
            locked.summary = dict(Counter(d.action for d in diffs), total=len(diffs))
            if not diffs:
                locked.error = "未发现资源，已暂停缺失判断，请核对授权范围"
            locked.save()
            TaskStep.objects.filter(pk=step.pk).update(
                status="success", finished_at=timezone.now(), meta=locked.summary, exit_code=0)
            queue.append_system_log(task.pk, f"采集完成，共 {len(diffs)} 条资源。\n")
            if diffs and source.auto_update:
                apply = TaskStep.objects.create(run=task, phase="apply")
                try:
                    locked = confirm(run.pk, locked.operator, automatic=True)
                except Exception as exc:
                    reason = f"自动更新已回滚，请人工复核（{type(exc).__name__}）"
                    SyncRun.objects.filter(pk=run.pk).update(error=reason)
                    TaskStep.objects.filter(pk=apply.pk).update(status="failed", error=reason, finished_at=timezone.now())
                    queue.finish_run(task.pk, "failed", summary=locked.summary, error=reason)
                    queue.append_system_log(task.pk, reason + "\n")
                    return
                TaskStep.objects.filter(pk=apply.pk).update(status="success", finished_at=timezone.now(), exit_code=0)
            queue.finish_run(task.pk, "success", exit_code=0, summary=locked.summary)
            pending = locked.summary.get("create", 0)
            queue.append_system_log(task.pk, (locked.error or (
                "未开启已存在资产自动更新，本次仅采集比对" if not source.auto_update
                else "审核通过，变更已写入 CMDB" if locked.status == "applied" and not pending
                else "已有资产已自动更新，新发现资源请在「资产发现」导入" if pending and locked.summary.get("applied")
                else "新发现资源请在「资产发现」导入" if pending
                else "已生成差异，请在 CMDB 复核")) + "\n")
    except Exception as exc:
        reason = safe_message(exc)
        with transaction.atomic():
            if not _own_task(task):
                return
            SyncRun.objects.filter(pk=run.pk, status="running").update(
                status="failed", finished_at=timezone.now(), input_rows=[], error=reason)
            TaskStep.objects.filter(pk=step.pk).update(status="failed", error=reason, finished_at=timezone.now())
            queue.finish_run(task.pk, "failed", error=reason)
            queue.append_system_log(task.pk, reason + "\n")
