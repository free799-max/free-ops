"""secret:// 引用解析与资源绑定凭证解析。

字段值为 "secret://<id>" 时取库解密并写 use 审计；否则原样返回
（存量明文继续可用，平滑过渡）。

CMDB 资源的认证密钥不再存实例字段值，统一经 Secret 绑定与凭证模板解析：
resolve_bound_credential 按「实例绑定 > 模型关联模板 > 旧模型默认」取凭证、
解密并返回账号/元数据；resolve_bound_secret 保留只取主值的旧调用方式。
"""

import json
import os
import re
import tempfile
from contextlib import contextmanager

from apps.cicd.services import (
    find_instance_by_value,
    resolve_instance,
    resolve_resource_model,
)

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


# ---------------------------------------------------------------------------
# 目标主机 / 集群连接凭证解析（任务模块下线后保留）
# ---------------------------------------------------------------------------

# 主机模型取登录地址的字段优先级：cloud_vm 可被 ssh_addr 指定，
# 缺省依次取 private_ip / public_ip；其余主机模型取 ip
HOST_ADDR_FIELDS = {
    "vm": ("ip",),
    "physical_machine": ("ip",),
    "cloud_vm": ("ssh_addr", "private_ip", "public_ip"),
}


def resolve_host_credential(resource, value, *, source=""):
    """解析一台主机的连接信息。

    返回 (target, error)：target 为 {value, label, addr, port, user,
    auth_type, password, key, passphrase}；实例不存在或凭证缺失时 error
    说明原因。ssh_password / ssh_key 经密钥管理资源关联解析（source 写入
    use 审计）。

    账号与端口优先取凭证自身的 username / metadata.port，未填写时才回落到
    CMDB 的 ssh_user / ssh_port。这样同一台机器可绑定不同账号的凭证，
    也避免「密码改了但 CMDB 里的用户名还是旧的」这类错配。
    """
    model, value_field, name_field = resolve_resource_model(resource)
    if model is None or value_field is None:
        return None, (f"资源类型 {resource} 未配置 CMDB 映射且无可兜底模型，"
                      "请先在资源映射页配置")
    instance_id = find_instance_by_value(model, value_field, value)
    if instance_id is None:
        return None, f"CMDB 中不存在标识值为 {value} 的 {model.name} 实例"
    row = resolve_instance(instance_id)
    if row is None:
        return None, f"CMDB 实例 {instance_id} 不存在"

    label = str(row.get("display_name") or value)
    addr = None
    for code in HOST_ADDR_FIELDS.get(resource, ("ip",)):
        if row.get(code):
            addr = str(row[code])
            break
    if not addr:
        fields = "/".join(HOST_ADDR_FIELDS.get(resource, ("ip",)))
        return None, f"缺少登录地址（{fields} 均为空），请先在 CMDB 补充"
    auth_type = row.get("ssh_auth_type") or (
        "key" if (find_binding(model_id=model.id, instance_id=row["id"],
                               usage="ssh_key")
                  or find_template(model.id, "ssh_key")) else "password")
    usage = "ssh_key" if auth_type == "key" else "password"
    try:
        credential = resolve_bound_credential(
            model.id, row["id"], usage, source=source)
    except ValueError as e:
        return None, f"{usage} {e}"
    if not credential:
        return None, (f"未配置 {usage} 的资源关联密钥，"
                      "请在密钥管理-资源关联中配置")
    metadata = credential.get("metadata") or {}
    fields = credential.get("fields") or {}
    user = str(credential.get("username") or row.get("ssh_user") or "").strip()
    if not user:
        return None, "缺少登录账号：请在绑定凭证中填写账号，或先在 CMDB 补充 ssh_user"
    try:
        port = int(metadata.get("port") or row.get("ssh_port") or 22)
    except (TypeError, ValueError):
        return None, "登录端口格式非法，请检查凭证或 CMDB 的 ssh_port"
    if not 1 <= port <= 65535:
        return None, "登录端口须为 1-65535"
    target = {
        "value": str(value), "label": label, "addr": addr,
        "port": port, "user": user,
        "auth_type": auth_type, "password": "", "key": "", "passphrase": "",
        "become": str(metadata.get("become") or ""),
        "become_user": str(metadata.get("become_user") or ""),
    }
    if auth_type == "key":
        key = fields.get("private_key") or credential.get("primary") or ""
        if not key:
            return None, "绑定的密钥没有可用的 SSH 私钥内容"
        target["key"] = key
        target["passphrase"] = fields.get("passphrase") or ""
    else:
        password = fields.get("password") or credential.get("primary") or ""
        if not password:
            return None, "绑定的密钥没有可用的登录密码"
        target["password"] = password
    return target, None


def resolve_kube_credential(cluster_value, *, source=""):
    """解析集群连接配置。

    返回 (conf, error)：conf 为 {name, kubeconfig, api_server, api_token,
    tls_skip_verify}；kubeconfig 优先，其次 api_token + api_server。
    kubeconfig / api_token 经密钥管理资源关联解析（source 写入 use 审计）。
    """
    model, value_field, name_field = resolve_resource_model("k8s_cluster")
    if model is None or value_field is None:
        return None, ("资源类型 k8s_cluster 未配置 CMDB 映射且无可兜底模型，"
                      "请先在资源映射页配置")
    instance_id = find_instance_by_value(model, value_field, cluster_value)
    if instance_id is None:
        return None, f"CMDB 中不存在标识值为 {cluster_value} 的集群实例"
    row = resolve_instance(instance_id)
    if row is None:
        return None, f"CMDB 实例 {instance_id} 不存在"

    try:
        kubeconfig = resolve_bound_secret(model.id, row["id"], "kubeconfig",
                                          source=source) or ""
        api_token = resolve_bound_secret(model.id, row["id"], "api_token",
                                         source=source) or ""
    except ValueError as e:
        return None, str(e)
    conf = {
        "name": str(row.get("display_name") or cluster_value),
        "kubeconfig": kubeconfig,
        "api_server": str(row.get("api_server") or ""),
        "api_token": api_token,
        "tls_skip_verify": bool(row.get("tls_skip_verify")),
    }
    if conf["kubeconfig"]:
        return conf, None
    if conf["api_server"] and conf["api_token"]:
        return conf, None
    return None, "缺少集群凭证：请在密钥管理-资源关联中配置 kubeconfig，" \
                 "或配置 api_token 并在 CMDB 补充 api_server"


@contextmanager
def kube_api_client(conf):
    """按集群连接配置构建 ApiClient 上下文（退出时清理临时文件）。

    kubeconfig 写 0600 临时文件后 load_kube_config；
    token 方式构造 Configuration（host + bearer token）。
    """
    from kubernetes import client, config

    if conf.get("kubeconfig"):
        fd, path = tempfile.mkstemp(prefix="kubeconfig-", suffix=".yaml")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(conf["kubeconfig"])
            configuration = client.Configuration()
            config.load_kube_config(
                config_file=path, client_configuration=configuration)
            if conf.get("tls_skip_verify"):
                configuration.verify_ssl = False
            yield client.ApiClient(configuration)
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        return

    configuration = client.Configuration(host=conf["api_server"])
    configuration.api_key = {"authorization": "Bearer " + conf["api_token"]}
    if conf.get("tls_skip_verify"):
        configuration.verify_ssl = False
    yield client.ApiClient(configuration)
