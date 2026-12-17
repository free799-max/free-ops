"""工作流 Worker：处理事件队列、超时提醒与延迟节点。"""

import signal
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.workflow.engine import (
    process_outbox_once,
    process_timeouts_and_reminders,
    wake_delay_tokens,
)


class Command(BaseCommand):
    help = "工作流 Worker：处理事件队列、任务超时/提醒和延迟节点"

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=float, default=2.0, help="轮询间隔（秒）")
        parser.add_argument("--once", action="store_true", help="只跑一个周期后退出")

    def handle(self, *args, **options):
        running = True

        def stop(_signum, _frame):
            nonlocal running
            running = False

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)

        self.stdout.write("workflow_worker 启动")
        while running:
            close_old_connections()
            started = time.monotonic()
            try:
                outbox = process_outbox_once()
            except Exception as exc:  # noqa: BLE001
                outbox = {"processed": 0, "failed": 1}
                self.stderr.write(f"[ERROR] 处理事件失败：{exc}")
            try:
                timers = process_timeouts_and_reminders()
            except Exception as exc:  # noqa: BLE001
                timers = {"timeouts": 0, "reminders": 0, "errors": 1}
                self.stderr.write(f"[ERROR] 处理超时提醒失败：{exc}")
            try:
                delays = wake_delay_tokens()
            except Exception as exc:  # noqa: BLE001
                delays = {"woken": 0, "errors": 1}
                self.stderr.write(f"[ERROR] 唤醒延迟节点失败：{exc}")
            if (
                outbox.get("processed")
                or outbox.get("failed")
                or timers.get("timeouts")
                or timers.get("reminders")
                or delays.get("woken")
            ):
                self.stdout.write(
                    f"周期完成：事件 {outbox}，超时提醒 {timers}，延迟节点 {delays}"
                )
            if options["once"]:
                break
            elapsed = time.monotonic() - started
            wait = max(options["interval"] - elapsed, 0.0)
            while running and wait > 0:
                time.sleep(min(0.5, wait))
                wait -= 0.5
        self.stdout.write("workflow_worker 已停止")
