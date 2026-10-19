"""数据迁移：把 CMDB 实例上 password 类字段的存量值/secret:// 引用转为
SecretBinding 绑定，随后删除对应 InstanceValue 行（CMDB 不再保存凭证值）。

- secret://N 且密钥存在 → 直接建实例级绑定；
- 明文 → 自动建 Secret（名称 <实例显示名>-<field_code>，类型按 field_code
  映射，created_by=null）+ 实例级绑定；
- 目标绑定已存在或引用的密钥不存在 → 跳过转换，值行仍删除。
"""

from django.db import migrations
from django.db.models import Q

# 已知凭证字段 code → Secret.secret_type，其余一律 password
SECRET_TYPE_BY_CODE = {
    "ssh_key": "ssh_key",
    "kubeconfig": "kubeconfig",
    "api_token": "api_token",
}
CREDENTIAL_CODES = tuple(SECRET_TYPE_BY_CODE)


def migrate_credential_values(apps, schema_editor):
    from apps.secret.crypto import encrypt_str
    from apps.secret.services import resolve_secret_ref

    ModelField = apps.get_model("cmdb", "ModelField")
    InstanceValue = apps.get_model("cmdb", "InstanceValue")
    Secret = apps.get_model("secret", "Secret")
    SecretBinding = apps.get_model("secret", "SecretBinding")

    fields = ModelField.objects.filter(
        Q(field_type="password") | Q(code__in=CREDENTIAL_CODES))
    # 候选字段类型（password/char/text/url 等）值都落在 value_char 列
    rows = list(
        InstanceValue.objects.filter(field__in=fields)
        .exclude(value_char__in=(None, ""))
        .select_related("field", "instance", "instance__model"))
    if not rows:
        print("\n凭证值迁移：无存量数据")
        return

    secrets = {s.id: s for s in Secret.objects.all()}
    existing = set(SecretBinding.objects.filter(instance__isnull=False)
                   .values_list("model_id", "instance_id", "field_id"))
    converted, skipped = 0, 0
    for v in rows:
        field = v.field
        raw = v.value_char
        if raw in (None, ""):
            continue
        key = (field.model_id, v.instance_id, field.id)
        if key in existing:
            skipped += 1
            continue
        secret = None
        ref_id = resolve_secret_ref(raw)
        if ref_id is not None:
            secret = secrets.get(ref_id)
            if secret is None:
                skipped += 1
                continue
        else:
            # 历史模型无 display_name 属性，取 name 字段值作密钥名前缀
            display = (InstanceValue.objects.filter(
                instance_id=v.instance_id, field__code="name")
                .values_list("value_char", flat=True).first()
                or f"实例{v.instance_id}")
            name = f"{display}-{field.code}"[:64]
            secret = Secret.objects.create(
                name=name,
                secret_type=SECRET_TYPE_BY_CODE.get(field.code, "password"),
                value=encrypt_str(str(raw)),
                description="由 CMDB 实例字段值自动迁移",
                created_by=None)
            secrets[secret.id] = secret
        SecretBinding.objects.create(
            secret=secret, model_id=field.model_id, instance_id=v.instance_id,
            field=field, remark="由 CMDB 实例字段值自动迁移")
        existing.add(key)
        converted += 1

    deleted, _ = InstanceValue.objects.filter(field__in=fields).delete()
    print(f"\n凭证值迁移：转换 {converted} 条，跳过 {skipped} 条，"
          f"删除 InstanceValue {deleted} 行")


class Migration(migrations.Migration):

    dependencies = [
        ("secret", "0002_alter_secretaccesslog_action_secretbinding"),
    ]

    operations = [
        migrations.RunPython(migrate_credential_values,
                             migrations.RunPython.noop),
    ]
