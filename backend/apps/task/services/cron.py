"""最小 5 段 cron 解析器，供任务计划使用。"""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo


class CronError(ValueError):
    pass


def _parse_field(expr: str, low: int, high: int) -> set[int]:
    values = set()
    for raw in str(expr).split(","):
        part = raw.strip()
        if not part:
            raise CronError(f"cron 字段为空: {expr!r}")
        step = 1
        if "/" in part:
            part, step_text = part.split("/", 1)
            try:
                step = int(step_text)
            except ValueError as exc:
                raise CronError(f"cron 步长非法: {step_text!r}") from exc
            if step <= 0:
                raise CronError(f"cron 步长必须为正数: {step_text!r}")
        if part == "*":
            start, end = low, high
        elif "-" in part:
            start_text, end_text = part.split("-", 1)
            try:
                start, end = int(start_text), int(end_text)
            except ValueError as exc:
                raise CronError(f"cron 范围非法: {part!r}") from exc
        else:
            try:
                start = end = int(part)
            except ValueError as exc:
                raise CronError(f"cron 值非法: {part!r}") from exc
        if start < low or end > high or start > end:
            raise CronError(f"cron 值超出范围 {low}-{high}: {part!r}")
        values.update(range(start, end + 1, step))
    return values


def parse_cron(expr: str):
    fields = str(expr or "").split()
    if len(fields) != 5:
        raise CronError("cron 必须为 5 段：分 时 日 月 周")
    minute = _parse_field(fields[0], 0, 59)
    hour = _parse_field(fields[1], 0, 23)
    day = _parse_field(fields[2], 1, 31)
    month = _parse_field(fields[3], 1, 12)
    weekday = {0 if value == 7 else value
               for value in _parse_field(fields[4], 0, 7)}
    return minute, hour, day, month, weekday


def validate_cron(expr: str) -> list[str]:
    try:
        parse_cron(expr)
    except CronError as exc:
        return [str(exc)]
    return []


def next_run_time(expr: str, after: datetime, tz_name: str = "Asia/Shanghai"):
    minute, hour, day, month, weekday = parse_cron(expr)
    try:
        tz = ZoneInfo(tz_name or "Asia/Shanghai")
    except Exception:
        tz = ZoneInfo("Asia/Shanghai")
    local = after.astimezone(tz)
    candidate = local.replace(second=0, microsecond=0) + timedelta(minutes=1)

    dom_restricted = set(range(1, 32)) != day
    dow_restricted = set(range(7)) != weekday

    for _ in range(366 * 24 * 60):
        if (candidate.month in month and candidate.hour in hour
                and candidate.minute in minute):
            dom_ok = candidate.day in day
            dow_ok = (candidate.weekday() + 1) % 7 in weekday
            if dom_restricted and dow_restricted:
                day_ok = dom_ok or dow_ok
            elif dom_restricted:
                day_ok = dom_ok
            elif dow_restricted:
                day_ok = dow_ok
            else:
                day_ok = True
            if day_ok:
                return candidate.astimezone(timezone.utc)
        candidate += timedelta(minutes=1)
    raise CronError("未来一年内没有匹配的执行时间")
