"""触发器配置与执行记录序列化器。"""

import copy
from urllib.parse import urlparse

from rest_framework import serializers

from apps.task.services.inventory import HOST_RESOURCES

from ..models import HookExecution, ModelHook
from .service import (
    CONDITION_OPS, EVENT_CHOICES, HTTP_METHODS, SOURCE_CHOICES,
    mask_headers, validate_jinja,
)


def _validate_strings_jinja(value, label):
    if isinstance(value, str):
        validate_jinja(value, label)
    elif isinstance(value, dict):
        for k, v in value.items():
            _validate_strings_jinja(v, f"{label}.{k}")
    elif isinstance(value, list):
        for idx, item in enumerate(value):
            _validate_strings_jinja(item, f"{label}[{idx}]")


class ModelHookSerializer(serializers.ModelSerializer):
    template_name = serializers.CharField(source="template.name", read_only=True, default=None)
    project_name = serializers.CharField(
        source="template.project.name", read_only=True, default=None)
    model_name = serializers.CharField(source="model.name", read_only=True, default=None)

    class Meta:
        model = ModelHook
        fields = [
            "id", "model", "model_name", "name", "action_type", "events", "sources",
            "watch_fields", "conditions", "action_config", "template", "template_name",
            "project_name", "timeout_seconds", "is_active", "order",
            "created_at", "updated_at",
        ]
        read_only_fields = ["created_at", "updated_at"]

    def validate(self, attrs):
        instance = self.instance
        model = attrs.get("model", getattr(instance, "model", None))
        if model is None:
            raise serializers.ValidationError({"model": "必须指定所属模型"})
        if instance is not None and attrs.get("model") and attrs["model"].pk != instance.model_id:
            raise serializers.ValidationError({"model": "触发器所属模型不可修改"})
        attrs["model"] = model

        action_type = attrs.get("action_type", getattr(instance, "action_type", ModelHook.ActionType.HTTP))
        if action_type not in ModelHook.ActionType.values:
            raise serializers.ValidationError({"action_type": "非法的动作类型"})
        attrs["action_type"] = action_type

        events = attrs.get("events", getattr(instance, "events", None))
        if not isinstance(events, list) or not events or any(e not in EVENT_CHOICES for e in events):
            raise serializers.ValidationError({"events": "触发事件必须为非空数组，取值为 create/update/delete"})
        attrs["events"] = [e for e in EVENT_CHOICES if e in events]

        sources = attrs.get("sources", getattr(instance, "sources", None) or ["manual"])
        if not isinstance(sources, list) or not sources or any(s not in SOURCE_CHOICES for s in sources):
            raise serializers.ValidationError({"sources": "触发来源必须为非空数组，取值为 manual/sync"})
        attrs["sources"] = [s for s in SOURCE_CHOICES if s in sources]

        field_codes = set(
            model.fields.filter(is_active=True).exclude(field_type="password")
            .values_list("code", flat=True)
        )
        watch_fields = attrs.get("watch_fields", getattr(instance, "watch_fields", None) or [])
        if not isinstance(watch_fields, list) or any(not isinstance(c, str) for c in watch_fields):
            raise serializers.ValidationError({"watch_fields": "监听字段应为字段编码数组"})
        bad_watch = [c for c in watch_fields if c not in field_codes]
        if bad_watch:
            raise serializers.ValidationError({"watch_fields": f"不存在的字段编码: {', '.join(bad_watch)}"})
        attrs["watch_fields"] = list(dict.fromkeys(watch_fields))

        conditions = attrs.get("conditions", getattr(instance, "conditions", None) or [])
        if not isinstance(conditions, list):
            raise serializers.ValidationError({"conditions": "触发条件应为数组"})
        norm_conditions = []
        for cond in conditions:
            if not isinstance(cond, dict):
                raise serializers.ValidationError({"conditions": "每条触发条件应为对象"})
            f, op = cond.get("field"), cond.get("op")
            if f not in field_codes:
                raise serializers.ValidationError({"conditions": f"条件字段不存在或为密码字段: {f}"})
            if op not in CONDITION_OPS:
                raise serializers.ValidationError({"conditions": f"不支持的条件操作符: {op}"})
            item = {"field": f, "op": op}
            if op not in ("empty", "not_empty"):
                if "value" not in cond or cond["value"] is None:
                    raise serializers.ValidationError({"conditions": f"字段 {f} 的条件需要填写比较值"})
                item["value"] = cond["value"]
            norm_conditions.append(item)
        attrs["conditions"] = norm_conditions

        timeout = attrs.get("timeout_seconds", getattr(instance, "timeout_seconds", 30))
        if not isinstance(timeout, int) or isinstance(timeout, bool) or not 5 <= timeout <= 300:
            raise serializers.ValidationError({"timeout_seconds": "超时时间应为 5-300 的整数秒"})
        attrs["timeout_seconds"] = timeout

        cfg = attrs.get("action_config", getattr(instance, "action_config", None) or {})
        if not isinstance(cfg, dict):
            raise serializers.ValidationError({"action_config": "动作配置应为对象"})

        try:
            if action_type == ModelHook.ActionType.HTTP:
                method = str(cfg.get("method") or "POST").upper()
                if method not in HTTP_METHODS:
                    raise ValueError(f"请求方法仅支持 {'/'.join(HTTP_METHODS)}")
                url = str(cfg.get("url") or "").strip()
                if not url:
                    raise ValueError("请填写请求 URL")
                validate_jinja(url, "URL")
                if url.startswith(("http://", "https://")) and "{{" not in url:
                    parsed = urlparse(url)
                    if not parsed.netloc:
                        raise ValueError("请求 URL 缺少主机地址")
                headers = cfg.get("headers") or {}
                if not isinstance(headers, dict):
                    raise ValueError("请求头应为键值对象")
                clean_headers = {}
                for k, v in headers.items():
                    key = str(k).strip()
                    if not key:
                        continue
                    if isinstance(v, (dict, list)):
                        raise ValueError(f"请求头 {key} 的值应为字符串或 secret:// 引用")
                    val = "" if v is None else str(v)
                    validate_jinja(key, f"请求头名 {key}")
                    validate_jinja(val, f"请求头 {key}")
                    clean_headers[key] = val
                body_type = cfg.get("body_type") or "json"
                if body_type not in ("json", "raw"):
                    raise ValueError("请求体类型仅支持 json 或 raw")
                body = cfg.get("body", "")
                if isinstance(body, (dict, list)):
                    import json
                    body = json.dumps(body, ensure_ascii=False)
                body = "" if body is None else str(body)
                validate_jinja(body, "请求体")
                expected_raw = cfg.get("expected_status") or []
                if not isinstance(expected_raw, list):
                    raise ValueError("预期状态码应为数组")
                expected = []
                for item in expected_raw:
                    try:
                        code = int(item)
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f"预期状态码应为整数: {item}") from exc
                    if not 100 <= code <= 599:
                        raise ValueError(f"预期状态码超出范围: {code}")
                    if code not in expected:
                        expected.append(code)
                attrs["action_config"] = {
                    "method": method,
                    "url": url,
                    "headers": clean_headers,
                    "body_type": body_type,
                    "body": body,
                    "expected_status": expected,
                    "verify_ssl": bool(cfg.get("verify_ssl", True)),
                }
                attrs["template"] = None
            else:
                template = attrs.get("template", getattr(instance, "template", None))
                if template is None:
                    raise ValueError("执行任务动作必须选择任务模板")
                if template.engine == "internal":
                    raise ValueError("触发器不支持内部任务模板，请选择 Ansible 或 Terraform 模板")
                attrs["template"] = template
                mode = cfg.get("mode") or "apply"
                if mode not in ("apply", "plan"):
                    raise ValueError("执行模式仅支持 apply 或 plan")
                inputs = cfg.get("inputs") or {}
                if not isinstance(inputs, dict):
                    raise ValueError("任务参数 inputs 应为键值对象")
                clean_inputs = {}
                for k, v in inputs.items():
                    key = str(k).strip()
                    if key:
                        clean_inputs[key] = v
                _validate_strings_jinja(clean_inputs, "任务参数")
                targets = cfg.get("target_hosts") or []
                if not isinstance(targets, list):
                    raise ValueError("执行目标应为数组")
                clean_targets = []
                for item in targets:
                    if not isinstance(item, dict):
                        raise ValueError("每条执行目标应为对象")
                    resource = item.get("resource")
                    value = str(item.get("value") or "").strip()
                    label = item.get("label")
                    if resource not in HOST_RESOURCES:
                        raise ValueError(f"执行目标资源类型非法: {resource}")
                    if not value:
                        raise ValueError("执行目标的标识值不能为空（可填写模板变量）")
                    entry = {"resource": resource, "value": value}
                    if label not in (None, ""):
                        entry["label"] = str(label).strip()
                    clean_targets.append(entry)
                _validate_strings_jinja(clean_targets, "执行目标")
                attrs["action_config"] = {
                    "mode": mode,
                    "inputs": clean_inputs,
                    "target_hosts": clean_targets,
                }
        except ValueError as exc:
            raise serializers.ValidationError({"action_config": str(exc)}) from exc

        return attrs


class HookExecutionSerializer(serializers.ModelSerializer):
    operator_name = serializers.CharField(source="operator.username", read_only=True, default=None)
    task_run = serializers.IntegerField(source="task_run_id", read_only=True)
    task_run_status = serializers.CharField(source="task_run.status", read_only=True, default=None)
    request_data = serializers.SerializerMethodField()

    class Meta:
        model = HookExecution
        fields = [
            "id", "hook", "hook_name", "model", "instance_id", "instance_label",
            "event", "action_type", "source", "status", "request_data",
            "response_status", "response_body", "error", "duration_ms",
            "operator", "operator_name", "task_run", "task_run_status", "retry_of",
            "created_at", "started_at", "finished_at",
        ]
        read_only_fields = fields

    def get_request_data(self, obj):
        from apps.task.serializers import public_parameters

        req = copy.deepcopy(obj.request_data or {})
        if obj.action_type == ModelHook.ActionType.HTTP and "headers" in req:
            req["headers"] = mask_headers(req.get("headers"))
        elif obj.action_type == ModelHook.ActionType.TASK and "inputs" in req:
            req["inputs"] = public_parameters(req.get("inputs"), set())
        return req
