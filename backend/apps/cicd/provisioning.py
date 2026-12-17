"""配置比对 / 配置回写 / 服务初始化（应用发布配置的初始化能力）。

三种动作作用于同一份发布配置（AppDeployConfig），按部署类型走不同链路：

* server（服务器）
    - 配置比对：采集各目标机上的配置文件，与平台 manage_config 逐台比对；
    - 配置回写：采集线上配置文件覆盖平台 manage_config；
    - 服务初始化：把 manage_config 下发到目标机，并纳入 systemd /
      supervisor 管理（daemon-reload + enable + restart）。
* kube（容器）
    - 配置比对：读取集群 live 对象，与平台 manifest_docs 中同 kind+name
      的资源文档比对（按平台定义的字段结构比对，忽略集群自动填充的
      默认字段）；
    - 配置回写：读取 live 对象规范化后覆盖平台 manifest_docs；
    - 服务初始化：先检查并创建缺失的命名空间，再读取 live 对象，
      不存在才 create、内容一致跳过、有真实差异才 replace。
      整批资源下发后等待工作负载就绪，失败时收集事件和容器日志。

server 目标通过 ansible ad-hoc CLI 执行（沿用项目已有依赖 ansible-core）：
主机密码、私钥与私钥口令只写进 0600 的临时 inventory 与私钥文件，用完即删，
不进命令行参数；连接凭证统一走凭证管理（实例绑定优先，凭证模板回落，命中
即解密并写 use 审计）。kube 目标通过 kubernetes SDK 直连集群，集群凭证同样
来自凭证管理。

本模块为同步执行：一次请求返回全部目标的结果，单个目标失败不影响其余目标
（逐项 status / message）。返回结构：
    {action, release_type, summary, message, saved,
     results: [{target, target_label, status, changed, expected, actual,
                diff, message, log}]}
"""

import base64
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

ACTIONS = ("config_compare", "config_writeback", "service_init")
ACTION_LABELS = {
    "config_compare": "配置比对",
    "config_writeback": "配置回写",
    "service_init": "服务初始化",
}

MASK = "******"
ANSIBLE_TIMEOUT = 120
# kube 请求超时（连接, 读取）秒：集群不可达时快速失败，避免请求长时间挂起
KUBE_TIMEOUT = (5, 30)

# 配置文件路径 / 服务名的合法字符：同时避免拼进 shell 与管理器命令后错位
SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9_.@:-]+$")
CONFIG_PATH_RE = re.compile(r"^/[A-Za-z0-9_./@+-]+$")


class ProvisionError(Exception):
    """执行失败原因，message 可直接展示（不含凭据）。"""


# ---------------------------------------------------------------------------
# 文本比对
# ---------------------------------------------------------------------------

def normalize_text(text):
    """统一换行、去掉行尾空白与首尾空行，用于配置文件比较。

    行尾空白与末尾空行属于编辑器噪声，不应被当成配置差异。
    """
    if not text:
        return ""
    lines = str(text).replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lines = [line.rstrip() for line in lines]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines)


def unified_diff(expected, actual, fromfile="平台配置", tofile="线上配置"):
    """计算 unified diff 文本；无差异返回空串。"""
    expected = normalize_text(expected)
    actual = normalize_text(actual)
    if expected == actual:
        return ""
    return "\n".join(difflib.unified_diff(
        expected.splitlines(), actual.splitlines(),
        fromfile=fromfile, tofile=tofile, lineterm=""))


# ---------------------------------------------------------------------------
# 服务名 / 配置文件路径
# ---------------------------------------------------------------------------

def _derive_service_name(deploy_config):
    """按管理方式与 CMDB 系统名推导服务名（不看已保存值）。"""
    manage_config = deploy_config.manage_config or ""
    if deploy_config.manage_type == "supervisor":
        match = re.search(r"^\s*\[program:([^\]]+)\]", manage_config, re.M)
        if match:
            return match.group(1).strip()
    name = (deploy_config.app.system or "").strip() or "app"
    name = re.sub(r"[^A-Za-z0-9_.@-]+", "-", name).strip("-")
    return name or "app"


def default_service_name(deploy_config):
    """服务名：优先取发布配置里保存的值，否则按系统名推导。

    supervisor 推导时优先用配置文件里的 [program:xxx] 名称；systemd 用
    CMDB 系统名（与内置模板 restart_command 的 ${SYSTEM} 一致）。
    """
    stored = (getattr(deploy_config, "service_name", "") or "").strip()
    return stored or _derive_service_name(deploy_config)


def _derive_config_path(deploy_config, service_name=None):
    """按管理方式与服务名推导配置文件路径（不看已保存值）。"""
    name = service_name or _derive_service_name(deploy_config)
    if deploy_config.manage_type == "supervisor":
        return f"/etc/supervisor/conf.d/{name}.conf"
    return f"/etc/systemd/system/{name}.service"


def default_config_path(deploy_config, service_name=None):
    """配置文件路径：优先取发布配置里保存的值，否则按管理方式推导。"""
    stored = (getattr(deploy_config, "config_path", "") or "").strip()
    return stored or _derive_config_path(deploy_config, service_name)


def validate_service_name(name):
    name = (name or "").strip()
    if not name:
        raise ProvisionError("服务名称不能为空")
    if not SERVICE_NAME_RE.match(name):
        raise ProvisionError(
            "服务名称只能包含字母、数字与 _ . @ : -")
    return name


def validate_config_path(path):
    path = (path or "").strip()
    if not path:
        raise ProvisionError("配置文件路径不能为空")
    if not path.startswith("/") or not CONFIG_PATH_RE.match(path):
        raise ProvisionError(
            "配置文件路径须为绝对路径，且只能包含字母、数字与 _ . / @ + -")
    if ".." in path.split("/"):
        raise ProvisionError("配置文件路径不能包含 .. 上级目录")
    return path


# ---------------------------------------------------------------------------
# 目标解析
# ---------------------------------------------------------------------------

def resolve_server_targets(deploy_config, hosts=None):
    """server 型目标主机：来自 CMDB 系统与主机的关联（与详情页一致）。

    hosts 为前端勾选的子集 [{resource, value}]，None 表示全量；只保留仍
    存在于关联关系中的主机，避免使用过期快照。
    """
    from .services import resolve_system_deploy_targets

    available = [
        target for target in
        resolve_system_deploy_targets(deploy_config.app.system)
        if target.get("value") and target.get("resource")
    ]
    if hosts is None:
        return available
    if not isinstance(hosts, list):
        raise ProvisionError("hosts 应为数组")
    chosen = {
        (str(h.get("resource") or ""), str(h.get("value") or ""))
        for h in hosts if isinstance(h, dict)
    }
    return [
        target for target in available
        if (str(target["resource"]), str(target["value"])) in chosen
    ]


def resolve_kube_docs(deploy_config, docs=None):
    """kube 型目标资源：发布配置的资源清单（含 namespace）。

    docs 为前端勾选的子集 [{kind, name}]，None 表示全量；namespace 取自
    文档 YAML 的 metadata.namespace，缺省 default。
    """
    available = [
        doc for doc in (deploy_config.manifest_docs or [])
        if doc.get("kind") and doc.get("name")
    ]
    if docs is not None:
        if not isinstance(docs, list):
            raise ProvisionError("docs 应为数组")
        chosen = {
            (str(d.get("kind") or ""), str(d.get("name") or ""))
            for d in docs if isinstance(d, dict)
        }
        available = [
            doc for doc in available
            if (str(doc["kind"]), str(doc["name"])) in chosen
        ]
    targets = []
    for doc in available:
        namespace = "default"
        try:
            obj = yaml.safe_load(doc.get("yaml") or "") or {}
        except yaml.YAMLError:
            obj = {}
        if isinstance(obj, dict):
            namespace = ((obj.get("metadata") or {}).get("namespace")
                         or "default")
        targets.append({
            "kind": str(doc["kind"]),
            "name": str(doc["name"]),
            "namespace": str(namespace),
        })
    return targets


def _release_plans(deploy_config):
    """同 应用+区域+环境 的发布计划（服务初始化绑定发布版本用）。"""
    from .models import ReleasePlan

    return list(ReleasePlan.objects.filter(
        app=deploy_config.app, origin=deploy_config.origin,
        env=deploy_config.env).order_by("-id"))


def _built_versions(plans):
    """已构建成功的版本：发布计划下 action=build 且 status=success 的记录。"""
    from .models import ReleaseRecord

    records = (ReleaseRecord.objects
               .filter(plan__in=plans, action="build", status="success")
               .order_by("-id"))
    return [{
        "record_id": record.id,
        "plan_id": record.plan_id,
        "plan_name": record.plan.name,
        "tag_branch": record.tag_branch,
        "build_number": record.jenkins_build_number,
        "build_url": record.jenkins_build_url or "",
        "triggered_at": record.triggered_at.isoformat()
        if record.triggered_at else "",
    } for record in records]


def _require_built_version(deploy_config, tag_branch):
    """服务初始化前置：所选版本必须在同 应用+区域+环境 下构建成功过。"""
    from .models import ReleaseRecord

    tag_branch = (tag_branch or "").strip()
    if not tag_branch:
        raise ProvisionError("服务初始化需要先选择已构建成功的发布版本")
    exists = ReleaseRecord.objects.filter(
        plan__app=deploy_config.app, plan__origin=deploy_config.origin,
        plan__env=deploy_config.env, action="build", status="success",
        tag_branch=tag_branch).exists()
    if not exists:
        raise ProvisionError(
            f"版本 {tag_branch} 在当前区域+环境下尚未构建成功，"
            "请先在发布中打包")
    return tag_branch


def provision_context(deploy_config):
    """初始化弹窗的上下文：默认服务名/路径、目标主机或资源清单。

    plans / versions 供服务初始化选择发布版本：plans 为同 应用+区域+环境
    的正式发布计划（生产环境版本约束用；配置初始化打包自动创建的内部
    计划不计入），versions 为已构建成功的版本列表（含内部计划的构建）。
    """
    app = deploy_config.app
    plans = _release_plans(deploy_config)
    context = {
        "app": app.id,
        "app_name": app.name,
        "project": app.project,
        "system": app.system,
        "release_type": app.release_type,
        "origin": deploy_config.origin,
        "env": deploy_config.env,
        "manage_type": deploy_config.manage_type,
        "service_name": "",
        "config_path": "",
        "has_config": bool(normalize_text(deploy_config.manage_config)),
        "targets": [],
        "docs": [],
        "kube_cluster": deploy_config.kube_cluster or "",
        "plans": [{
            "id": plan.id,
            "name": plan.name,
            "tag_branch": plan.tag_branch,
            "status": plan.status,
        } for plan in plans if not plan.is_auto],
        "versions": _built_versions(plans),
    }
    if app.release_type == "kube":
        context["docs"] = resolve_kube_docs(deploy_config)
        context["has_config"] = bool(context["docs"])
        return context
    service_name = default_service_name(deploy_config)
    context["service_name"] = service_name
    context["config_path"] = default_config_path(deploy_config, service_name)
    context["targets"] = resolve_server_targets(deploy_config)
    return context


# ---------------------------------------------------------------------------
# 结果项
# ---------------------------------------------------------------------------

def _item(target, status, *, changed=False, expected="", actual="",
          diff="", message="", log=""):
    """构造单目标结果。

    server 目标传 {value, label}；kube 目标传 {kind, name}（见 _kube_item）。
    """
    value = str(target.get("value") or "")
    label = str(target.get("label") or value)
    return {
        "target": value,
        "target_label": label,
        "status": status,
        "changed": bool(changed),
        "expected": expected or "",
        "actual": actual or "",
        "diff": diff or "",
        "message": message or "",
        "log": log or "",
    }


def _kube_item(target, status, **kwargs):
    label = f"{target.get('kind')}/{target.get('name')}"
    return _item({"value": label, "label": label}, status, **kwargs)


# ---------------------------------------------------------------------------
# ansible 执行
# ---------------------------------------------------------------------------

def _ansible_bin():
    """定位 ansible 命令：优先 PATH，其次后端 Python 所在虚拟环境。"""
    found = shutil.which("ansible")
    if found:
        return found
    for name in ("ansible", "ansible.exe"):
        candidate = os.path.join(os.path.dirname(sys.executable), name)
        if os.path.isfile(candidate):
            return candidate
    raise ProvisionError(
        "未找到 ansible 命令：请在后端环境安装 ansible-core，"
        "并确保 ansible 在 PATH 中")


def write_inventory(workdir, targets):
    """写临时 YAML inventory，返回 (路径, {别名: target})。

    主机别名用 h0/h1… 规避 IPv6、特殊字符对主机名解析的影响；密码、
    私钥路径、提权口令只出现在 0600 的 inventory 与私钥文件中。
    """
    hosts = {}
    aliases = {}
    for index, target in enumerate(targets):
        alias = f"h{index}"
        aliases[alias] = target
        entry = {
            "ansible_host": target["addr"],
            "ansible_port": target["port"],
            "ansible_user": target["user"],
        }
        if target["auth_type"] == "key":
            key_path = os.path.join(workdir, f"id-{alias}")
            fd = os.open(key_path,
                         os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                content = target.get("key") or ""
                if not content.endswith("\n"):
                    content += "\n"
                fh.write(content)
            entry["ansible_ssh_private_key_file"] = key_path
            entry["ansible_ssh_common_args"] = "-o IdentitiesOnly=yes"
            if target.get("passphrase"):
                entry["ansible_ssh_pass"] = target["passphrase"]
        else:
            entry["ansible_password"] = target["password"]
        become = (target.get("become") or "").strip().lower()
        if become and become not in ("none", "no", "false", "0"):
            entry["ansible_become"] = True
            entry["ansible_become_method"] = "sudo"
            entry["ansible_become_user"] = target.get("become_user") or "root"
            # 密码登录且明确用 sudo 时复用登录密码；免密提权不写该变量
            if target.get("password") and become in (
                    "sudo", "password", "sudo_password"):
                entry["ansible_become_password"] = target["password"]
        hosts[alias] = entry
    path = os.path.join(workdir, "inventory.yml")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        yaml.safe_dump({"all": {"hosts": hosts}}, fh,
                       allow_unicode=True, sort_keys=False)
    return path, aliases


def run_ansible(workdir, inventory, module, args, pattern="all",
                timeout=ANSIBLE_TIMEOUT):
    """执行一条 ansible ad-hoc 命令，返回 oneline 输出（stdout + stderr）。"""
    command = [
        _ansible_bin(), pattern, "-i", inventory, "-m", module,
        "-a", args, "--one-line", "--timeout", "30", "--forks", "10",
    ]
    env = dict(os.environ)
    env.update({
        "ANSIBLE_HOST_KEY_CHECKING": "False",
        "ANSIBLE_RETRY_FILES_ENABLED": "False",
        "ANSIBLE_DEPRECATION_WARNINGS": "False",
        "ANSIBLE_NOCOLOR": "1",
        "PYTHONIOENCODING": "utf-8",
    })
    try:
        proc = subprocess.run(
            command, cwd=workdir, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout)
    except FileNotFoundError:
        raise ProvisionError(
            "未找到 ansible 命令：请在后端环境安装 ansible-core，"
            "并确保 ansible 在 PATH 中") from None
    except subprocess.TimeoutExpired:
        raise ProvisionError(
            f"ansible 执行超时（{timeout} 秒），请检查目标机连通性") from None
    return (proc.stdout or "") + (proc.stderr or "")


_RESULT_LINE_RE = re.compile(
    r"^(\S+) \| (SUCCESS|CHANGED|FAILED|UNREACHABLE)(?:!)? => (.*)$")


def parse_host_results(text):
    """解析 oneline 输出为 {别名: {ok, changed, msg}}。

    行格式：`h0 | SUCCESS => {...}` / `h0 | FAILED! => {...}`。
    失败原因只取首行并截断，避免把敏感回显带进接口。
    """
    results = {}
    for line in (text or "").splitlines():
        match = _RESULT_LINE_RE.match(line.strip())
        if not match:
            continue
        alias, status, payload = match.groups()
        data = {}
        try:
            parsed = json.loads(payload)
            if isinstance(parsed, dict):
                data = parsed
        except ValueError:
            pass
        ok = status in ("SUCCESS", "CHANGED")
        changed = bool(data.get("changed"))
        message = str(data.get("msg") or data.get("stderr") or "")
        if not data:
            # 少数回调输出是 Python repr（单引号），用正则兜底
            changed = bool(re.search(
                r"['\"]changed['\"]\s*:\s*(?:true|True)", payload))
            found = re.search(
                r"['\"]msg['\"]\s*:\s*['\"](.*?)['\"]", payload)
            message = found.group(1) if found else ""
        if not ok and not message:
            message = payload
        message = message.splitlines()[0][:300] if message else ""
        results[alias] = {
            "ok": ok,
            "changed": changed,
            "msg": message,
        }
    return results


def _scrub(text, secrets):
    """把凭据从文本中抹掉，避免 ansible 回显进接口或日志。"""
    text = str(text or "")
    for secret in secrets:
        if secret:
            text = text.replace(str(secret), MASK)
    return text


def _tail(text, limit=300):
    text = " ".join(str(text or "").split())
    return text[:limit]


def _friendly_error(message, secrets=()):
    """抹掉凭据并补充常见环境问题的处理提示。"""
    text = _scrub(message, secrets)
    if "sshpass" in text.lower():
        text += ("（后端未安装 sshpass：密码登录需要它，"
                 "或改用 SSH 私钥凭证）")
    return text


def _read_fetched(dest, alias, config_path):
    """读取 fetch 取回的主机文件（flat=no 按主机别名建目录）。

    路径再做一次 realpath 归属校验，避免配置路径越出本次临时目录。
    """
    base = os.path.realpath(os.path.join(dest, alias))
    path = os.path.realpath(os.path.join(base, config_path.lstrip("/")))
    if not path.startswith(base + os.sep):
        return None
    if os.path.isfile(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    return None


# ---------------------------------------------------------------------------
# server：采集 / 回写 / 初始化
# ---------------------------------------------------------------------------

def _server_items(deploy_config, action, targets, config_path, service_name,
                  source):
    """server 型执行入口：解析凭证 → ansible 采集/下发 → 逐台结果。"""
    from django.core.exceptions import ImproperlyConfigured

    from apps.secret.services import resolve_host_credential

    results = []
    usable = []
    for host in targets:
        try:
            resolved, error = resolve_host_credential(
                host.get("resource"), host.get("value"), source=source)
        except ImproperlyConfigured as exc:
            raise ProvisionError(str(exc)) from None
        if error:
            results.append(_item(host, "failed", message=str(error)))
            continue
        resolved["label"] = host.get("label") or resolved.get("label") \
            or resolved["value"]
        usable.append(resolved)
    if not usable:
        return results

    secrets = [t.get("password") for t in usable]
    secrets += [t.get("passphrase") for t in usable]
    if action == "service_init" and not normalize_text(
            deploy_config.manage_config):
        for target in usable:
            results.append(_item(
                target, "failed",
                message="平台配置为空：请先在「编辑」中填写配置文件内容"))
        return results

    workdir = tempfile.mkdtemp(prefix="freeops-provision-")
    rows = []
    try:
        os.chmod(workdir, 0o700)
        inventory, aliases = write_inventory(workdir, usable)
        if action == "service_init":
            rows = _init_server(deploy_config, aliases, workdir, inventory,
                                config_path, service_name, secrets)
        else:
            rows = _read_server(deploy_config, aliases, workdir, inventory,
                                config_path, secrets)
    except (ProvisionError, OSError) as exc:
        rows = [_item(target, "failed", message=str(exc))
                for target in usable]
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    results.extend(rows)
    return results


def _read_server(deploy_config, aliases, workdir, inventory, config_path,
                 secrets):
    """比对/回写共用：fetch 采集各主机配置文件，在本机计算 diff。"""
    dest = os.path.join(workdir, "fetched")
    os.makedirs(dest, exist_ok=True)
    try:
        output = run_ansible(
            workdir, inventory, "fetch",
            f"src={config_path} dest={dest} flat=no")
    except ProvisionError as exc:
        return [_item(target, "failed", message=str(exc))
                for target in aliases.values()]
    parsed = parse_host_results(output)
    if not parsed:
        detail = _tail(_friendly_error(output, secrets)) or "ansible 无输出"
        return [_item(target, "failed",
                      message=f"ansible 执行失败：{detail}")
                for target in aliases.values()]

    expected = deploy_config.manage_config or ""
    expected_normalized = normalize_text(expected)
    rows = []
    for alias, target in aliases.items():
        result = parsed.get(alias) or {}
        content = _read_fetched(dest, alias, config_path)
        if content is None:
            message = result.get("msg") or \
                f"目标机不存在配置文件 {config_path}"
            rows.append(_item(
                target, "failed",
                message=_friendly_error(message, secrets)))
            continue
        diff = unified_diff(expected_normalized, content)
        rows.append(_item(
            target, "success", changed=bool(diff),
            expected=expected, actual=content, diff=diff,
            log=f"已采集 {config_path}"))
    return rows


def _init_server(deploy_config, aliases, workdir, inventory, config_path,
                 service_name, secrets):
    """服务初始化：下发配置文件，再由 systemd / supervisor 接管。"""
    expected = deploy_config.manage_config or ""
    source_file = os.path.join(workdir, "manage.conf")
    with open(source_file, "w", encoding="utf-8") as fh:
        fh.write(expected)

    rows = {}
    copied = []
    try:
        output = run_ansible(
            workdir, inventory, "copy",
            f"src={source_file} dest={config_path} mode=0644 backup=yes")
    except ProvisionError as exc:
        return [_item(target, "failed", expected=expected,
                      message=str(exc))
                for target in aliases.values()]
    parsed = parse_host_results(output)
    for alias, target in aliases.items():
        result = parsed.get(alias) or {}
        if not result.get("ok"):
            message = result.get("msg") or _tail(
                _friendly_error(output, secrets)) or "下发失败"
            rows[alias] = _item(
                target, "failed", expected=expected,
                message=_friendly_error(message, secrets),
                log=f"下发 {config_path} 失败")
            continue
        copied.append(alias)
        rows[alias] = _item(
            target, "success", expected=expected,
            changed=bool(result.get("changed")),
            log=f"已下发 {config_path}")

    if copied:
        _manage_service(deploy_config, aliases, copied, rows, workdir,
                        inventory, service_name, secrets)
    return [rows[alias] for alias in aliases]


def _manage_service(deploy_config, aliases, copied, rows, workdir, inventory,
                    service_name, secrets):
    """把已下发的主机纳入进程管理：重载配置、开机自启、重启服务。"""
    pattern = ",".join(copied)
    if deploy_config.manage_type == "supervisor":
        args = (
            "supervisorctl reread && supervisorctl update && "
            f"(supervisorctl restart {service_name} || "
            f"supervisorctl start {service_name}) && "
            f"supervisorctl status {service_name}")
        module = "shell"
        action = f"supervisorctl 重载并启动 {service_name}"
    else:
        args = (f"name={service_name} state=restarted enabled=yes "
                "daemon_reload=yes")
        module = "systemd"
        action = f"systemd 重载并启用 {service_name}"
    try:
        output = run_ansible(workdir, inventory, module, args,
                             pattern=pattern)
    except ProvisionError as exc:
        for alias in copied:
            rows[alias]["status"] = "failed"
            rows[alias]["message"] = f"{action} 失败：{exc}"
        return
    parsed = parse_host_results(output)
    fallback = _tail(_friendly_error(output, secrets)) or "管理器执行失败"
    for alias in copied:
        row = rows[alias]
        result = parsed.get(alias) or {}
        if result.get("ok"):
            row["status"] = "success"
            row["changed"] = True
            row["log"] = f"{row['log']}；{action} 成功"
            continue
        message = _friendly_error(result.get("msg") or fallback, secrets)
        lowered = message.lower()
        if "sudo" in lowered or "permission denied" in lowered:
            message += ("（请在该主机凭证中配置提权方式 sudo，"
                        "或改用有权限的账号）")
        row["status"] = "failed"
        row["message"] = f"{action} 失败：{message}"
        row["log"] = f"{row['log']}；{action} 失败"


# ---------------------------------------------------------------------------
# kube：规范化 / 采集 / 回写 / 初始化
# ---------------------------------------------------------------------------

# kind -> (kubernetes.client 中的 API 类名, 资源函数后缀)
KIND_API = {
    "deployment": ("AppsV1Api", "deployment"),
    "statefulset": ("AppsV1Api", "stateful_set"),
    "service": ("CoreV1Api", "service"),
    "configmap": ("CoreV1Api", "config_map"),
    "secret": ("CoreV1Api", "secret"),
    "ingress": ("NetworkingV1Api", "ingress"),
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


def _strip_nulls(value):
    """递归去掉 None：集群对象里的 null 默认值与平台未配置等价。"""
    if isinstance(value, dict):
        return {key: _strip_nulls(item)
                for key, item in value.items() if item is not None}
    if isinstance(value, list):
        return [_strip_nulls(item) for item in value]
    return value


def normalize_manifest(obj, mask_secret=False):
    """把 K8s 对象规范化为稳定 dict：剥 status 与 metadata 托管字段。

    mask_secret=True 时 Secret 的 data/stringData 值打码（保留键名），
    用于接口展示；写库仍使用未打码内容。
    """
    if not isinstance(obj, dict):
        return {}
    kind = obj.get("kind") or ""
    normalized = {
        "apiVersion": obj.get("apiVersion"),
        "kind": kind,
        "metadata": dict(obj.get("metadata") or {}),
        "spec": obj.get("spec"),
    }
    for key in ("data", "stringData", "binaryData", "type",
                "immutable", "rules", "subsets"):
        if key in obj:
            normalized[key] = obj[key]
    metadata = normalized["metadata"]
    for key in MANAGED_METADATA_KEYS:
        metadata.pop(key, None)
    annotations = metadata.get("annotations")
    if isinstance(annotations, dict):
        annotations = dict(annotations)
        for key in MANAGED_ANNOTATION_KEYS:
            annotations.pop(key, None)
        if annotations:
            metadata["annotations"] = annotations
        else:
            metadata.pop("annotations", None)
    result = _strip_nulls({key: value for key, value in normalized.items()
                           if value is not None})
    if mask_secret and kind == "Secret":
        for key in ("data", "stringData"):
            values = result.get(key)
            if isinstance(values, dict):
                result[key] = {name: MASK for name in values}
    return result


def dump_yaml(obj):
    return yaml.safe_dump(obj, allow_unicode=True, sort_keys=False,
                          default_flow_style=False)


def _comparison_view(obj):
    """比对视图：规范化后再去掉 namespace（定位信息，不参与内容比对）。

    Secret 的 stringData 是只写入字段、API 不回显，这里按 base64 编码
    归并到 data 后再比对，避免每次都被判定为有差异。
    """
    data = normalize_manifest(obj)
    metadata = data.get("metadata")
    if isinstance(metadata, dict):
        metadata.pop("namespace", None)
    if str(data.get("kind") or "").lower() == "secret":
        string_data = data.pop("stringData", None)
        if isinstance(string_data, dict) and string_data:
            encoded = dict(data.get("data") or {})
            for key, value in string_data.items():
                text = "" if value is None else str(value)
                encoded[key] = base64.b64encode(text.encode()).decode()
            data["data"] = encoded
        if isinstance(data.get("data"), dict) and not data["data"]:
            data.pop("data")
    return _strip_nulls(data)


def _project(expected, actual):
    """按平台配置的结构裁剪线上对象，忽略集群自动填充的默认字段。

    dict 只保留 expected 里的键；list 长度不一致时原样返回实际值，
    以便 diff 展示多出/缺少的元素；标量直接返回值（缺失为 None）。
    """
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return actual
        return {key: _project(value, actual.get(key))
                for key, value in expected.items()}
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return actual
        return [_project(left, right)
                for left, right in zip(expected, actual)]
    return actual


def _align_order(reference, value):
    """把 value 的键顺序调整为 reference 的顺序，用于生成无噪声 diff。

    两份 YAML 语义一致、只是键顺序不同时，dict 相等但文本 diff 会整段
    变红变绿；按平台配置的书写顺序重排线上对象后，diff 里只剩真实差异。
    """
    if isinstance(reference, dict) and isinstance(value, dict):
        ordered = {key: _align_order(reference[key], value[key])
                   for key in reference if key in value}
        for key, item in value.items():
            if key not in ordered:
                ordered[key] = item
        return ordered
    if isinstance(reference, list) and isinstance(value, list):
        return [
            _align_order(reference[index], item)
            if index < len(reference) else item
            for index, item in enumerate(value)
        ]
    return value


def _masked_view(obj):
    """比对展示视图：与 _comparison_view 一致，Secret 的 data 值打码。"""
    view = _comparison_view(obj)
    if str(view.get("kind") or "").lower() != "secret":
        return view
    view = dict(view)
    data = view.get("data")
    if isinstance(data, dict):
        view["data"] = {key: MASK for key in data}
    return view


def _doc_object(doc):
    """解析资源清单 YAML 为对象；失败抛 ProvisionError。"""
    try:
        obj = yaml.safe_load((doc or {}).get("yaml") or "")
    except yaml.YAMLError as exc:
        raise ProvisionError(f"资源清单 YAML 解析失败：{exc}") from None
    if not isinstance(obj, dict) or not obj:
        raise ProvisionError("资源清单 YAML 不是有效对象")
    if not obj.get("kind"):
        raise ProvisionError("资源清单 YAML 缺少 kind")
    return obj


def _find_doc(deploy_config, kind, name):
    for doc in deploy_config.manifest_docs or []:
        if str(doc.get("kind")) == kind and str(doc.get("name")) == name:
            return doc
    return None


def _kube_api(api_client, kind):
    """按 kind 构造 kubernetes API 客户端，返回 (api, 资源后缀)。"""
    from kubernetes import client

    spec = KIND_API.get(kind.lower())
    if spec is None:
        raise ProvisionError(
            f"暂不支持初始化 {kind} 资源（支持 Deployment / StatefulSet / "
            "Service / ConfigMap / Secret / Ingress）")
    api_class, resource = spec
    return getattr(client, api_class)(api_client), resource


def _read_live(api, resource, name, namespace, api_client):
    """读取集群 live 对象为 dict；不存在返回 None。"""
    from kubernetes.client.exceptions import ApiException

    try:
        obj = getattr(api, f"read_namespaced_{resource}")(
            name=name, namespace=namespace, _request_timeout=KUBE_TIMEOUT)
    except ApiException as exc:
        if exc.status == 404:
            return None
        raise
    return api_client.sanitize_for_serialization(obj)


def _read_kube(deploy_config, target, api_client, action):
    """比对/回写：读取 live 对象，按平台配置结构比对或回写。"""
    kind = target["kind"]
    name = target["name"]
    namespace = target.get("namespace") or "default"
    doc = _find_doc(deploy_config, kind, name)
    if doc is None:
        return _kube_item(target, "failed",
                          message="平台发布配置中不存在该资源文档")
    expected_obj = _doc_object(doc)
    masked = kind.lower() == "secret"
    doc_yaml = doc.get("yaml", "")

    api, resource = _kube_api(api_client, kind)
    live = _read_live(api, resource, name, namespace, api_client)
    if live is None:
        return _kube_item(
            target, "failed",
            message=f"集群 {namespace} 命名空间中不存在 {kind}/{name}")

    if action == "config_writeback":
        # 回写以集群实际内容覆盖平台，是否变更按规范化后的语义判定，
        # 不按文本判定：两边只是键顺序不同不算差异。
        # 写库用未打码内容，接口展示打码，避免 Secret 明文出网。
        real = normalize_manifest(live)
        real_yaml = dump_yaml(real)
        changed = _comparison_view(expected_obj) != _comparison_view(live)
        shown = normalize_manifest(live, mask_secret=masked)
        diff = ""
        if changed:
            from_view = _masked_view(expected_obj) if masked \
                else _comparison_view(expected_obj)
            to_view = _masked_view(live) if masked else _comparison_view(live)
            diff = unified_diff(
                dump_yaml(from_view),
                dump_yaml(_align_order(from_view, to_view)))
        row = _kube_item(
            target, "success", changed=changed, expected=doc_yaml,
            actual=dump_yaml(shown), diff=diff,
            message="Secret 内容存在差异（值已打码）"
            if masked and changed else "",
            log=f"已读取 {namespace} 中的 {kind}/{name}")
        # 内部字段：execute 用它覆盖库里的资源文档，返回前会移除
        row["writeback_yaml"] = real_yaml
        return row

    # 比对：只比对平台定义的字段结构，忽略集群自动填充的默认字段
    expected_view = _comparison_view(expected_obj)
    live_view = _comparison_view(live)
    projected = _project(expected_view, live_view)
    # 按平台配置的键顺序重排后再出 diff，避免兜底分支带出键顺序噪声
    projected = _align_order(expected_view, projected)
    changed = expected_view != projected
    shown_projected = normalize_manifest(projected, mask_secret=masked) \
        if masked else projected
    diff = ""
    if changed:
        diff = unified_diff(
            dump_yaml(normalize_manifest(expected_view,
                                         mask_secret=masked)
                      if masked else expected_view),
            dump_yaml(shown_projected))
    return _kube_item(
        target, "success", changed=changed, expected=doc_yaml,
        actual=dump_yaml(shown_projected), diff=diff,
        message="Secret 内容存在差异（值已打码）"
        if masked and changed else "",
        log=(f"已读取 {namespace} 中的 {kind}/{name}；"
             "按平台配置的字段结构比对，忽略集群自动填充字段"))


def _validate_init_body(kind, body):
    """下发前的硬性校验：给出可操作的中文原因，而不是裸 422。"""
    if kind.lower() == "ingress":
        spec = body.get("spec") or {}
        if not isinstance(spec, dict) or not (
                spec.get("rules") or spec.get("defaultBackend")):
            raise ProvisionError(
                "Ingress 未配置域名规则（spec.rules 为空）：K8s 要求至少"
                "配置一条 rules（host/path）或 defaultBackend，"
                "请在资源清单中补充后重试")


def _retag_image(image, tag):
    """把镜像地址的 tag 段替换为指定版本，保留仓库与镜像名。"""
    image = (image or "").strip()
    if not image:
        return image
    # 取最后一个 / 之后的一段，避免仓库地址里的端口冒号被当成 tag 分隔符
    name_part = image.rsplit("/", 1)[-1]
    if ":" in name_part:
        return image[: image.rfind(":")] + f":{tag}"
    return f"{image}:{tag}"


def _retag_workload_image(body, deploy_config, tag):
    """服务初始化下发前，把业务容器镜像 tag 替换为选中的发布版本。

    只处理 Deployment / StatefulSet；业务容器按容器名 == CMDB 系统名识别
    （与内置模板 - name: "{{ SYSTEM }}" 一致），找不到时回退替换镜像前缀
    为 {image_registry}/{system} 或 {system} 的容器。只改本次下发的 body，
    不写回库里的资源清单。
    """
    kind = (body.get("kind") or "").lower()
    if kind not in ("deployment", "statefulset"):
        return
    pod_spec = (((body.get("spec") or {}).get("template") or {})
                .get("spec") or {})
    containers = pod_spec.get("containers") or []
    if not isinstance(containers, list):
        return
    system = (deploy_config.app.system or "").strip()
    registry = (deploy_config.image_registry or "").strip().rstrip("/")
    prefixes = [p for p in (
        f"{registry}/{system}:" if registry and system else "",
        f"{system}:" if system else "",
    ) if p]

    def retag(container):
        image = container.get("image")
        if image:
            container["image"] = _retag_image(image, tag)

    for container in containers:
        if isinstance(container, dict) and container.get("name") == system \
                and system:
            retag(container)
            return
    for container in containers:
        if not isinstance(container, dict):
            continue
        image = str(container.get("image") or "")
        if any(image.startswith(p) for p in prefixes):
            retag(container)


def _ensure_kube_namespace(api_client, namespace):
    """下发前检查命名空间，仅在集群明确返回 404 时创建。"""
    from kubernetes import client
    from kubernetes.client.exceptions import ApiException

    api = client.CoreV1Api(api_client)
    try:
        current = api.read_namespace(
            name=namespace, _request_timeout=KUBE_TIMEOUT)
    except ApiException as exc:
        if exc.status != 404:
            raise
        try:
            api.create_namespace(
                body={"apiVersion": "v1", "kind": "Namespace",
                      "metadata": {"name": namespace}},
                _request_timeout=KUBE_TIMEOUT)
            return f"已创建命名空间 {namespace}"
        except ApiException as conflict:
            if conflict.status != 409:
                raise
            # 可能有其他初始化请求抢先创建，重新确认该命名空间可用。
            current = api.read_namespace(
                name=namespace, _request_timeout=KUBE_TIMEOUT)
    if current.status and current.status.phase == "Terminating":
        raise ProvisionError(f"命名空间 {namespace} 正在删除，请稍后重试")
    return f"命名空间 {namespace} 已存在"


def _init_kube(deploy_config, target, api_client, tag=None):
    """服务初始化：把资源文档 create / replace 到集群。

    先读 live 对象再决定动作：不存在才 create，内容一致直接跳过（不再
    无脑 replace，避免把未变更的资源也重新写一遍）；只有平台与集群存在
    真实差异时才 replace，保证多次初始化幂等。tag 为选中的发布版本，
    下发前替换业务容器镜像 tag。
    """
    kind = target["kind"]
    name = target["name"]
    doc = _find_doc(deploy_config, kind, name)
    if doc is None:
        return _kube_item(target, "failed",
                          message="平台发布配置中不存在该资源文档")
    body = _doc_object(doc)
    if tag:
        _retag_workload_image(body, deploy_config, tag)
    namespace = target.get("namespace") or "default"

    api, resource = _kube_api(api_client, kind)
    live = _read_live(api, resource, name, namespace, api_client)
    masked = kind.lower() == "secret"
    actual = dump_yaml(normalize_manifest(body, mask_secret=masked))
    if live is None:
        _validate_init_body(kind, body)
        getattr(api, f"create_namespaced_{resource}")(
            namespace=namespace, body=body,
            _request_timeout=KUBE_TIMEOUT)
        return _kube_item(
            target, "success", changed=True,
            expected=doc.get("yaml", ""), actual=actual,
            log=f"已在 {namespace} 中创建 {kind}/{name}")

    expected_view = _comparison_view(body)
    changed = expected_view != _project(
        expected_view, _comparison_view(live))
    if not changed:
        return _kube_item(
            target, "success", changed=False,
            expected=doc.get("yaml", ""), actual=actual,
            log=f"{kind}/{name} 已存在且内容一致，未做变更")

    _validate_init_body(kind, body)
    resource_version = (live.get("metadata") or {}).get("resourceVersion")
    if resource_version:
        body.setdefault("metadata", {})["resourceVersion"] = resource_version
    getattr(api, f"replace_namespaced_{resource}")(
        name=name, namespace=namespace, body=body,
        _request_timeout=KUBE_TIMEOUT)
    return _kube_item(
        target, "success", changed=True,
        expected=doc.get("yaml", ""),
        actual=actual,
        log=f"已更新 {namespace} 中的 {kind}/{name}")


def _kube_error(exc):
    from kubernetes.client.exceptions import ApiException

    if isinstance(exc, ApiException):
        detail = ""
        try:
            payload = json.loads(exc.body or "")
            if isinstance(payload, dict):
                detail = str(payload.get("message") or "")
        except (TypeError, ValueError):
            detail = str(exc.body or "")
        return _tail(f"K8s API 错误 {exc.status}："
                     f"{detail or exc.reason or '请求失败'}", 400)
    if isinstance(exc, ProvisionError):
        return str(exc)
    return _tail(str(exc) or exc.__class__.__name__, 300)


def _prepare_kube_namespaces(api_client, docs):
    """每个命名空间只检查一次，失败仅阻止对应资源的下发。"""
    logs, errors = {}, {}
    for namespace in dict.fromkeys(doc.get("namespace") or "default"
                                   for doc in docs):
        try:
            logs[namespace] = _ensure_kube_namespace(api_client, namespace)
        except Exception as exc:  # noqa: BLE001
            errors[namespace] = (
                f"准备命名空间 {namespace} 失败：{_kube_error(exc)}")
    return logs, errors


def _kube_items(deploy_config, action, docs, source, tag=None):
    """kube 型执行入口：解析集群凭证 → 逐资源 read / init。"""
    from django.core.exceptions import ImproperlyConfigured

    from apps.secret.services import kube_api_client, resolve_kube_credential

    from .kube_rollout import wait_for_workloads

    if not deploy_config.kube_cluster:
        return [_kube_item(target, "failed",
                           message="发布配置未选择 K8s 集群")
                for target in docs]
    try:
        conf, error = resolve_kube_credential(deploy_config.kube_cluster,
                                              source=source)
    except ImproperlyConfigured as exc:
        raise ProvisionError(str(exc)) from None
    if error:
        return [_kube_item(target, "failed", message=error)
                for target in docs]
    results = []
    try:
        with kube_api_client(conf) as api_client:
            namespace_logs, namespace_errors = {}, {}
            if action == "service_init":
                namespace_logs, namespace_errors = _prepare_kube_namespaces(
                    api_client, docs)
            for target in docs:
                namespace = target.get("namespace") or "default"
                if namespace in namespace_errors:
                    results.append(_kube_item(
                        target, "failed", message=namespace_errors[namespace]))
                    continue
                try:
                    if action == "service_init":
                        row = _init_kube(deploy_config, target, api_client,
                                         tag=tag)
                    else:
                        row = _read_kube(deploy_config, target, api_client,
                                         action)
                except Exception as exc:  # noqa: BLE001 单资源失败不影响其余
                    row = _kube_item(target, "failed", message=_kube_error(exc))
                namespace_log = namespace_logs.pop(namespace, "")
                if namespace_log:
                    row["log"] = f"{namespace_log}\n{row['log']}".rstrip()
                results.append(row)
            if action == "service_init":
                wait_for_workloads(api_client, docs, results)
    except Exception as exc:  # noqa: BLE001 连不上集群时逐项说明原因
        message = _kube_error(exc)
        return [_kube_item(target, "failed",
                           message=f"连接集群失败：{message}")
                for target in docs]
    return results


# ---------------------------------------------------------------------------
# 回写落库 / 汇总
# ---------------------------------------------------------------------------

def _apply_server_writeback(deploy_config, results):
    """配置回写：用第一台采集成功的主机内容覆盖平台 manage_config。"""
    usable = [row for row in results if row["status"] == "success"]
    if not usable:
        return False
    content = usable[0]["actual"]
    if normalize_text(deploy_config.manage_config) == normalize_text(content):
        return False
    deploy_config.manage_config = content
    deploy_config.save(update_fields=["manage_config", "updated_at"])
    return True


def _apply_kube_writeback(deploy_config, results):
    """配置回写：用 live 对象覆盖 manifest_docs 中同 kind+name 的文档。"""
    docs = list(deploy_config.manifest_docs or [])
    changed = False
    for row in results:
        if row["status"] != "success" or not row.get("changed"):
            continue
        content = row.get("writeback_yaml")
        if not content:
            continue
        for doc in docs:
            if f"{doc.get('kind')}/{doc.get('name')}" == row["target"]:
                doc["yaml"] = content
                changed = True
                break
    if not changed:
        return False
    deploy_config.manifest_docs = docs
    deploy_config.save(update_fields=["manifest_docs", "updated_at"])
    return True


def _remember_server_settings(deploy_config, *, name, path, service_name,
                              config_path):
    """记住用户显式覆盖的服务名/路径，与推导值相同的保持为空。

    保持为空可让默认值跟随 CMDB 系统名、管理方式变化而重新推导；
    只有真正偏离默认的取值才落库。
    """
    updates = []
    if service_name:
        value = "" if name == _derive_service_name(deploy_config) else name
        if getattr(deploy_config, "service_name", "") != value:
            deploy_config.service_name = value
            updates.append("service_name")
    if config_path:
        derived = _derive_config_path(deploy_config, name)
        value = "" if path == derived else path
        if getattr(deploy_config, "config_path", "") != value:
            deploy_config.config_path = value
            updates.append("config_path")
    if updates:
        deploy_config.save(update_fields=[*updates, "updated_at"])


def _summary(results):
    return {
        "total": len(results),
        "success": sum(1 for row in results if row["status"] == "success"),
        "failed": sum(1 for row in results if row["status"] == "failed"),
        "changed": sum(1 for row in results if row.get("changed")),
    }


def workload_failed(action, release_type, results):
    return action == "service_init" and release_type == "kube" and any(
        row["status"] == "failed" and row["target"].lower().startswith(
            ("deployment/", "statefulset/")) for row in results)


def _result_message(action, summary, saved, inconsistent):
    failed = summary["failed"]
    changed = summary["changed"]
    if action == "config_compare":
        if not summary["success"]:
            return "配置采集失败"
        if changed:
            text = f"{changed} 个目标与平台配置存在差异"
        else:
            text = "采集成功的目标均与平台配置一致"
        return text + (f"，{failed} 个目标采集失败" if failed else "")
    if action == "config_writeback":
        if saved:
            text = "线上配置已回写到平台"
            if inconsistent:
                text += "（各主机线上配置不一致，已回写第一台成功主机的配置）"
            return text + (f"，{failed} 个目标失败" if failed else "")
        if summary["success"]:
            text = "线上配置与平台一致，无需回写"
            return text + (f"，{failed} 个目标失败" if failed else "")
        return "未回写：没有采集成功的目标"
    if failed == 0:
        return "服务初始化完成"
    if summary["success"]:
        return f"服务初始化部分完成，{failed} 个目标失败"
    return "服务初始化失败"


def execute(deploy_config, action, *, hosts=None, docs=None, config_path=None,
            service_name=None, source="", tag_branch=None,
            build_version=None):
    """执行配置比对 / 配置回写 / 服务初始化，返回统一结果结构。

    hosts / docs 为目标子集（None 为全量）；config_path、service_name
    仅 server 型使用，None 时按 manage_type 与 CMDB 系统名推导。
    tag_branch 仅 service_init 使用：所选发布版本必须先在同 应用+区域+
    环境下构建成功。build_version 为构建产物版本号（镜像 tag / 包版本，
    约定 {分支或tag}_{commit 前八位}），缺省用 tag_branch；kube 型下发
    前用它替换业务容器镜像 tag。
    失败原因通过 ProvisionError 抛出（参数/凭证/目标解析类问题）。
    """
    if action not in ACTIONS:
        raise ProvisionError(
            "action 应为 config_compare / config_writeback / service_init")
    app = deploy_config.app
    source = source or f"cicd:provision:{deploy_config.id}"
    inconsistent = False
    saved = False

    tag = None
    if action == "service_init":
        tag = _require_built_version(deploy_config, tag_branch)
        tag = (build_version or "").strip() or tag

    if app.release_type == "kube":
        targets = resolve_kube_docs(deploy_config, docs)
        if not targets:
            raise ProvisionError(
                "发布配置没有可用的资源清单，请先「从模板创建」渲染资源清单")
        results = _kube_items(deploy_config, action, targets, source, tag=tag)
        if action == "config_writeback":
            saved = _apply_kube_writeback(deploy_config, results)
    else:
        targets = resolve_server_targets(deploy_config, hosts)
        if not targets:
            if hosts is not None:
                raise ProvisionError("请至少选择一台目标主机")
            raise ProvisionError(
                "没有可用的部署主机：请先在 CMDB 中维护系统与主机"
                "（虚拟机 / 物理机 / 云主机）的关联关系")
        name = validate_service_name(
            service_name or default_service_name(deploy_config))
        path = validate_config_path(
            config_path or default_config_path(deploy_config, name))
        # 显式传入且偏离推导值的服务名/路径落库，下次打开弹窗直接带出
        _remember_server_settings(
            deploy_config, name=name, path=path,
            service_name=service_name, config_path=config_path)
        results = _server_items(deploy_config, action, targets, path, name,
                                source)
        if action == "config_writeback":
            contents = {normalize_text(row["actual"])
                        for row in results if row["status"] == "success"}
            inconsistent = len(contents) > 1
            saved = _apply_server_writeback(deploy_config, results)

    summary = _summary(results)
    message = _result_message(action, summary, saved, inconsistent)
    if workload_failed(action, app.release_type, results):
        message = "服务初始化失败，工作负载未确认就绪，请查看执行日志"
    for row in results:
        row.pop("writeback_yaml", None)
    return {
        "action": action,
        "action_label": ACTION_LABELS[action],
        "release_type": app.release_type,
        "summary": summary,
        "message": message,
        "saved": saved,
        "results": results,
    }
