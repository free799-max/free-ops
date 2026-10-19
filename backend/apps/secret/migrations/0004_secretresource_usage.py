"""凭证用途与 CMDB 字段解耦：SecretBinding.field FK → usage 枚举；
新增 SecretResource（实例接入密钥管理的记录）。

旧绑定按 field.code 映射 usage（ssh_password→password、ssh_key→ssh_key、
kubeconfig/api_token 同名，其余→password）；旧绑定涉及的实例自动补
SecretResource 接入记录；同 (model, instance, usage) 的重复行保留最新。
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

USAGE_BY_FIELD_CODE = {
    "ssh_password": "password",
    "ssh_key": "ssh_key",
    "kubeconfig": "kubeconfig",
    "api_token": "api_token",
}


def forwards(apps, schema_editor):
    SecretBinding = apps.get_model("secret", "SecretBinding")
    SecretResource = apps.get_model("secret", "SecretResource")

    bindings = list(SecretBinding.objects.select_related("field"))
    for b in bindings:
        b.usage = USAGE_BY_FIELD_CODE.get(b.field.code, "password")
    if bindings:
        SecretBinding.objects.bulk_update(bindings, ["usage"])

    pairs = {(b.model_id, b.instance_id) for b in bindings
             if b.instance_id is not None}
    SecretResource.objects.bulk_create(
        [SecretResource(model_id=m, instance_id=i) for m, i in pairs],
        ignore_conflicts=True)

    # 同键重复保留最新（id 最大），其余删除
    seen = set()
    duplicates = []
    for b in SecretBinding.objects.order_by("-id"):
        key = (b.model_id, b.instance_id, b.usage)
        if key in seen:
            duplicates.append(b.id)
        else:
            seen.add(key)
    if duplicates:
        SecretBinding.objects.filter(id__in=duplicates).delete()

    print(f"\n绑定解耦迁移：更新 usage {len(bindings)} 条，"
          f"补接入记录 {len(pairs)} 条，合并重复 {len(duplicates)} 条")


class Migration(migrations.Migration):

    dependencies = [
        ("cmdb", "0017_task_connection_field_templates"),
        ("secret", "0003_migrate_credential_values"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SecretResource",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True,
                                           serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True,
                                                    verbose_name="接入时间")),
                ("created_by", models.ForeignKey(
                    blank=True, null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name="secret_resources",
                    to=settings.AUTH_USER_MODEL, verbose_name="接入人")),
                ("instance", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="secret_resources", to="cmdb.assetinstance",
                    verbose_name="资源实例")),
                ("model", models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name="secret_resources", to="cmdb.assetmodel",
                    verbose_name="资源模型")),
            ],
            options={
                "ordering": ["-id"],
                "constraints": [models.UniqueConstraint(
                    fields=("model", "instance"), name="uniq_secret_resource")],
            },
        ),
        migrations.RemoveConstraint(
            model_name="secretbinding",
            name="uniq_binding_instance_field",
        ),
        migrations.RemoveConstraint(
            model_name="secretbinding",
            name="uniq_binding_model_default",
        ),
        migrations.AddField(
            model_name="secretbinding",
            name="usage",
            field=models.CharField(
                choices=[("password", "登录密码"), ("ssh_key", "SSH 私钥"),
                         ("api_token", "API 令牌"),
                         ("kubeconfig", "Kubeconfig")],
                default="password", max_length=16, verbose_name="凭证用途"),
        ),
        migrations.RunPython(forwards, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="secretbinding",
            name="field",
        ),
        migrations.AddConstraint(
            model_name="secretbinding",
            constraint=models.UniqueConstraint(
                fields=("model", "instance", "usage"),
                name="uniq_binding_instance_usage"),
        ),
        migrations.AddConstraint(
            model_name="secretbinding",
            constraint=models.UniqueConstraint(
                condition=models.Q(("instance", None)),
                fields=("model", "usage"), name="uniq_binding_model_default"),
        ),
    ]
