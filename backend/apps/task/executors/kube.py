"""容器目标执行器：kubernetes SDK 直连集群。

kind → API 映射只覆盖平台资源模板可产出的 6 种资源；
namespace 从文档 metadata.namespace 取，缺省 default。
Secret 的 data 值在落库的 actual/diff 中打码（回写写库用真值）。
"""

import yaml
from kubernetes import client
from kubernetes.client.exceptions import ApiException

from ..services import MASK, kube_api_client, resolve_kube_credential
from .base import finish_item, prepare_items, start_item
from .diffutil import unified_diff

# kind -> (api 类, 资源函数名)
KIND_API = {
    "deployment": (client.AppsV1Api, "deployment"),
    "statefulset": (client.AppsV1Api, "stateful_set"),
    "service": (client.CoreV1Api, "service"),
    "configmap": (client.CoreV1Api, "config_map"),
    "secret": (client.CoreV1Api, "secret"),
    "ingress": (client.NetworkingV1Api, "ingress"),
}

# 规范化时剥离的 metadata 托管字段
MANAGED_METADATA_KEYS = (
    "uid", "resourceVersion", "creationTimestamp", "generation",
    "managedFields", "deletionTimestamp", "deletionGracePeriodSeconds",
    "ownerReferences", "finalizers", "selfLink",
)
MANAGED_ANNOTATION_KEYS = (
    "kubectl.kubernetes.io/last-applied-configuration",
    "deployment.kubernetes.io/revision",
)


def normalize_manifest(obj, mask_secret=False):
    """规范化集群对象为稳定 dict：剥 status 与 metadata 托管字段。

    mask_secret=True 时 Secret 的 data 值打码（保留键名），用于落库展示。
    """
    kind = obj.get("kind")
    normalized = {
        "apiVersion": obj.get("apiVersion"),
        "kind": kind,
        "metadata": obj.get("metadata") or {},
        "spec": obj.get("spec"),
    }
    for key in ("data", "stringData", "binaryData", "type",
                "immutable", "rules", "subsets"):
        if key in obj:
            normalized[key] = obj[key]
    meta = normalized["metadata"]
    for key in MANAGED_METADATA_KEYS:
        meta.pop(key, None)
    annotations = meta.get("annotations")
    if isinstance(annotations, dict):
        for key in MANAGED_ANNOTATION_KEYS:
            annotations.pop(key, None)
        if not annotations:
            meta.pop("annotations", None)
    if mask_secret and kind == "Secret":
        data = normalized.get("data")
        if isinstance(data, dict):
            normalized["data"] = {k: MASK for k in data}
    return {k: v for k, v in normalized.items() if v is not None}


def dump_yaml(obj):
    return yaml.dump(obj, allow_unicode=True, sort_keys=False)


def doc_namespace(doc_obj):
    return ((doc_obj.get("metadata") or {}).get("namespace") or "default")


def read_live(api_client, kind, name, namespace):
    """读取集群 live 对象并转为 dict；不存在返回 None。"""
    api_cls, resource = KIND_API[kind.lower()]
    api = api_cls(api_client)
    try:
        obj = getattr(api, f"read_namespaced_{resource}")(
            name=name, namespace=namespace)
    except ApiException as e:
        if e.status == 404:
            return None
        raise
    return api_client.sanitize_for_serialization(obj)


def run(task):
    cluster_value = task.deploy_config.kube_cluster
    conf, error = resolve_kube_credential(cluster_value,
                                          source=f"task:{task.id}")
    if error:
        task.message = error
        task.save(update_fields=["message"])
        return
    items = prepare_items(task)
    with kube_api_client(conf) as api_client:
        for item in items:
            kind, name = item.target.split("/", 1)
            start_item(item)
            try:
                if task.task_type == "service_init":
                    _init_doc(task, item, api_client, kind, name)
                else:
                    _read_doc(task, item, api_client, kind, name)
            except ApiException as e:
                finish_item(item, "failed",
                            message=f"K8s API 错误 {e.status}：{e.reason}")
            except Exception as e:  # noqa: BLE001 单项失败不影响其余目标
                finish_item(item, "failed", message=str(e))


def _find_doc(task, kind, name):
    """任务目标快照与平台 manifest_docs 中同 kind+name 的文档。"""
    for doc in task.deploy_config.manifest_docs or []:
        if doc.get("kind") == kind and doc.get("name") == name:
            return doc
    return None


def _read_doc(task, item, api_client, kind, name):
    """比对/回写共用：读取 live 对象，规范化后与平台配置比对或回写。"""
    namespace = "default"
    for d in task.params.get("docs") or []:
        if d.get("kind") == kind and d.get("name") == name:
            namespace = d.get("namespace") or "default"
    live = read_live(api_client, kind, name, namespace)
    if live is None:
        finish_item(item, "failed", message="集群中不存在")
        return
    masked = dump_yaml(normalize_manifest(live, mask_secret=True))
    if task.task_type == "config_compare":
        doc = _find_doc(task, kind, name)
        expected = doc.get("yaml", "") if doc else ""
        diff = unified_diff(expected, masked)
        finish_item(item, "success", expected=expected, actual=masked,
                    diff=diff, changed=bool(diff),
                    log=f"已读取 {namespace} 中的 {item.target}")
        return
    # 配置回写：线上值覆盖平台；expected 存被覆盖前的旧值
    doc = _find_doc(task, kind, name)
    old_yaml = doc.get("yaml", "") if doc else ""
    real = dump_yaml(normalize_manifest(live))
    finish_item(item, "success", expected=old_yaml, actual=real,
                diff=unified_diff(old_yaml, masked), changed=real != old_yaml,
                log=f"已读取 {namespace} 中的 {item.target}，回写平台配置")


def _init_doc(task, item, api_client, kind, name):
    """服务初始化：把平台文档下发到集群（不存在 create，已存在 replace）。"""
    doc = _find_doc(task, kind, name)
    if doc is None:
        finish_item(item, "failed",
                    message="平台发布配置中不存在该资源文档")
        return
    try:
        body = yaml.safe_load(doc.get("yaml") or "")
    except yaml.YAMLError as e:
        finish_item(item, "failed", message=f"资源清单 YAML 解析失败：{e}")
        return
    if not isinstance(body, dict):
        finish_item(item, "failed", message="资源清单 YAML 内容为空")
        return
    namespace = doc_namespace(body)
    api_cls, resource = KIND_API[kind.lower()]
    api = api_cls(api_client)
    read_func = getattr(api, f"read_namespaced_{resource}")
    try:
        old = read_func(name=name, namespace=namespace)
        exists = True
    except ApiException as e:
        if e.status != 404:
            raise
        old, exists = None, False
    if exists:
        # replace 要求携带当前 resourceVersion（乐观并发校验）
        body.setdefault("metadata", {})["resourceVersion"] = \
            old.metadata.resource_version
        getattr(api, f"replace_namespaced_{resource}")(
            name=name, namespace=namespace, body=body)
        old_dict = api_client.sanitize_for_serialization(old)
        old_yaml = dump_yaml(normalize_manifest(old_dict,
                                                  mask_secret=True))
        new_yaml = dump_yaml(normalize_manifest(body, mask_secret=True))
        diff = unified_diff(old_yaml, new_yaml)
        # 是否变更按未打码内容判定（Secret 打码后 diff 可能为空）
        changed = normalize_manifest(old_dict) != normalize_manifest(body)
        finish_item(item, "success", expected=doc.get("yaml", ""),
                    actual=new_yaml, diff=diff, changed=changed,
                    log=f"已替换 {namespace} 中的 {item.target}")
    else:
        getattr(api, f"create_namespaced_{resource}")(
            namespace=namespace, body=body)
        finish_item(item, "success", expected=doc.get("yaml", ""),
                    changed=True,
                    log=f"已在 {namespace} 中创建 {item.target}")
