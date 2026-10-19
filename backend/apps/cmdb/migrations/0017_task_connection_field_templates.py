# 任务中心连接信息公共字段模板（ssh 凭证 / k8s 集群凭证）

from django.db import migrations


def seed_connection_field_templates(apps, schema_editor):
    """补充任务中心读取连接凭证所需的公共字段模板（只加模板行）。"""
    FieldTemplate = apps.get_model("cmdb", "FieldTemplate")
    templates = [
        dict(code="ssh_port", name="SSH 端口", field_type="int", default=22,
             description="任务中心 SSH 登录端口，缺省 22", order=20),
        dict(code="ssh_user", name="SSH 用户", field_type="char",
             description="任务中心 SSH 登录用户", order=21),
        dict(code="ssh_auth_type", name="SSH 认证方式", field_type="enum",
             options=[{"label": "密码", "value": "password"},
                      {"label": "私钥", "value": "key"}],
             description="缺省：有 ssh_key 用私钥，否则密码", order=22),
        dict(code="ssh_password", name="SSH 密码", field_type="password",
             description="密码方式登录凭证", order=23),
        dict(code="ssh_key", name="SSH 私钥", field_type="password",
             description="私钥方式登录凭证（完整私钥内容）", order=24),
        dict(code="ssh_addr", name="SSH 地址", field_type="char",
             description="云主机指定登录地址；缺省取 private_ip 回退 public_ip",
             order=25),
        dict(code="kubeconfig", name="Kubeconfig", field_type="password",
             description="完整 kubeconfig 内容，集群凭证优先使用", order=26),
        dict(code="api_token", name="API Token", field_type="password",
             description="与 api_server 配合的集群访问令牌", order=27),
        dict(code="tls_skip_verify", name="跳过 TLS 校验", field_type="bool",
             description="集群 API 证书不校验（测试环境）", order=28),
    ]
    for t in templates:
        FieldTemplate.objects.get_or_create(code=t["code"], defaults=t)


class Migration(migrations.Migration):

    dependencies = [
        ('cmdb', '0016_instancechange'),
    ]

    operations = [
        migrations.RunPython(seed_connection_field_templates,
                             migrations.RunPython.noop),
    ]
