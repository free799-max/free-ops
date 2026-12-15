"""扫描并触发到期的任务计划。"""

import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.task.services.schedule import process_due


class Command(BaseCommand):
    help = "处理到期任务计划（cron）"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true",
                            help="只扫描一次后退出")
        parser.add_argument("--interval", type=float, default=30.0,
                            help="循环扫描间隔（秒）")

    def handle(self, *args, **options):
        try:
            while True:
                close_old_connections()
                created = process_due()
                if created:
                    self.stdout.write(f"创建任务 {len(created)} 个: {created}")
                if options["once"]:
                    break
                time.sleep(max(5.0, options["interval"]))
        except KeyboardInterrupt:
            self.stdout.write("run_schedules 已停止")
