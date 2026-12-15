"""CI/CD 工具：应用查询、发布历史、发布预览（写操作走确认流）。"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .base import (
    Tool, ToolContext, ToolError, api_get, api_post, truncate_text,
)

ACTION_LABELS = {"build": "构建", "release": "发布", "back": "回退"}


def _int(value, name: str) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ToolError(f"{name} 必须是整数")


async def list_apps(ctx: ToolContext, args: dict) -> dict:
    params = {"page": 1, "page_size": 20}
    for key in ("search", "release_type", "dev_stage"):
        if args.get(key):
            params[key] = args[key]
    if args.get("page"):
        params["page"] = _int(args["page"], "page")
    data = await api_get(ctx, "/api/cicd/app-configs/", params=params)
    rows = (data or {}).get("list") or []
    picked = []
    for row in rows[:20]:
        picked.append({
            "id": row.get("id"),
            "name": row.get("name"),
            "project": row.get("project"),
            "system": row.get("system"),
            "release_type": row.get("release_type"),
            "dev_stage": row.get("dev_stage"),
            "is_offline": row.get("is_offline"),
            "pipeline_name": row.get("pipeline_name"),
        })
    return {
        "total": (data or {}).get("total", len(rows)),
        "rows": picked,
        "truncated": len(rows) > 20,
    }


async def get_app(ctx: ToolContext, args: dict) -> dict:
    app_id = _int(args.get("app_id"), "app_id")
    detail = await api_get(
        ctx, f"/api/cicd/app-configs/{app_id}/detail-config/"
    )
    deploy_configs = []
    for cfg in detail.get("deploy_configs") or []:
        deploy_configs.append({
            "origin": cfg.get("origin"),
            "env": cfg.get("env"),
            "manage_type": cfg.get("manage_type"),
            "image_registry": cfg.get("image_registry"),
            "kube_cluster": cfg.get("kube_cluster"),
            "replicas": cfg.get("replicas"),
            "deploy_targets": cfg.get("deploy_targets") or [],
        })
    # 环境变量只给 key，不给 value，避免密钥进上下文
    env_vars = [
        {"key": item.get("key"), "description": item.get("description")}
        for item in (detail.get("env_vars") or [])
    ]
    return {
        "id": detail.get("id"),
        "name": detail.get("name"),
        "project": detail.get("project"),
        "system": detail.get("system"),
        "release_type": detail.get("release_type"),
        "dev_stage": detail.get("dev_stage"),
        "git_url": detail.get("git_url"),
        "pipeline_name": detail.get("pipeline_name"),
        "description": detail.get("description"),
        "deploy_configs": deploy_configs,
        "env_vars": env_vars[:50],
    }


async def list_git_refs(ctx: ToolContext, args: dict) -> dict:
    app_id = _int(args.get("app_id"), "app_id")
    data = await api_get(ctx, f"/api/cicd/app-configs/{app_id}/git-refs/")
    branches = data.get("branches") or []
    tags = data.get("tags") or []
    commits = data.get("commits") or {}
    return {
        "app_id": app_id,
        "branches": branches[:30],
        "tags": tags[:30],
        "commits": {ref: (sha or "")[:8] for ref, sha in list(commits.items())[:50]},
        "branch_count": len(branches),
        "tag_count": len(tags),
        "truncated": len(branches) > 30 or len(tags) > 30,
    }


async def list_release_plans(ctx: ToolContext, args: dict) -> dict:
    app_id = _int(args.get("app_id"), "app_id")
    params = {"app": app_id, "page_size": 20}
    for key in ("origin", "env", "status"):
        if args.get(key):
            params[key] = args[key]
    data = await api_get(ctx, "/api/cicd/release-plans/", params=params)
    rows = (data or {}).get("list") or []
    return {
        "total": (data or {}).get("total", len(rows)),
        "rows": [
            {
                "id": row.get("id"),
                "name": row.get("name"),
                "origin": row.get("origin"),
                "env": row.get("env"),
                "tag_branch": row.get("tag_branch"),
                "status": row.get("status"),
                "latest_record": row.get("latest_record"),
                "auto_plan": "-初始化" in (row.get("name") or ""),
            }
            for row in rows[:20]
        ],
    }


async def release_history(ctx: ToolContext, args: dict) -> dict:
    params = {"page": 1, "page_size": 20}
    if args.get("app_id"):
        params["plan__app"] = _int(args["app_id"], "app_id")
    for key in ("origin", "env"):
        if args.get(key):
            params[f"plan__{key}"] = args[key]
    for key in ("action", "status"):
        if args.get(key):
            params[key] = args[key]
    if args.get("since"):
        params["triggered_at_after"] = args["since"]
    if args.get("page"):
        params["page"] = _int(args["page"], "page")
    data = await api_get(
        ctx, "/api/cicd/release-records/", params=params, timeout=8
    )
    rows = (data or {}).get("list") or []
    picked = []
    for row in rows[:20]:
        picked.append({
            "id": row.get("id"),
            "plan_name": row.get("plan_name"),
            "project": row.get("project"),
            "system": row.get("system"),
            "origin": row.get("origin"),
            "env": row.get("env"),
            "action": row.get("action"),
            "action_label": row.get("action_label"),
            "tag_branch": row.get("tag_branch"),
            "status": row.get("status"),
            "status_label": row.get("status_label"),
            "triggered_by_name": row.get("triggered_by_name"),
            "triggered_at": row.get("triggered_at"),
            "duration": row.get("duration"),
            "message": truncate_text(row.get("message") or "", 200),
        })
    return {
        "total": (data or {}).get("total", len(rows)),
        "rows": picked,
        "truncated": len(rows) > 20,
    }


async def get_release(ctx: ToolContext, args: dict) -> dict:
    record_id = _int(args.get("record_id"), "record_id")
    row = await api_get(ctx, f"/api/cicd/release-records/{record_id}/")
    return {
        "id": row.get("id"),
        "plan_name": row.get("plan_name"),
        "origin": row.get("origin"),
        "env": row.get("env"),
        "action": row.get("action"),
        "tag_branch": row.get("tag_branch"),
        "status": row.get("status"),
        "message": truncate_text(row.get("message") or "", 500),
        "triggered_by_name": row.get("triggered_by_name"),
        "triggered_at": row.get("triggered_at"),
        "finished_at": row.get("finished_at"),
        "duration": row.get("duration"),
        "jenkins_build_url": row.get("jenkins_build_url"),
    }


async def release_log(ctx: ToolContext, args: dict) -> dict:
    record_id = _int(args.get("record_id"), "record_id")
    start = max(_int(args.get("start") or 0, "start"), 0)
    data = await api_get(
        ctx,
        f"/api/cicd/release-records/{record_id}/log/",
        params={"start": start},
        timeout=15,
    )
    text = data.get("text") or ""
    return {
        "record_id": record_id,
        "status": data.get("status"),
        "next_start": data.get("size"),
        "more": data.get("more"),
        "text": text[-8000:],
        "truncated": len(text) > 8000,
    }


async def _find_deploy_config(detail: dict, origin: str, env: str):
    for cfg in detail.get("deploy_configs") or []:
        if cfg.get("origin") == origin and cfg.get("env") == env:
            return cfg
    return None


async def prepare_release(ctx: ToolContext, args: dict) -> dict:
    """只读预检 + 落一条待确认动作，不触发任何构建。"""
    from apps.assistant.models import AssistantPendingAction

    app_id = _int(args.get("app_id"), "app_id")
    origin = (args.get("origin") or "").strip()
    env = (args.get("env") or "").strip()
    action = (args.get("action") or "").strip()
    if not origin or not env:
        raise ToolError("origin / env 不能为空，可先调用 cicd_get_app 查看部署配置")
    if action not in ACTION_LABELS:
        raise ToolError("action 只能是 build / release / back")

    detail = await api_get(ctx, f"/api/cicd/app-configs/{app_id}/detail-config/")
    deploy_cfg = await _find_deploy_config(detail, origin, env)
    if deploy_cfg is None:
        envs = [
            f"{cfg.get('origin')}/{cfg.get('env')}"
            for cfg in (detail.get("deploy_configs") or [])
        ]
        raise ToolError(
            f"应用 {detail.get('name')} 没有 {origin}/{env} 的部署配置，可用："
            + "、".join(envs or ["无"])
        )

    warnings = []
    targets = deploy_cfg.get("deploy_targets") or []
    deploy_hosts = args.get("deploy_hosts")
    if deploy_hosts:
        if not isinstance(deploy_hosts, list):
            raise ToolError("deploy_hosts 必须是 [{resource,value,label}] 数组")
    elif detail.get("release_type") == "server" and action in ("release", "back"):
        deploy_hosts = targets
        if targets:
            warnings.append(f"未指定主机，默认部署全部 {len(targets)} 台")
        else:
            raise ToolError("该应用没有可部署主机，请先在 CMDB 维护系统与主机关系")

    plans = await api_get(
        ctx,
        "/api/cicd/release-plans/",
        params={"app": app_id, "origin": origin, "env": env,
                "status": "draft", "page_size": 20},
    )
    plan_rows = (plans or {}).get("list") or []
    tag_branch = (args.get("tag_branch") or "").strip()
    plan = None
    for row in plan_rows:
        if tag_branch and row.get("tag_branch") == tag_branch:
            plan = row
            break
    if plan is None and plan_rows:
        plan = plan_rows[0]
        if not tag_branch:
            tag_branch = plan.get("tag_branch") or ""
    if plan is None and plan_rows:
        plan = plan_rows[0]

    plan_id = plan.get("id") if plan else None
    plan_will_be_created = plan_id is None

    if not tag_branch:
        raise ToolError(
            "未确定版本，请先调用 cicd_list_git_refs 获取分支/标签后再指定 tag_branch"
        )
    if env == "prod" and plan and plan.get("tag_branch") \
            and tag_branch != plan.get("tag_branch"):
        warnings.append(
            f"生产环境固定使用发布单版本 {plan.get('tag_branch')}，已按发布单版本执行"
        )
        tag_branch = plan.get("tag_branch")

    if env == "prod" and action == "release":
        if plan_id is None:
            return {
                "ok": False,
                "reason": "生产发布需要先在同一个发布单上完成构建，当前没有草稿发布单",
                "suggestion": "先执行 action=build（会新建发布单），成功后再 release",
            }
        builds = await api_get(
            ctx,
            "/api/cicd/release-records/",
            params={"plan": plan_id, "action": "build", "status": "success",
                    "page_size": 1},
            timeout=8,
        )
        if not (builds or {}).get("total"):
            return {
                "ok": False,
                "reason": "该发布单还没有成功的构建记录，生产发布会失败",
                "suggestion": "先执行 action=build，构建成功后再 release",
            }

    ttl = int(getattr(settings, "ASSISTANT_ACTION_TTL", 600))
    title = f"{ACTION_LABELS[action]} {detail.get('name')} → {env}"
    payload = {
        "app_id": app_id,
        "app_name": detail.get("name"),
        "origin": origin,
        "env": env,
        "action": action,
        "tag_branch": tag_branch,
        "deploy_hosts": deploy_hosts or [],
        "plan_id": plan_id,
        "plan_will_be_created": plan_will_be_created,
    }
    pending = await AssistantPendingAction.objects.acreate(
        session=ctx.session,
        user=ctx.user,
        tool_name="cicd_prepare_release",
        title=title,
        payload=payload,
        warnings=warnings,
        expires_at=timezone.now() + timedelta(seconds=ttl),
    )

    details = [
        {"label": "应用", "value": detail.get("name")},
        {"label": "环境", "value": f"{origin} / {env}"},
        {"label": "动作", "value": ACTION_LABELS[action]},
        {"label": "版本", "value": tag_branch},
        {"label": "发布单", "value": (
            f"#{plan_id} {plan.get('name')}" if plan_id else "将新建"
        )},
    ]
    if deploy_hosts:
        labels = [item.get("label") or item.get("value") for item in deploy_hosts]
        details.append({
            "label": "目标主机",
            "value": f"{len(labels)} 台：" + "、".join(labels[:10])
            + ("…" if len(labels) > 10 else ""),
        })

    return {
        "ok": True,
        "action_id": str(pending.id),
        "preview": {
            "title": title,
            "details": details,
            "warnings": warnings,
            "expires_in": ttl,
        },
        "summary": "已生成发布预览，必须等待用户在界面上点击确认后才能执行，"
                   "不要自行假定已确认。",
    }


TOOLS = [
    Tool(
        name="cicd_list_apps",
        description=(
            "搜索应用配置，按名称/项目/系统模糊匹配，可按 release_type、dev_stage 过滤。"
            "返回应用 id、名称、项目、系统、部署类型。发布前先找到应用。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "search": {"type": "string"},
                "release_type": {"type": "string", "enum": ["server", "kube"]},
                "dev_stage": {"type": "string", "enum": ["TEST", "PROD"]},
                "page": {"type": "integer", "minimum": 1},
            },
        },
        handler=list_apps,
    ),
    Tool(
        name="cicd_get_app",
        description=(
            "查看应用详情：部署配置（origin/env、目标主机）、流水线、Git 地址、"
            "环境变量 key（不含值）。发布前用它确认环境和主机。"
        ),
        parameters={
            "type": "object",
            "properties": {"app_id": {"type": "integer"}},
            "required": ["app_id"],
        },
        handler=get_app,
    ),
    Tool(
        name="cicd_list_git_refs",
        description="查询应用可发布的分支、标签和 commit 前 8 位。",
        parameters={
            "type": "object",
            "properties": {"app_id": {"type": "integer"}},
            "required": ["app_id"],
        },
        handler=list_git_refs,
    ),
    Tool(
        name="cicd_list_release_plans",
        description="查询应用的发布单（草稿/已发布），发布时优先复用 draft 计划。",
        parameters={
            "type": "object",
            "properties": {
                "app_id": {"type": "integer"},
                "origin": {"type": "string"},
                "env": {"type": "string"},
                "status": {"type": "string", "enum": ["draft", "ready", "released"]},
            },
            "required": ["app_id"],
        },
        handler=list_release_plans,
    ),
    Tool(
        name="cicd_release_history",
        description=(
            "查询发布历史，可按应用/环境/动作/状态/起始时间过滤，返回时间、状态、"
            "操作人、耗时。注意：接口会顺带刷新执行中的记录，可能稍慢。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "app_id": {"type": "integer"},
                "origin": {"type": "string"},
                "env": {"type": "string"},
                "action": {"type": "string", "enum": ["build", "release", "back"]},
                "status": {"type": "string",
                           "enum": ["pending", "running", "success", "failed", "unknown"]},
                "since": {"type": "string", "description": "ISO 时间，如 2026-11-01T00:00:00"},
                "page": {"type": "integer", "minimum": 1},
            },
        },
        handler=release_history,
    ),
    Tool(
        name="cicd_get_release",
        description="查询单条发布记录详情（状态、版本、操作人、Jenkins 链接）。",
        parameters={
            "type": "object",
            "properties": {"record_id": {"type": "integer"}},
            "required": ["record_id"],
        },
        handler=get_release,
    ),
    Tool(
        name="cicd_release_log",
        description="增量读取发布日志（默认从头），单次最多 8KB。轮询时把 next_start 传回 start。",
        parameters={
            "type": "object",
            "properties": {
                "record_id": {"type": "integer"},
                "start": {"type": "integer", "minimum": 0},
            },
            "required": ["record_id"],
        },
        handler=release_log,
    ),
    Tool(
        name="cicd_prepare_release",
        description=(
            "生成发布预览（只读预检，不触发构建）。会校验环境、部署主机、生产构建前置"
            "条件，并给出待用户确认的动作。调用后必须停止并等待用户确认。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "app_id": {"type": "integer"},
                "origin": {"type": "string", "description": "部署区域，来自 cicd_get_app"},
                "env": {"type": "string", "description": "环境，如 test / prod"},
                "action": {"type": "string", "enum": ["build", "release", "back"]},
                "tag_branch": {"type": "string",
                               "description": "分支或标签，如 origin/master"},
                "deploy_hosts": {
                    "type": "array",
                    "description": "可选，[{resource,value,label}]，不传则默认全部目标主机",
                    "items": {"type": "object"},
                },
            },
            "required": ["app_id", "origin", "env", "action"],
        },
        handler=prepare_release,
    ),
]
