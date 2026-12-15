from apps.cicd.services import find_instance_by_value, resolve_resource_model
from apps.cmdb.models import AssetInstance, InstanceValue
from apps.cmdb.services.permissions import has_subscription, readable_field_ids

HOST_RESOURCES = ("vm", "physical_machine", "cloud_vm")
CONNECTION_FIELDS = {
    "vm": ("ip", "ssh_user", "ssh_port", "ssh_auth_type"),
    "physical_machine": ("ip", "ssh_user", "ssh_port", "ssh_auth_type"),
    "cloud_vm": (
        "ssh_addr", "private_ip", "public_ip", "ssh_user", "ssh_port",
        "ssh_auth_type",
    ),
}


class TargetValidationError(ValueError):
    pass


def normalize_target_hosts(targets, *, required=False):
    if targets in (None, ""):
        targets = []
    if not isinstance(targets, list):
        raise TargetValidationError("target_hosts 应为数组")
    normalized = []
    seen = set()
    for index, item in enumerate(targets):
        if not isinstance(item, dict):
            raise TargetValidationError(f"第 {index + 1} 个执行目标应为对象")
        resource = item.get("resource")
        value = item.get("value")
        label = item.get("label")
        if resource not in HOST_RESOURCES:
            raise TargetValidationError(f"第 {index + 1} 个执行目标资源类型非法")
        if not isinstance(value, str) or not value.strip():
            raise TargetValidationError(f"第 {index + 1} 个执行目标缺少 CMDB 标识")
        if label is not None and not isinstance(label, str):
            raise TargetValidationError(f"第 {index + 1} 个执行目标展示名应为字符串")
        value = value.strip()
        key = (resource, value)
        if key in seen:
            continue
        seen.add(key)
        normalized.append({
            "resource": resource,
            "value": value,
            "label": (label or value).strip(),
        })
    if required and not normalized:
        raise TargetValidationError("Ansible 执行目标不能为空")
    return normalized


def _readable_fields(user, model):
    return {field.id for field in readable_field_ids(user, model)}


def _model_access(user, resource, *, for_execution=False):
    model, value_field, name_field = resolve_resource_model(resource)
    if model is None or value_field is None:
        raise TargetValidationError(
            f"资源类型 {resource} 未配置 CMDB 映射且无可兜底模型")
    if not getattr(user, "is_authenticated", False) or not has_subscription(user, model):
        raise TargetValidationError(f"没有资源类型 {resource} 的 CMDB 查看权限")
    readable = _readable_fields(user, model)
    if value_field.id not in readable:
        raise TargetValidationError(f"没有资源类型 {resource} 的标识字段读取权限")
    if for_execution:
        fields = {field.code: field for field in model.fields.filter(is_active=True)}
        denied = [
            code for code in CONNECTION_FIELDS[resource]
            if code in fields and fields[code].id not in readable
        ]
        if denied:
            raise TargetValidationError(
                f"没有资源类型 {resource} 的连接字段读取权限: {', '.join(denied)}")
    elif name_field is None or name_field.id not in readable:
        raise TargetValidationError(f"没有资源类型 {resource} 的名称字段读取权限")
    return model, value_field, name_field


def validate_target_hosts(targets, *, user, required=False):
    normalized = normalize_target_hosts(targets, required=required)
    for target in normalized:
        resource = target["resource"]
        value = target["value"]
        model, value_field, _ = _model_access(
            user, resource, for_execution=True)
        instance_id = find_instance_by_value(model, value_field, value)
        if instance_id is None or not AssetInstance.objects.filter(
                pk=instance_id, model=model).exists():
            raise TargetValidationError(
                f"执行目标 {resource}:{value} 不存在或标识已变更")
    return normalized


def host_options(user, *, search="", resource=None, limit=20, offset=0):
    """按资源分页返回可执行主机，避免一次性把全部主机下发到前端。"""
    search = (search or "").strip()
    resource = resource if resource in HOST_RESOURCES else None
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        limit = 20
    limit = max(1, min(limit, 100))
    try:
        offset = int(offset)
    except (TypeError, ValueError):
        offset = 0
    offset = max(0, offset)

    options = []
    total = 0
    for res in [resource] if resource else HOST_RESOURCES:
        try:
            model, value_field, name_field = _model_access(user, res)
        except TargetValidationError:
            continue
        usable_ids = InstanceValue.objects.filter(
            field_id=value_field.id,
        ).exclude(value_char__isnull=True).exclude(
            value_char="",
        ).values("instance_id")
        queryset = model.instances.filter(
            id__in=usable_ids,
        ).prefetch_related("values__field").order_by("id")
        if search:
            field_ids = {value_field.id, name_field.id}
            instance_ids = InstanceValue.objects.filter(
                field_id__in=field_ids, value_char__icontains=search,
            ).values("instance_id")
            queryset = queryset.filter(id__in=instance_ids)
        total += queryset.count()
        page = queryset[offset:offset + limit] if resource else queryset[:limit]
        for instance in page:
            values = {value.field_id: value.value for value in instance.values.all()}
            value = values.get(value_field.id)
            if value in (None, ""):
                continue
            label = values.get(name_field.id)
            options.append({
                "resource": res,
                "value": str(value),
                "label": str(label if label not in (None, "") else value),
            })
    return {
        "resource": resource or "all",
        "offset": offset,
        "limit": limit,
        "total": total,
        "items": options,
    }
