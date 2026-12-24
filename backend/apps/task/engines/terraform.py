"""Terraform 执行器：MinIO/S3 远端 state + 原生锁。"""

import json
import os
import re
from pathlib import Path

from django.conf import settings

from apps.task.services.outputs import extract_declared_outputs
from apps.task.services.variables import engine_variables, render_text
from apps.task.services.workspace import data_root, write_private

from .base import (
    CommandRunner, EngineAdapter, EngineError, ExecutionContext, safe_path,
)


class TerraformEngine(EngineAdapter):
    engine = "terraform"

    def _workdir(self, ctx: ExecutionContext) -> Path:
        rel = (ctx.template.entrypoint or ".").strip()
        if ctx.template.workdir:
            rel = str(Path(ctx.template.workdir) / rel)
        path = safe_path(ctx.repo_root, rel)
        if not path.is_dir():
            raise EngineError(f"Terraform 工作目录不存在: {rel}")
        return path

    def _state_key(self, ctx: ExecutionContext) -> str:
        options = ctx.template.engine_options or {}
        if options.get("state_key"):
            rendered = render_text(
                str(options["state_key"]), engine_variables(ctx.context)).strip()
            if (
                not rendered
                or len(rendered) > 240
                or not re.fullmatch(r"[A-Za-z0-9_./-]+", rendered)
                or ".." in rendered.split("/")
            ):
                raise EngineError(f"渲染后的 state_key 非法: {rendered!r}")
            return rendered
        env = ctx.template.environment.name if ctx.template.environment else "-"
        return (
            f"projects/{ctx.template.project_id}/templates/"
            f"{ctx.template.pk}/{env}/terraform.tfstate"
        )

    def _backend_file(self, ctx: ExecutionContext) -> Path:
        options = ctx.template.engine_options or {}
        bucket = str(options.get("state_bucket") or settings.TASK_TFSTATE_BUCKET)
        endpoint = str(options.get("state_endpoint") or settings.TASK_TFSTATE_ENDPOINT)
        region = str(options.get("state_region") or settings.TASK_TFSTATE_REGION)
        lines = [
            f"bucket = {json.dumps(bucket)}",
            f"key = {json.dumps(self._state_key(ctx))}",
            f"region = {json.dumps(region)}",
            f"endpoints = {{ s3 = {json.dumps(endpoint)} }}",
            "use_path_style = true",
            "use_lockfile = true",
            "skip_credentials_validation = true",
            "skip_region_validation = true",
            "skip_requesting_account_id = true",
            "skip_s3_checksum = true",
        ]
        return write_private(
            ctx.workspace / "backend.hcl", "\n".join(lines) + "\n")

    def _tfvars_file(self, ctx: ExecutionContext) -> Path:
        values = engine_variables(ctx.context)
        values.update((ctx.template.engine_options or {}).get("tfvars") or {})
        return write_private(
            ctx.workspace / "terraform.tfvars.json",
            json.dumps(values, ensure_ascii=False, indent=2, default=str),
        )

    def _terraform_env(self) -> dict:
        env = {
            "TF_IN_AUTOMATION": "1",
            "TF_INPUT": "0",
            "TF_PLUGIN_CACHE_DIR": str(
                data_root() / "terraform-plugin-cache"),
        }
        Path(env["TF_PLUGIN_CACHE_DIR"]).mkdir(parents=True, exist_ok=True)
        if os.environ.get("AWS_ACCESS_KEY_ID") and os.environ.get(
                "AWS_SECRET_ACCESS_KEY"):
            env["AWS_ACCESS_KEY_ID"] = os.environ["AWS_ACCESS_KEY_ID"]
            env["AWS_SECRET_ACCESS_KEY"] = os.environ["AWS_SECRET_ACCESS_KEY"]
            return env
        env_file = Path(settings.TASK_TFSTATE_ENV_FILE)
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip()
        return env

    def _check_backend_block(self, ctx: ExecutionContext) -> None:
        workdir = ctx.extras["tf_workdir"]
        content = "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in workdir.rglob("*.tf")
        )
        if not re.search(r'backend\s+"s3"\s*\{', content):
            raise EngineError(
                "Terraform 代码缺少 backend \"s3\" {} 声明；"
                "请在 terraform 块中加入空的 S3 backend，"
                "运行时由平台注入 -backend-config")

    def preflight(self, ctx: ExecutionContext) -> None:
        ctx.extras["terraform_bin"] = ctx.binary("terraform")
        ctx.env.update(self._terraform_env())
        if getattr(ctx.run, "debug", False):
            ctx.env["TF_LOG"] = "DEBUG"
        ctx.extras["tf_workdir"] = self._workdir(ctx)
        self._check_backend_block(ctx)
        ctx.extras["tf_backend"] = self._backend_file(ctx)
        ctx.extras["tfvars"] = self._tfvars_file(ctx)

        runner = CommandRunner(ctx, "preflight")
        runner.capture([ctx.extras["terraform_bin"], "version"],
                       log_output=True)
        runner.run(
            [ctx.extras["terraform_bin"], "init", "-input=false",
             f"-backend-config={ctx.extras['tf_backend']}", "-reconfigure",
             "-no-color"],
            cwd=ctx.extras["tf_workdir"],
            timeout=max(300, ctx.timeout_seconds // 2),
        )
        runner.run(
            [ctx.extras["terraform_bin"], "validate", "-no-color"],
            cwd=ctx.extras["tf_workdir"],
            timeout=300,
        )

    def plan(self, ctx: ExecutionContext) -> dict:
        runner = CommandRunner(ctx, "plan")
        runner.run(
            [ctx.extras["terraform_bin"], "plan", "-input=false",
             "-out=tfplan", f"-var-file={ctx.extras['tfvars']}",
             "-detailed-exitcode", "-no-color"],
            cwd=ctx.extras["tf_workdir"],
            timeout=ctx.timeout_seconds,
            allow_exit_codes=(0, 2),
        )
        plan_file = ctx.extras["tf_workdir"] / "tfplan"
        if not plan_file.is_file():
            raise EngineError("terraform plan 未生成 tfplan")
        ctx.extras["planfile"] = plan_file

        shown = runner.capture(
            [ctx.extras["terraform_bin"], "show", "-json", "tfplan"],
            cwd=ctx.extras["tf_workdir"],
            timeout=120,
        )
        try:
            data = json.loads(shown.output or "{}")
        except json.JSONDecodeError as exc:
            raise EngineError(f"解析 terraform plan JSON 失败: {exc}") from exc
        write_private(
            ctx.workspace / "plan.json",
            json.dumps(data, ensure_ascii=False),
        )
        ctx.extras["tf_summary"] = self._summarize_plan(data)
        return ctx.extras["tf_summary"]

    def apply(self, ctx: ExecutionContext) -> dict:
        if "planfile" not in ctx.extras:
            self.plan(ctx)
        runner = CommandRunner(ctx, "apply")
        runner.run(
            [ctx.extras["terraform_bin"], "apply", "-input=false",
             "-auto-approve", "-no-color", str(ctx.extras["planfile"])],
            cwd=ctx.extras["tf_workdir"],
            timeout=ctx.timeout_seconds,
        )
        return self.summarize(ctx)

    def collect_outputs(self, ctx: ExecutionContext) -> dict:
        runner = CommandRunner(ctx, "outputs")
        result = runner.capture(
            [ctx.extras["terraform_bin"], "output", "-json"],
            cwd=ctx.extras["tf_workdir"],
            timeout=60, log_output=False, log_command=False,
        )
        try:
            payload = json.loads(result.output or "{}")
        except json.JSONDecodeError as exc:
            raise EngineError(f"解析 terraform output JSON 失败: {exc}") from exc
        if not isinstance(payload, dict):
            raise EngineError("terraform output -json 返回格式非法")
        raw = {
            key: item.get("value")
            for key, item in payload.items() if isinstance(item, dict)
        }
        sensitive = {
            key for key, item in payload.items()
            if isinstance(item, dict) and item.get("sensitive")
        }
        try:
            return extract_declared_outputs(
                ctx.template.output_schema, raw,
                tf_sensitive=sensitive, secret_values=ctx.secret_values)
        except ValueError as exc:
            raise EngineError(str(exc)) from exc

    def _summarize_plan(self, data: dict) -> dict:
        counts = {"create": 0, "update": 0, "delete": 0, "replace": 0}
        resources = []
        for change in data.get("resource_changes") or []:
            actions = change.get("change", {}).get("actions") or []
            label = ",".join(actions)
            if "create" in actions and "delete" in actions:
                counts["replace"] += 1
                label = "replace"
            elif "create" in actions:
                counts["create"] += 1
            elif "delete" in actions:
                counts["delete"] += 1
            elif "update" in actions:
                counts["update"] += 1
            resources.append({
                "address": change.get("address"),
                "actions": actions,
                "label": label,
            })
        return {"counts": counts, "resources": resources[:500]}

    def summarize(self, ctx: ExecutionContext) -> dict:
        return ctx.extras.get("tf_summary") or {}

    def artifacts(self, ctx: ExecutionContext) -> list[dict]:
        items = []
        workdir = ctx.extras.get("tf_workdir", ctx.workdir)
        for kind, name, location in (
                ("tfplan", "tfplan", workdir),
                ("tf_plan_json", "plan.json", ctx.workspace)):
            path = Path(location) / name
            if path.is_file():
                try:
                    rel = path.resolve().relative_to(ctx.workspace.resolve())
                except ValueError:
                    rel = Path(name)
                items.append({"kind": kind, "path": str(rel),
                              "size": path.stat().st_size})
        return items
