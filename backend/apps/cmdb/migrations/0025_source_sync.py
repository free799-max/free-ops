from django.conf import settings
from django.db import migrations, models
from django.db.models.deletion import PROTECT, SET_NULL


def merge_plans(apps, schema_editor):
    db = schema_editor.connection.alias
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    sources = apps.get_model("cmdb", "SyncSource").objects.using(db)
    plans = apps.get_model("cmdb", "SyncPlan").objects.using(db)
    runs = apps.get_model("cmdb", "SyncRun").objects.using(db)
    # 同一来源的不同周期、身份或自动写入权限不可静默合并。
    multiple = plans.values("source_id").annotate(n=models.Count("id")).filter(n__gt=1)
    if multiple.exists():
        raise RuntimeError(f"请先将以下数据源的旧同步配置合并为一份：{list(multiple.values_list('source_id', flat=True))}")
    sources.filter(provider__in=["inventory", "netbox"]).update(kinds=["physical_machine"])
    sources.exclude(provider__in=["inventory", "netbox"]).update(kinds=["cloud_vm"])
    for plan in plans.select_related("source"):
        enabled = plan.source.enabled and plan.enabled
        sources.filter(pk=plan.source_id).update(
            kinds=plan.kinds, cron=plan.cron, auto_update=bool(plan.cron and plan.auto_update),
            enabled=enabled, operator_id=plan.operator_id, next_run=plan.next_run if enabled else None,
        )
        runs.filter(plan_id=plan.pk).update(source_id=plan.source_id)
        # 只有仍匹配旧配置版本的有效预览可以沿用。
        for run in runs.filter(plan_id=plan.pk, status__in=["queued", "running", "ready"]).iterator():
            if run.revision.get("plan") == plan.updated_at.isoformat():
                run.revision.pop("plan")
                runs.filter(pk=run.pk).update(revision=run.revision)


def restore_plans(apps, schema_editor):
    db = schema_editor.connection.alias
    if schema_editor.connection.vendor == "postgresql":
        schema_editor.execute("SET CONSTRAINTS ALL IMMEDIATE")
    sources = apps.get_model("cmdb", "SyncSource").objects.using(db)
    plans = apps.get_model("cmdb", "SyncPlan").objects.using(db)
    runs = apps.get_model("cmdb", "SyncRun").objects.using(db)
    for source in sources.all():
        plan = plans.create(source_id=source.pk, name=source.name, kinds=source.kinds,
                            cron=source.cron, auto_update=source.auto_update, enabled=source.enabled,
                            operator_id=source.operator_id, next_run=source.next_run)
        runs.filter(source_id=source.pk).update(plan_id=plan.pk)


class Migration(migrations.Migration):
    dependencies = [
        ("cmdb", "0024_mapping_target_models"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField("syncsource", "kinds", models.JSONField(default=list)),
        migrations.AddField("syncsource", "cron", models.CharField(max_length=100, blank=True)),
        migrations.AddField("syncsource", "auto_update", models.BooleanField(default=False)),
        migrations.AddField("syncsource", "operator", models.ForeignKey(
            settings.AUTH_USER_MODEL, null=True, on_delete=SET_NULL)),
        migrations.AddField("syncsource", "next_run", models.DateTimeField(null=True, db_index=True)),
        migrations.AddField("syncrun", "source", models.ForeignKey("cmdb.syncsource", null=True, on_delete=PROTECT)),
        migrations.RemoveConstraint("syncrun", "uniq_active_cmdb_sync_plan"),
        migrations.AlterField("syncrun", "plan", models.ForeignKey("cmdb.syncplan", null=True, on_delete=PROTECT)),
        migrations.RunPython(merge_plans, restore_plans),
        migrations.AlterField("syncrun", "source", models.ForeignKey("cmdb.syncsource", on_delete=PROTECT)),
        migrations.RemoveField("syncrun", "plan"),
        migrations.DeleteModel("SyncPlan"),
        migrations.AddConstraint("syncrun", models.UniqueConstraint(
            fields=["source"], condition=models.Q(status__in=["queued", "running"]),
            name="uniq_active_cmdb_sync_source")),
    ]
