import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.cmdb.sync.worker import process_one, schedule


class Command(BaseCommand):
    help = "CMDB 资产同步定时计划与采集队列"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--interval", type=int, default=5)

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            schedule()
            processed = process_one()
            if options["once"]:
                return
            if not processed:
                time.sleep(max(1, options["interval"]))
