"""旧版 kube_config / AppDeployConfig 结构 → 新资源清单结构的翻译函数。

migration 0027 与测试共用：保持为无副作用的纯函数。
"""

import yaml

from .default_manifests import (
    DEFAULT_MANIFESTS,
    POD_RESOURCES_BLOCK,
    RESOURCE_KIND_ORDER,
)

# 旧版 kube_config 资源键 → resources.<kind>
LEGACY_RESOURCE_KEYS = {
    "deployment": "deployment",
    "service_yaml": "service",
    "ingress": "ingress",
}
# 历史残留键：直接删除
LEGACY_LEFT_KEYS = ("mirror_name", "entrypoint", "kube_namespace",
                    "build_script")

# 默认 deployment 模板中主容器 resources 块，迁移时替换为旧 container
# dict 的内容（command/args/resources/探针等覆盖主容器）
_CONTAINER_RESOURCES_BLOCK = POD_RESOURCES_BLOCK.rstrip("\n")


def _truthy(value):
    """旧 <key>_enabled 值的真假判定（兼容字符串假值）。"""
    if isinstance(value, str):
        return value.strip().lower() not in ("", "false", "0", "no", "off")
    return bool(value)


def _to_template_text(value):
    """旧资源键值 → 模板文本：dict/list 用 yaml.safe_dump 成文本。"""
    if isinstance(value, (dict, list)):
        return yaml.safe_dump(value, allow_unicode=True,
                              default_flow_style=False, sort_keys=False)
    return value


def build_deployment_template(container_cfg):
    """旧 container dict → 完整 deployment 自定义模板。

    以内置默认 deployment 模板为底，主容器的 resources 行替换为旧
    container dict（command/args/resources/探针等）dump 出的 YAML
    片段（缩进到主容器键层级）。
    """
    text = yaml.safe_dump(dict(container_cfg), allow_unicode=True,
                          default_flow_style=False, sort_keys=False)
    indented = "\n".join(
        ("          " + line) if line.strip() else line
        for line in text.rstrip("\n").splitlines())
    return DEFAULT_MANIFESTS["deployment"].replace(
        _CONTAINER_RESOURCES_BLOCK, indented)


def translate_kube_config(config):
    """旧版 kube_config → 新结构（resources + containers）。

    - deployment/service_yaml/ingress：文本原样搬进
      resources.<kind>.template，dict/list 先 dump 成文本；enabled 取
      旧 <key>_enabled（无则 true）；
    - container dict 非空：生成完整 deployment 自定义模板（默认模板 +
      container 内容覆盖主容器），优先级高于旧 deployment 键；
    - 删除旧资源键、<key>_enabled 与历史残留键；
    - 补齐 resources 缺省种类（enabled=false，template 空=用默认模板）
      与 containers: []。
    """
    config = dict(config or {})
    resources = config.pop("resources", None) or {}
    containers = config.pop("containers", None) or []
    container_cfg = config.pop("container", None)
    for old_key, kind in LEGACY_RESOURCE_KEYS.items():
        enabled = config.pop(old_key + "_enabled", None)
        value = config.pop(old_key, None)
        if value in (None, "", {}, []):
            continue
        entry = resources.setdefault(kind, {})
        entry["template"] = _to_template_text(value)
        entry["enabled"] = True if enabled is None else _truthy(enabled)
    if container_cfg:
        entry = resources.setdefault("deployment", {})
        entry["template"] = build_deployment_template(container_cfg)
        entry["enabled"] = True
    for key in LEGACY_LEFT_KEYS:
        config.pop(key, None)
    for kind in RESOURCE_KIND_ORDER:
        entry = resources.setdefault(kind, {})
        entry.setdefault("enabled", False)
        entry.setdefault("template", "")
    config["resources"] = resources
    config["containers"] = containers
    return config


def deploy_config_to_manifest(container, deployment, service_yaml,
                              ingress):
    """旧 AppDeployConfig 的 4 个 JSON 字段 → multi-doc YAML 文本。

    按 deployment（并入 container）→ service → ingress 顺序 dump，
    非空字段各产出一个 doc，带 "# --- migrated" 头；全空返回 ""。
    """
    deploy_doc = dict(deployment or {})
    if container:
        deploy_doc["container"] = container
    docs = [doc for doc in (deploy_doc, service_yaml, ingress) if doc]
    if not docs:
        return ""
    body = "---\n".join(
        yaml.safe_dump(doc, allow_unicode=True, default_flow_style=False,
                       sort_keys=False)
        for doc in docs)
    return "# --- migrated\n" + body
