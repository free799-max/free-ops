"""初始化历史只保留操作结果、差异和日志，不复制原始配置或请求参数。"""

import re

from django.db import transaction
from django.utils import timezone

from .kube_rollout import _redact
from .models import ProvisionRecord
from .provisioning import ACTIONS, ProvisionError, workload_failed

BUILD_LOG_LIMIT = 200_000


def clean(text):
    text = str(text or "").replace("\x00", "")
    text = re.sub(r"-----BEGIN [^-\n]*PRIVATE KEY-----.*?"
                  r"(?:-----END [^-\n]*PRIVATE KEY-----|\Z)", "******",
                  text, flags=re.S)
    # Kubernetes env 的变量名与 value 通常位于 diff 中相邻的两行。
    text = re.sub(
        r"(?im)(\bname:\s*[^\n]*(?:password|passwd|token|secret|api[_-]?key)"
        r"[^\n]*\n[+ -]*value:[ \t]*)[^\n]*", r"\1******", text)
    return _redact(text)


def snapshot(data):
    rows = []
    for item in data["results"]:
        row = {key: item[key] for key in ("target", "target_label", "status", "changed")}
        # Secret 的 expected 可能是未脱敏的源 YAML，不能照搬接口响应。
        secret = item["target"].lower().startswith("secret/")
        row.update(expected="", actual="", message=clean(item["message"]),
                   log=clean(item["log"]), diff="" if secret else clean(item["diff"]))
        rows.append(row)
    return {**data, "message": clean(data["message"]), "results": rows}


def begin(config, user, action, params):
    if action not in ACTIONS:
        raise ProvisionError("action 应为 config_compare / config_writeback / service_init")
    version = ""
    if action == "service_init":
        tag = str(params.get("tag_branch") or "").strip()
        version = str(params.get("build_version") or tag)[:512]
        build_id = params.get("build_record_id")
        if build_id is not None:
            if not isinstance(build_id, int) or build_id <= 0:
                raise ProvisionError("无效的构建记录")
            # 仅本次操作的发起人可以接续构建，禁止跨配置或重复覆盖历史。
            with transaction.atomic():
                entry = config.provision_records.select_for_update().filter(
                    action=action, build_id=build_id, build__triggered_by=user,
                    build__tag_branch=tag, build__status="success",
                    status__in=["building", "built"]).first()
                if not entry:
                    raise ProvisionError("构建记录与本次初始化不匹配或已执行")
                entry.status = "running"
                entry.version = version
                entry.message = "正在执行服务初始化"
                entry.save(update_fields=["status", "version", "message"])
                return entry
    return config.provision_records.create(
        action=action, operator=user.get_username(), version=version)


def finish(entry, *, data=None, error=""):
    entry.finished_at = timezone.now()
    entry.status = "failed"
    entry.message = clean(error)
    if data is not None:
        entry.result = snapshot(data)
        entry.message = entry.result["message"]
        summary = data["summary"]
        if not summary["failed"]:
            entry.status = "success"
        elif summary["success"] and not workload_failed(
                entry.action, data["release_type"], data["results"]):
            entry.status = "partial"
    entry.save(update_fields=["finished_at", "status", "message", "result"])


@transaction.atomic
def save_build_progress(build, start, data):
    """按 Jenkins 字节偏移去重。只保存初始化构建，绝不覆盖已经下发的结果。"""
    entry = ProvisionRecord.objects.select_for_update().filter(
        build=build, status="building").first()
    if not entry:
        return
    if start == entry.build_offset and data.get("size", start) > start:
        text = entry.build_log + clean(data["text"])
        if len(text) > BUILD_LOG_LIMIT:
            text = "[INFO] 较早的构建日志已截断\n" + text[-BUILD_LOG_LIMIT:]
        entry.build_log = text
        entry.build_offset = data["size"]
    if data.get("more"):
        # Jenkins 可能先返回构建终态，再输出最后一段日志。
        entry.save(update_fields=["build_log", "build_offset"])
        return
    if build.status == "success":
        entry.status = "built"
        entry.message = "构建成功，尚未执行服务初始化"
    elif build.status in ("failed", "unknown"):
        entry.status = "failed"
        entry.finished_at = timezone.now()
        entry.message = clean(build.message or "构建未成功，未执行服务初始化")
    entry.save(update_fields=["build_log", "build_offset", "status",
                              "message", "finished_at"])
