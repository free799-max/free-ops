"""监控 Worker：刷新监控对象状态并求值告警规则。"""

import signal
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.monitor.evaluator import run_once
from apps.monitor.services import refresh_resources


class Command(BaseCommand):
    help = "监控 Worker：刷新监控对象状态、求值告警规则并发送通知"

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=float, default=30.0,
                            help="轮询间隔（秒），默认 30")
        parser.add_argument("--once", action="store_true",
                            help="只跑一个周期后退出，便于联调")

    def handle(self, *args, **options):
        running = True

        def stop(_signum, _frame):
            nonlocal running
            running = False

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)

        self.stdout.write("monitor_worker 启动")
        while running:
            close_old_connections()
            started = time.monotonic()
            try:
                refreshed = refresh_resources()
            except Exception as exc:  # noqa: BLE001 单周期失败不退出
                refreshed = 0
                self.stderr.write(f"[ERROR] 刷新监控对象失败：{exc}")
            try:
                stats = run_once(stdout=self.stdout)
            except Exception as exc:  # noqa: BLE001 单周期失败不退出
                stats = {"rules": 0, "fired": 0, "resolved": 0, "errors": 0}
                self.stderr.write(f"[ERROR] 告警求值失败：{exc}")
            if refreshed:
                self.stdout.write(f"已刷新监控对象 {refreshed} 个")
            if stats.get("fired") or stats.get("resolved") or stats.get("errors"):
                self.stdout.write(
                    f"周期完成：规则 {stats['rules']}，触发 {stats['fired']}，"
                    f"恢复 {stats['resolved']}，异常 {stats['errors']}")
            if options["once"]:
                break
            elapsed = time.monotonic() - started
            wait = max(options["interval"] - elapsed, 0.0)
            while running and wait > 0:
                time.sleep(min(1.0, wait))
                wait -= 1.0
        self.stdout.write("monitor_worker 已停止")
