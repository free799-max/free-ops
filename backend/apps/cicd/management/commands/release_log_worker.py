"""保留手动补录入口，常驻采集由统一调度器和 Worker 执行。"""

from django.core.management.base import BaseCommand

from ...release_logs import collect_due


class Command(BaseCommand):
    help = "手动补录待采集的发布日志（仅单次）"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", required=True)

    def handle(self, *args, **options):
        collect_due(history_limit=None, stderr=self.stderr)
