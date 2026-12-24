"""Ansible Playbook 执行器。"""

import json
import re
from pathlib import Path

from apps.cicd.provisioning import write_inventory
from apps.secret.services import resolve_host_credential
from apps.task.services.inventory import normalize_target_hosts
from apps.task.services.outputs import MAX_OUTPUT_BYTES, extract_declared_outputs
from apps.task.services.variables import engine_variables
from apps.task.services.workspace import write_private

from .base import (
    CommandRunner, EngineAdapter, EngineError, ExecutionContext, safe_path,
)

RECAP_RE = re.compile(
    r"^(?P<host>\S+)\s*:\s*"
    r"ok=(?P<ok>\d+)\s+changed=(?P<changed>\d+)\s+"
    r"unreachable=(?P<unreachable>\d+)\s+failed=(?P<failed>\d+)\s+"
    r"skipped=(?P<skipped>\d+)",
    re.MULTILINE,
)
VERSION_RE = re.compile(r"ansible-playbook \[([^\]]+)\]")
PYTHON_RE = re.compile(r"python version = (\S+)")


class AnsibleEngine(EngineAdapter):
    engine = "ansible"

    def _playbook(self, ctx: ExecutionContext):
        if not ctx.template.entrypoint:
            raise EngineError("Ansible 模板缺少 playbook 入口路径")
        path = safe_path(ctx.repo_root, ctx.template.entrypoint)
        if not path.is_file():
            raise EngineError(f"playbook 不存在: {ctx.template.entrypoint}")
        return path

    def _inventory(self, ctx: ExecutionContext):
        targets = normalize_target_hosts(ctx.run.target_hosts, required=False)
        sensitive_files = ctx.extras.setdefault("sensitive_files", [])
        if not targets:
            inventory = write_private(
                Path(ctx.workspace) / "inventory.yml",
                "all:\n  hosts:\n    localhost:\n      ansible_connection: local\n",
            )
            sensitive_files.append(inventory)
            return inventory
        resolved_targets = []
        for target in targets:
            try:
                resolved, error = resolve_host_credential(
                    target["resource"], target["value"],
                    source=f"task:{ctx.run.id}")
            except Exception as exc:
                raise EngineError(
                    f"目标 {target['resource']}:{target['value']} 认证解析失败: {exc}"
                ) from exc
            if error:
                raise EngineError(
                    f"目标 {target['resource']}:{target['value']} 认证解析失败: {error}")
            resolved_targets.append(resolved)
            for key in ("password", "key", "passphrase"):
                value = resolved.get(key)
                if value:
                    if value not in ctx.secret_values:
                        ctx.secret_values.append(value)
                    if value not in ctx.logger.secret_values:
                        ctx.logger.secret_values.append(value)
        ctx.secret_values.sort(key=len, reverse=True)
        ctx.logger.secret_values.sort(key=len, reverse=True)
        sensitive_files.append(Path(ctx.workspace) / "inventory.yml")
        for index, target in enumerate(resolved_targets):
            if target.get("auth_type") == "key":
                sensitive_files.append(Path(ctx.workspace) / f"id-h{index}")
        inventory, _ = write_inventory(ctx.workspace, resolved_targets)
        return Path(inventory)

    def _extra_vars(self, ctx: ExecutionContext):
        values = engine_variables(ctx.context)
        values.update((ctx.template.engine_options or {}).get("extra_vars") or {})
        path = write_private(
            ctx.workspace / "extra_vars.json",
            json.dumps(values, ensure_ascii=False, indent=2, default=str),
        )
        return path

    def _vault_password(self, ctx: ExecutionContext):
        ref = (ctx.template.engine_options or {}).get("vault_password_secret")
        if not ref:
            return None
        value = ctx.resolve(ref)
        return write_private(ctx.workspace / ".vault-pass", str(value) + "\n")

    def _base_argv(self, ctx: ExecutionContext, inventory, playbook, extra_vars):
        options = ctx.template.engine_options or {}
        argv = [
            ctx.extras["ansible_bin"],
            "-i", str(inventory),
            str(playbook),
            "--extra-vars", f"@{extra_vars}",
        ]
        if options.get("forks"):
            argv.extend(["--forks", str(options["forks"])])
        if options.get("timeout"):
            argv.extend(["--timeout", str(options["timeout"])])
        if options.get("tags"):
            argv.extend(["--tags", str(options["tags"])])
        if options.get("skip_tags"):
            argv.extend(["--skip-tags", str(options["skip_tags"])])
        if options.get("limit"):
            argv.extend(["--limit", str(options["limit"])])
        verbose = 0
        if options.get("verbose"):
            verbose = min(int(options["verbose"]), 4)
        if getattr(ctx.run, "debug", False):
            verbose = max(verbose, 3)
        if verbose:
            argv.append("-" + "v" * verbose)
        return argv

    @staticmethod
    def _version_label(output: str) -> str:
        parts = []
        core = VERSION_RE.search(output or "")
        if core:
            parts.append(f"ansible-playbook [{core.group(1)}]")
        python = PYTHON_RE.search(output or "")
        if python:
            parts.append(f"python {python.group(1)}")
        if parts:
            return " · ".join(parts)
        first = next(
            (line.strip() for line in (output or "").splitlines() if line.strip()),
            "")
        return first or "ansible-playbook"

    def preflight(self, ctx: ExecutionContext) -> None:
        from django.conf import settings

        extra = [
            settings.TASK_ANSIBLE_BIN,
            Path(settings.BASE_DIR) / ".venv" / "bin" / "ansible-playbook",
        ]
        ctx.extras["ansible_bin"] = ctx.binary("ansible-playbook", extra=extra)
        ctx.env.update({
            "ANSIBLE_NOCOLOR": "1",
            "ANSIBLE_FORCE_COLOR": "0",
            "ANSIBLE_HOST_KEY_CHECKING": "False",
            "ANSIBLE_RETRY_FILES_ENABLED": "False",
        })
        playbook = self._playbook(ctx)
        inventory = self._inventory(ctx)
        extra_vars = self._extra_vars(ctx)
        ctx.extras.update({
            "playbook": playbook, "inventory": inventory,
            "extra_vars": extra_vars,
        })

        # 预检的逐步命令与完整输出只在调试模式下进日志，常规执行保持精简
        detail = bool(getattr(ctx.run, "debug", False))
        runner = CommandRunner(ctx, "preflight")
        version = runner.capture(
            [ctx.extras["ansible_bin"], "--version"],
            timeout=60, log_command=detail, log_output=detail,
        )
        if not detail:
            ctx.system(f"[INFO] {self._version_label(version.output)}\n")
        runner.capture(
            self._base_argv(ctx, inventory, playbook, extra_vars)
            + ["--syntax-check"],
            timeout=120, log_command=detail, log_output=detail,
        )
        if not detail:
            ctx.system("[INFO] playbook 语法检查通过\n")

    def plan(self, ctx: ExecutionContext) -> dict:
        runner = CommandRunner(ctx, "plan")
        result = runner.run(
            self._base_argv(
                ctx, ctx.extras["inventory"], ctx.extras["playbook"],
                ctx.extras["extra_vars"],
            ) + ["--check", "--diff"],
            timeout=ctx.timeout_seconds,
        )
        ctx.extras["ansible_output"] = result.output
        return self.summarize(ctx)

    def apply(self, ctx: ExecutionContext) -> dict:
        runner = CommandRunner(ctx, "apply")
        result = runner.run(
            self._base_argv(
                ctx, ctx.extras["inventory"], ctx.extras["playbook"],
                ctx.extras["extra_vars"],
            ),
            timeout=ctx.timeout_seconds,
        )
        ctx.extras["ansible_output"] = result.output
        return self.summarize(ctx)

    def collect_outputs(self, ctx: ExecutionContext) -> dict:
        raw_path = ctx.env.get("TASK_OUTPUT_FILE")
        if not raw_path:
            return {}
        path = Path(raw_path).resolve()
        try:
            path.relative_to(Path(ctx.workspace).resolve())
        except ValueError as exc:
            raise EngineError("任务输出文件路径超出工作目录") from exc
        if not path.is_file():
            if any(item.get("required") for item in (ctx.template.output_schema or [])):
                raise EngineError("任务未生成声明了必填输出的 outputs.json 文件")
            return {}
        if path.stat().st_size > MAX_OUTPUT_BYTES:
            raise EngineError("任务输出文件超过 64 KiB 上限")
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            if ctx.template.output_schema:
                raise EngineError(f"解析任务输出文件失败: {exc}") from exc
            return {}
        try:
            return extract_declared_outputs(
                ctx.template.output_schema, raw,
                secret_values=ctx.secret_values)
        except ValueError as exc:
            raise EngineError(str(exc)) from exc

    def summarize(self, ctx: ExecutionContext) -> dict:
        output = ctx.extras.get("ansible_output", "")
        hosts = {}
        totals = {"ok": 0, "changed": 0, "unreachable": 0,
                  "failed": 0, "skipped": 0}
        for match in RECAP_RE.finditer(output or ""):
            row = {
                key: int(match.group(key))
                for key in ("ok", "changed", "unreachable", "failed", "skipped")
            }
            hosts[match.group("host")] = row
            for key in totals:
                totals[key] += row[key]
        return {"hosts": hosts, "totals": totals}
