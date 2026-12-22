"""CMDB 权限判定：查看资格（订阅前置） + 订阅（查看） + 模型操作权限 + 字段读写权限。

规则：
- 超级用户拥有全部权限，无需订阅。
- 查看资格：任一角色在 ModelPermission 中授予 can_view；只有具备查看资格才能在订阅页订阅该模型。
- 查看某模型实例数据：用户本人或其任一角色订阅了该模型。
- 新增/编辑/删除：任一角色在 ModelPermission 中授予对应操作。
- 字段可读：默认可读；若任一角色显式配置 FieldPermission.can_read=False 且没有任何角色授予可读，则不可读。
  简化为：存在显式配置时以「任一角色可读即可读」的并集为准；无配置默认可读可写。
"""

from apps.cmdb.models import (
    AssetModel,
    FieldPermission,
    ModelPermission,
    ModelSubscription,
)


def is_super(user):
    return user.is_authenticated and user.is_superuser


def user_role_ids(user):
    return list(user.roles.values_list("id", flat=True))


def subscribed_model_ids(user):
    """用户可见（已订阅）的模型 id 集合。超空返回 None 表示全部。"""
    if is_super(user):
        return None  # None 表示全部模型可见
    qs = ModelSubscription.objects.all()
    from django.db.models import Q

    return set(
        qs.filter(Q(user=user) | Q(role_id__in=user_role_ids(user)))
        .values_list("model_id", flat=True)
    )


def has_subscription(user, model: AssetModel) -> bool:
    if is_super(user):
        return True
    from django.db.models import Q

    return ModelSubscription.objects.filter(model=model).filter(
        Q(user=user) | Q(role_id__in=user_role_ids(user))
    ).exists()


def view_grant_model_ids(user):
    """用户拥有查看资格（可订阅）的模型 id 集合。超管返回 None 表示全部。"""
    if is_super(user):
        return None
    return set(
        ModelPermission.objects.filter(
            role_id__in=user_role_ids(user), can_view=True
        ).values_list("model_id", flat=True)
    )


def has_view_grant(user, model: AssetModel) -> bool:
    """是否具备某模型的查看资格（任一角色 can_view，超管豁免）。"""
    if is_super(user):
        return True
    return ModelPermission.objects.filter(
        role_id__in=user_role_ids(user), model=model, can_view=True
    ).exists()


def get_model_permission(user, model: AssetModel) -> dict:
    """合并用户所有角色对模型的操作权限（并集）。"""
    if is_super(user):
        return {"can_add": True, "can_change": True, "can_delete": True}
    perms = ModelPermission.objects.filter(
        role_id__in=user_role_ids(user), model=model
    )
    return {
        "can_add": any(p.can_add for p in perms),
        "can_change": any(p.can_change for p in perms),
        "can_delete": any(p.can_delete for p in perms),
    }


def get_field_permissions(user, model: AssetModel) -> dict:
    """返回 {field_id: {"can_read": bool, "can_write": bool}}。

    用户任一角色授予读/写即生效（并集）；某字段完全无配置时默认可读可写。
    """
    if is_super(user):
        return {}
    role_ids = user_role_ids(user)
    merged: dict[int, dict] = {}
    configured = set()
    for fp in FieldPermission.objects.filter(
        role_id__in=role_ids, field__model=model
    ):
        configured.add(fp.field_id)
        slot = merged.setdefault(fp.field_id, {"can_read": False, "can_write": False})
        slot["can_read"] = slot["can_read"] or fp.can_read
        slot["can_write"] = slot["can_write"] or fp.can_write
    return merged


def readable_field_ids(user, model: AssetModel):
    fields = list(model.fields.filter(is_active=True))
    if is_super(user):
        return fields
    merged = get_field_permissions(user, model)
    return [f for f in fields if merged.get(f.id, {}).get("can_read", True)]


def writable_field_ids(user, model: AssetModel):
    fields = list(model.fields.filter(is_active=True))
    if is_super(user):
        return fields
    merged = get_field_permissions(user, model)
    return [f for f in fields if merged.get(f.id, {}).get("can_write", True)]


def get_user_model_permissions(user) -> dict:
    """给前端 user-info 用的汇总：{model_code: {view, add, change, delete}}。"""
    result = {}
    if is_super(user):
        for m in AssetModel.objects.all():
            result[m.code] = {"view": True, "add": True, "change": True, "delete": True}
        return result
    from django.db.models import Q

    subs = set(
        ModelSubscription.objects.filter(
            Q(user=user) | Q(role_id__in=user_role_ids(user))
        ).values_list("model_id", flat=True)
    )
    perms: dict[int, dict] = {}
    for p in ModelPermission.objects.filter(role_id__in=user_role_ids(user)):
        slot = perms.setdefault(
            p.model_id, {"can_add": False, "can_change": False, "can_delete": False}
        )
        slot["can_add"] |= p.can_add
        slot["can_change"] |= p.can_change
        slot["can_delete"] |= p.can_delete
    for m in AssetModel.objects.all():
        op = perms.get(m.id, {})
        result[m.code] = {
            "view": m.id in subs,
            "add": op.get("can_add", False),
            "change": op.get("can_change", False),
            "delete": op.get("can_delete", False),
        }
    return result


def visible_names(user, instances):
    """批量解析关联实例名称，每个可见模型只计算一次可读字段。"""
    subscribed = subscribed_model_ids(user)
    fields = {}
    names = {}
    for inst in instances:
        if subscribed is not None and inst.model_id not in subscribed:
            continue
        if inst.model_id not in fields:
            fields[inst.model_id] = readable_field_ids(user, inst.model)
        names[inst.pk] = inst.readable_name(fields[inst.model_id])
    return names
