"""发布状态与控制台日志同步，供后台采集、列表刷新和日志弹窗共用。"""

import logging
import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from . import jenkins, provision_history
from .models import ReleaseRecord

logger = logging.getLogger(__name__)
ACTIVE = ("pending", "running")


class MissingBuild(jenkins.JenkinsError):
    """Jenkins 已清理记录或构建地址已被复用。"""


def _check_origin(instance, url):
    # 不把当前实例的凭据发送到历史记录中的其他服务器。
    base, target = urlsplit(instance.base_url), urlsplit(url)
    if (base.scheme, base.netloc) != (target.scheme, target.netloc):
        raise MissingBuild("构建地址与当前 Jenkins 接入平台不匹配")


def _build_changes(record, info):
    deploy_id = info.get("deploy_id")
    if deploy_id not in (None, ""):
        if str(deploy_id) != str(record.pk):
            raise MissingBuild("Jenkins 构建地址已被其他发布复用")
    elif record.finished_at and info.get("timestamp"):
        # 早期模板可能没有声明 DEPLOY_ID，排除明显不在发布时段内的构建。
        started = info["timestamp"] / 1000
        if not (record.triggered_at.timestamp() - 60 <= started
                <= record.finished_at.timestamp() + 60):
            raise MissingBuild("Jenkins 构建时间与历史发布不符")
    if record.status not in ACTIVE:
        return {}  # 归档历史记录不能改写发布结果或手动取消信息
    changes = {}
    if info["number"]:
        changes["jenkins_build_number"] = info["number"]
    result = info["result"]
    if info["building"]:
        changes["status"] = "running"
    elif result == "SUCCESS":
        changes["status"] = "success"
    else:
        changes["status"] = "failed" if result in ("FAILURE", "ABORTED") else "unknown"
        changes["message"] = f"Jenkins 构建结果: {result or '无'}"
    return changes


@transaction.atomic
def _save(record, changes, chunk=None):
    """网络请求在事务外执行。仅允许从读取时的状态和游标推进一次。"""
    start = record.log_offset
    if chunk and chunk["size"] > start:
        changes["log_offset"] = chunk["size"]
    if record.status in ACTIVE and changes.get("status", record.status) not in ACTIVE:
        changes["finished_at"] = record.finished_at or timezone.now()
    changes = {k: v for k, v in changes.items() if getattr(record, k) != v}
    if not changes:
        return
    updated = ReleaseRecord.objects.filter(
        pk=record.pk, status=record.status, jenkins_build_url=record.jenkins_build_url,
        log_offset=start, log_complete=False, log_unavailable="",
        jenkins_queue_url=record.jenkins_queue_url,
    ).update(**changes)
    if not updated:
        record.refresh_from_db()
        return
    for field, value in changes.items():
        setattr(record, field, value)
    if record.log_offset > start:
        record.log_chunks.create(end=record.log_offset, text=chunk["text"])
    if chunk or (record.status not in ACTIVE and not record.jenkins_build_url):
        provision_history.save_build_progress(record, start, chunk or {})


def _sync_queue(record, client):
    item = client.get_queue_item(record.jenkins_queue_url)
    if item["cancelled"]:
        _save(record, {"status": "failed", "message": "构建已在 Jenkins 队列中取消"})
    elif item["build_url"]:
        url = item["build_url"]
        changes = {"jenkins_build_url": url, "status": "running"}
        match = re.search(r"/(\d+)/?$", url)
        if match:
            changes["jenkins_build_number"] = int(match.group(1))
        _save(record, changes)


def stop_archive(record, reason):
    """保留发布结果和已保存的日志片段，单独记录无法继续归档的原因。"""
    changes = {"log_unavailable": reason[:255], "log_retry_at": None}
    if record.status in ACTIVE:
        changes.update(status="unknown", message=reason)
    _save(record, changes)


def sync_record(record, *, collect=True):
    if record.log_unavailable:
        raise MissingBuild(record.log_unavailable)
    if record.log_complete or (record.status not in ACTIVE and not record.jenkins_build_url):
        return
    try:
        _collect(record, collect)
    except MissingBuild as exc:
        stop_archive(record, str(exc))
        raise
    except jenkins.JenkinsError as exc:
        if not re.match(r"^(?:Jenkins 返回 )?HTTP 404\b", str(exc)):
            raise
        reason = "Jenkins 中已找不到对应的构建或日志"
        stop_archive(record, reason)
        raise MissingBuild(reason) from exc


def _collect(record, collect):
    plan = record.plan
    pipeline = plan.pipeline if plan.pipeline_id else plan.app.pipeline
    instance = pipeline.jenkins_instance if pipeline else None
    if instance is None:
        raise jenkins.JenkinsError("发布计划未关联 Jenkins 接入平台")
    url = record.jenkins_build_url or record.jenkins_queue_url
    if not url:
        raise jenkins.JenkinsError("该记录缺少 Jenkins 队列/构建地址")
    _check_origin(instance, url)
    client = jenkins.JenkinsClient(instance)
    if not record.jenkins_build_url:
        _sync_queue(record, client)
        if not collect or not record.jenkins_build_url:
            return
        _check_origin(instance, record.jenkins_build_url)
    info = client.get_build_status(record.jenkins_build_url)
    changes = _build_changes(record, info)
    if not collect and changes.get("status", record.status) in ACTIVE:
        _save(record, changes)
        return
    try:
        chunk = client.get_build_log(record.jenkins_build_url, record.log_offset)
    except jenkins.JenkinsError:
        _save(record, changes)
        raise
    chunk = {**chunk, "text": provision_history.clean(chunk["text"])}
    changes["log_complete"] = not info["building"] and not chunk["more"]
    changes["log_retry_at"] = None
    _save(record, changes, chunk)


def read_log(record, start):
    """前端仅回传上次的 size，Jenkins 游标不能用脱敏后的文本长度推算。"""
    warning = ""
    try:
        sync_record(record)
    except jenkins.JenkinsError as exc:
        if not record.log_offset:
            raise jenkins.JenkinsError(f"{exc}，数据库中暂无归档日志") from exc
        warning = (f"{record.log_unavailable}，仅显示已归档的部分。"
                   if record.log_unavailable else "暂时无法从 Jenkins 补全日志，当前仅显示已保存的部分。")
    chunks = record.log_chunks.filter(end__gt=start, end__lte=record.log_offset)
    return {
        "text": "".join(chunks.order_by("end").values_list("text", flat=True)),
        "size": record.log_offset,
        "more": record.status in ACTIVE or bool(
            record.jenkins_build_url and not record.log_complete and not warning),
        "status": record.status,
        "warning": warning,
    }


def due_records(now):
    return ReleaseRecord.objects.filter(log_complete=False, log_unavailable="").filter(
        Q(log_retry_at__isnull=True) | Q(log_retry_at__lte=now)
    ).filter(~Q(jenkins_build_url="") | (Q(status__in=ACTIVE) & ~Q(jenkins_queue_url="")))


def collect_due(*, history_limit=5, stderr=None, can_continue=None):
    due = due_records(timezone.now()).select_related(
        "plan__pipeline__jenkins_instance", "plan__app__pipeline__jenkins_instance")
    stats = {"processed": 0, "unavailable": 0, "errors": 0}
    for batch in (due.filter(status__in=ACTIVE), due.exclude(status__in=ACTIVE)[:history_limit]):
        for record in batch.iterator(chunk_size=50):
            if can_continue and not can_continue():
                return stats
            stats["processed"] += 1
            try:
                sync_record(record)
            except MissingBuild:
                stats["unavailable"] += 1
            except Exception as exc:
                stats["errors"] += 1
                ReleaseRecord.objects.filter(
                    pk=record.pk, log_complete=False, log_unavailable="", log_offset=record.log_offset,
                ).update(log_retry_at=timezone.now() + timedelta(minutes=1))
                if stderr:
                    stderr.write(f"发布记录 {record.pk} 日志同步失败 ({type(exc).__name__})")
                else:
                    logger.warning("发布记录 %s 日志同步失败 (%s)", record.pk, type(exc).__name__)
    return stats
