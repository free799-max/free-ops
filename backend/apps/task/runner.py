"""任务执行编排：准备 -> 预检 -> 计划/执行 -> 收尾。"""

import fcntl
import hashlib
from datetime import timedelta
from pathlib import Path

from django.utils import timezone

from apps.task.engines import get_engine
from apps.task.engines.base import (
    ExecutionContext, TaskCanceled, TaskTimeout,
)
from apps.task.models import TaskArtifact, TaskRun, TaskStep
from apps.task.services import periodic, queue
from apps.task.services.git import checkout, resolve_commit
from apps.task.services.logs import RunLogger
from apps.task.services.secrets import resolve_context
from apps.task.services.variables import (
    build_context, snapshot_context,
)
from apps.task.services.workspace import mirrors_root, run_dir


def _start_step(run: TaskRun, phase: str) -> TaskStep:
    return TaskStep.objects.create(run=run, phase=phase, status="running")


def _finish_step(step: TaskStep, status: str, *, exit_code=None,
                 meta=None, error=""):
    TaskStep.objects.filter(pk=step.pk).update(
        status=status,
        exit_code=exit_code,
        meta=meta or {},
        error=error or "",
        finished_at=timezone.now(),
    )


def _artifact_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _record_artifacts(run: TaskRun, workspace: Path, items):
    for item in items:
        raw = Path(item.get("path") or "")
        path = raw if raw.is_absolute() else workspace / raw
        try:
            resolved = path.resolve()
            resolved.relative_to(workspace.resolve())
        except (ValueError, OSError):
            continue
        if not resolved.is_file():
            continue
        TaskArtifact.objects.create(
            run=run,
            kind=str(item.get("kind") or "file")[:32],
            path=str(resolved.relative_to(workspace)),
            size=resolved.stat().st_size,
            sha256=_artifact_sha256(resolved),
        )


def _cleanup_sensitive_files(ctx) -> None:
    if ctx is None:
        return
    workspace = ctx.workspace.resolve()
    repo_root = ctx.repo_root.resolve()
    for raw in ctx.extras.get("sensitive_files", []):
        try:
            path = Path(raw).resolve()
            path.relative_to(workspace)
        except (ValueError, OSError):
            continue
        try:
            path.relative_to(repo_root)
        except ValueError:
            pass
        else:
            continue
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def execute_run(run_id: int, *, worker_id: str) -> None:
    run = (
        TaskRun.objects.select_related(
            "template", "template__project", "template__repository",
            "template__environment", "project",
        ).filter(pk=run_id, worker_id=worker_id, status="preparing", lease_expires_at__gt=timezone.now()).first()
    )
    if run is None:
        return
    if run.engine in periodic.JOBS:
        periodic.execute(run)
        return
    if run.engine == "cmdb_hook":
        from apps.cmdb.hooks.executor import execute_http_hook
        execute_http_hook(run)
        return
    if run.engine == "internal":
        from .services.internal import resolve
        resolve(run.inputs).execute(run)
        return
    template = run.template
    logger = RunLogger(run.id)
    lock_key = None
    step = None
    ctx = None

    if template is None:
        queue.finish_run(run.id, "failed", error="任务模板已删除")
        logger.system("[ERROR] 任务模板已删除\n")
        logger.close()
        return

    try:
        lock_key = run.concurrency_key or template.resolved_concurrency_key()
        if not queue.acquire_concurrency_lock(lock_key):
            queue.reschedule(
                run.id, delay_seconds=30,
                reason=f"并发键 {lock_key} 正被其他任务占用")
            logger.system(
                f"[INFO] 并发键 {lock_key} 正被占用，30 秒后重试\n")
            return

        step = _start_step(run, "prepare")
        workspace = run_dir(run.id)
        repo = template.repository
        if repo is None:
            raise ValueError("任务模板未绑定任务仓库")

        source = f"task:{run.id}"
        logger.system(f"[STAGE] 准备代码 {repo.git_url}\n")
        # 同一主机上的并发任务共享 bare 仓库，克隆和更新期间串行访问。
        with (mirrors_root() / f"{repo.pk}.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            mirror, sha = resolve_commit(
                repo, run.ref or repo.default_branch, workspace,
                source=source, ref_policy=template.ref_policy,
            )
            repo_root = checkout(
                repo, sha, workspace / "repo", workspace,
                source=source, sparse_paths=repo.sparse_paths,
            )
        run.commit_sha = sha
        run.workspace = str(workspace)
        run.save(update_fields=["commit_sha", "workspace"])
        logger.system(f"[INFO] commit {sha}\n")

        builtins = {
            "TASK_PROJECT": template.project.name,
            "TASK_TEMPLATE": template.name,
            "TASK_ENGINE": template.engine,
            "TASK_MODE": run.mode,
            "TASK_RUN_ID": run.id,
            "TASK_COMMIT": sha,
        }
        context, sensitive, errors = build_context(
            template, run.inputs, builtins=builtins)
        if errors:
            raise ValueError("; ".join(errors))
        run.input_snapshot = snapshot_context(context, sensitive)
        run.save(update_fields=["input_snapshot"])

        resolved_context, secret_values = resolve_context(
            context, source=source)
        logger.secret_values = secret_values

        workdir = (repo_root / template.workdir).resolve()
        try:
            workdir.relative_to(repo_root.resolve())
        except ValueError as exc:
            raise ValueError("工作目录超出仓库范围") from exc
        if not workdir.is_dir():
            raise ValueError(f"工作目录不存在: {template.workdir}")

        timeout_seconds = run.timeout_seconds or template.timeout_seconds
        deadline = (run.started_at or timezone.now()) + timedelta(
            seconds=timeout_seconds)
        ctx = ExecutionContext(
            run=run,
            template=template,
            workspace=workspace,
            repo_root=repo_root,
            workdir=workdir,
            context=resolved_context,
            sensitive_names=sensitive,
            secret_values=secret_values,
            logger=logger,
            deadline=deadline,
        )
        output_file = Path(workspace) / "outputs.json"
        ctx.env["TASK_OUTPUT_FILE"] = str(output_file)
        ctx.extras.setdefault("sensitive_files", []).append(output_file)
        _finish_step(step, "success", exit_code=0)
        step = None

        engine = get_engine(template.engine)
        logger.system(
            f"[STAGE] {template.engine} 预检\n")
        if not queue.mark_running(run.id, run.worker_id):
            raise TaskCanceled("任务已取消或节点租约已失效")
        engine.preflight(ctx)

        outputs = {}
        if run.mode == "plan":
            step = _start_step(run, "plan")
            logger.system("[STAGE] 计划/预检\n")
            summary = engine.plan(ctx)
            _finish_step(step, "success", exit_code=0, meta=summary)
            step = None
        else:
            step = _start_step(run, "apply")
            logger.system("[STAGE] 执行\n")
            summary = engine.apply(ctx)
            outputs = engine.collect_outputs(ctx) or {}
            _finish_step(step, "success", exit_code=0, meta=summary)
            step = None

        artifacts = engine.artifacts(ctx)
        _record_artifacts(run, workspace, artifacts)
        elapsed = int(
            (timezone.now() - (run.started_at or timezone.now())).total_seconds())
        payload = {
            "commit": sha,
            "engine": template.engine,
            "mode": run.mode,
            "duration_seconds": elapsed,
            "result": summary or {},
            "outputs": outputs,
        }
        queue.finish_run(
            run.id, "success", exit_code=0, summary=payload)
        logger.system("[OK] 任务执行成功\n")
    except TaskCanceled as exc:
        if step:
            _finish_step(step, "failed", error=str(exc))
        logger.system(f"[ERROR] {exc}\n")
        queue.finish_run(run.id, "canceled", error=str(exc))
    except TaskTimeout as exc:
        if step:
            _finish_step(step, "failed", error=str(exc))
        logger.system(f"[ERROR] {exc}\n")
        queue.finish_run(run.id, "timeout", error=str(exc))
    except Exception as exc:
        if step:
            _finish_step(step, "failed", error=str(exc))
        logger.system(f"[ERROR] {exc}\n")
        queue.finish_run(run.id, "failed", error=str(exc))
    finally:
        _cleanup_sensitive_files(ctx)
        logger.close()
        if lock_key:
            queue.release_concurrency_lock(lock_key)
