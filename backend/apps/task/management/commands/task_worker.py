"""任务 Worker：从数据库队列领取并执行任务。"""

import logging
import os
import signal
import socket
import subprocess
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Event

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections, connections
from django.utils import timezone

from apps.task.engines.base import resolve_binary
from apps.task.models import TaskRun, WorkPool
from apps.task.runner import execute_run
from apps.task.services.workers import keep_alive, pulse, register
from apps.task.services.queue import claim_next, reap_expired_leases


logger = logging.getLogger(__name__)


def claim_fair(worker, pools, lease):
    # 空闲节点仅做一次队列查询。轮转起点，避免一个繁忙工作池占满后续所有空位。
    ready = set(TaskRun.objects.filter(
        pool_id__in=pools, status="queued", available_at__lte=timezone.now(),
    ).order_by().values_list("pool_id", flat=True).distinct())
    for _ in range(len(pools)):
        pool = pools[0]
        pools.rotate(-1)
        if pool in ready:
            run = claim_next(worker.pk, pool=pool, lease_seconds=lease)
            if run:
                return run
    return None


def execute(worker, run, lease):
    try:
        with keep_alive(worker, run, lease):
            execute_run(run.id, worker_id=worker.pk)
    except Exception:
        # 未知异常交由租约回收器收口，避免覆盖已完成的任务或留下孤立同步批次。
        logger.exception("任务 #%s 执行中断", run.pk)
    finally:
        connections.close_all()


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
        parser.add_argument("--pool", default="", help="逗号分隔的工作池，默认订阅全部")
        parser.add_argument("--concurrency", type=int, default=4, help="节点最大并发任务数")
        parser.add_argument("--worker-id", default="",
                            help="Worker 标识，默认 主机名:pid")

    def handle(self, *args, **options):
        if options["check"]:
            return self._check()
        worker_id = options["worker_id"] or (
            f"{socket.gethostname()}:{os.getpid()}")
        stopping = Event()

        def stop(_signum, _frame):
            stopping.set()
            self.stdout.write("收到退出信号，当前任务结束后停止")

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)

        available = list(WorkPool.objects.order_by("name").values_list("name", flat=True))
        selected = options["pool"].split(",") if options["pool"] else available
        pools = deque(dict.fromkeys(name.strip() for name in selected))
        if not pools or set(pools) - set(available):
            raise CommandError("请指定有效的工作池：" + ", ".join(available))
        limit = 1 if options["once"] else options["concurrency"]
        if not 1 <= limit <= 64:
            raise CommandError("节点并发数应在 1 到 64 之间")
        lease = options["lease"]
        if len(worker_id) > 128 or lease < 3:
            raise CommandError("节点标识最多 128 字符，租约至少 3 秒")
        try:
            worker = register(worker_id, list(pools), limit)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"task_worker 启动: {worker_id} / {','.join(pools)} / 并发 {limit}")
        last_reap = 0.0
        pending = set()
        try:
            with ThreadPoolExecutor(max_workers=limit, thread_name_prefix="task") as executor:
                while not stopping.is_set():
                    close_old_connections()
                    if not pulse(worker):
                        raise CommandError("节点已由其他进程接管")
                    now = time.monotonic()
                    if now - last_reap >= 30:
                        reap_expired_leases()
                        last_reap = now
                    pending = {job for job in pending if not job.done()}
                    while len(pending) < limit and not stopping.is_set():
                        run = claim_fair(worker, pools, lease)
                        if run is None:
                            break
                        self.stdout.write(f"执行任务 #{run.id} ({run.engine})")
                        if options["once"]:
                            with keep_alive(worker, run, lease):
                                execute_run(run.pk, worker_id=worker_id)
                            break
                        pending.add(executor.submit(execute, worker, run, lease))
                    if options["once"]:
                        break
                    stopping.wait(min(15, max(0.5, options["poll"])))
        finally:
            pulse(worker, stop=True)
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
