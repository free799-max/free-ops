"""按当前监控配置刷新资源并求值告警。"""

import logging

from .evaluator import run_once
from .models import MonitorAlertRule, MonitorResource
from .services import refresh_resources

logger = logging.getLogger(__name__)


def has_work():
    return (MonitorResource.objects.filter(enabled=True).exists() or
            MonitorAlertRule.objects.filter(enabled=True).exists())


def evaluate(*, can_continue=None):
    stats = {"refreshed": 0, "errors": 0}
    try:
        stats["refreshed"] = refresh_resources()
    except Exception:
        logger.exception("刷新监控对象失败")
        stats["errors"] += 1
    if not can_continue or can_continue():
        alerts = run_once()
        alerts["errors"] += stats["errors"]
        stats.update(alerts)
    return stats
