"""将标准化的清单与 CMDB 比对。预览与确认使用相同的匹配和字段校验。"""
from collections import Counter
from copy import copy
from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from ..models import (
    AssetInstance, AssetModel, InstanceRelation, InstanceValue, ModelRelationBinding,
    SyncBinding, SyncDiff, SyncObservation, SyncRun, SyncSource, SyncPlatformMapping,
)
from ..serializers import read_instance_values, record_change, validate_instance_data, write_instance_values
from .catalog import EXTRA_PREFIX, FIELDS, KEYS, PROTECTED, TEXT_TYPES, UNSUPPORTED_TYPES, SyncError, extra_names, normalize

WRITABLE = ("create", "update", "link", "unchanged")
INVALID_SN = {"", "unknown", "default string", "none", "n/a", "to be filled by o.e.m.", "na"}


def scope_for(source, region=None):
    """多地域数据源按记录所属地域构造作用域，身份标识与单地域配置一致。"""
    if not region or region == source.region:
        return source
    scoped = copy(source)
    scoped.region = region
    return scoped


def pending_key(source, kind, external_id):
    """同批次依赖的键。云资源按记录地域隔离，物理机不区分地域。"""
    region = "" if kind == "physical_machine" else source.region
    return kind, region, external_id


def identity(source, kind, external_id):
    # 同一站点下 Neutron 共享网络在多个项目中可见。
    scope = source.endpoint if source.provider == "openstack" else source.account
    return "|".join((source.provider, scope, source.region, kind, external_id))


def revision(src, *, lock_mapping=False):
    if lock_mapping:
        # 确认期间锁定规则，首次保存也不能和同一平台的写入交错。
        config, _ = SyncPlatformMapping.objects.select_for_update().get_or_create(provider=src.provider)
    else:
        config = SyncPlatformMapping.objects.filter(provider=src.provider).first()
    result = dict(source=src.updated_at.isoformat(),
                  secret=src.secret.updated_at.isoformat() if src.secret_id else None)
    if config and config.mapping:
        result["mapping"] = config.mapping
    if config and config.target_models:
        result["target_models"] = config.target_models
    return result


def target_model(run, kind):
    return run.revision.get("target_models", {}).get(kind, kind)


def find_instance(model, key, value):
    candidates = list(AssetInstance.objects.filter(
        model=model, values__field__code=key, values__value_char=value,
    )[:2])
    if len(candidates) > 1:
        raise SyncError(f"{key} 匹配多条资产，需要人工核对")
    return candidates[0] if candidates else None


def resolve_ref(field, raw, source, pending, run, origin):
    target = field.ref_model
    if not target or not target.is_active:
        raise SyncError(f"{field.name} 引用的模型不可用")
    kind = target.code
    # 显式的 VPC 等来源属性优先。手动添加的字段按引用模型反查唯一的来源类型。
    candidates = [code for code in KEYS if target_model(run, code) == kind]
    if origin in candidates or (len(candidates) == 1 and kind not in ("region", "flavor")):
        kind = origin if origin in candidates else candidates[0]
        if pending_key(source, kind, raw) in pending:
            return {"kind": kind, "id": raw}
        bound = SyncBinding.objects.filter(identity=identity(source, kind, raw),
                                           instance__model=target).first()
        if bound:
            return bound.instance_id
    elif kind in ("region", "flavor"):
        key = "region_code" if kind == "region" else "spec_code"
        instance = find_instance(target, key, raw)
        if instance:
            provider = read_instance_values(instance).get("provider")
            if provider and provider != ("private" if source.provider == "openstack" else source.provider):
                raise SyncError(f"{field.name} 所属平台不符")
            return instance.pk
    elif not candidates:
        keys = list(target.fields.filter(is_active=True, unique_in_model=True, field_type__in=TEXT_TYPES)
                    .exclude(code__in=PROTECTED).values_list("code", flat=True)[:2])
        if len(keys) == 1:
            instance = find_instance(target, keys[0], raw)
            if instance:
                return instance.pk
    if field.required:
        raise SyncError(f"缺少引用 {field.name}，请先同步或关联 {raw}")


def compare(run, kind, ext, attrs, pending):
    source = scope_for(run.source, attrs.get("region"))
    item = SyncDiff(run=run, kind=kind, external_id=ext, attrs=attrs,
                    region=attrs.get("region") or "")
    mapping = run.revision.get("mapping", {}).get(kind, {})
    model_code = target_model(run, kind)
    model = AssetModel.objects.filter(code=model_code, is_active=True).first()
    if not model:
        raise SyncError(f"请配置并启用 {model_code} 模型")
    fields = {f.code: f for f in model.fields.filter(is_active=True).select_related("ref_model")}
    key = mapping.get(KEYS[kind], KEYS[kind])
    if key in PROTECTED or key not in fields or fields[key].field_type not in TEXT_TYPES:
        raise SyncError(f"模型缺少文本标识字段 {key}")
    physical = kind == "physical_machine"
    if physical and (ext.lower() in INVALID_SN or not ext.strip("0- ")):
        raise SyncError("序列号无效，保留为待核实候选")
    binding = SyncBinding.objects.filter(identity=identity(source, kind, ext)).first()
    if binding and binding.instance_id and binding.instance.model_id != model.pk:
        raise SyncError("资源已绑定其他 CMDB 模型，请核对目标模型和原有绑定")
    instance = find_instance(model, key, ext)
    if binding and (not instance or instance.pk != binding.instance_id):
        raise SyncError("已关联的资产被删除或标识已改变")
    if instance and not binding and SyncBinding.objects.filter(instance=instance).exists():
        raise SyncError("已绑定其他来源或范围，禁止重复认领")
    current = read_instance_values(instance) if instance else {}
    provider_field = mapping.get("provider", "provider")
    if not physical and "provider" in attrs and current.get(provider_field) and attrs["provider"] != current[provider_field]:
        raise SyncError("平台不匹配，不能关联已有资产")
    bmc = mapping.get("bmc_ip", "bmc_ip")
    if physical:
        for code in ("manufacturer", "hardware_uuid"):
            existing = current.get(mapping.get(code, code))
            if existing and attrs.get(code) and str(existing).casefold() != attrs[code].casefold():
                raise SyncError("厂商或硬件 UUID 与已有资产不一致")
        if attrs["bmc_ip"] == current.get("ip"):
            raise SyncError("管理地址与业务 IP 相同，请核实")
        # 同一网络域内，不能将已知地址静默分配给其他服务器。
        if SyncBinding.objects.filter(
            identity__startswith=identity(source, kind, ""), baseline__bmc_ip=attrs["bmc_ip"],
        ).exclude(instance=instance).exists():
            raise SyncError("此管理地址已绑定其他物理机")
        if bmc in fields and InstanceValue.objects.filter(
            field=fields[bmc], value_char=attrs["bmc_ip"],
        ).exclude(instance=instance).exists():
            raise SyncError("管理地址已被占用，请核对网络域")

    item.instance = instance
    item.version = instance.updated_at.isoformat() if instance else ""
    data, refs, unresolved = {}, {}, []
    # 新增采集属性时，同名目标可能已被旧版的自定义规则占用。
    reserved = set(mapping.values())
    incoming = {k: v for k, v in attrs.items()
                if k in FIELDS[kind] or (k.startswith(EXTRA_PREFIX) and k in mapping)}
    if not instance and "name" not in attrs and "name" not in incoming:
        incoming["name"] = ext
    for code, value in incoming.items():
        if code not in mapping and code in reserved:
            continue
        dest = mapping.get(code, code)
        if not dest or dest not in fields:
            if code in mapping and dest:
                raise SyncError(f"映射目标 {dest} 已停用或不存在")
            continue
        field = fields[dest]
        if dest in PROTECTED or field.field_type in UNSUPPORTED_TYPES:
            raise SyncError(f"不能向受保护或不支持的字段 {dest} 同步数据")
        if physical and code in ("manufacturer", "model_no") and current.get(dest):
            continue
        if field.field_type == "ref":
            value = resolve_ref(field, value, source, pending, run, code)
            if value is None:
                unresolved.append(code)
                continue
            if isinstance(value, dict):
                refs[dest] = value
                continue
        if field.field_type == "int" and isinstance(value, float) and not value.is_integer():
            raise SyncError(f"{dest} 无法无损转换为整数")
        data[dest] = value
    if not instance:
        missing = [f.name for f in fields.values() if f.required and f.field_type != "password"
                   and f.code not in data and f.code not in refs]
        if missing:
            raise SyncError("缺少必填字段 " + "、".join(missing))
    try:
        values = validate_instance_data(model, data, partial=True, instance=instance)
    except ValidationError as exc:
        raise SyncError(f"字段校验失败 {exc.detail}")
    values.update(refs)
    if physical and bmc not in fields:
        # 未建带外字段时只保存在受限同步记录，绝不写入业务 ip。
        values["@bmc_ip"] = attrs["bmc_ip"]
        if binding:
            current["@bmc_ip"] = binding.baseline.get("bmc_ip")
    for code, value in values.items():
        old = current.get(code)
        if old == value:
            continue
        if (binding and binding.baseline.get(code) != old
                and not (code == bmc and old is None and binding.baseline.get("@inventory_only"))):
            raise SyncError(f"{code} 已被人工修改，请核对后再同步")
        item.before[code] = old
        item.after[code] = value
    if not instance:
        item.action = "create"
    elif not binding:
        item.action = "link"
    else:
        item.action = "update" if item.after else "unchanged"
    if unresolved:
        item.reason = "未找到可选引用，已保留原值 " + "、".join(unresolved)
    if physical and bmc not in fields:
        item.reason = "管理地址仅保存到资产同步记录，添加 bmc_ip 文本字段后可写回模型"
    absent = [name for name in extra_names(mapping) if EXTRA_PREFIX + name not in attrs]
    if absent:
        item.reason = "。".join(filter(None, [item.reason, "未返回自定义字段 " + "、".join(absent)]))[:500]
    return item


def prepare(run, records):
    source = run.source
    rows = {}
    duplicates = set()
    addresses = Counter()
    for n, (kind, data) in enumerate(records, 1):
        if kind not in source.kinds:
            raise SyncError("资源类型超出数据源同步范围")
        attrs = normalize(source, kind, data, run.revision.get("mapping", {}).get(kind))
        # 子网通过 VPC 归属地域，地域编码只用于匹配同一地域的 VPC，不作为子网属性写入。
        if kind == "subnet":
            attrs["region"] = data.get("region") or source.region
        ext = str(attrs.get(KEYS[kind]) or "")
        if kind == "physical_machine":
            addresses[attrs["bmc_ip"]] += 1
            ext = ext or f"待核实-{n}"
        if not ext or len(ext) > 255:
            raise SyncError("缺少有效的原生资源 ID")
        # 同一原生 ID 在不同地域是不同资源，仅同地域内判重。
        key = kind, attrs.get("region") or "", ext
        if key in rows:
            duplicates.add(key)
        rows[key] = attrs
        if n % 100 == 0:
            if not SyncRun.objects.filter(pk=run.pk, status="running").update(heartbeat=timezone.now()):
                raise SyncError("批次已取消")
    pending, diffs = set(), []
    for (kind, region, ext), attrs in sorted(rows.items(), key=lambda row: list(KEYS).index(row[0][0])):
        try:
            if (kind, region, ext) in duplicates:
                raise SyncError("同一批次出现重复标识")
            if kind == "physical_machine" and (not attrs.get("sn") or addresses[attrs["bmc_ip"]] > 1):
                raise SyncError("无序列号或地址重复，请人工核查")
            item = compare(run, kind, ext, attrs, pending)
            if item.action in ("create", "link"):
                pending.add((kind, region, ext))
        except SyncError as exc:
            item = SyncDiff(run=run, kind=kind, external_id=ext, attrs=attrs,
                            region=region, action="conflict", reason=str(exc)[:500])
        diffs.append(item)
        if len(diffs) % 50 == 0:
            if not SyncRun.objects.filter(pk=run.pk, status="running").update(heartbeat=timezone.now()):
                raise SyncError("批次已取消")
    return diffs


def link_relation(instance, values, kind, mapping):
    """只补齐已配置的关联，不改写手工边。"""
    if kind not in ("subnet", "security_group", "cloud_vm"):
        return
    origin = "region" if kind == "cloud_vm" else "vpc"
    dest = mapping.get(origin, origin)
    if not values.get(dest) or not instance.model.fields.filter(code=dest, field_type="ref").exists():
        return
    if origin == "vpc":
        source, target, relation = values[dest], instance.pk, "contain"
    else:
        source, target, relation = instance.pk, values[dest], "belong"
    nodes = AssetInstance.objects.select_for_update().in_bulk([source, target])
    binding = ModelRelationBinding.objects.filter(
        relation__code=relation, source_model_id=nodes[source].model_id,
        target_model_id=nodes[target].model_id).first()
    if not binding:
        return
    edges = InstanceRelation.objects.filter(relation=binding.relation,
        source__model_id=binding.source_model_id, target__model_id=binding.target_model_id)
    if edges.filter(source_id=source, target_id=target).exists():
        return
    if ((binding.cardinality in ("one_to_one", "many_to_one") and edges.filter(source_id=source).exists())
            or (binding.cardinality in ("one_to_one", "one_to_many") and edges.filter(target_id=target).exists())):
        raise SyncError("关联关系基数冲突，请先核对现有关联")
    InstanceRelation.objects.create(relation=binding.relation, source_id=source, target_id=target)


def persist(run, item, actor):
    source = scope_for(run.source, item.attrs.get("region"))
    instance = item.instance
    model = AssetModel.objects.get(code=target_model(run, item.kind), is_active=True)
    values = {}
    for code, value in item.after.items():
        if code.startswith("@"):
            continue
        if isinstance(value, dict):
            dep = identity(source, value["kind"], value["id"])
            value = SyncBinding.objects.filter(identity=dep).values_list("instance_id", flat=True).first()
            if not value:
                raise SyncError("请同时确认依赖资源")
        values[code] = value
    cleaned = validate_instance_data(model, values, partial=bool(instance), instance=instance)
    if not instance:
        instance = AssetInstance.objects.create(model=model, created_by=actor, updated_by=actor)
    diff = []
    write_instance_values(instance, cleaned, diff)
    if diff:
        instance.updated_by = actor
        instance.save(update_fields=["updated_by", "updated_at"])
        event_action = "create" if item.action == "create" else "update"
        item.change = record_change(instance, event_action,
                                    snapshot=cleaned if item.action == "create" else None,
                                    diff=diff if item.action != "create" else [], operator=actor)
        from ..hooks.service import dispatch_hook_event, fallback_label
        current_data = cleaned if event_action == "create" else read_instance_values(instance)
        dispatch_hook_event(model, event_action, [{
            "instance_id": instance.pk,
            "data": current_data,
            "changes": item.change.changes,
            "display_name": fallback_label(model.name, instance.pk, current_data),
        }], operator=actor, source="sync")
    mapping = run.revision.get("mapping", {}).get(item.kind, {})
    link_relation(instance, cleaned, item.kind, mapping)
    binding, _ = SyncBinding.objects.get_or_create(
        identity=identity(source, item.kind, item.external_id), defaults={"instance": instance})
    if binding.instance_id != instance.pk:
        raise SyncError("资源关联已改变，请重新预览")
    # 关联已有资产时，未变化的已映射字段也需要建立基线。
    owned = {mapping.get(k, k) for k in item.attrs if k in FIELDS[item.kind] or k in mapping}
    actual = read_instance_values(instance)
    binding.baseline = {**binding.baseline, **{k: actual[k] for k in owned if k in actual}, **cleaned}
    if item.kind == "physical_machine":
        binding.baseline["bmc_ip"] = item.attrs["bmc_ip"]
        binding.baseline["@bmc_ip"] = item.attrs["bmc_ip"]
        binding.baseline["@inventory_only"] = mapping.get("bmc_ip", "bmc_ip") not in actual
    binding.save()
    SyncObservation.objects.update_or_create(source=source, binding=binding,
        defaults=dict(kind=item.kind, last_run=run, missing_count=0, missing_since=None))
    item.instance, item.applied = instance, True
    item.save(update_fields=["instance", "applied", "change"])


def check_missing(run, items):
    source = run.source
    if source.provider in ("inventory", "netbox"):
        return
    now = timezone.now()
    suspected = []
    for kind in source.kinds:
        seen = {identity(scope_for(source, i.attrs.get("region")), kind, i.external_id)
                for i in items if i.kind == kind}
        observations = SyncObservation.objects.filter(source=source, kind=kind)
        if not seen or len(seen) < observations.count() * 0.8:
            continue
        for obs in observations.exclude(binding__identity__in=seen).select_related("binding"):
            if obs.last_run_id >= run.pk:
                continue
            obs.missing_since = obs.missing_since or now
            obs.missing_count += 1
            obs.last_run = run
            obs.save()
            if obs.missing_count >= 3 and now - obs.missing_since >= timedelta(hours=24):
                if not obs.binding.observations.exclude(source=source).filter(missing_count=0).exists():
                    suspected.append(obs.binding.identity.split("|")[-1])
    if suspected:
        run.summary["suspected"] = suspected


@transaction.atomic
def confirm(pk, actor, selected=None, automatic=False):
    run = SyncRun.objects.select_for_update().get(pk=pk)
    if run.status == "applied":
        return run
    if run.status != "ready":
        raise SyncError("此批次无法确认")
    source = SyncSource.objects.select_for_update().get(pk=run.source_id)
    run.source = source
    if (not actor or not actor.is_active or not actor.is_superuser
            or not run.operator or not run.operator.is_active or not run.operator.is_superuser
            or not source.enabled or revision(source, lock_mapping=True) != run.revision
            or timezone.now() - run.created_at > timedelta(hours=24)):
        raise SyncError("授权、配置或预览有效期已变化，请重新采集")
    if SyncRun.objects.filter(source=source, pk__gt=pk, status__in=["ready", "applied"],
                              diffs__kind__in=source.kinds).exists():
        raise SyncError("已有较新的预览，请使用最新批次")
    items = list(run.diffs.order_by("pk"))
    todo = [i for i in items if i.action in WRITABLE and not i.applied and
            (selected is None or i.pk in selected or i.action == "unchanged")]
    if automatic:
        todo = [i for i in todo if i.action in ("link", "update", "unchanged")]
    if selected is not None and not selected.issubset({i.pk for i in todo}):
        raise SyncError("选区有已处理或不可写的记录，请刷新")
    if not todo and not automatic:
        raise SyncError("没有可确认的记录")
    # 先复查整个选区，再顺序落库。并发变化时整批回滚。
    list(AssetInstance.objects.select_for_update().filter(
        pk__in=[i.instance_id for i in todo if i.instance_id]).order_by("pk"))
    pending = {(i.kind, i.attrs.get("region") or "", i.external_id) for i in items
               if i.applied and i.action in ("create", "link")}
    for i in todo:
        fresh = compare(run, i.kind, i.external_id, i.attrs, pending)
        if any(getattr(i, k) != getattr(fresh, k)
               for k in ("instance_id", "action", "before", "after", "version")):
            raise SyncError(f"{i.external_id} 已变化，请重新预览")
        if i.action in ("create", "link"):
            pending.add((i.kind, i.attrs.get("region") or "", i.external_id))
    for item in todo:
        persist(run, item, actor)
    run.summary["applied"] = sum(i.applied for i in items)
    if all(i.applied or i.action == "conflict" for i in items):
        if all(i.applied for i in items) and items:
            check_missing(run, items)
        run.status = "applied" if todo else "ready"
    if not todo:
        return run
    run.confirmed_by, run.confirmed_at = actor, timezone.now()
    run.save()
    return run
