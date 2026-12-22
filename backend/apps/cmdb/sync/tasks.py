"""CMDB 向任务平台提供的资产同步操作。"""

from django.utils import timezone

from apps.task.services.variables import VariableError

from ..models import SyncRun, SyncSource
from .catalog import inventory_rows
from .reconcile import revision


def authorized(user):
    return bool(user and user.is_active and user.is_superuser)


class AssetSync:
    module = "CMDB"
    action = "sync"
    label = "资产同步"
    pool = "cmdb"
    fields = [{"name": "source_id", "type": "cmdb_source", "label": "数据源"}]

    @classmethod
    def inputs(cls, source_id):
        return {"module": cls.module, "action": cls.action, "source_id": source_id}

    @classmethod
    def validate(cls, inputs, *, scheduled=False, lock=False):
        pk = inputs.get("source_id")
        if type(pk) is not int or not 0 < pk < 2**63 or inputs != cls.inputs(pk):
            raise VariableError("资产同步需要有效的数据源 ID，不支持其他参数")
        sources = SyncSource.objects
        if lock:
            sources = sources.select_for_update()
        source = sources.filter(pk=pk).first()
        if not source:
            raise VariableError("数据源不存在")
        if scheduled and source.provider == "inventory":
            raise VariableError("机房清单仅支持手动导入")
        return source

    @classmethod
    def schedule_ready(cls, inputs):
        return cls.validate(inputs, scheduled=True, lock=True).enabled

    @classmethod
    def prepare(cls, inputs, operator, trigger_type, rows, cron):
        source = cls.validate(inputs, scheduled=trigger_type == "schedule", lock=True)
        if not source.enabled:
            raise VariableError("数据源已停用")
        snapshot = revision(source)
        if source.provider == "inventory":
            rows = inventory_rows(source, rows, snapshot.get("mapping", {}).get("physical_machine"))
        elif rows:
            raise VariableError("只有机房管理清单可以上传数据")
        if SyncRun.objects.filter(source=source, status__in=["queued", "running"]).exists():
            raise VariableError("该数据源已有排队或采集中的批次")

        def attach(task):
            SyncRun.objects.create(
                task_run=task, source=source, operator=operator, revision=snapshot,
                input_rows=rows or [], trigger="cron" if trigger_type == "schedule" else "manual")

        # 凭证、清单原文和字段映射只保留在 CMDB。
        return {
            **inputs, "source_name": source.name, "provider": source.provider,
            "account": source.account, "region": source.region, "kinds": source.kinds,
            "auto_update": source.auto_update, "cron": cron, "row_count": len(rows or []),
        }, attach

    @staticmethod
    def execute(task):
        from .worker import execute_sync
        execute_sync(task)

    @staticmethod
    def stop(run, canceled, reason):
        now = timezone.now()
        SyncRun.objects.filter(task_run=run, status__in=["queued", "running"]).update(
            status="cancelled" if canceled else "failed", error=reason, finished_at=now, input_rows=[])
        run.steps.filter(status="running").update(status="failed", error=reason, finished_at=now)
