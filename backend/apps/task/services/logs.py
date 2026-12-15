"""任务日志写入：分块持久化、ANSI 清理、敏感值脱敏。"""

import re
import threading
import time

from django.db import transaction
from django.db.models import Max

from apps.task.models import TaskLog

from .secrets import redact

ANSI_RE = re.compile(
    r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")
MAX_BUFFER_LINES = 20
MAX_LINE_LENGTH = 16000


class RunLogger:
    def __init__(self, run_id: int, secret_values=None):
        self.run_id = run_id
        self.secret_values = secret_values or []
        self.buffer = []
        self.seq = None
        self.last_flush = time.monotonic()
        self.lock = threading.Lock()

    def _next_seq(self) -> int:
        if self.seq is None:
            value = (
                TaskLog.objects.filter(run_id=self.run_id)
                .aggregate(value=Max("seq"))["value"]
            )
            self.seq = value or 0
        self.seq += 1
        return self.seq

    def write(self, stream: str, text: str) -> None:
        if not text:
            return
        text = redact(text, self.secret_values)
        text = ANSI_RE.sub("", text)
        with self.lock:
            for line in text.splitlines(keepends=True):
                if len(line) > MAX_LINE_LENGTH:
                    line = line[:MAX_LINE_LENGTH] + "…\n"
                self.buffer.append((stream, line))
            overflow = len(self.buffer) >= MAX_BUFFER_LINES
        if overflow:
            self.flush()

    def system(self, text: str) -> None:
        self.write("system", text if text.endswith("\n") else text + "\n")

    def stdout(self, text: str) -> None:
        self.write("stdout", text)

    def stderr(self, text: str) -> None:
        self.write("stderr", text)

    def flush(self) -> None:
        with self.lock:
            if not self.buffer:
                return
            rows = []
            for stream, content in self.buffer:
                rows.append(TaskLog(
                    run_id=self.run_id, seq=self._next_seq(),
                    stream=stream, content=content,
                ))
            self.buffer.clear()
            with transaction.atomic():
                TaskLog.objects.bulk_create(rows, ignore_conflicts=True)
            self.last_flush = time.monotonic()

    def close(self) -> None:
        self.flush()


def read_logs(run_id: int, after: int = 0, limit: int = 500):
    limit = max(1, min(int(limit or 500), 2000))
    rows = list(
        TaskLog.objects.filter(run_id=run_id, seq__gt=after)
        .order_by("seq")[:limit]
    )
    return rows
