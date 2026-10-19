"""SecretResource 收敛为模型级：按 model 去重（保留最早 created_at/
created_by 的行），删除 instance FK，model 加唯一约束。
"""

from django.db import migrations, models


def dedupe_to_model_level(apps, schema_editor):
    SecretResource = apps.get_model("secret", "SecretResource")

    keep, drop = [], []
    seen = set()
    for r in SecretResource.objects.order_by("created_at", "id"):
        if r.model_id in seen:
            drop.append(r.id)
        else:
            seen.add(r.model_id)
            keep.append(r.id)
    if drop:
        SecretResource.objects.filter(id__in=drop).delete()
    print(f"\n接入记录收敛：保留 {len(keep)} 条模型级记录，删除重复 {len(drop)} 条")


class Migration(migrations.Migration):

    dependencies = [
        ("secret", "0004_secretresource_usage"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="secretresource",
            name="uniq_secret_resource",
        ),
        migrations.RunPython(dedupe_to_model_level, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="secretresource",
            name="instance",
        ),
        migrations.AddConstraint(
            model_name="secretresource",
            constraint=models.UniqueConstraint(fields=("model",),
                                               name="uniq_secret_resource"),
        ),
    ]
