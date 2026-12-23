"""触发器：匹配、条件判断、模板渲染、事务提交后入队与状态同步。"""

import copy
import json
import logging
import re
from datetime import date, datetime, time

from django.db import transaction
from django.utils import timezone
from jinja2 import Environment, StrictUndefined, TemplateSyntaxError

from apps.task.models import TaskRun, TaskTemplate
from apps.task.services import queue
from apps.task.services.inventory import TargetValidationError
from apps.task.services.variables import VariableError, render_text

from ..models import AssetModel, HookExecution, ModelHook

logger = logging.getLogger(__name__)

HTTP_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
CONDITION_OPS = (
    "eq", "ne", "gt", "gte", "lt", "lte", "contains", "in", "empty", "not_empty",
)
EVENT_CHOICES = ("create", "update", "delete")
SOURCE_CHOICES = ("manual", "sync")
TERMINAL_STATUSES = ("success", "failed", "canceled", "timeout")
ACTIVE_STATUSES = ("queued", "running")
SENSITIVE_HEADER_RE = re.compile(
    r"authorization|cookie|token|api[-_]?key|secret|password|credential", re.I)
SECRET_REF_RE = re.compile(r"secret://\d+")
HTTP_POOL = "hook"
HTTP_ENGINE = "cmdb_hook"
MAX_ERROR_LEN = 4000


def json_safe(value):
    if isinstance(value, datetime):
        return timezone.localtime(value).isoformat() if timezone.is_aware(value) else value.isoformat()
    if isinstance(value, (date, time)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    return value


def mask_headers(headers):
    if not isinstance(headers, dict):
        return {}
    return {
        k: ("***" if v not in (None, "") and SENSITIVE_HEADER_RE.search(str(k)) else v)
        for k, v in headers.items()
    }


def validate_jinja(text, label="模板"):
    try:
        Environment(undefined=StrictUndefined, autoescape=False).parse(text or "")
    except TemplateSyntaxError as exc:
        raise ValueError(f"{label}语法错误: {exc.message}") from exc


def build_context(*, model_code, model_name, event, instance_id, data,
                  changes=None, display_name="", operator_name=""):
    clean_changes = json_safe(changes or [])
    return {
        "event": event,
        "instance_id": instance_id,
        "model_code": model_code,
        "model_name": model_name,
        "display_name": display_name or "",
        "operator": operator_name or "",
        "data": json_safe(data or {}),
        "changes": clean_changes,
        "before": {
            c["field"]: c.get("old") for c in clean_changes
            if isinstance(c, dict) and c.get("field")
        },
    }


def render_structure(value, context):
    if isinstance(value, str):
        return render_text(value, context)
    if isinstance(value, dict):
        return {str(k): render_structure(v, context) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [render_structure(v, context) for v in value]
    return value


def _is_empty(val):
    return val is None or val == "" or val == [] or val == {}


def _to_float(val):
    if isinstance(val, bool) or val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _eq(val, target):
    if _is_empty(val) and _is_empty(target):
        return True
    if isinstance(val, bool) or isinstance(target, bool):
        def as_bool(v):
            if isinstance(v, bool):
                return v
            return str(v).strip().lower() in ("1", "true", "yes", "on")
        if str(val).strip().lower() in ("1", "true", "yes", "on", "0", "false", "no", "off") and \
                str(target).strip().lower() in ("1", "true", "yes", "on", "0", "false", "no", "off"):
            return as_bool(val) == as_bool(target)
    fv, ft = _to_float(val), _to_float(target)
    if fv is not None and ft is not None:
        return fv == ft
    return str(val) == str(target)


def _compare(val, target, op):
    fv, ft = _to_float(val), _to_float(target)
    if fv is not None and ft is not None:
        left, right = fv, ft
    else:
        if val is None or target is None:
            return False
        left, right = str(val), str(target)
    if op == "gt":
        return left > right
    if op == "gte":
        return left >= right
    if op == "lt":
        return left < right
    if op == "lte":
        return left <= right
    return False


def condition_match(cond, data):
    if not isinstance(cond, dict):
        return False
    field = cond.get("field")
    op = cond.get("op")
    target = cond.get("value")
    val = data.get(field)
    if op == "empty":
        return _is_empty(val)
    if op == "not_empty":
        return not _is_empty(val)
    if op == "eq":
        return _eq(val, target)
    if op == "ne":
        return not _eq(val, target)
    if op in ("gt", "gte", "lt", "lte"):
        return _compare(val, target, op)
    if op == "contains":
        if _is_empty(val):
            return False
        if isinstance(val, (list, dict)):
            return target in val
        return str(target) in str(val)
    if op == "in":
        if isinstance(target, list):
            return any(_eq(val, item) for item in target)
        candidates = [s.strip() for s in str(target or "").split(",") if s.strip()]
        return any(_eq(val, c) for c in candidates)
    return False


def conditions_match(conditions, data):
    return all(condition_match(c, data) for c in (conditions or []))


def hook_matches(hook, event, data, changes, source):
    if not hook.is_active or event not in (hook.events or []):
        return False
    if source not in (hook.sources or []):
        return False
    if event == "update" and hook.watch_fields:
        changed_codes = {
            c.get("field") for c in (changes or [])
            if isinstance(c, dict) and c.get("field")
        }
        if not (changed_codes & set(hook.watch_fields)):
            return False
    return conditions_match(hook.conditions, data)


def render_action(action_type, action_config, *, timeout_seconds=30, context):
    cfg = action_config or {}
    if action_type == ModelHook.ActionType.HTTP:
        method = str(cfg.get("method") or "POST").upper()
        if method not in HTTP_METHODS:
            raise VariableError(f"不支持的请求方法: {method}")
        url = render_text(str(cfg.get("url") or ""), context).strip()
        if not url.startswith(("http://", "https://")):
            raise VariableError(f"请求 URL 渲染后必须以 http:// 或 https:// 开头: {url or '（空）'}")
        raw_headers = cfg.get("headers") or {}
        if not isinstance(raw_headers, dict):
            raise VariableError("请求头配置应为键值对象")
        headers = {
            str(render_text(str(k), context)).strip(): render_structure(v, context)
            for k, v in raw_headers.items() if str(k).strip()
        }
        body_type = cfg.get("body_type") or "json"
        if body_type not in ("json", "raw"):
            raise VariableError(f"不支持的请求体类型: {body_type}")
        body_tpl = cfg.get("body")
        if isinstance(body_tpl, (dict, list)):
            body_tpl = json.dumps(body_tpl, ensure_ascii=False)
        body_tpl = "" if body_tpl is None else str(body_tpl)
        body = None
        if body_tpl.strip():
            rendered = render_text(body_tpl, context)
            if body_type == "json":
                try:
                    body = json.loads(rendered)
                except json.JSONDecodeError as exc:
                    raise VariableError(f"请求体渲染后不是合法 JSON: {exc}") from exc
            else:
                body = rendered
        expected = cfg.get("expected_status") or []
        timeout = min(max(int(timeout_seconds or 30), 1), 300)
        return {
            "method": method,
            "url": url,
            "headers": json_safe(headers),
            "body_type": body_type,
            "body": json_safe(body),
            "timeout": timeout,
            "verify_ssl": bool(cfg.get("verify_ssl", True)),
            "expected_status": expected,
        }

    if action_type == ModelHook.ActionType.TASK:
        inputs = cfg.get("inputs") or {}
        targets = cfg.get("target_hosts") or []
        if not isinstance(inputs, dict):
            raise VariableError("任务参数 inputs 应为对象")
        if not isinstance(targets, list):
            raise VariableError("执行目标 target_hosts 应为数组")
        mode = cfg.get("mode") or "apply"
        if mode not in ("apply", "plan"):
            raise VariableError(f"执行模式非法: {mode}")
        template_id = cfg.get("template_id")
        return {
            "template_id": template_id,
            "template_name": cfg.get("template_name") or "",
            "inputs": json_safe(render_structure(inputs, context)),
            "target_hosts": json_safe(render_structure(targets, context)),
            "mode": mode,
        }

    raise VariableError(f"未知的触发器动作类型: {action_type}")


def _valid_user(operator):
    return operator if (operator and getattr(operator, "pk", None) and operator.is_active) else None


def _create_task_run_for_http(exec_row, user):
    return TaskRun.objects.create(
        pool_id=HTTP_POOL,
        engine=HTTP_ENGINE,
        template_name=exec_row.hook_name,
        trigger_type="hook",
        triggered_by=user,
        inputs={"hook_execution_id": exec_row.pk},
        input_snapshot={"hook_execution_id": exec_row.pk},
    )


def _enqueue_row(exec_row, operator):
    user = _valid_user(operator)
    if exec_row.action_type == ModelHook.ActionType.HTTP:
        run = _create_task_run_for_http(exec_row, user)
        exec_row.task_run_id = run.pk
        exec_row.save(update_fields=["task_run"])
        return

    req = exec_row.request_data or {}
    template = TaskTemplate.objects.filter(pk=req.get("template_id")).first()
    if template is None:
        raise VariableError("任务模板不存在或已删除")
    try:
        run = queue.create_run(
            template,
            inputs=req.get("inputs") or {},
            target_hosts=req.get("target_hosts") or [],
            mode=req.get("mode") or "apply",
            user=user,
            trigger_type="hook",
            allow_empty_targets=True,
        )
    except (VariableError, TargetValidationError):
        raise
    exec_row.task_run_id = run.pk
    exec_row.save(update_fields=["task_run"])


def enqueue_rendered(*, hook, hook_name, action_type, model, event, source,
                     instance_id, instance_label, data, changes, request_data,
                     operator=None, retry_of=None):
    exec_row = HookExecution.objects.create(
        hook=hook,
        hook_name=(hook_name or "")[:64],
        model=model,
        instance_id=instance_id,
        instance_label=(instance_label or "")[:255],
        event=event,
        action_type=action_type,
        source=source,
        status=HookExecution.Status.QUEUED,
        context_snapshot={"data": json_safe(data or {}), "changes": json_safe(changes or [])},
        request_data=json_safe(request_data or {}),
        operator=_valid_user(operator),
        retry_of=retry_of,
    )
    try:
        with transaction.atomic():
            _enqueue_row(exec_row, operator)
    except Exception as exc:
        exec_row.status = HookExecution.Status.FAILED
        exec_row.error = f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LEN] \
            if not isinstance(exc, (VariableError, TargetValidationError)) else str(exc)[:MAX_ERROR_LEN]
        exec_row.finished_at = timezone.now()
        exec_row.save(update_fields=["status", "error", "finished_at"])
    return exec_row


def create_and_enqueue(hook, *, model, event, source, instance_id, instance_label,
                       data, changes, context, operator=None):
    template = hook.template
    cfg = dict(hook.action_config or {})
    if hook.action_type == ModelHook.ActionType.TASK and template is not None:
        cfg["template_id"] = template.pk
        cfg["template_name"] = template.name
    try:
        request_data = render_action(
            hook.action_type, cfg,
            timeout_seconds=hook.timeout_seconds, context=context,
        )
    except Exception as exc:
        msg = str(exc) if isinstance(exc, (VariableError, ValueError)) else f"{type(exc).__name__}: {exc}"
        now = timezone.now()
        return HookExecution.objects.create(
            hook=hook,
            hook_name=(hook.name or "")[:64],
            model=model,
            instance_id=instance_id,
            instance_label=(instance_label or "")[:255],
            event=event,
            action_type=hook.action_type,
            source=source,
            status=HookExecution.Status.FAILED,
            context_snapshot={"data": json_safe(data or {}), "changes": json_safe(changes or [])},
            request_data={},
            error=msg[:MAX_ERROR_LEN],
            operator=_valid_user(operator),
            finished_at=now,
        )
    return enqueue_rendered(
        hook=hook, hook_name=hook.name, action_type=hook.action_type, model=model,
        event=event, source=source, instance_id=instance_id, instance_label=instance_label,
        data=data, changes=changes, request_data=request_data, operator=operator,
    )


def fallback_label(model_name, instance_id, data):
    name = (data or {}).get("name")
    if name not in (None, ""):
        return str(name)
    return f"{model_name} #{instance_id}"


def dispatch_hook_event(model: AssetModel, event: str, items, *, operator=None, source="manual"):
    """在事务内调用：预匹配后注册 on_commit，提交后才异步生成执行与队列任务。"""
    hooks = list(ModelHook.objects.filter(model=model, is_active=True).order_by("order", "id"))
    if not hooks:
        return
    matched = []
    for item in items:
        data = item.get("data") or {}
        changes = item.get("changes") or []
        for hook in hooks:
            if hook_matches(hook, event, data, changes, source):
                matched.append((hook, item))
    if not matched:
        return

    model_id = model.pk
    operator_id = operator.pk if operator and getattr(operator, "pk", None) else None

    def run_after_commit():
        from apps.users.models import User

        try:
            current_model = AssetModel.objects.filter(pk=model_id).first()
            if current_model is None:
                return
            current_operator = User.objects.filter(pk=operator_id).first() if operator_id else None
            operator_name = current_operator.username if current_operator else ""
            for hook, item in matched:
                try:
                    data = item.get("data") or {}
                    changes = item.get("changes") or []
                    context = build_context(
                        model_code=current_model.code, model_name=current_model.name,
                        event=event, instance_id=item["instance_id"], data=data,
                        changes=changes,
                        display_name=item.get("display_name") or "",
                        operator_name=operator_name,
                    )
                    label = item.get("display_name") or fallback_label(
                        current_model.name, item["instance_id"], data)
                    create_and_enqueue(
                        hook, model=current_model, event=event, source=source,
                        instance_id=item["instance_id"], instance_label=label,
                        data=data, changes=changes, context=context,
                        operator=current_operator,
                    )
                except Exception:
                    logger.exception("模型钩子触发失败 hook=%s instance=%s", hook.pk, item.get("instance_id"))
        except Exception:
            logger.exception("模型钩子 on_commit 回调失败 model=%s", model_id)

    transaction.on_commit(run_after_commit)


def trigger_test(hook: ModelHook, *, instance, event, operator):
    from ..serializers import read_instance_values

    data = read_instance_values(instance)
    context = build_context(
        model_code=hook.model.code, model_name=hook.model.name,
        event=event, instance_id=instance.pk, data=data, changes=[],
        display_name=instance.display_name,
        operator_name=operator.username if operator else "",
    )
    return create_and_enqueue(
        hook, model=hook.model, event=event, source="test",
        instance_id=instance.pk, instance_label=instance.display_name,
        data=data, changes=[], context=context, operator=operator,
    )


def retry_execution(exec_row: HookExecution, operator):
    snap = exec_row.context_snapshot or {}
    data = snap.get("data") or {}
    changes = snap.get("changes") or []
    return enqueue_rendered(
        hook=exec_row.hook, hook_name=exec_row.hook_name, action_type=exec_row.action_type,
        model=exec_row.model, event=exec_row.event, source="retry",
        instance_id=exec_row.instance_id, instance_label=exec_row.instance_label,
        data=data, changes=changes, request_data=copy.deepcopy(exec_row.request_data or {}),
        operator=operator, retry_of=exec_row,
    )


def map_run_status(run_status):
    return {
        "queued": "queued",
        "preparing": "running",
        "running": "running",
        "success": "success",
        "failed": "failed",
        "canceled": "canceled",
        "timeout": "timeout",
    }.get(run_status, "queued")


def sync_executions_status(logs):
    """把关联 TaskRun 的状态批量同步回 HookExecution（就地更新对象并落库）。"""
    logs = list(logs)
    candidates = [
        log for log in logs
        if log.task_run_id and (
            log.status in ACTIVE_STATUSES or log.action_type == ModelHook.ActionType.TASK
        )
    ]
    if not candidates:
        return
    runs = {r.pk: r for r in TaskRun.objects.filter(id__in={l.task_run_id for l in candidates})}
    dirty = []
    for log in candidates:
        run = runs.get(log.task_run_id)
        if run is None:
            continue
        desired = map_run_status(run.status)
        changed = False
        if log.status != desired and log.action_type == ModelHook.ActionType.TASK:
            log.status = desired
            changed = True
        elif log.status in ACTIVE_STATUSES and run.status in ("success", "failed", "canceled", "timeout"):
            log.status = desired
            changed = True
        elif log.status == "queued" and desired == "running":
            log.status = "running"
            changed = True

        new_error = log.error
        if log.action_type == ModelHook.ActionType.TASK or run.status in ("failed", "timeout"):
            new_error = (run.error or ("" if log.status in ACTIVE_STATUSES else log.error))[:MAX_ERROR_LEN]
        if log.status == "success" and log.error:
            new_error = ""
        if new_error != log.error:
            log.error = new_error
            changed = True

        started = log.started_at or run.started_at
        finished = run.finished_at if log.status in TERMINAL_STATUSES else log.finished_at
        if started != log.started_at:
            log.started_at = started
            changed = True
        if finished != log.finished_at and finished is not None:
            log.finished_at = finished
            changed = True

        summary = run.summary if isinstance(run.summary, dict) else {}
        if log.response_status is None and summary.get("response_status") is not None:
            log.response_status = summary["response_status"]
            changed = True
        if changed:
            dirty.append(log)
    if dirty:
        HookExecution.objects.bulk_update(
            dirty, ["status", "error", "started_at", "finished_at", "response_status"]
        )
