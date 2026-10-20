from django.db import migrations, models


class Migration(migrations.Migration):
    """密钥结构化：补充账号/元数据，并扩展凭证类型。

    value 仍是唯一加密字段；多字段类型使用带版本标记的 JSON 信封，
    单字段类型保持裸密文，历史数据无需迁移。
    """

    dependencies = [
        ("secret", "0005_secretresource_model_level"),
    ]

    operations = [
        migrations.AddField(
            model_name="secret",
            name="username",
            field=models.CharField(blank=True, default="", max_length=128,
                                   verbose_name="账号"),
        ),
        migrations.AddField(
            model_name="secret",
            name="metadata",
            field=models.JSONField(blank=True, default=dict,
                                   verbose_name="元数据"),
        ),
        migrations.AlterField(
            model_name="secret",
            name="secret_type",
            field=models.CharField(
                choices=[
                    ("password", "通用密码"),
                    ("account_password", "主机账号"),
                    ("ssh_key", "SSH 私钥"),
                    ("api_token", "API 令牌"),
                    ("access_key", "云访问密钥"),
                    ("kubeconfig", "Kubeconfig"),
                    ("tls_cert", "TLS 证书"),
                    ("custom", "自定义"),
                ],
                default="password", max_length=24, verbose_name="类型"),
        ),
    ]
