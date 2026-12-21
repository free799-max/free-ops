"""发布状态与控制台日志同步，供后台采集、列表刷新和日志弹窗共用。"""

import re
from urllib.parse import urlsplit

from django.db import transaction
from django.utils import timezone

from . import jenkins, provision_history
from .models import ReleaseRecord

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
        log_offset=start, log_complete=False,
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


def sync_record(record, *, collect=True):
    """完成归档后不再访问 Jenkins。列表仅在发现构建结束时采集日志。"""
    if record.log_complete or (record.status not in ACTIVE and not record.jenkins_build_url):
        return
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
    try:
        if not record.jenkins_build_url:
            _sync_queue(record, client)
            if not collect or not record.jenkins_build_url:
                return
            _check_origin(instance, record.jenkins_build_url)
        info = client.get_build_status(record.jenkins_build_url)
        changes = _build_changes(record, info)
    except jenkins.JenkinsError as exc:
        if "HTTP 404" not in str(exc) and not isinstance(exc, MissingBuild):
            raise
        if record.status in ACTIVE:
            _save(record, {"status": "unknown", "message": f"Jenkins 记录不存在：{exc}"})
        raise MissingBuild("Jenkins 中已找不到对应的构建") from exc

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
        warning = "暂时无法从 Jenkins 补全日志，当前仅显示已保存的部分。"
    chunks = record.log_chunks.filter(end__gt=start, end__lte=record.log_offset)
    return {
        "text": "".join(chunks.order_by("end").values_list("text", flat=True)),
        "size": record.log_offset,
        "more": record.status in ACTIVE or bool(
            record.jenkins_build_url and not record.log_complete and not warning),
        "status": record.status,
        "warning": warning,
    }
