"""节点订阅多个工作池，共享进程内的并发上限。阻塞的 SDK、Git 调用期间也要续租。"""

import logging
import socket
from contextlib import contextmanager
from datetime import timedelta
from threading import Event, Thread

from django.db import close_old_connections, connections, transaction
from django.utils import timezone

from ..models import TaskWorker
from .queue import heartbeat

OFFLINE_AFTER = timedelta(seconds=45)
logger = logging.getLogger(__name__)


@transaction.atomic
def register(worker_id, pools, concurrency=1):
    now = timezone.now()
    worker, created = TaskWorker.objects.select_for_update().get_or_create(
        worker_id=worker_id, defaults={"hostname": socket.gethostname()})
    if not created and not worker.stopped_at and worker.heartbeat_at > now - OFFLINE_AFTER:
        raise ValueError(f"节点 {worker_id} 正在运行，请指定其他 --worker-id")
    worker.concurrency = concurrency
    worker.hostname = socket.gethostname()
    worker.started_at = worker.heartbeat_at = now
    worker.stopped_at = None
    worker.save()
    worker.pools.set([pools] if isinstance(pools, str) else pools)
    return worker


def pulse(worker, *, stop=False):
    now = timezone.now()
    return TaskWorker.objects.filter(pk=worker.pk, started_at=worker.started_at).update(
        heartbeat_at=now, stopped_at=now if stop else None)


@contextmanager
def keep_alive(worker, run, lease_seconds):
    done = Event()

    def renew():
        try:
            while not done.wait(min(10, lease_seconds / 3)):
                try:
                    close_old_connections()
                    if not pulse(worker):
                        return
                    heartbeat(run.pk, worker.pk, lease_seconds=lease_seconds)
                except Exception:
                    logger.exception("Worker 心跳失败")
        finally:
            connections.close_all()

    thread = Thread(target=renew, daemon=True)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join(timeout=3)
