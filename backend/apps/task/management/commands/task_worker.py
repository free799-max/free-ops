"""任务 Worker：从数据库队列领取并执行任务。"""

import os
import signal
import socket
import subprocess
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.task.engines.base import resolve_binary
from apps.task.runner import execute_run
from apps.task.services.queue import claim_next, reap_expired_leases


class Command(BaseCommand):
    help = "启动任务 Worker（数据库队列 + 租约 + 心跳）"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true",
                            help="只处理一个任务后退出")
        parser.add_argument("--check", action="store_true",
                            help="检查 ansible/terraform 是否可用")
        parser.add_argument("--poll", type=float, default=3.0,
                            help="无任务时的轮询间隔（秒）")
        parser.add_argument("--lease", type=int, default=120,
                            help="任务租约（秒）")
        parser.add_argument("--worker-id", default="",
                            help="Worker 标识，默认 主机名:pid")

    def handle(self, *args, **options):
        if options["check"]:
            return self._check()
        worker_id = options["worker_id"] or (
            f"{socket.gethostname()}:{os.getpid()}")
        running = True

        def stop(_signum, _frame):
            nonlocal running
            running = False
            self.stdout.write("收到退出信号，当前任务结束后停止")

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)

        self.stdout.write(f"task_worker 启动: {worker_id}")
        last_reap = 0.0
        while running:
            close_old_connections()
            now = time.monotonic()
            if now - last_reap >= 30:
                reaped = reap_expired_leases()
                if reaped:
                    self.stdout.write(f"回收过期任务 {reaped} 个")
                last_reap = now
            run = claim_next(worker_id, lease_seconds=options["lease"])
            if run is None:
                if options["once"]:
                    break
                time.sleep(max(0.5, options["poll"]))
                continue
            self.stdout.write(
                f"执行任务 #{run.id} {run.template_name} ({run.engine})")
            execute_run(run.id, lease_seconds=options["lease"])
            if options["once"]:
                break
        self.stdout.write("task_worker 已停止")

    def _check(self):
        ok = True
        extra = {
            "ansible-playbook": [
                settings.TASK_ANSIBLE_BIN,
                str(settings.BASE_DIR / ".venv" / "bin" / "ansible-playbook"),
            ],
        }
        for name in ("ansible-playbook", "terraform"):
            try:
                path = resolve_binary(name, extra=extra.get(name, ()))
                proc = subprocess.run(
                    [path, "--version"] if name == "ansible-playbook"
                    else [path, "version"],
                    capture_output=True, text=True, timeout=20,
                )
                version = (proc.stdout or proc.stderr).splitlines()
                self.stdout.write(
                    f"[OK] {name}: {path} :: "
                    f"{version[0] if version else 'unknown'}")
            except Exception as exc:
                ok = False
                self.stderr.write(f"[MISSING] {name}: {exc}")
        if not ok:
            raise SystemExit(1)
