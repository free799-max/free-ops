"""持续采集发布日志，同时逐批补录上线前尚未归档的构建。"""

import signal
from datetime import timedelta
from threading import Event

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.db.models import Q
from django.utils import timezone

from ...models import ReleaseRecord
from ...release_logs import ACTIVE, MissingBuild, sync_record


class Command(BaseCommand):
    help = "同步发布状态并归档 Jenkins 控制台日志"

    def add_arguments(self, parser):
        parser.add_argument("--interval", type=float, default=5)
        parser.add_argument("--once", action="store_true", help="扫描一轮后退出")

    def handle(self, *args, **options):
        stop = Event()
        if not options["once"]:
            def shutdown(*_):
                stop.set()

            signal.signal(signal.SIGTERM, shutdown)
            signal.signal(signal.SIGINT, shutdown)

        while not stop.is_set():
            if not options["once"]:
                close_old_connections()
            due = ReleaseRecord.objects.filter(log_complete=False).filter(
                Q(log_retry_at__isnull=True) | Q(log_retry_at__lte=timezone.now())
            ).select_related("plan__pipeline__jenkins_instance",
                             "plan__app__pipeline__jenkins_instance")
            active = due.filter(status__in=ACTIVE).exclude(
                jenkins_build_url="", jenkins_queue_url="")
            history = due.exclude(status__in=ACTIVE).exclude(jenkins_build_url="")
            # 优先跟进在途构建。单次运行时扫描全部历史，常驻时分批补录。
            for records in (active, history if options["once"] else history[:5]):
                for record in records.iterator(chunk_size=50):
                    if stop.is_set():
                        return
                    try:
                        sync_record(record)
                    except Exception as exc:
                        retry = (timedelta(days=1) if isinstance(exc, MissingBuild)
                                 else timedelta(minutes=1))
                        ReleaseRecord.objects.filter(pk=record.pk, log_complete=False).update(
                            log_retry_at=timezone.now() + retry)
                        self.stderr.write(f"发布记录 {record.pk} 日志同步失败 ({type(exc).__name__})")
            if options["once"]:
                return
            stop.wait(options["interval"])
