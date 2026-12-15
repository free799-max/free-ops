"""流水线执行上下文解析：参数收集 → CMDB 实例解析 → 脚本占位符渲染。

占位符语法（与前端约定一致）：
  ${VAR}          普通参数 / 内置变量，直接替换为字符串
  ${VAR.field}    cmdb 类型参数，点取 CMDB 实例的字段值（field 为模型字段编码）
未命中的占位符原样保留，便于节点脚本里使用 shell 自身的变量时不冲突
（shell 的 ${VAR} 若与流水线参数同名会被替换，命名时请避开）。

应用模板（AppTemplate）的配置值在 ${VAR} 占位符之上还支持 Jinja 模板
语法（借鉴 Helm 的模板组合思想）：
  {{ VAR }} / {% if %} / {% for %}   条件、循环等模板逻辑
  {{ value | to_yaml / nindent(8) / quote }}  Helm 风格的 YAML 辅助过滤器
  {{ container("名称") }}            引用容器模板（AppContainerTemplate）
kube_config 另含 resources（6 种 K8s 资源的 {enabled, template} 开关组合，
模板留空用内置默认模板）与 containers（附加容器模板名列表），由
render_kube_manifest 渲染成 multi-doc YAML 资源清单。
渲染顺序：先 Jinja（决定结构），再 ${VAR}（填值，整体引用时保留类型）。
"""

import json
import re

import yaml

from apps.cmdb.models import AssetInstance
from apps.cmdb.serializers import read_instance_values

VAR_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)?)\}")
EXACT_PLACEHOLDER_RE = re.compile(
    r"^\$\{([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z0-9_]+)?)\}$")

VARIABLE_TYPES = {"string", "text", "number", "bool", "choice", "secret", "cmdb"}


def validate_variables(variables):
    """流水线参数定义校验，返回错误信息列表（空列表为合法）。"""
    if not isinstance(variables, list):
        return ["variables 应为数组"]
    errors = []
    names = set()
    for i, var in enumerate(variables):
        if not isinstance(var, dict):
            errors.append(f"第 {i + 1} 个参数应为对象")
            continue
        name = var.get("name") or ""
        if not VAR_NAME_RE.match(name):
            errors.append(f"参数名非法: {name!r}（须为字母/下划线开头的标识符）")
        elif name in names:
            errors.append(f"参数名重复: {name}")
        names.add(name)
        vtype = var.get("type", "string")
        if vtype not in VARIABLE_TYPES:
            errors.append(f"参数 {name} 类型非法: {vtype}")
        if vtype == "cmdb" and not var.get("model_code"):
            errors.append(f"参数 {name} 为 cmdb 类型，缺少 model_code")
        resource_key = var.get("resource_key")
        if resource_key:
            from .models import CmdbResourceMapping

            valid_keys = {k for k, _ in CmdbResourceMapping.KEY_CHOICES}
            if resource_key not in valid_keys:
                errors.append(
                    f"参数 {name} 的数据源非法: {resource_key}（须为已注册的资源类型）"
                )
    return errors


def builtin_context(pipeline):
    """执行时由系统注入的内置变量。"""
    return {
        "PIPELINE_ID": pipeline.id,
        "PIPELINE_NAME": pipeline.name,
    }


def resolve_instance(instance_id):
    """把 CMDB 实例 ID 解析为完整属性字典；不存在返回 None。

    password 字段不再存值（认证密钥走密钥管理-资源关联），统一返回 None。
    """
    try:
        inst = AssetInstance.objects.select_related("model").get(pk=instance_id)
    except (AssetInstance.DoesNotExist, ValueError, TypeError):
        return None
    row = {
        "id": inst.id,
        "model": inst.model.code,
        "display_name": inst.display_name,
    }
    fields = inst.model.fields.filter(is_active=True)
    row.update(read_instance_values(inst, fields, mask_secrets=False))
    return row


def build_run_context(pipeline, values=None):
    """组装执行上下文。

    values: 触发时传入的参数覆盖值 {NAME: value}，缺省用参数定义里的 default。
    返回 (context, errors)。context 中：
      - 普通参数：ctx[NAME] = 值
      - cmdb 参数：ctx[NAME] = 实例 display_name，
        ctx[NAME.field] = 实例字段值，完整对象在 ctx["_cmdb"][NAME]
    """
    ctx = builtin_context(pipeline)
    errors = []
    values = values or {}
    for var in pipeline.variables or []:
        name = var.get("name")
        vtype = var.get("type", "string")
        raw = values.get(name, var.get("default"))
        if raw is None or raw == "":
            if var.get("required"):
                errors.append(f"缺少必填参数: {name}")
            continue
        if vtype == "cmdb":
            inst = resolve_instance(raw)
            if inst is None:
                errors.append(f"参数 {name} 引用的 CMDB 实例不存在: {raw}")
                continue
            ctx[name] = inst["display_name"]
            for key, val in inst.items():
                if key not in ("id", "model", "display_name"):
                    ctx[f"{name}.{key}"] = val
            ctx.setdefault("_cmdb", {})[name] = inst
        else:
            ctx[name] = raw
    return ctx, errors


def render_script(script, context):
    """用上下文渲染节点脚本中的 ${VAR} / ${VAR.field} 占位符。"""
    def repl(match):
        key = match.group(1)
        if key not in context:
            return match.group(0)
        val = context[key]
        if isinstance(val, bool):
            return "true" if val else "false"
        if isinstance(val, (dict, list)):
            return json.dumps(val, ensure_ascii=False)
        return str(val)

    return PLACEHOLDER_RE.sub(repl, script or "")


# ---------------- 编排图节点按发布动作筛选 ----------------

RELEASE_ACTIONS = ("build", "release", "back")
RELEASE_ACTION_LABELS = {"build": "打包", "release": "发布", "back": "回退"}


def nodes_for_action(graph, action):
    """筛选编排图中本次发布动作应执行的节点，按连线拓扑排序返回。

    节点 data.actions 显式列出了归属的发布动作，仅当 action 在列表中
    才执行（空列表 = 所有动作都跳过）；老数据中未设置过 actions 的节点
    视为所有动作都执行，前端打开设计器保存后即落为显式列表。
    返回元素形如 {id, nodeType, label, timeout, retries, onFailure}，
    触发时以 PIPELINE_NODES 参数传给 Jenkins，脚本按序执行其中的节点。
    """
    nodes = [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]
    edges = [e for e in (graph or {}).get("edges") or [] if isinstance(e, dict)]

    def executable(node):
        data = node.get("data") or {}
        if "actions" not in data:
            return True
        return action in (data.get("actions") or [])

    kept = [n for n in nodes if executable(n)]
    kept_ids = {n.get("id") for n in kept}
    order = {n.get("id"): i for i, n in enumerate(nodes)}
    indeg = {nid: 0 for nid in kept_ids}
    adj = {nid: [] for nid in kept_ids}
    for e in edges:
        s, t = e.get("source"), e.get("target")
        if s in kept_ids and t in kept_ids:
            adj[s].append(t)
            indeg[t] += 1
    ready = sorted((nid for nid in kept_ids if indeg[nid] == 0),
                   key=order.get)
    sorted_ids = []
    while ready:
        cur = ready.pop(0)
        sorted_ids.append(cur)
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=order.get)
    if len(sorted_ids) < len(kept_ids):
        # 成环兜底：按画布原顺序追加剩余节点
        sorted_ids.extend(nid for nid in sorted(kept_ids, key=order.get)
                          if nid not in sorted_ids)
    by_id = {n.get("id"): n for n in kept}
    result = []
    for nid in sorted_ids:
        data = by_id[nid].get("data") or {}
        result.append({
            "id": nid,
            "nodeType": data.get("nodeType", ""),
            "label": data.get("label", ""),
            "timeout": data.get("timeout", 0),
            "retries": data.get("retries", 0),
            "onFailure": data.get("onFailure", "abort"),
        })
    return result


def attach_step_hooks(exec_nodes, step_hooks, context):
    """把应用配置的步骤钩子合并进 PIPELINE_NODES 节点列表。

    按 node_id 匹配 enabled 的钩子，挂到节点元素的 "hooks" 键下
    （pre 在前，同 position 保持配置顺序）；script/url/body 用
    render_script 渲染 ${VAR} 占位符。节点已不在流水线中的钩子跳过。
    """
    by_id = {}
    for node in exec_nodes or []:
        if isinstance(node, dict):
            by_id.setdefault(node.get("id"), node)
    rendered = []
    for hook in step_hooks or []:
        if not isinstance(hook, dict) or not hook.get("enabled", True):
            continue
        node = by_id.get(hook.get("node_id"))
        if node is None:
            continue
        entry = {
            "position": hook.get("position"),
            "name": hook.get("name", ""),
            "type": hook.get("type"),
            "on_failure": hook.get("on_failure", "abort"),
        }
        if hook.get("type") == "shell":
            entry["script"] = render_script(hook.get("script") or "",
                                            context)
        else:
            entry["method"] = hook.get("method", "POST")
            entry["url"] = render_script(hook.get("url") or "", context)
            entry["headers"] = hook.get("headers") or {}
            entry["body"] = render_script(hook.get("body") or "", context)
        rendered.append((node, entry))
    per_node = {}
    for node, entry in rendered:
        per_node.setdefault(id(node), (node, []))[1].append(entry)
    for node, entries in per_node.values():
        entries.sort(key=lambda e: 0 if e["position"] == "pre" else 1)
        node["hooks"] = entries
    return exec_nodes


def pipeline_lane_view(graph):
    """编排图的分层泳道视图：节点带拓扑层级 level + 过滤后的边列表。

    level = 拓扑深度：无入边的节点为 0，其余为 max(前驱 level)+1
    （只考虑两端都在节点集内的边）；成环时剩余节点按画布顺序递增
    level 兜底，不死循环。返回 {"nodes": [...], "edges": [...]}。
    """
    nodes = [n for n in (graph or {}).get("nodes") or [] if isinstance(n, dict)]
    ids = [n.get("id") for n in nodes]
    id_set = set(ids)
    order = {nid: i for i, nid in enumerate(ids)}
    edges = []
    indeg = {nid: 0 for nid in ids}
    preds = {nid: [] for nid in ids}
    adj = {nid: [] for nid in ids}
    for e in (graph or {}).get("edges") or []:
        if not isinstance(e, dict):
            continue
        s, t = e.get("source"), e.get("target")
        if s in id_set and t in id_set:
            edges.append({"source": s, "target": t})
            adj[s].append(t)
            preds[t].append(s)
            indeg[t] += 1

    level = {}
    ready = sorted((nid for nid in ids if indeg[nid] == 0), key=order.get)
    while ready:
        cur = ready.pop(0)
        level[cur] = max((level[p] for p in preds[cur]), default=-1) + 1
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=order.get)
    # 成环兜底：未分出层级的节点按画布顺序递增 level
    nxt_level = max(level.values(), default=-1) + 1
    for nid in ids:
        if nid not in level:
            level[nid] = nxt_level
            nxt_level += 1

    out_nodes = []
    for n in nodes:
        data = n.get("data") or {}
        out_nodes.append({
            "id": n.get("id"),
            "nodeType": data.get("nodeType", ""),
            "label": data.get("label", ""),
            "actions": data.get("actions"),
            "level": level[n.get("id")],
        })
    return {"nodes": out_nodes, "edges": edges}


# ---------------- 应用模板渲染 ----------------

class TemplateRenderError(Exception):
    """应用模板渲染失败（Jinja 语法错误、结果非合法 YAML 等）。"""


# 值为 JSON 对象的配置键：允许写成 Jinja/YAML 模板文本，渲染后解析回对象
# （旧版 kube_config 的 4 个资源键，数据已迁移到 resources 结构，此处仅为
# 兼容遗留模板保留）
OBJECT_CONFIG_KEYS = ("container", "deployment", "service_yaml", "ingress")
# <key>_enabled 为假值时对应资源不生成（结构化配置的条件生成开关）
ENABLED_SUFFIX = "_enabled"
# render_app_template 跳过的键：由 render_kube_manifest 单独处理
MANIFEST_KEYS = ("resources", "containers")

_JINJA_MARK_RE = re.compile(r"\{\{|\{%|\{#")


def _to_yaml(value):
    """Jinja filter：对象 → YAML 文本（对应 Helm 的 toYaml）。"""
    return yaml.safe_dump(
        value, allow_unicode=True, default_flow_style=False,
        sort_keys=False).rstrip("\n")


def _nindent(value, width=4):
    """Jinja filter：换行 + 缩进 width 格（对应 Helm 的 nindent）。"""
    pad = " " * width
    return "\n" + "\n".join(
        pad + line if line.strip() else line
        for line in str(value).splitlines())


def _quote(value):
    """Jinja filter：加双引号的标量（对应 Helm 的 quote）。"""
    return json.dumps(str(value), ensure_ascii=False)


def _render_container_template(name, context):
    """按名渲染容器模板，返回 YAML 文本；不存在抛 TemplateRenderError。"""
    from .models import AppContainerTemplate

    tpl = AppContainerTemplate.objects.filter(name=name).first()
    if tpl is None:
        raise TemplateRenderError(f"容器模板不存在: {name}")
    return render_jinja(tpl.template, context)


def _build_jinja_env():
    from jinja2 import Environment, pass_context

    env = Environment(
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
    )

    @pass_context
    def render_container(ctx, name):
        """表达式方式引用容器模板（共享当前上下文）：

        {{ container("filebeat-sidecar") | nindent(8) }}
        """
        return _render_container_template(name, ctx.get_all())

    env.globals["container"] = render_container
    env.filters["to_yaml"] = _to_yaml
    env.filters["nindent"] = _nindent
    env.filters["quote"] = _quote
    return env


# 已移除的模板片段语法：{% include "x" %} / {{ include("x") }}
_INCLUDE_RE = re.compile(r"\{%[-+]?\s*include\s|\binclude\(")
_INCLUDE_REMOVED_MSG = "模板片段（include）功能已移除，请把内容直接写进模板"


def validate_jinja_source(text):
    """校验 Jinja 模板文本的语法，返回错误信息（None 为合法）。

    只做编译校验：运行期的容器模板缺失等问题在渲染时才能发现。
    """
    if not text or not _JINJA_MARK_RE.search(text):
        return None
    if _INCLUDE_RE.search(text):
        return _INCLUDE_REMOVED_MSG
    from jinja2 import TemplateSyntaxError

    try:
        _build_jinja_env().parse(text)
    except TemplateSyntaxError as e:
        return f"Jinja 语法错误（第 {e.lineno} 行）: {e.message}"
    return None


def render_jinja(text, context):
    """渲染文本中的 Jinja 语法；不含 Jinja 标记时原样返回。

    支持 {% if %}/{% for %} 等语句、to_yaml/nindent/quote 过滤器与
    {{ container("名称") }} 引用附加容器模板。
    语法错误、容器模板缺失等抛 TemplateRenderError。
    """
    if not text or not _JINJA_MARK_RE.search(text):
        return text
    if _INCLUDE_RE.search(text):
        raise TemplateRenderError(_INCLUDE_REMOVED_MSG)
    from jinja2 import TemplateError, TemplateSyntaxError

    try:
        return _build_jinja_env().from_string(text).render(context)
    except TemplateSyntaxError as e:
        raise TemplateRenderError(
            f"Jinja 语法错误（第 {e.lineno} 行）: {e.message}") from e
    except TemplateError as e:
        raise TemplateRenderError(f"Jinja 渲染失败: {e}") from e


def render_config_value(value, context):
    """对配置值递归渲染（dict/list/str），其余类型原样返回。

    字符串先经 Jinja 渲染（{% if %}/{% for %} 等决定结构），
    再替换 ${VAR} 占位符；字符串整体恰为单个占位符时直接取上下文原值，
    保留 int/bool 等原始类型（如 ports: ["${APP_PORT}"] 渲染为 [8080]
    而非 ["8080"]）。{{ VAR }} 产出的始终是文本，需保留类型时用 ${VAR}。
    """
    if isinstance(value, str):
        value = render_jinja(value, context)
        m = EXACT_PLACEHOLDER_RE.match(value)
        if m and m.group(1) in context:
            return context[m.group(1)]
        return render_script(value, context)
    if isinstance(value, list):
        return [render_config_value(item, context) for item in value]
    if isinstance(value, dict):
        return {k: render_config_value(v, context) for k, v in value.items()}
    return value


def _is_resource_enabled(config, key, context):
    """对象类资源的条件开关：<key>_enabled 渲染为假值时不生成该资源。

    开关值支持布尔/数字，"false"/"0"/"no"/"off" 等字符串假值，
    也可用 ${VAR} / {{ VAR }} 引用参数。
    """
    flag = config.get(key + ENABLED_SUFFIX)
    if flag is None:
        return True
    flag = render_config_value(flag, context)
    if isinstance(flag, str):
        return flag.strip().lower() not in ("", "false", "0", "no", "off")
    return bool(flag)


def _parse_object_text(key, text):
    """把对象类配置键渲染出的 YAML 文本解析回 dict/list。

    空文本（如 {% if %} 条件未命中）返回 None，表示该资源不生成。
    """
    if not text.strip():
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise TemplateRenderError(
            f"{key} 渲染结果不是合法 YAML: {e}") from e
    if data is None:
        return None
    if not isinstance(data, (dict, list)):
        raise TemplateRenderError(
            f"{key} 渲染结果应为 YAML 对象/数组，实际为 "
            f"{type(data).__name__}: {text[:200]!r}")
    return data


def build_template_context(app, origin=None, env=None, params=None):
    """组装应用模板渲染上下文：内置变量 + 用户参数（参数优先）。"""
    from .models import BuildRegion

    region_code = ""
    if app.build_region:
        region = BuildRegion.objects.filter(
            name=app.build_region).first() or BuildRegion.objects.filter(
            code=app.build_region).first()
        region_code = region.code if region else app.build_region
    ctx = {
        "PROJECT": app.project,
        "SYSTEM": app.system,
        "APP_NAME": app.name,
        "GIT_URL": app.git_url,
        "RELEASE_TYPE": app.release_type,
        "DEV_LANGUAGE": app.dev_language,
        "DEV_STAGE": app.dev_stage,
        "GRAY_TYPE": app.gray_type,
        "BUILD_REGION": app.build_region,
        "REGION_CODE": region_code,
        "BUILD_VERSION": app.build_version,
        "RUNTIME_CODE": app.build_version,
        "ORIGIN": origin or "",
        "ENV": env or "",
    }
    ctx.update(params or {})
    return ctx


class TriggerValueError(Exception):
    """触发构建参数取值失败（必填参数无值等），message 可直接展示。"""


# 触发参数默认值中的 {{ VAR }} 占位符（与 Job config.xml 变量语法一致）
TRIGGER_DEFAULT_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def _render_trigger_default(name, text, values):
    """渲染触发参数默认值中的 {{ VAR }} 占位符，未知变量抛错。"""
    def repl(match):
        key = match.group(1)
        if key not in values:
            raise TriggerValueError(
                f"触发参数 {name} 的默认值引用了未知变量: {key}")
        value = values[key]
        return "" if value is None else str(value)

    return TRIGGER_DEFAULT_RE.sub(repl, text)


def build_trigger_values(template, app, origin=None, env=None,
                         overrides=None):
    """组装触发 Jenkins 构建的参数取值，返回 {NAME: value}。

    取值优先级（后者覆盖前者）：模板 trigger_variables 各定义的
    default → build_template_context 内置变量（含小写别名）→
    发布计划 overrides。default 支持 {{VAR}} 占位符，渲染上下文为
    内置变量 + overrides（如 {{TAG_BRANCH}}、{{ORIGIN}}），未知
    变量抛 TriggerValueError。声明为 required 且无值的参数抛
    TriggerValueError；返回的 dict 仅含模板声明的触发参数名。
    """
    defs = [item for item in template.trigger_variables or []
            if isinstance(item, dict) and str(item.get("name") or "").strip()]
    ctx = build_template_context(app, origin, env)
    values = dict(ctx)
    values.update({k.lower(): v for k, v in ctx.items()})
    values.update(overrides or {})
    for item in defs:
        default = item.get("default")
        if default in (None, "") or item["name"] in values:
            continue
        values[item["name"]] = _render_trigger_default(
            item["name"], str(default), values)
    result = {}
    errors = []
    for item in defs:
        name = item["name"]
        value = values.get(name)
        if value in (None, ""):
            if item.get("required"):
                errors.append(f"缺少必填参数: {item.get('label') or name}")
            continue
        result[name] = value
    if errors:
        raise TriggerValueError("；".join(errors))
    return result


class GitRefError(Exception):
    """查询远程 Git 仓库分支/标签失败，message 可直接展示（不含凭据）。"""


def _git_auth_url(git_url, config, credential=None, username=None):
    """把凭据注入 http(s) 仓库地址；不适用于 http(s) 时原样返回。

    credential 为已解析（secret:// 引用解密后）的凭据，缺省取
    config.credential；username 缺省取 config.username。返回的地址含明文
    凭据，仅用于子进程调用，不得写日志或错误消息。
    """
    from urllib.parse import quote

    if not git_url.startswith(("http://", "https://")):
        return git_url
    credential = config.credential if credential is None else credential
    username = config.username if username is None else username
    if not credential:
        return git_url
    scheme, rest = git_url.split("://", 1)
    if config.auth_type == "token":
        if username:
            auth = f"{quote(username, safe='')}:{quote(credential, safe='')}"
        elif config.provider == "gitlab":
            auth = f"oauth2:{quote(credential, safe='')}"
        else:
            auth = quote(credential, safe="")
    elif config.auth_type == "password":
        auth = f"{quote(username, safe='')}:{quote(credential, safe='')}"
    else:
        return git_url
    return f"{scheme}://{auth}@{rest}"


def list_git_refs(git_url):
    """列出远程仓库的分支与标签，返回 {branches, tags, commits}。

    commits 为 {ref 名: 完整 commit sha}，前端取前 8 位拼接镜像/部署包
    版本号（{分支或tag}_{commit 前八位}）。
    凭据取自默认且启用的 GitConfig（无默认则取第一个启用的）：token/
    password 注入 http(s) 地址，ssh_key 写入临时文件并设
    GIT_SSH_COMMAND（用完删除）。凭据支持 secret://<id> 引用密钥库，
    密码认证同时读取凭据中的账号；此处解密并写 use 审计，只用于子进程，
    不出现在错误消息里。失败抛 GitRefError。
    """
    import os
    import subprocess
    import tempfile

    from apps.secret.services import resolve_secret_ref, resolve_value

    from .models import GitConfig

    config = (GitConfig.objects.filter(is_default=True, is_active=True)
              .first()
              or GitConfig.objects.filter(is_active=True).first())
    url = git_url
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    key_path = None
    if config is not None:
        raw_credential = config.credential or ""
        username = config.username
        secret_id = resolve_secret_ref(raw_credential)
        try:
            credential = resolve_value(
                raw_credential,
                source=f"cicd:git:{config.id}") if raw_credential else ""
            if secret_id is not None and config.auth_type == "password":
                from apps.secret.models import Secret

                secret = Secret.objects.filter(pk=secret_id).first()
                username = secret.username if secret else ""
                if not username:
                    raise ValueError("用户名密码认证所引用的凭据未配置用户名")
        except ValueError as e:
            raise GitRefError(str(e)) from None
        if config.auth_type == "ssh_key" and credential \
                and not git_url.startswith(("http://", "https://")):
            fd, key_path = tempfile.mkstemp(prefix="freeops_gitkey_")
            try:
                os.write(fd, credential.encode())
            finally:
                os.close(fd)
            os.chmod(key_path, 0o600)
            env["GIT_SSH_COMMAND"] = (
                f"ssh -i {key_path} -o BatchMode=yes"
                " -o StrictHostKeyChecking=no")
        else:
            url = _git_auth_url(git_url, config, credential, username)
    try:
        proc = subprocess.run(
            ["git", "ls-remote", "--heads", "--tags", url],
            capture_output=True, text=True, timeout=15, env=env)
    except FileNotFoundError:
        raise GitRefError("服务器未安装 git 命令") from None
    except subprocess.TimeoutExpired:
        raise GitRefError("查询远程仓库超时（15 秒）") from None
    finally:
        if key_path is not None:
            os.unlink(key_path)
    if proc.returncode != 0:
        # stderr 可能回显含凭据的地址，先剔除
        detail = (proc.stderr or "").replace(url, git_url)
        detail = " ".join(detail.split())[:300]
        raise GitRefError(
            f"查询远程仓库失败：{detail or f'git 退出码 {proc.returncode}'}")
    branches, tags, commits = [], [], {}
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) != 2:
            continue
        sha, ref = parts
        if ref.startswith("refs/heads/"):
            name = ref[len("refs/heads/"):]
            branches.append(name)
            commits[name] = sha
        elif ref.startswith("refs/tags/") and not ref.endswith("^{}"):
            name = ref[len("refs/tags/"):]
            tags.append(name)
            commits[name] = sha
    return {"branches": branches, "tags": tags, "commits": commits}


def sync_app_jenkins_job(app, old_name=None):
    """创建/编辑应用配置后同步 Jenkins Job（Job 名 = 配置名称）。

    Job 内容一律由关联流水线上配置的 Job 模板渲染（不使用内置兜底
    模板）：流水线未关联 Job 模板或模板未启用时同步失败并提示。
    配置名称中的 / 映射为 Jenkins 目录层级，缺失的目录自动创建。
    接入平台（关联流水线的 Jenkins 实例）为空时重置同步状态并跳过；
    配置名称变更时删除 Jenkins 上的旧 Job。同步失败不抛异常，
    结果落库到 sync_status/sync_message/synced_at。
    返回 (是否同步成功, 同步信息)。
    """
    from django.utils import timezone

    from .jenkins import JenkinsClient, JenkinsError, render_job_xml

    def save_sync(status, message, synced_at):
        app.sync_status = status
        app.sync_message = message
        app.synced_at = synced_at
        app.save(update_fields=["sync_status", "sync_message", "synced_at",
                                "updated_at"])

    pipeline = app.pipeline if app.pipeline_id else None
    instance = pipeline.jenkins_instance if pipeline else None
    if instance is None:
        save_sync("never", "", None)
        return False, ""

    template = pipeline.job_template if pipeline.job_template_id else None
    if template is None:
        message = f"流水线「{pipeline.name}」未关联 Job 模板，请先在流水线中配置"
        save_sync("failed", message, timezone.now())
        return False, message
    if not template.is_active:
        message = f"Job 模板「{template.name}」未启用"
        save_sync("failed", message, timezone.now())
        return False, message

    try:
        client = JenkinsClient(instance)
        values = build_template_context(app)
        # 模板变量名不区分大小写：同时提供小写别名（如 git_url 与 GIT_URL）
        values.update({k.lower(): v for k, v in list(values.items())})
        xml = render_job_xml(template, values)
        message = client.create_or_update_job(app.name, xml)
        if old_name and old_name != app.name:
            client.delete_job(old_name)
    except JenkinsError as e:
        save_sync("failed", str(e), timezone.now())
        return False, str(e)
    save_sync("success", message, timezone.now())
    return True, message


def render_app_template(template, release_type, context):
    """渲染应用模板中指定部署类型的配置，返回渲染后的 dict。

    旧版对象类键（container/deployment/service_yaml/ingress）除结构化
    JSON 外还支持写成 Jinja/YAML 模板文本，渲染后解析回对象；对应
    <key>_enabled 渲染为假值或渲染结果为空文本时该键渲染为空对象 {}。
    kube_config 的 resources/containers 两个键不在此处理（跳过），
    由 render_kube_manifest 渲染成资源清单。
    渲染失败抛 TemplateRenderError。
    """
    config = template.server_config if release_type == "server" \
        else template.kube_config
    config = config or {}
    rendered = {}
    for key, value in config.items():
        if key.endswith(ENABLED_SUFFIX) or key in MANIFEST_KEYS:
            continue
        if key in OBJECT_CONFIG_KEYS:
            if not _is_resource_enabled(config, key, context):
                rendered[key] = {}
                continue
            result = render_config_value(value, context)
            if isinstance(result, str):
                result = _parse_object_text(key, result)
                if result is None:
                    result = {}
        else:
            result = render_config_value(value, context)
        rendered[key] = result
    return rendered


def _flag_enabled(value, context):
    """resources.<kind>.enabled 的开关判定：支持布尔/数字/字符串假值，
    也可用 ${VAR} / {{ VAR }} 引用参数。"""
    value = render_config_value(value, context)
    if isinstance(value, str):
        return value.strip().lower() not in ("", "false", "0", "no", "off")
    return bool(value)


def _render_extra_containers(kube_config, context):
    """渲染 containers 列表引用的附加容器模板。

    返回 (init_containers, sidecars)：容器 spec dict 列表。
    """
    from .models import AppContainerTemplate

    init_containers, sidecars = [], []
    for name in kube_config.get("containers") or []:
        tpl = AppContainerTemplate.objects.filter(name=name).first()
        if tpl is None:
            raise TemplateRenderError(f"容器模板不存在: {name}")
        text = render_jinja(tpl.template, context)
        if not (text or "").strip():
            continue
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise TemplateRenderError(
                f"容器模板 {name} 渲染结果不是合法 YAML: {e}") from e
        items = data if isinstance(data, list) else [data]
        if not all(isinstance(item, dict) for item in items):
            raise TemplateRenderError(
                f"容器模板 {name} 渲染结果应为容器 spec 列表项")
        if tpl.category == "init":
            init_containers.extend(items)
        else:
            sidecars.extend(items)
    return init_containers, sidecars


def _associate_extra_volumes(doc, extra_names):
    """附加容器（init/sidecar）与业务容器的卷关联。

    附加容器 volumeMounts 引用而 Pod 未定义的卷（典型：日志收集
    sidecar 挂载 app-logs 卷读业务日志），自动补 emptyDir 卷定义，
    并以相同路径挂载进业务容器，二者由此共享数据；挂载路径跟随
    sidecar 渲染后的 mountPath，可在容器模板里参数化（如内置
    filebeat 的 {{ APP_LOG_PATH }}）。Pod 已定义的同名卷
    （configmap/pvc 等）视为模板作者自行管理，不重复创建、
    不自动关联。业务容器取第一个非附加容器。
    """
    pod_spec = doc.get("spec", {}).get("template", {}).get("spec")
    if not isinstance(pod_spec, dict):
        return
    containers = pod_spec.get("containers")
    if not isinstance(containers, list) or not containers:
        return
    main = next(
        (c for c in containers
         if isinstance(c, dict) and c.get("name") not in extra_names),
        None)
    if main is None:
        return
    defined = {v.get("name") for v in pod_spec.get("volumes") or []
               if isinstance(v, dict)}
    mounted = {m.get("name") for m in main.get("volumeMounts") or []
               if isinstance(m, dict)}
    extras = [c for c in (pod_spec.get("initContainers") or []) + containers
              if isinstance(c, dict) and c.get("name") in extra_names]
    new_volumes, new_mounts = [], []
    for c in extras:
        for m in c.get("volumeMounts") or []:
            if not isinstance(m, dict):
                continue
            name = m.get("name")
            if not name or name in defined:
                continue
            defined.add(name)
            new_volumes.append({"name": name, "emptyDir": {}})
            path = m.get("mountPath")
            if path and name not in mounted:
                mounted.add(name)
                new_mounts.append({"name": name, "mountPath": path})
    if new_volumes:
        pod_spec["volumes"] = list(
            pod_spec.get("volumes") or []) + new_volumes
    if new_mounts:
        main["volumeMounts"] = list(
            main.get("volumeMounts") or []) + new_mounts


def _validate_manifest_doc(kind, doc):
    """校验单个资源 doc：应为含 apiVersion/kind/metadata.name 的对象。"""
    if not isinstance(doc, dict):
        raise TemplateRenderError(
            f"{kind} 渲染结果应为 YAML 对象，实际为 "
            f"{type(doc).__name__}")
    for field in ("apiVersion", "kind"):
        if not doc.get(field):
            raise TemplateRenderError(
                f"{kind} 渲染结果缺少 {field}")
    metadata = doc.get("metadata")
    if not isinstance(metadata, dict) or not metadata.get("name"):
        raise TemplateRenderError(
            f"{kind} 渲染结果缺少 metadata.name")


def render_kube_manifest(kube_config, cfg, context, env_vars=None):
    """把 kube_config 的 resources/containers 渲染成 multi-doc 资源清单。

    kube_config: 模板原始 kube_config（含 resources/containers 键）；
    cfg: 已渲染的标量 kube 配置（render_app_template 的产物），注入为
    上下文变量 CFG；context: 渲染上下文；env_vars: 当前 (origin, env)
    的文本型环境变量 {KEY: value}，注入为 ENV_VARS。

    每个启用资源（resources.<kind>.enabled 为真）按其 template 渲染，
    template 留空依次回退到平台级自定义模板（AppResourceTemplate）
    和内置默认模板（default_manifests）；渲染结果按 ---
    切分逐 doc 校验（合法 YAML 且含 apiVersion/kind/metadata.name），
    空文本跳过。Deployment/StatefulSet 中的附加容器再经
    _associate_extra_volumes 与业务容器做卷关联（引用而未定义的卷
    自动补 emptyDir 并挂进业务容器）。产物每个 doc 前置
    "# --- <kind>" 注释头，--- 连接。
    返回 {"manifest_yaml": str, "documents": [{kind, name}],
    "docs": [{kind, name, yaml}]}，docs 为逐资源的独立 YAML 文本，
    供按资源存储/编辑（AppDeployConfig.manifest_docs）。
    渲染/校验失败抛 TemplateRenderError。
    """
    from .default_manifests import DEFAULT_MANIFESTS, RESOURCE_KIND_ORDER
    from .models import AppResourceTemplate

    overrides = dict(
        AppResourceTemplate.objects.values_list("kind", "template"))

    init_containers, sidecars = _render_extra_containers(
        kube_config, context)
    extra_names = {c.get("name") for c in init_containers + sidecars}
    registry = str(
        cfg.get("image_registry") or context.get("IMAGE_REGISTRY") or ""
    ).strip().rstrip("/")
    system = str(context.get("SYSTEM") or "").strip() or "app"
    tag = str(context.get("IMAGE_TAG") or "").strip() or "latest"
    image = f"{registry}/{system}:{tag}" if registry else f"{system}:{tag}"
    ctx = dict(context)
    ctx.update({
        "CFG": cfg,
        "IMAGE": image,
        "ENV_VARS": env_vars or {},
    })
    if init_containers:
        ctx["INIT_CONTAINERS"] = init_containers
    if sidecars:
        ctx["SIDECARS"] = sidecars

    resources = kube_config.get("resources") or {}
    documents = []
    for kind in RESOURCE_KIND_ORDER:
        spec = resources.get(kind) or {}
        if not isinstance(spec, dict):
            raise TemplateRenderError(
                f"resources.{kind} 应为对象 {{enabled, template}}")
        if "enabled" not in spec or not _flag_enabled(
                spec.get("enabled"), ctx):
            continue
        text = (spec.get("template") or overrides.get(kind)
                or DEFAULT_MANIFESTS[kind])
        rendered = render_config_value(text, ctx)
        if not isinstance(rendered, str) or not rendered.strip():
            continue
        try:
            docs = [d for d in yaml.safe_load_all(rendered)
                    if d is not None]
        except yaml.YAMLError as e:
            raise TemplateRenderError(
                f"{kind} 渲染结果不是合法 YAML: {e}") from e
        for doc in docs:
            _validate_manifest_doc(kind, doc)
            if extra_names and doc.get("kind") in (
                    "Deployment", "StatefulSet"):
                _associate_extra_volumes(doc, extra_names)
            documents.append(doc)

    chunks = []
    summary = []
    docs = []
    for doc in documents:
        kind_name = doc["kind"]
        name = doc["metadata"]["name"]
        text = yaml.safe_dump(doc, allow_unicode=True,
                              default_flow_style=False, sort_keys=False)
        summary.append({"kind": kind_name, "name": name})
        docs.append({"kind": kind_name, "name": name, "yaml": text})
        chunks.append(f"# --- {kind_name}\n" + text)
    return {
        "manifest_yaml": "---\n".join(chunks),
        "documents": summary,
        "docs": docs,
    }


def resolve_resource_model(key):
    """解析资源类型对应的 (model, value_field, name_field)。

    优先取 CmdbResourceMapping 配置；未配置时回退为编码 == key 的模型。
    标识字段缺省取模型的唯一字段（优先 name 之外的标识类字段），
    其次展示字段，最后 name 字段；名称字段缺省取展示字段，其次 name
    字段。解析失败返回 (None, None, None)。
    """
    from apps.cmdb.models import AssetModel

    from .models import CmdbResourceMapping

    mapping = CmdbResourceMapping.objects.filter(key=key).select_related(
        "model", "value_field", "name_field").first()
    model = mapping.model if mapping else None
    if model is None:
        model = AssetModel.objects.filter(code=key).first()
    if model is None:
        return None, None, None
    value_field = mapping.value_field if mapping else None
    if value_field is None or value_field.model_id != model.id:
        fields = model.fields.filter(is_active=True)
        unique = fields.filter(unique_in_model=True)
        value_field = (
            unique.exclude(code="name").first()
            or unique.first()
            or (model.display_field if model.display_field_id else None)
            or fields.filter(code="name").first()
        )
    name_field = mapping.name_field if mapping else None
    if name_field is None or name_field.model_id != model.id:
        name_field = (
            (model.display_field if model.display_field_id else None)
            or model.fields.filter(is_active=True, code="name").first()
        )
    return model, value_field, name_field


def find_instance_by_value(model, value_field, value):
    """按标识字段值反查 CMDB 实例 id，查不到返回 None。"""
    from apps.cmdb.models import InstanceValue

    if value in (None, ""):
        return None
    column = value_field.value_column
    raw = value
    if column == "value_int":
        try:
            raw = int(value)
        except (TypeError, ValueError):
            return None
    elif column == "value_float":
        try:
            raw = float(value)
        except (TypeError, ValueError):
            return None
    return (InstanceValue.objects
            .filter(field=value_field, **{column: raw})
            .values_list("instance_id", flat=True).first())


def resolve_image_registry_url(value):
    """把部署配置的镜像仓库标识解析为仓库地址。

    image_registry 存的是 CMDB 镜像仓库实例的标识字段值（如
    harbor-local），真实地址在实例的 url 字段（如
    https://harbor.cacty.top）。值本身已是仓库地址（含域名/端口或
    localhost）时原样返回；解析不到返回空串。
    """
    value = (value or "").strip()
    if not value:
        return ""
    host = re.sub(r"^https?://", "", value, flags=re.I).rstrip("/")
    if host == "localhost" or "." in host or ":" in host:
        return value
    model, value_field, _ = resolve_resource_model("image_registry")
    if model is None or value_field is None:
        return ""
    instance_id = find_instance_by_value(model, value_field, value)
    if instance_id is None:
        return ""
    row = resolve_instance(instance_id)
    if not row:
        return ""
    return str(row.get("url") or "").strip()


def apply_cloud_cluster_config(cloud):
    """同步 Jenkins Cloud 前，按 CMDB 集群与密钥管理解析连接配置。

    只改内存属性不落库。cluster_value 非空时从 CMDB 集群实例读
    api_server / tls_skip_verify 覆盖表单值；凭证按优先级解析：
    credential_content 为 secret://<id> 引用时解密指定密钥，否则按
    集群的资源绑定解析（kubeconfig 优先，其次 api_token）。解析失败
    抛 ValueError，由调用方转为同步失败。
    """
    from apps.secret.services import (
        resolve_bound_secret,
        resolve_secret_ref,
        resolve_value,
    )

    source = f"cicd:cloud:{cloud.pk}"
    cluster_value = (getattr(cloud, "cluster_value", "") or "").strip()
    secret_id = resolve_secret_ref(cloud.credential_content or "")

    model = instance_id = None
    if cluster_value:
        model, value_field, _ = resolve_resource_model("k8s_cluster")
        if model is None or value_field is None:
            raise ValueError(
                "资源类型 k8s_cluster 未配置 CMDB 映射且无可兜底模型，"
                "请先在资源映射页配置")
        instance_id = find_instance_by_value(model, value_field,
                                             cluster_value)
        if instance_id is None:
            raise ValueError(
                f"CMDB 中不存在标识值为 {cluster_value} 的集群实例")
        row = resolve_instance(instance_id)
        if row is None:
            raise ValueError(f"CMDB 实例 {instance_id} 不存在")
        api_server = str(row.get("api_server") or "")
        if api_server:
            cloud.server_url = api_server
        cloud.skip_tls_verify = bool(row.get("tls_skip_verify"))
        if not (cloud.server_url or "").strip():
            raise ValueError(
                "K8s API 地址为空：请在 CMDB 集群实例补充 api_server，"
                "或在 Cloud 表单中填写")

    if secret_id is not None:
        from apps.secret.models import Secret

        secret = Secret.objects.filter(pk=secret_id).first()
        if secret is None:
            raise ValueError(f"引用的密钥不存在: secret://{secret_id}")
        cloud.credential_type = (
            "kubeconfig" if secret.secret_type == "kubeconfig" else "token")
        cloud.credential_content = resolve_value(
            cloud.credential_content, source=source)
        return

    if not cluster_value:
        return
    kubeconfig = resolve_bound_secret(
        model.id, instance_id, "kubeconfig", source=source) or ""
    if kubeconfig:
        cloud.credential_type = "kubeconfig"
        cloud.credential_content = kubeconfig
        return
    api_token = resolve_bound_secret(
        model.id, instance_id, "api_token", source=source) or ""
    if api_token:
        cloud.credential_type = "token"
        cloud.credential_content = api_token
        return
    if not (cloud.credential_type and (cloud.credential_content or "").strip()):
        raise ValueError(
            "未找到可用凭证：请在凭证管理中为该集群绑定 Kubeconfig "
            "或 API 令牌")


SERVER_RESOURCE_KEYS = ("vm", "physical_machine", "cloud_vm")


def resolve_system_deploy_targets(system_value):
    """按 CMDB 关联推导系统的服务器部署目标。

    找到标识值为 system_value 的系统实例，取其双向关联中属于服务器
    资源类型（虚拟机/物理机/云主机，经资源映射解析）模型的对端实例，
    按各资源的标识/名称字段拼装 [{resource, value, label}]，
    value 为标识字段值（存库/部署用），label 为名称字段值（展示用）。
    系统不存在或无任何关联主机时返回空列表。
    """
    from django.db.models import Q

    from apps.cmdb.models import InstanceRelation

    if not system_value:
        return []
    sys_model, sys_value_field, _ = resolve_resource_model("system")
    if sys_model is None or sys_value_field is None:
        return []
    system_id = find_instance_by_value(sys_model, sys_value_field,
                                       system_value)
    if system_id is None:
        return []
    resolved = {}
    for key in SERVER_RESOURCE_KEYS:
        model, value_field, name_field = resolve_resource_model(key)
        if model is not None and value_field is not None:
            resolved[model.id] = (key, value_field, name_field)
    if not resolved:
        return []
    model_ids = list(resolved.keys())
    rels = (InstanceRelation.objects
            .filter(Q(source_id=system_id, target__model_id__in=model_ids)
                    | Q(target_id=system_id, source__model_id__in=model_ids))
            .select_related("source__model", "target__model")
            .prefetch_related("source__values__field",
                              "target__values__field"))
    targets = []
    seen = set()
    for rel in rels:
        host = rel.target if rel.source_id == system_id else rel.source
        key, value_field, name_field = resolved[host.model_id]
        if (key, host.id) in seen:
            continue
        seen.add((key, host.id))
        values = {v.field_id: v.value for v in host.values.all()}
        value = values.get(value_field.id)
        if value in (None, ""):
            continue
        label = values.get(name_field.id) if name_field else None
        if label in (None, ""):
            label = host.display_name
        targets.append({
            "resource": key,
            "value": str(value),
            "label": str(label),
        })
    return targets


def format_field_value(field, value):
    """把 EAV 原始值格式化为表格展示文本。"""
    from apps.cmdb.models import AssetInstance

    if value is None or value == "":
        return ""
    if field.field_type == "bool":
        return "是" if value else "否"
    if field.field_type == "ref":
        inst = AssetInstance.objects.filter(id=value).first()
        return inst.display_name if inst else str(value)
    if field.field_type in ("date", "datetime"):
        return value.strftime("%Y-%m-%d %H:%M:%S") \
            if hasattr(value, "strftime") else str(value)
    if field.field_type in ("json", "enum_multi"):
        return json.dumps(value, ensure_ascii=False)
    if field.field_type == "enum":
        for opt in field.options or []:
            if opt.get("value") == value:
                return opt.get("label") or str(value)
        return str(value)
    return str(value)


def resolve_system_server_groups(system_value):
    """按 CMDB 关联推导系统的主机，按资源类型分组并携带表格数据。

    返回 [{resource, resource_label, columns, rows}]：
    columns 为模型的默认展示字段（default_fields，有序；为空取全部启用
    字段），rows 为每台主机的 {id, value, label, values}，values 已按
    列字段格式化。系统不存在或无关联主机时返回空列表。
    """
    from django.db.models import Q

    from apps.cmdb.models import InstanceRelation

    from .models import CmdbResourceMapping

    if not system_value:
        return []
    sys_model, sys_value_field, _ = resolve_resource_model("system")
    if sys_model is None or sys_value_field is None:
        return []
    system_id = find_instance_by_value(sys_model, sys_value_field,
                                       system_value)
    if system_id is None:
        return []
    resolved = {}
    for key in SERVER_RESOURCE_KEYS:
        model, value_field, name_field = resolve_resource_model(key)
        if model is not None and value_field is not None:
            resolved[model.id] = (key, model, value_field, name_field)
    if not resolved:
        return []
    model_ids = list(resolved.keys())
    rels = (InstanceRelation.objects
            .filter(Q(source_id=system_id, target__model_id__in=model_ids)
                    | Q(target_id=system_id, source__model_id__in=model_ids))
            .select_related("source__model", "target__model")
            .prefetch_related("source__values__field",
                              "target__values__field"))
    hosts_by_model = {}
    seen = set()
    for rel in rels:
        host = rel.target if rel.source_id == system_id else rel.source
        if host.model_id not in resolved or host.id in seen:
            continue
        seen.add(host.id)
        hosts_by_model.setdefault(host.model_id, []).append(host)
    labels = dict(CmdbResourceMapping.KEY_CHOICES)
    groups = []
    for model_id, hosts in hosts_by_model.items():
        key, model, value_field, name_field = resolved[model_id]
        fields = list(model.fields.filter(is_active=True)
                      .order_by("order", "id"))
        default_codes = model.default_fields or []
        if default_codes:
            by_code = {f.code: f for f in fields}
            columns = [by_code[c] for c in default_codes if c in by_code]
        else:
            columns = fields
        rows = []
        for host in hosts:
            values = {v.field_id: v.value for v in host.values.all()}
            value = values.get(value_field.id)
            label = values.get(name_field.id) if name_field else None
            if label in (None, ""):
                label = host.display_name
            rows.append({
                "id": host.id,
                "value": "" if value in (None, "") else str(value),
                "label": str(label),
                "values": {f.code: format_field_value(f, values.get(f.id))
                           for f in columns},
            })
        groups.append({
            "resource": key,
            "resource_label": labels.get(key, key),
            "columns": [{"code": f.code, "name": f.name} for f in columns],
            "rows": rows,
        })
    return groups


def send_pipeline_notification(pipeline, success: bool, detail: str = ""):
    """流水线执行结束通知：按开关向关联的启用渠道发送 markdown 通知。

    未开启对应开关（失败 notify_on_failure / 成功 notify_on_success）
    或未关联任何启用渠道时不发送，直接返回 []。
    返回 notify_send 的逐渠道结果列表。
    """
    from django.utils import timezone

    from apps.notify.senders import notify_send

    if success and not pipeline.notify_on_success:
        return []
    if not success and not pipeline.notify_on_failure:
        return []
    channels = pipeline.notify_channels.filter(enabled=True)
    if not channels.exists():
        return []
    result = "成功" if success else "失败"
    title = f"流水线「{pipeline.name}」执行{result}"
    lines = [
        f"流水线: {pipeline.name}",
        f"结果: {result}",
    ]
    if detail:
        lines.append(f"详情: {detail}")
    lines.append(
        f"时间: {timezone.localtime(timezone.now()):%Y-%m-%d %H:%M:%S}")
    return notify_send(channels, title, "\n".join(lines),
                       source="cicd.pipeline")
