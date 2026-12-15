"""执行器公共接口与子进程运行器。"""

import os
import shlex
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from apps.task.models import TaskRun, TaskTemplate
from apps.task.services import queue
from apps.task.services.logs import RunLogger
from apps.task.services.secrets import resolve_ref


class TaskCanceled(RuntimeError):
    pass


class TaskTimeout(RuntimeError):
    pass


class EngineError(RuntimeError):
    pass


@dataclass
class CommandResult:
    exit_code: int
    canceled: bool = False
    timed_out: bool = False
    output: str = ""


def safe_path(root, relative: str) -> Path:
    root = Path(root).resolve()
    path = (root / (relative or ".")).resolve()
    if path != root and root not in path.parents:
        raise EngineError(f"路径超出仓库范围: {relative}")
    return path


def resolve_binary(name: str, *, extra=()) -> str:
    candidates = []
    if settings.TASK_BIN_DIR:
        candidates.append(Path(settings.TASK_BIN_DIR) / name)
    for item in extra:
        candidates.append(Path(item))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    raise EngineError(f"未找到可执行文件: {name}（已查找 {settings.TASK_BIN_DIR} 和 PATH）")


@dataclass
class ExecutionContext:
    run: TaskRun
    template: TaskTemplate
    workspace: Path
    repo_root: Path
    workdir: Path
    context: dict
    sensitive_names: set
    secret_values: list
    logger: RunLogger
    deadline: datetime
    env: dict = field(default_factory=dict)
    extras: dict = field(default_factory=dict)

    def resolve(self, raw, *, source=""):
        return resolve_ref(raw, source=source or f"task:{self.run.id}")

    def system(self, text: str) -> None:
        self.logger.system(text)

    def check_cancel(self) -> None:
        if queue.cancel_requested(self.run.id):
            raise TaskCanceled("任务被取消")
        if timezone.now() >= self.deadline:
            raise TaskTimeout("任务超过模板超时时间")

    def heartbeat(self) -> None:
        queue.heartbeat(self.run.id, self.run.worker_id)

    def binary(self, name: str, *, extra=()) -> str:
        return resolve_binary(name, extra=extra)


class CommandRunner:
    def __init__(self, ctx: ExecutionContext, phase: str):
        self.ctx = ctx
        self.phase = phase
        self.output = []

    def _child_env(self, extra=None) -> dict:
        env = os.environ.copy()
        bin_dir = str(settings.TASK_BIN_DIR)
        venv_bin = str(Path(settings.BASE_DIR) / ".venv" / "bin")
        env["PATH"] = os.pathsep.join(
            [bin_dir, venv_bin, env.get("PATH", "")])
        env.update(self.ctx.env or {})
        env.update(extra or {})
        return env

    def _kill(self, proc) -> None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            return
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    def run(self, argv, *, cwd=None, env=None, timeout=None,
            allow_exit_codes=(0,), log_command=True) -> CommandResult:
        argv = [str(item) for item in argv]
        if log_command:
            self.ctx.system(f"$ {' '.join(shlex.quote(item) for item in argv)}\n")
        child_env = self._child_env(env)
        proc = subprocess.Popen(
            argv,
            cwd=str(cwd or self.ctx.workdir),
            env=child_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            errors="replace",
            start_new_session=True,
        )

        def reader(pipe, stream):
            try:
                for line in pipe:
                    self.output.append(line)
                    if stream == "stdout":
                        self.ctx.logger.stdout(line)
                    else:
                        self.ctx.logger.stderr(line)
            finally:
                pipe.close()
                close_old_connections()

        threads = [
            threading.Thread(
                target=reader, args=(proc.stdout, "stdout"), daemon=True),
            threading.Thread(
                target=reader, args=(proc.stderr, "stderr"), daemon=True),
        ]
        for thread in threads:
            thread.start()

        canceled = timed_out = False
        next_heartbeat = time.monotonic() + 5
        deadline = (
            time.monotonic() + timeout if timeout
            else None
        )
        try:
            while proc.poll() is None:
                try:
                    self.ctx.check_cancel()
                except TaskCanceled:
                    canceled = True
                    self.ctx.system("收到取消请求，终止进程\n")
                    self._kill(proc)
                    break
                except TaskTimeout:
                    timed_out = True
                    self.ctx.system("任务超时，终止进程\n")
                    self._kill(proc)
                    break
                if deadline and time.monotonic() > deadline:
                    timed_out = True
                    self.ctx.system("命令超时，终止进程\n")
                    self._kill(proc)
                    break
                if time.monotonic() >= next_heartbeat:
                    self.ctx.heartbeat()
                    next_heartbeat = time.monotonic() + 5
                time.sleep(0.5)
        finally:
            for thread in threads:
                thread.join(timeout=5)

        exit_code = proc.returncode if proc.returncode is not None else -1
        result = CommandResult(
            exit_code=exit_code,
            canceled=canceled,
            timed_out=timed_out,
            output="".join(self.output),
        )
        if canceled:
            raise TaskCanceled("任务被取消")
        if timed_out:
            raise TaskTimeout("命令执行超时")
        if exit_code not in allow_exit_codes:
            raise EngineError(
                f"{self.phase} 命令失败，退出码 {exit_code}: "
                f"{' '.join(argv[:3])}")
        return result

    def capture(self, argv, *, cwd=None, env=None, timeout=None,
                allow_exit_codes=(0,), log_output=False,
                log_command=True) -> CommandResult:
        argv = [str(item) for item in argv]
        if log_command:
            self.ctx.system(f"$ {' '.join(shlex.quote(item) for item in argv)}\n")
        self.ctx.check_cancel()
        try:
            proc = subprocess.run(
                argv,
                cwd=str(cwd or self.ctx.workdir),
                env=self._child_env(env),
                capture_output=True,
                text=True,
                timeout=timeout,
                errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            raise TaskTimeout("命令执行超时") from exc
        output = (proc.stdout or "") + (proc.stderr or "")
        if log_output:
            self.ctx.logger.stdout(output)
        if proc.returncode not in allow_exit_codes:
            raise EngineError(
                f"{self.phase} 命令失败，退出码 {proc.returncode}: "
                f"{' '.join(argv[:3])}\n{(proc.stderr or '')[:1000]}")
        return CommandResult(
            exit_code=proc.returncode, output=output)


class EngineAdapter:
    engine = ""

    def preflight(self, ctx: ExecutionContext) -> None:
        raise NotImplementedError

    def plan(self, ctx: ExecutionContext) -> dict:
        raise NotImplementedError

    def apply(self, ctx: ExecutionContext) -> dict:
        raise NotImplementedError

    def summarize(self, ctx: ExecutionContext) -> dict:
        return {}

    def artifacts(self, ctx: ExecutionContext) -> list[dict]:
        return []
