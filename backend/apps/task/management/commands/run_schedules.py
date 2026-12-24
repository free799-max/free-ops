"""统一调度定时模板、CMDB 数据源、监控与发布日志。"""

import logging
import signal
from threading import Event

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils import timezone

from apps.task.services import flow_engine, periodic
from apps.task.services.schedule import process_due

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "统一调度到期任务"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="只扫描一次后退出")
        parser.add_argument("--interval", type=float, default=5, help="扫描间隔（秒）")

    def handle(self, *args, **options):
        stop = Event()
        if not options["once"]:
            for sig in (signal.SIGTERM, signal.SIGINT):
                signal.signal(sig, lambda *_: stop.set())
        while not stop.is_set():
            close_old_connections()
            now = timezone.now()
            for schedule in (process_due, periodic.schedule, flow_engine.process_due):
                try:
                    created = schedule(now)
                    if created:
                        self.stdout.write(f"创建任务 {created}")
                except Exception:
                    if options["once"]:
                        raise
                    logger.exception("计划扫描失败")
            if options["once"]:
                break
            stop.wait(max(1, options["interval"]))
