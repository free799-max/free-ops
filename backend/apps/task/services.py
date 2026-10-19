"""目标解析与连接凭证读取。

连接信息中非敏感字段仍从 CMDB 实例字段读取（复用 cicd.services 的解析
链路），认证密钥（password 类字段）不再存 CMDB，统一经密钥管理的资源
关联（SecretBinding）解析，实例绑定优先、模型默认回落。
约定字段见 apps/cmdb/migrations/0017 的公共字段模板与 README：
  主机（vm/physical_machine/cloud_vm）：
    ssh_port(int, 缺省22) / ssh_user / ssh_auth_type(password|key) /
    ssh_addr(仅 cloud_vm，指定登录地址) 读 CMDB；
    ssh_password / ssh_key(私钥) 走密钥管理-资源关联
  集群（k8s_cluster）：
    api_server / tls_skip_verify 读 CMDB；
    kubeconfig(优先) / api_token 走密钥管理-资源关联
密钥命中即解密并写 use 审计。字段/绑定缺失时不静默失败，由调用方把
缺失原因写进任务项错误信息。
"""

import os
import tempfile
from contextlib import contextmanager

from apps.cicd.services import (
    find_instance_by_value,
    resolve_instance,
    resolve_resource_model,
)
from apps.secret.services import find_binding, resolve_bound_secret

MASK = "******"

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
    auth_type, password, key}；实例不存在或凭证缺失时 error 说明原因。
    ssh_password / ssh_key 经密钥管理资源关联解析（source 写入 use 审计）。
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
    user = row.get("ssh_user")
    if not user:
        return None, "缺少字段 ssh_user，请先在 CMDB 补充"
    auth_type = row.get("ssh_auth_type") or (
        "key" if find_binding(model_id=model.id, instance_id=row["id"],
                              usage="ssh_key") else "password")
    target = {
        "value": str(value), "label": label, "addr": addr,
        "port": int(row.get("ssh_port") or 22), "user": str(user),
        "auth_type": auth_type, "password": "", "key": "",
    }
    usage = "ssh_key" if auth_type == "key" else "password"
    try:
        credential = resolve_bound_secret(model.id, row["id"], usage,
                                          source=source)
    except ValueError as e:
        return None, f"{usage} {e}"
    if not credential:
        return None, (f"未配置 {usage} 的资源关联密钥，"
                      "请在密钥管理-资源关联中配置")
    target["key" if auth_type == "key" else "password"] = credential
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
