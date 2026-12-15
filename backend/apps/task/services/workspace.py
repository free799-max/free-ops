"""任务工作目录与私有文件工具。"""

import os
import shutil
from pathlib import Path

from django.conf import settings


def data_root() -> Path:
    root = Path(settings.TASK_DATA_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    return root


def runs_root() -> Path:
    path = data_root() / "runs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def mirrors_root() -> Path:
    path = data_root() / "git-mirrors"
    path.mkdir(parents=True, exist_ok=True)
    return path


def run_dir(run_id: int) -> Path:
    path = runs_root() / str(run_id)
    path.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def mirror_dir(repository_id: int) -> Path:
    return mirrors_root() / f"{repository_id}.git"


def write_private(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def write_executable(path: Path, content: str) -> Path:
    path = write_private(path, content)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    return path


def cleanup_run(run_id: int, keep: bool | None = None) -> None:
    if keep is None:
        keep = settings.TASK_KEEP_WORKSPACE
    if keep:
        return
    shutil.rmtree(runs_root() / str(run_id), ignore_errors=True)
