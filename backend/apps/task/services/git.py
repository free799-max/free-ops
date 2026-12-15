"""Git 仓库镜像、版本解析与检出。

每个仓库维护一个 bare mirror，执行前 fetch，之后按 commit SHA 检出到
独立工作目录。HTTPS 凭证通过 GIT_ASKPASS 临时脚本传入，避免把 token
写进仓库配置；SSH 私钥写 0600 临时文件并通过 GIT_SSH_COMMAND 使用。
"""

import os
import re
import subprocess
from pathlib import Path

from apps.secret.models import SecretAccessLog
from apps.secret.services import secret_payload

from .workspace import mirror_dir, write_executable, write_private

SAFE_REF_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


class GitError(RuntimeError):
    pass


def _validate_ref(ref: str) -> str:
    ref = (ref or "").strip()
    if not ref or ref.startswith("-") or ".." in ref or not SAFE_REF_RE.match(ref):
        raise GitError(f"Git 版本引用非法: {ref!r}")
    return ref


def _credential(repo, source: str):
    secret = repo.credential
    if secret is None:
        return None
    fields = secret_payload(secret)
    SecretAccessLog.objects.create(
        secret=secret, secret_name=secret.name, action="use", source=source)
    return {
        "fields": fields,
        "username": secret.username or "",
        "metadata": secret.metadata or {},
        "secret_type": secret.secret_type,
    }


def _credential_env(repo, run_dir: Path, source: str):
    """返回 (env, temp_paths)。临时文件由调用方在 finally 中删除。"""
    cred = _credential(repo, source)
    if not cred:
        return {}, []

    fields = cred["fields"]
    env = {
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_SSH_COMMAND": (
            "ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new"),
    }
    temp_paths = []

    is_ssh = repo.git_url.startswith(("git@", "ssh://"))
    if is_ssh or cred["secret_type"] == "ssh_key":
        private_key = fields.get("private_key") or next(
            (value for value in fields.values() if "PRIVATE KEY" in str(value)),
            "",
        )
        if not private_key:
            raise GitError("仓库绑定的 SSH 凭证没有私钥内容")
        key_path = write_private(run_dir / ".git-ssh-key", str(private_key))
        temp_paths.append(key_path)
        env["GIT_SSH_COMMAND"] = (
            f"ssh -i {key_path} -o IdentitiesOnly=yes "
            "-o BatchMode=yes -o StrictHostKeyChecking=accept-new"
        )
        return env, temp_paths

    token = (
        fields.get("token") or fields.get("password")
        or fields.get("value") or next(iter(fields.values()), "")
    )
    if not token:
        raise GitError("仓库绑定的 HTTPS 凭证没有可用令牌")

    if repo.provider == "github":
        username = cred["username"] or "x-access-token"
    elif repo.provider == "gitlab":
        username = cred["username"] or "oauth2"
    else:
        username = cred["username"] or "token"

    askpass = run_dir / ".git-askpass"
    write_executable(askpass, (
        "#!/bin/sh\n"
        'case "$1" in\n'
        '  *Username*) printf "%s\\n" "$GIT_USERNAME" ;;\n'
        '  *) printf "%s\\n" "$GIT_PASSWORD" ;;\n'
        "esac\n"
    ))
    temp_paths.append(askpass)
    env.update({
        "GIT_ASKPASS": str(askpass),
        "GIT_USERNAME": username,
        "GIT_PASSWORD": str(token),
    })
    return env, temp_paths


def _run(argv, *, cwd=None, env=None, timeout=300):
    merged_env = os.environ.copy()
    merged_env.update(env or {})
    try:
        proc = subprocess.run(
            argv, cwd=str(cwd) if cwd else None, env=merged_env,
            capture_output=True, text=True, timeout=timeout,
            errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"Git 命令超时: {' '.join(argv)}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise GitError(
            f"Git 命令失败({proc.returncode}): {' '.join(argv)}\n{detail}")
    return proc.stdout.strip()


def sync_mirror(repo, run_dir: Path, *, source: str) -> Path:
    mirror = mirror_dir(repo.id)
    env, temp_paths = _credential_env(repo, run_dir, source)
    try:
        if not mirror.exists():
            _run(["git", "clone", "--mirror", repo.git_url, str(mirror)],
                 env=env)
        else:
            _run(["git", "-C", str(mirror), "remote", "set-url", "origin",
                  repo.git_url], env=env)
            _run(["git", "-C", str(mirror), "fetch", "--prune", "--tags",
                  "origin"], env=env)
    finally:
        for path in temp_paths:
            Path(path).unlink(missing_ok=True)
    return mirror


def resolve_commit(repo, ref: str, run_dir: Path, *, source: str,
                   ref_policy: str = "branch") -> tuple[Path, str]:
    ref = _validate_ref(ref)
    mirror = sync_mirror(repo, run_dir, source=source)
    if ref_policy == "tag":
        candidates = [f"refs/tags/{ref}", ref]
    elif ref_policy == "commit":
        candidates = [ref]
    else:
        candidates = [f"refs/heads/{ref}", ref, f"refs/tags/{ref}"]
    last_error = None
    for candidate in candidates:
        try:
            sha = _run(
                ["git", "-C", str(mirror), "rev-parse", "--verify",
                 f"{candidate}^{{commit}}"])
            if sha:
                return mirror, sha
        except GitError as exc:
            last_error = exc
    raise GitError(f"无法解析 Git 版本 {ref}: {last_error}")


def checkout(repo, sha: str, dest: Path, run_dir: Path, *,
             source: str, sparse_paths=None) -> Path:
    if dest.exists():
        import shutil
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    mirror = mirror_dir(repo.id)
    if not mirror.exists():
        sync_mirror(repo, run_dir, source=source)
    _run(["git", "clone", "--no-checkout", str(mirror), str(dest)],
         timeout=300)
    if sparse_paths:
        _run(["git", "-C", str(dest), "sparse-checkout", "init", "--no-cone"])
        _run(["git", "-C", str(dest), "sparse-checkout", "set", "--no-cone",
              *[str(item) for item in sparse_paths]])
    _run(["git", "-C", str(dest), "checkout", "--detach", sha], timeout=300)
    _run(["git", "-C", str(dest), "remote", "set-url", "origin",
          repo.git_url])
    return dest
