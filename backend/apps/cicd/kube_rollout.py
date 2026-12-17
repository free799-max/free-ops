"""服务初始化完成下发后，等待工作负载就绪并收集失败现场。"""

import re
import time

# 同一次初始化的所有工作负载共用等待时间，给失败诊断预留请求时间。
ROLLOUT_TIMEOUT = 120
POLL_INTERVAL = 3
DIAGNOSTIC_TIMEOUT = 25
REQUEST_TIMEOUT = (2, 5)


def _rollout_state(kind, obj):
    """返回就绪状态、进度说明和控制器报告的失败原因。"""
    metadata = obj.get("metadata") or {}
    spec = obj.get("spec") or {}
    status = obj.get("status") or {}
    desired = spec.get("replicas", 1)
    ready = status.get("readyReplicas", 0)
    updated = status.get("updatedReplicas", 0)
    progress = f"就绪 {ready}/{desired}，已更新 {updated}/{desired}"
    if metadata.get("deletionTimestamp"):
        return False, progress, "工作负载正在删除"
    if (status.get("observedGeneration") or 0) < metadata.get("generation", 1):
        return False, f"{progress}，控制器尚未处理最新配置", ""

    for condition in status.get("conditions") or []:
        if ((condition.get("type") == "Progressing"
             and condition.get("status") == "False"
             and condition.get("reason") == "ProgressDeadlineExceeded")
                or (condition.get("type") == "ReplicaFailure"
                    and condition.get("status") == "True")):
            reason = condition.get("reason") or condition["type"]
            return False, progress, f"{reason} {condition.get('message', '')}".strip()

    complete = status.get("replicas", 0) == desired and ready == desired
    if desired == 0:
        return complete, "期望副本数为 0，无需启动" if complete else progress, ""

    if kind == "deployment":
        available = status.get("availableReplicas", 0)
        progress += f"，可用 {available}/{desired}"
        complete = complete and updated == desired and available == desired
    else:
        # 分区更新时，低于 partition 的副本按配置保留原版本。
        strategy = spec.get("updateStrategy") or {}
        partition = (strategy.get("rollingUpdate") or {}).get("partition", 0)
        complete = complete and updated >= desired - partition
        if not partition:
            complete = complete and (
                status.get("currentRevision") == status.get("updateRevision"))
        if spec.get("minReadySeconds"):
            complete = complete and status.get("availableReplicas", 0) == desired
    return complete, progress, ""


def _error(exc):
    # 限制错误回显，避免输出客户端请求头或整段响应对象。
    if getattr(exc, "status", None):
        return f"K8s API {exc.status} {exc.reason or ''}".strip()
    return _redact(str(exc)[:300]) or type(exc).__name__


def _redact(text):
    """遮盖容器输出和事件中常见的凭据字段。"""
    text = re.sub(r"(?i)((?:bearer|basic)[ \t]+)\S+", r"\1******", text)
    return re.sub(
        r"""(?i)((?:password|passwd|token|secret|api[_-]?key|authorization)["']?\s*[:=]\s*)"""
        r"""(?:"[^"\n]*"|'[^'\n]*'|[^\s,;]+)""", r"\1******", text)


def _owned_by(obj, uids):
    refs = obj.get("metadata", {}).get("ownerReferences") or []
    return any(ref.get("controller") and ref.get("uid") in uids for ref in refs)


def _pod_details(namespace, pod, core, read):
    """列出未就绪原因，优先保留崩溃前一次运行的日志。"""
    lines = []
    name = pod["metadata"]["name"]
    status = pod.get("status") or {}
    lines.append(f"Pod {namespace}/{name} · {status.get('phase', 'Unknown')} "
                 f"{status.get('reason', '')} {status.get('message', '')}".strip())
    for condition in status.get("conditions") or []:
        if condition.get("status") == "False" and condition.get("message"):
            lines.append(f"{condition.get('reason', '')} {condition['message']}")
    init = status.get("initContainerStatuses") or []
    containers = [c for c in init if (
        (c.get("state") or {}).get("terminated") or {}).get("reason") != "Completed"]
    containers.extend(status.get("containerStatuses") or [])
    for container in containers:
        state = container.get("state") or {}
        terminated = state.get("terminated") or {}
        if container.get("ready"):
            continue
        detail = state.get("waiting") or terminated or {}
        restarts = container.get("restartCount", 0)
        cname = container["name"]
        lines.append(f"容器 {cname} · 重启 {restarts} 次 "
                     f"{detail.get('reason', '')} {detail.get('message', '')}".strip())
        last = (container.get("lastState") or {}).get("terminated") or terminated
        if last:
            lines.append(f"退出码 {last.get('exitCode')} {last.get('reason', '')} "
                         f"{last.get('message', '')}".strip())
        for previous in ([True, False] if restarts else [False]):
            if not previous and state.get("waiting"):
                continue
            label = "上次容器日志" if previous else "当前容器日志"
            text = read(label, core.read_namespaced_pod_log, name=name,
                        container=cname, previous=previous, tail_lines=80,
                        limit_bytes=8192)
            if text:
                lines.append(f"--- {cname} {label} ---\n{str(text)[-8192:].rstrip()}")
    return lines


def _diagnose(api_client, apps, namespace, kind, obj, deadline):
    """只读取当前工作负载控制的 Pod，诊断权限不足时保留原始失败原因。"""
    from kubernetes import client

    core = client.CoreV1Api(api_client)
    lines = []
    uid = obj.get("metadata", {}).get("uid")
    if not uid:
        return "缺少工作负载 UID，无法定位所属 Pod"

    def read(label, method, **kwargs):
        if time.monotonic() >= deadline:
            return None
        try:
            value = method(namespace=namespace, _request_timeout=REQUEST_TIMEOUT,
                           **kwargs)
            return api_client.sanitize_for_serialization(value)
        except Exception as exc:  # 单项诊断失败不影响其余日志
            lines.append(f"[WARN] 读取{label}失败：{_error(exc)}")
            return None

    def events(target_uid):
        if not target_uid:
            return
        result = read("事件", core.list_namespaced_event,
                      field_selector=f"involvedObject.uid={target_uid},type=Warning")
        items = (result or {}).get("items") or []
        for item in items[-5:]:
            lines.append(f"[WARN] {item.get('reason', '')} "
                         f"{item.get('message', '')[:600]}")

    labels = obj.get("spec", {}).get("selector", {}).get("matchLabels") or {}
    selector = ",".join(f"{key}={value}" for key, value in labels.items())
    owners = {uid}
    if kind == "deployment":
        replicas = read("ReplicaSet", apps.list_namespaced_replica_set,
                        label_selector=selector)
        owners = {rs["metadata"]["uid"] for rs in (replicas or {}).get("items", [])
                  if _owned_by(rs, {uid}) and rs.get("spec", {}).get("replicas", 1)}
    pods = []
    if owners:
        result = read("Pod", core.list_namespaced_pod, label_selector=selector)
        pods = [pod for pod in (result or {}).get("items", [])
                if _owned_by(pod, owners)
                and not pod["metadata"].get("deletionTimestamp")
                and not any(c.get("type") == "Ready" and c.get("status") == "True"
                            for c in pod.get("status", {}).get("conditions") or [])]
    if not pods:
        lines.append("没有可供诊断的异常 Pod，检查控制器事件")
        events(uid)
        if kind == "deployment":
            for owner in sorted(owners)[:2]:
                events(owner)

    for pod in pods[:3]:
        lines.extend(_pod_details(namespace, pod, core, read))
        events(pod["metadata"].get("uid"))
    if time.monotonic() >= deadline:
        lines.append("[WARN] 诊断时间已用完，部分日志未获取")
    return _redact("\n".join(lines))[:32768]


def wait_for_workloads(api_client, targets, results):
    """在所有资源下发后轮询，原地更新对应结果，保持顺序和实际变更记录。"""
    from kubernetes import client

    pending = [(target, row) for target, row in zip(targets, results)
               if row["status"] == "success"
               and target["kind"].lower() in ("deployment", "statefulset")]
    if not pending:
        return
    apps = client.AppsV1Api(api_client)
    deadline = time.monotonic() + ROLLOUT_TIMEOUT
    failed = []
    while pending:
        waiting = []
        for target, row in pending:
            kind = target["kind"].lower()
            namespace = target.get("namespace") or "default"
            read = (apps.read_namespaced_deployment if kind == "deployment"
                    else apps.read_namespaced_stateful_set)
            try:
                live = read(name=target["name"], namespace=namespace,
                            _request_timeout=REQUEST_TIMEOUT)
                obj = api_client.sanitize_for_serialization(live)
                ready, progress, error = _rollout_state(kind, obj)
            except Exception as exc:
                row.update(status="failed", message=f"启动状态检查失败：{_error(exc)}")
                continue
            if ready:
                row["log"] += f"\n[OK] {row['target']} · {progress}"
            elif error or time.monotonic() >= deadline:
                reason = error or f"等待启动超时（{ROLLOUT_TIMEOUT} 秒）"
                row.update(status="failed", message=_redact(f"{reason}，{progress}"))
                failed.append((row, namespace, kind, obj))
            else:
                waiting.append((target, row))
        pending = waiting
        if pending:
            time.sleep(min(POLL_INTERVAL, max(0, deadline - time.monotonic())))

    diagnostic_deadline = time.monotonic() + DIAGNOSTIC_TIMEOUT
    for row, namespace, kind, obj in failed:
        try:
            detail = _diagnose(api_client, apps, namespace, kind, obj,
                               diagnostic_deadline)
        except Exception as exc:
            detail = f"[WARN] 启动诊断失败：{_error(exc)}"
        row["log"] += f"\n{detail}"
