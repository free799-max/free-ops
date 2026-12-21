from django.db import migrations, models


def move_to_sources(apps, schema_editor):
    db = schema_editor.connection.alias
    sources = apps.get_model("cmdb", "SyncSource").objects.using(db)
    plans = apps.get_model("cmdb", "SyncPlan").objects.using(db)
    shared = {}
    for source_id, kinds, mapping in plans.values_list("source_id", "kinds", "mapping"):
        by_kind = shared.setdefault(source_id, {})
        for kind in kinds:
            # 缺省同名映射也参与比较，避免把另一任务的跳过规则套到它上面。
            rules = {k: v for k, v in mapping.get(kind, {}).items() if k != v}
            if by_kind.setdefault(kind, rules) != rules:
                raise RuntimeError(
                    f"数据源 #{source_id} 的 {kind} 存在不同任务映射，请先统一后再迁移"
                )
    for source_id, by_kind in shared.items():
        sources.filter(pk=source_id).update(mapping={k: v for k, v in by_kind.items() if v})


def move_to_plans(apps, schema_editor):
    plans = apps.get_model("cmdb", "SyncPlan").objects.using(schema_editor.connection.alias)
    for plan in plans.select_related("source"):
        plan.mapping = {k: v for k, v in plan.source.mapping.items() if k in plan.kinds}
        plan.save(update_fields=["mapping"])


class Migration(migrations.Migration):
    dependencies = [("cmdb", "0019_netbox_source")]

    operations = [
        migrations.AddField(
            model_name="syncsource", name="mapping", field=models.JSONField(blank=True, default=dict),
        ),
        migrations.RunPython(move_to_sources, move_to_plans),
        migrations.RemoveField(model_name="syncplan", name="mapping"),
    ]
