"""工单 Worker：扫描 SLA 超时并触发升级。"""

import signal
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.ticket.services import scan_sla_breaches


class Command(BaseCommand):
    help = "工单 Worker：扫描 SLA 超时并触发升级"

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=float, default=30.0, help="轮询间隔（秒）")
        parser.add_argument("--once", action="store_true", help="只跑一个周期后退出")

    def handle(self, *args, **options):
        running = True

        def stop(_signum, _frame):
            nonlocal running
            running = False

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)

        self.stdout.write("ticket_worker 启动")
        while running:
            close_old_connections()
            started = time.monotonic()
            try:
                stats = scan_sla_breaches()
            except Exception as exc:  # noqa: BLE001
                stats = {"response": 0, "resolve": 0, "errors": 1}
                self.stderr.write(f"[ERROR] 扫描 SLA 失败：{exc}")
            if stats.get("response") or stats.get("resolve") or stats.get("errors"):
                self.stdout.write(
                    f"周期完成：响应超时 {stats.get('response', 0)}，"
                    f"解决超时 {stats.get('resolve', 0)}，异常 {stats.get('errors', 0)}"
                )
            if options["once"]:
                break
            elapsed = time.monotonic() - started
            wait = max(options["interval"] - elapsed, 0.0)
            while running and wait > 0:
                time.sleep(min(1.0, wait))
                wait -= 1.0
        self.stdout.write("ticket_worker 已停止")
