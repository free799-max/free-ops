from django.core.management.base import BaseCommand

from apps.monitor.cycle import evaluate


class Command(BaseCommand):
    help = "手动刷新监控对象并求值一次，常驻执行请使用任务平台"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", required=True)

    def handle(self, *args, **options):
        self.stdout.write(str(evaluate()))
