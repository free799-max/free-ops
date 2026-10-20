"""服务器目标执行器：subprocess 调 ansible ad-hoc CLI。

密码/私钥通过临时 inventory 与临时私钥文件传递（0600 + finally 清理），
不进命令行参数与日志。采集用 fetch 模块按树状目录取回各主机文件，
diff 统一在平台后端计算；下发用 copy + 管理器重读（不重启业务进程）。
"""

import json
import os
import re
import shutil
import subprocess
import tempfile

from ..services import resolve_host_credential
from .base import finish_item, prepare_items, start_item
from .diffutil import unified_diff

ANSIBLE_TIMEOUT = 120


def default_config_path(deploy_config):
    """配置文件路径缺省值：systemd → .service，supervisor → .conf。"""
    name = deploy_config.app.system
    if deploy_config.manage_type == "supervisor":
        return f"/etc/supervisor/conf.d/{name}.conf"
    return f"/etc/systemd/system/{name}.service"


def write_inventory(workdir, hosts):
    """生成 INI inventory：密码与私钥文件路径写在这里，不进命令行。"""
    lines = ["[targets]"]
    for host in hosts:
        vars_ = [f"ansible_host={host['addr']}",
                 f"ansible_port={host['port']}",
                 f"ansible_user={host['user']}"]
        if host["auth_type"] == "key":
            key_path = os.path.join(workdir, f"key-{host['value']}")
            with open(os.open(key_path, os.O_WRONLY | os.O_CREAT, 0o600),
                      "w") as f:
                content = host["key"]
                if not content.endswith("\n"):
                    content += "\n"
                f.write(content)
            vars_.append(f"ansible_ssh_private_key_file={key_path}")
            # 私钥口令：ansible 经 sshpass 读取该变量解锁 key（无口令时不写）
            if host.get("passphrase"):
                vars_.append(f"ansible_ssh_pass={host['passphrase']}")
        else:
            vars_.append(f"ansible_ssh_pass={host['password']}")
        become = host.get("become") or ""
        if become in ("sudo", "sudo_nopasswd"):
            vars_.append("ansible_become=true")
            vars_.append("ansible_become_method=sudo")
            vars_.append(f"ansible_become_user={host.get('become_user') or 'root'}")
            # sudo 需要密码时复用登录密码；免密提权不写该变量
            if become == "sudo" and host.get("password"):
                vars_.append(f"ansible_become_password={host['password']}")
        lines.append(f"{host['value']} " + " ".join(vars_))
    path = os.path.join(workdir, "inventory.ini")
    with open(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
        f.write("\n".join(lines) + "\n")
    return path


def run_ansible(workdir, inventory, module, args, pattern="targets"):
    """执行一条 ansible ad-hoc 命令，返回 --one-line 结果文本。"""
    cmd = ["ansible", pattern, "-i", inventory, "-m", module,
           "-a", args, "--one-line", "--timeout", "30"]
    env = dict(os.environ)
    env["ANSIBLE_HOST_KEY_CHECKING"] = "False"
    env["ANSIBLE_DEPRECATION_WARNINGS"] = "False"
    try:
        proc = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True,
                              text=True, timeout=ANSIBLE_TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"ansible 执行超时（{ANSIBLE_TIMEOUT}s）"
    return proc.stdout + proc.stderr


def parse_host_results(text):
    """解析 --one-line 输出为 {主机: {ok, changed, msg}}。

    行格式：`host | SUCCESS => {...}` / `host | FAILED! => {...}` /
    `host | UNREACHABLE! => {...}`；msg 截取首行，避免敏感回显落库。
    """
    results = {}
    for line in text.splitlines():
        m = re.match(r"^(\S+) \| (SUCCESS|FAILED|UNREACHABLE)(?:!)? => (.*)$",
                     line)
        if not m:
            continue
        host, status, payload = m.groups()
        ok = status == "SUCCESS"
        msg = ""
        if not ok:
            mm = re.search(r'"msg":\s*"((?:[^"\\]|\\.)*)"', payload)
            if mm:
                try:
                    msg = json.loads(f'"{mm.group(1)}"')
                except ValueError:
                    msg = mm.group(1)
            else:
                msg = payload
            msg = msg.splitlines()[0][:300] if msg else payload[:300]
        results[host] = {"ok": ok, "changed": '"changed": true' in payload,
                         "msg": msg}
    return results


def run(task):
    params = task.params or {}
    hosts = params.get("hosts") or []
    config_path = (params.get("config_path") or "").strip() \
        or default_config_path(task.deploy_config)
    targets, missing = {}, []
    for h in hosts:
        value = str(h.get("value") or "")
        target, error = resolve_host_credential(h.get("resource"), value,
                                                source=f"task:{task.id}")
        if error:
            missing.append((value, str(h.get("label") or value), error))
        else:
            targets[value] = target
    items = prepare_items(task)
    items_by_target = {i.target: i for i in items}
    # 凭证缺失的主机直接标记失败（写明缺哪个字段），不影响其余目标
    for value, label, error in missing:
        item = items_by_target.pop(value, None)
        if item is not None:
            start_item(item)
            finish_item(item, "failed", message=error)
    items = [items_by_target[v] for v in targets if v in items_by_target]
    if not items:
        return

    workdir = tempfile.mkdtemp(prefix=f"task-{task.id}-")
    try:
        os.chmod(workdir, 0o700)
        inventory = write_inventory(workdir, list(targets.values()))
        if task.task_type == "service_init":
            _run_init(task, items, targets, workdir, inventory, config_path)
        else:
            _run_fetch(task, items, targets, workdir, inventory, config_path)
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def _run_fetch(task, items, targets, workdir, inventory, config_path):
    """比对/回写共用：fetch 采集各主机配置文件，再按任务类型落库。"""
    dest = os.path.join(workdir, "fetched")
    os.mkdir(dest)
    output = run_ansible(workdir, inventory, "fetch",
                         f"src={config_path} dest={dest} flat=no")
    results = parse_host_results(output)
    writeback = task.task_type == "config_writeback"
    expected = task.deploy_config.manage_config or ""
    for item in items:
        start_item(item)
        host = targets[item.target]
        result = results.get(item.target,
                             {"ok": False, "msg": "ansible 无该主机结果"})
        content = _read_fetched(dest, item.target, host["addr"], config_path)
        if not result["ok"] and content is None:
            finish_item(item, "failed",
                        message=result["msg"]
                                or f"抓取失败：{config_path} 不存在")
            continue
        if content is None:
            finish_item(item, "failed",
                        message=f"目标机不存在配置文件 {config_path}")
            continue
        old = expected
        item.expected = old
        diff = unified_diff(old, content)
        if writeback:
            # 回写：线上内容覆盖平台；actual 存新值供联动更新
            finish_item(item, "success", actual=content, diff=diff,
                        changed=content != old,
                        log="已抓取线上配置，回写平台配置")
        else:
            finish_item(item, "success", actual=content, diff=diff,
                        changed=bool(diff),
                        log=f"已抓取 {config_path}")


def _read_fetched(dest, value, addr, config_path):
    """读取 fetch 按树状目录取回的主机文件；ansible 优先以主机名建目录。"""
    for dirname in (value, addr):
        path = os.path.join(dest, dirname, config_path.lstrip("/"))
        if os.path.isfile(path):
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.read()
    return None


def _run_init(task, items, targets, workdir, inventory, config_path):
    """服务初始化：下发平台配置 + 管理器重读（不重启业务进程）。"""
    expected = task.deploy_config.manage_config or ""
    src = os.path.join(workdir, "expected.conf")
    with open(src, "w", encoding="utf-8") as f:
        f.write(expected)
    output = run_ansible(workdir, inventory, "copy",
                         f"src={src} dest={config_path} mode=0644")
    results = parse_host_results(output)
    ok_hosts = []
    for item in items:
        start_item(item)
        result = results.get(item.target,
                             {"ok": False, "changed": False,
                              "msg": "ansible 无该主机结果"})
        if not result["ok"]:
            finish_item(item, "failed", message=result["msg"] or "下发失败")
            continue
        ok_hosts.append(item.target)
        finish_item(item, "success", expected=expected,
                    changed=result["changed"], log=f"已下发 {config_path}")
    if not ok_hosts:
        return
    # 全部下发成功的主机执行管理器重读
    pattern = ",".join(ok_hosts)
    if task.deploy_config.manage_type == "supervisor":
        output = run_ansible(workdir, inventory, "command",
                             "supervisorctl reread && supervisorctl update",
                             pattern=pattern)
        action = "supervisorctl reread/update"
    else:
        output = run_ansible(workdir, inventory, "systemd",
                             "daemon_reload=true", pattern=pattern)
        action = "systemd daemon-reload"
    results = parse_host_results(output)
    for value in ok_hosts:
        item = next(i for i in items if i.target == value)
        result = results.get(value, {"ok": False, "msg": "ansible 无该主机结果"})
        item.log = (item.log + f"；{action} "
                    + ("成功" if result["ok"] else f"失败：{result['msg']}")
                    ).strip("；")
        if not result["ok"]:
            item.status = "failed"
            item.message = f"{action} 失败：{result['msg']}"
        item.save(update_fields=["status", "message", "log"])
