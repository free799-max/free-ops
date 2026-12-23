"""HTTP 模型钩子 Worker 执行器：由 task_worker 领取 engine=cmdb_hook 的 TaskRun 调用。"""

import json
import logging
import time
import warnings

import requests
from django.db import transaction
from django.utils import timezone
from urllib3.exceptions import InsecureRequestWarning

from apps.task.models import TaskRun
from apps.task.services import queue
from apps.task.services.logs import RunLogger
from apps.task.services.secrets import redact

from ..models import HookExecution
from .service import (
    SECRET_REF_RE, ACTIVE_STATUSES, mask_headers, sync_executions_status,
)

_logger = logging.getLogger(__name__)
MAX_BODY_STORE = 8000
MAX_BODY_LOG = 4000


def _resolve_secrets(value, secret_values, *, operator, source):
    from apps.secret.services import resolve_value

    if isinstance(value, str):
        def repl(match):
            plain = str(resolve_value(match.group(0), operator=operator, source=source))
            if plain:
                secret_values.append(plain)
            return plain
        return SECRET_REF_RE.sub(repl, value)
    if isinstance(value, list):
        return [_resolve_secrets(v, secret_values, operator=operator, source=source) for v in value]
    if isinstance(value, dict):
        return {
            k: _resolve_secrets(v, secret_values, operator=operator, source=source)
            for k, v in value.items()
        }
    return value


def execute_http_hook(run):
    exec_id = (run.inputs or {}).get("hook_execution_id")
    log = HookExecution.objects.filter(pk=exec_id).first() if exec_id else None
    if log is None:
        queue.append_system_log(run.pk, "[ERROR] 触发器执行记录不存在\n")
        queue.finish_run(run.pk, "failed", exit_code=1, error="触发器执行记录不存在")
        return

    if not queue.mark_running(run.pk, run.worker_id):
        sync_executions_status([log])
        return

    now = timezone.now()
    HookExecution.objects.filter(pk=log.pk).update(status="running", started_at=now)
    log.status = "running"
    log.started_at = now

    secret_values = []
    run_logger = None
    http_ok = False
    response_status = None
    response_text = ""
    err_msg = ""
    duration_ms = 0

    try:
        source_label = f"cmdb-hook:{log.hook_id or 0}"
        req = dict(log.request_data or {})
        url = _resolve_secrets(
            str(req.get("url") or ""), secret_values, operator=log.operator, source=source_label)
        headers = _resolve_secrets(
            dict(req.get("headers") or {}), secret_values, operator=log.operator, source=source_label)
        body_type = req.get("body_type") or "json"
        raw_body = req.get("body")
        body = _resolve_secrets(
            raw_body, secret_values, operator=log.operator, source=source_label
        ) if raw_body is not None else None
        timeout = min(max(int(req.get("timeout") or 30), 1), 300)
        verify = bool(req.get("verify_ssl", True))
        expected = req.get("expected_status") or []
        method = (req.get("method") or "POST").upper()

        run_logger = RunLogger(run.pk, secret_values=secret_values)
        run_logger.system(f"CMDB 触发器：{log.hook_name}（事件 {log.event}，实例 #{log.instance_id}）")
        run_logger.system(f"请求：{method} {url}（timeout={timeout}s, verify_ssl={verify}）")
        for k, v in mask_headers(headers).items():
            run_logger.system(f"请求头 {k}: {v}")

        payload = None
        if body is not None and not (isinstance(body, str) and body == ""):
            if body_type == "json":
                payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
                body_preview = json.dumps(body, ensure_ascii=False)
                if not any(k.lower() == "content-type" for k in headers):
                    headers["Content-Type"] = "application/json"
            else:
                body_preview = str(body)
                payload = body_preview.encode("utf-8")
            run_logger.system(f"请求体：{body_preview[:MAX_BODY_LOG]}")

        t0 = time.monotonic()
        try:
            with warnings.catch_warnings():
                if not verify:
                    warnings.simplefilter("ignore", InsecureRequestWarning)
                resp = requests.request(
                    method, url, headers=headers, data=payload,
                    timeout=timeout, verify=verify,
                )
            duration_ms = int((time.monotonic() - t0) * 1000)
            response_status = resp.status_code
            response_text = redact(resp.text[:MAX_BODY_STORE], secret_values)
            http_ok = (resp.status_code in expected) if expected else (200 <= resp.status_code < 300)
            if not http_ok:
                expected_desc = ",".join(str(s) for s in expected) if expected else "200-299"
                err_msg = f"HTTP 状态码 {resp.status_code} 不符合预期（预期 {expected_desc}）"
            run_logger.system(f"响应：HTTP {resp.status_code}，耗时 {duration_ms} ms")
            if response_text:
                run_logger.stdout(response_text + ("\n" if not response_text.endswith("\n") else ""))
            if err_msg:
                run_logger.stderr(f"[ERROR] {err_msg}\n")
        except requests.RequestException as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            err_msg = f"{type(exc).__name__}: {redact(str(exc), secret_values)}"
            run_logger.stderr(f"[ERROR] 请求失败：{err_msg}\n")
        except Exception as exc:
            duration_ms = int((time.monotonic() - t0) * 1000)
            err_msg = f"{type(exc).__name__}: {redact(str(exc), secret_values)}"
            _logger.exception("HTTP 钩子请求异常 run=%s", run.pk)
            run_logger.stderr(f"[ERROR] 执行异常：{err_msg}\n")
    except Exception as exc:
        err_msg = f"{type(exc).__name__}: {exc}"
        _logger.exception("HTTP 钩子准备阶段失败 run=%s", run.pk)
        if run_logger is not None:
            run_logger.stderr(f"[ERROR] {err_msg}\n")
    finally:
        if run_logger is not None:
            run_logger.close()

    completed = False
    with transaction.atomic():
        current = TaskRun.objects.select_for_update().filter(
            pk=run.pk, worker_id=run.worker_id, status__in=queue.ACTIVE_STATUSES,
            lease_expires_at__gt=timezone.now(),
        ).first()
        if current is not None:
            completed = True
            finished = timezone.now()
            if current.cancel_requested:
                log_status, run_status, final_error = "canceled", "canceled", ""
            elif http_ok:
                log_status, run_status, final_error = "success", "success", ""
            else:
                log_status, run_status, final_error = "failed", "failed", err_msg
            HookExecution.objects.filter(pk=log.pk).update(
                status=log_status,
                response_status=response_status,
                response_body=response_text,
                error=final_error,
                duration_ms=duration_ms,
                finished_at=finished,
            )
            queue.finish_run(
                run.pk, run_status, exit_code=0 if http_ok else 1,
                summary={"response_status": response_status, "duration_ms": duration_ms},
                error=final_error,
            )

    if not completed:
        fresh = HookExecution.objects.filter(pk=log.pk).first()
        if fresh is not None and fresh.status in ACTIVE_STATUSES:
            fresh.status = "canceled"
            fresh.finished_at = timezone.now()
            fresh.save(update_fields=["status", "finished_at"])
        sync_executions_status([HookExecution.objects.get(pk=log.pk)])
