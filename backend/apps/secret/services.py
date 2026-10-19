"""secret:// 引用解析与资源绑定凭证解析。

字段值为 "secret://<id>" 时取库解密并写 use 审计；否则原样返回
（存量明文继续可用，平滑过渡）。

CMDB 资源的认证密钥不再存实例字段值，统一经 SecretBinding 解析：
resolve_bound_secret 按「实例绑定 > 模型默认」取密钥并解密。
"""

import re

REF_PREFIX = "secret://"

_REF_RE = re.compile(r"^secret://(\d+)$")


def resolve_secret_ref(raw):
    """纯解析：raw 为合法 secret://<id> 引用时返回密钥 id，否则返回 None。"""
    if not isinstance(raw, str):
        return None
    m = _REF_RE.match(raw.strip())
    return int(m.group(1)) if m else None


def resolve_value(raw, *, operator=None, source=""):
    """raw 以 secret://<id> 开头时取库解密并写 use 审计，否则原样返回。

    密钥不存在/解密失败抛 ValueError（调用方转为任务项错误信息）。
    """
    secret_id = resolve_secret_ref(raw)
    if secret_id is None:
        return raw

    from .crypto import decrypt_str
    from .models import Secret, SecretAccessLog

    secret = Secret.objects.filter(pk=secret_id).first()
    if secret is None:
        raise ValueError(f"引用的密钥不存在: {REF_PREFIX}{secret_id}")
    plain = decrypt_str(secret.value)
    SecretAccessLog.objects.create(
        secret=secret, secret_name=secret.name, action="use",
        operator=operator, source=source)
    return plain


def find_binding(*, model_id, instance_id, usage):
    """查 SecretBinding：实例绑定优先，落空回落模型默认；无绑定返回 None。"""
    from .models import SecretBinding

    qs = SecretBinding.objects.filter(
        model_id=model_id, usage=usage).select_related("secret")
    return (qs.filter(instance_id=instance_id).first()
            or qs.filter(instance__isnull=True).first())


def resolve_bound_secret(model_id, instance_id, usage, *, operator=None,
                         source=""):
    """解析资源绑定的密钥明文：实例绑定优先，落空回落模型默认。

    命中即解密并写 use 审计；无绑定返回 None；解密失败抛 ValueError。
    """
    binding = find_binding(model_id=model_id, instance_id=instance_id,
                           usage=usage)
    if binding is None:
        return None

    from .crypto import decrypt_str
    from .models import SecretAccessLog

    secret = binding.secret
    plain = decrypt_str(secret.value)
    SecretAccessLog.objects.create(
        secret=secret, secret_name=secret.name, action="use",
        operator=operator, source=source)
    return plain
