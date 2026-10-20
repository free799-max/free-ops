"""secret:// 引用解析与资源绑定凭证解析。

字段值为 "secret://<id>" 时取库解密并写 use 审计；否则原样返回
（存量明文继续可用，平滑过渡）。

CMDB 资源的认证密钥不再存实例字段值，统一经 Secret 绑定与凭证模板解析：
resolve_bound_credential 按「实例绑定 > 模型关联模板 > 旧模型默认」取凭证、
解密并返回账号/元数据；resolve_bound_secret 保留只取主值的旧调用方式。
"""

import json
import re

from .constants import SECRET_ENVELOPE_KEY, SECRET_TYPE_SPECS

REF_PREFIX = "secret://"

_REF_RE = re.compile(r"^secret://(\d+)$")


def resolve_secret_ref(raw):
    """纯解析：raw 为合法 secret://<id> 引用时返回密钥 id，否则返回 None。"""
    if not isinstance(raw, str):
        return None
    m = _REF_RE.match(raw.strip())
    return int(m.group(1)) if m else None


def decode_secret_payload(secret_type, plain):
    """把解密后的文本还原成 {字段: 值}。

    历史数据是单个字符串；新数据可能是带版本标记的 JSON 信封。普通 JSON
    内容（custom 类型）不会被误判，因为只认 SECRET_ENVELOPE_KEY 结构。
    """
    spec = SECRET_TYPE_SPECS.get(secret_type) or {}
    primary = spec.get("primary") or "value"
    raw = plain if isinstance(plain, str) else ("" if plain is None else str(plain))
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        data = None
    if (isinstance(data, dict)
            and data.get(SECRET_ENVELOPE_KEY) == 1
            and data.get("type") in SECRET_TYPE_SPECS
            and isinstance(data.get("fields"), dict)):
        fields = {str(k): "" if v is None else str(v)
                  for k, v in data["fields"].items()}
        if primary not in fields and fields:
            fields[primary] = next(iter(fields.values()))
        return fields
    return {primary: raw}


def encode_secret_payload(secret_type, fields):
    """把 {字段: 明文} 编码为待加密文本。

    只有一个主字段时保持裸字符串，兼容历史数据和直接解密读取的脚本；
    多字段时使用带版本标记的 JSON 信封。
    """
    from .crypto import encrypt_str

    spec = SECRET_TYPE_SPECS.get(secret_type) or {}
    allowed = spec.get("secret_fields", ())
    primary = spec.get("primary") or "value"
    clean = {}
    for key, value in (fields or {}).items():
        if key not in allowed:
            continue
        text = "" if value is None else str(value)
        if text:
            clean[str(key)] = text
    if not clean:
        raise ValueError("密钥内容不能为空")
    if len(clean) == 1 and primary in clean:
        return encrypt_str(clean[primary])
    return encrypt_str(json.dumps(
        {SECRET_ENVELOPE_KEY: 1, "type": secret_type, "fields": clean},
        ensure_ascii=False, separators=(",", ":")))


def secret_payload(secret):
    """解密 Secret 并返回 {字段: 明文}（调用方负责权限与审计）。"""
    from .crypto import decrypt_str

    return decode_secret_payload(secret.secret_type,
                                 decrypt_str(secret.value))


def _primary_of(secret_type, fields):
    spec = SECRET_TYPE_SPECS.get(secret_type) or {}
    primary = spec.get("primary") or "value"
    if primary in fields:
        return fields[primary]
    return next(iter(fields.values()), "")


def resolve_value(raw, *, operator=None, source=""):
    """raw 以 secret://<id> 开头时取库解密并写 use 审计，否则原样返回。

    多字段密钥返回其主字段（密码/令牌/私钥/kubeconfig），保证 CICD 等
    只消费单个字符串的链路无需感知结构化存储。
    """
    secret_id = resolve_secret_ref(raw)
    if secret_id is None:
        return raw

    from .models import Secret, SecretAccessLog

    secret = Secret.objects.filter(pk=secret_id).first()
    if secret is None:
        raise ValueError(f"引用的密钥不存在: {REF_PREFIX}{secret_id}")
    fields = secret_payload(secret)
    plain = _primary_of(secret.secret_type, fields)
    SecretAccessLog.objects.create(
        secret=secret, secret_name=secret.name, action="use",
        operator=operator, source=source)
    return plain


def find_template(model_id, usage):
    """查模型关联的凭证模板；一个模型同一用途至多一个模板。"""
    from .models import CredentialTemplateModel

    link = CredentialTemplateModel.objects.filter(
        model_id=model_id, usage=usage).select_related("template").first()
    return link.template if link else None


def find_binding(*, model_id, instance_id, usage):
    """查 SecretBinding：实例绑定优先，落空回落旧模型默认；无绑定返回 None。"""
    from .models import SecretBinding

    qs = SecretBinding.objects.filter(
        model_id=model_id, usage=usage).select_related("secret")
    return (qs.filter(instance_id=instance_id).first()
            or qs.filter(instance__isnull=True).first())


def _resolve_secret(secret, *, model_id=None, instance_id=None, usage=None,
                    operator=None, source="", inherit=False):
    from .models import SecretAccessLog

    fields = secret_payload(secret)
    SecretAccessLog.objects.create(
        secret=secret, secret_name=secret.name, action="use",
        operator=operator, source=source,
        detail="模型默认" if inherit else "")
    return {
        "binding": None,
        "template": None,
        "secret": secret,
        "fields": fields,
        "primary": _primary_of(secret.secret_type, fields),
        "username": secret.username or "",
        "metadata": secret.metadata or {},
        "source": "default" if inherit else "instance",
    }


def resolve_bound_credential(model_id, instance_id, usage, *, operator=None,
                             source=""):
    """解析资源可用的凭证：实例绑定 > 模型关联模板 > 旧模型默认。

    返回账号、元数据与解密后的字段字典；命中即写 use 审计；无凭证返回 None。
    模板是独立保存的凭证内容，进入结果时带 source="template" 与模板对象。
    """
    from .models import SecretBinding

    if instance_id:
        binding = SecretBinding.objects.filter(
            model_id=model_id, instance_id=instance_id, usage=usage) \
            .select_related("secret").first()
        if binding is not None and binding.secret is not None:
            return _resolve_secret(binding.secret, model_id=model_id,
                                   instance_id=instance_id, usage=usage,
                                   operator=operator, source=source)

    template = find_template(model_id, usage)
    if template is not None:
        from .models import SecretAccessLog

        fields = secret_payload(template)
        SecretAccessLog.objects.create(
            secret=None, secret_name=template.name, action="use",
            operator=operator, source=source,
            detail=f"凭证模板 #{template.id}（{template.get_usage_display()}）")
        return {
            "binding": None,
            "template": template,
            "secret": None,
            "fields": fields,
            "primary": _primary_of(template.secret_type, fields),
            "username": template.username or "",
            "metadata": template.metadata or {},
            "source": "template",
        }

    legacy = SecretBinding.objects.filter(
        model_id=model_id, instance__isnull=True, usage=usage) \
        .select_related("secret").first()
    if legacy is not None and legacy.secret is not None:
        return _resolve_secret(legacy.secret, model_id=model_id,
                               instance_id=instance_id, usage=usage,
                               operator=operator, source=source,
                               inherit=True)
    return None


def resolve_bound_secret(model_id, instance_id, usage, *, operator=None,
                         source=""):
    """解析资源绑定的密钥主值：实例绑定优先，落空回落模型默认。

    命中即解密并写 use 审计；无绑定返回 None；解密失败抛 ValueError。
    """
    credential = resolve_bound_credential(
        model_id, instance_id, usage, operator=operator, source=source)
    return credential["primary"] if credential else None
