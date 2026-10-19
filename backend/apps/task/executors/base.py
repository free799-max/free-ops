"""任务执行调度入口。

创建任务后由守护线程调用 run_task；线程内独立使用数据库连接，
结束时 close_old_connections 归还（仅工作线程；主线程直调时
——如测试——不关连接，避免破坏调用方事务）。
"""

import threading

from django.db import close_old_connections
from django.utils import timezone

from ..models import Task, TaskItem


def prepare_items(task):
    """按目标快照创建/重置 pending 任务项并返回列表。

    server 目标 target=主机标识值，kube 目标 target=kind/name。
    """
    targets = []
    if task.target_type == "kube":
        for d in task.params.get("docs") or []:
            target = f"{d.get('kind')}/{d.get('name')}"
            targets.append((target, target))
    else:
        for h in task.params.get("hosts") or []:
            value = str(h.get("value") or "")
            targets.append((value, str(h.get("label") or value)))
    items = []
    for target, label in targets:
        item, _ = TaskItem.objects.update_or_create(
            task=task, target=target,
            defaults={"target_label": label, "status": "pending",
                      "changed": False, "expected": "", "actual": "",
                      "diff": "", "message": "", "log": "",
                      "started_at": None, "finished_at": None})
        items.append(item)
    return items


def start_item(item):
    item.status = "running"
    item.started_at = timezone.now()
    item.save(update_fields=["status", "started_at"])


def finish_item(item, status, message="", expected=None, actual=None,
                diff=None, changed=False, log=""):
    item.status = status
    item.message = message
    if expected is not None:
        item.expected = expected
    if actual is not None:
        item.actual = actual
    if diff is not None:
        item.diff = diff
    item.changed = changed
    if log:
        item.log = log
    item.finished_at = timezone.now()
    item.save(update_fields=["status", "message", "expected", "actual",
                             "diff", "changed", "log", "finished_at"])


def run_task(task_id):
    """执行任务：置 running → 按目标类型分发 → 逐项落库 → 汇总状态。"""
    try:
        try:
            task = Task.objects.select_related(
                "app", "deploy_config").get(pk=task_id)
        except Task.DoesNotExist:
            return
        if task.status != "pending":
            return
        task.status = "running"
        task.started_at = timezone.now()
        task.save(update_fields=["status", "started_at"])
        try:
            if task.target_type == "kube":
                from . import kube
                kube.run(task)
            else:
                from . import server
                server.run(task)
        except Exception as e:  # noqa: BLE001 执行兜底，防止任务卡在 running
            task.status = "failed"
            task.message = f"执行异常：{e}"
            task.finished_at = timezone.now()
            task.save(update_fields=["status", "message", "finished_at"])
            return
        finish_task(task)
    finally:
        if threading.current_thread() is not threading.main_thread():
            close_old_connections()


def finish_task(task):
    """按任务项结果汇总任务状态与摘要，回写类成功后联动更新发布配置。"""
    task.refresh_from_db()
    items = list(task.items.all())
    success = sum(1 for i in items if i.status == "success")
    failed = sum(1 for i in items if i.status == "failed")
    changed = sum(1 for i in items if i.changed)
    task.summary = {"total": len(items), "success": success,
                    "failed": failed, "changed": changed}
    if not items:
        task.status = "failed"
        task.message = task.message or "没有可执行的目标"
    elif failed == 0:
        task.status = "success"
    elif success == 0:
        task.status = "failed"
    else:
        task.status = "partial"
    task.finished_at = timezone.now()
    task.save(update_fields=["status", "summary", "message", "finished_at"])
    if task.task_type == "config_writeback" and task.status in ("success",
                                                                "partial"):
        apply_writeback(task)


def apply_writeback(task):
    """配置回写联动：用任务项中的旧值快照覆盖平台发布配置。

    任务项字段在回写时的约定：expected=平台被覆盖前的旧值，
    actual=线上采集到的新值；server 覆盖 manage_config，kube 覆盖
    manifest_docs 中同 kind+name 的文档。
    """
    deploy_config = task.deploy_config
    if task.target_type == "server":
        item = task.items.filter(status="success").first()
        if item is not None and item.actual:
            deploy_config.manage_config = item.actual
            deploy_config.save(update_fields=["manage_config", "updated_at"])
        return
    docs = list(deploy_config.manifest_docs or [])
    changed = False
    for item in task.items.filter(status="success"):
        if not item.actual:
            continue
        for doc in docs:
            if f"{doc.get('kind')}/{doc.get('name')}" == item.target:
                doc["yaml"] = item.actual
                changed = True
                break
    if changed:
        deploy_config.manifest_docs = docs
        deploy_config.save(update_fields=["manifest_docs", "updated_at"])
