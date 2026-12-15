"""监控模块模型。

设计要点：
- 数据源只是"指标/日志在哪里"，凭据通过 secret:// 引用，不落明文；
- 监控对象（资源）由用户导入/手工登记，状态快照由 monitor_worker 定时刷新，
  页面列表不直连 Prometheus，避免打开页面就压垮数据源；
- 告警规则由平台自己求值，告警事件统一落 MonitorAlert，
  外部 Alertmanager 上报的事件也用同一张表（source=alertmanager）；
- for_seconds 用 pending 状态表达：先建 pending，持续达标后转 firing 并发通知。
"""

import re

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

SCOPE_CHOICES = [
    ("infra", "基础监控"),
    ("middleware", "中间件监控"),
    ("log", "日志监控"),
    ("application", "应用监控"),
]

KIND_CHOICES = [
    ("host", "主机"),
    ("mysql", "MySQL"),
    ("postgresql", "PostgreSQL"),
    ("redis", "Redis"),
    ("mongodb", "MongoDB"),
    ("nginx", "Nginx"),
    ("kafka", "Kafka"),
    ("rabbitmq", "RabbitMQ"),
    ("elasticsearch", "Elasticsearch"),
    ("kubernetes", "Kubernetes"),
    ("app", "应用"),
    ("log_source", "日志源"),
]

SEVERITY_CHOICES = [
    ("critical", "严重"),
    ("warning", "警告"),
    ("info", "提示"),
]

OPERATOR_CHOICES = [
    ("gt", "大于"),
    ("gte", "大于等于"),
    ("lt", "小于"),
    ("lte", "小于等于"),
    ("eq", "等于"),
    ("ne", "不等于"),
]

ALERT_STATUS_CHOICES = [
    ("pending", "待触发"),
    ("firing", "告警中"),
    ("acknowledged", "已确认"),
    ("resolved", "已恢复"),
]


class MonitorDatasource(models.Model):
    """监控数据源：Prometheus 兼容接口 / Loki（后续可扩展 ES）。"""

    KIND_CHOICES = [
        ("prometheus", "Prometheus"),
        ("loki", "Loki"),
        ("elasticsearch", "Elasticsearch"),
    ]
    AUTH_CHOICES = [
        ("none", "无认证"),
        ("basic", "Basic 认证"),
        ("bearer", "Bearer Token"),
    ]

    name = models.CharField("名称", max_length=64, unique=True)
    kind = models.CharField("类型", max_length=20, choices=KIND_CHOICES,
                            default="prometheus")
    base_url = models.CharField(
        "地址", max_length=512,
        help_text="如 http://prometheus:9090 或 http://loki:3100")
    auth_type = models.CharField("认证方式", max_length=10,
                                 choices=AUTH_CHOICES, default="none")
    username = models.CharField("账号", max_length=128, blank=True, default="")
    secret_ref = models.CharField(
        "密钥引用", max_length=128, blank=True, default="",
        help_text="secret://<id>，在「密钥管理」中维护 Token/密码")
    verify_ssl = models.BooleanField("校验 SSL 证书", default=True)
    timeout = models.PositiveSmallIntegerField("超时（秒）", default=10)
    is_default = models.BooleanField("默认数据源", default=False)
    enabled = models.BooleanField("启用", default=True)
    remark = models.CharField("备注", max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="monitor_datasources",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["kind", "name"]
        verbose_name = "监控数据源"

    def __str__(self):
        return f"{self.name}（{self.get_kind_display()}）"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            MonitorDatasource.objects.filter(
                kind=self.kind).exclude(pk=self.pk).update(is_default=False)


class MonitorResource(models.Model):
    """监控对象：主机、中间件实例、日志源、应用。"""

    STATUS_CHOICES = [
        ("up", "正常"),
        ("down", "异常"),
        ("unknown", "未知"),
    ]

    name = models.CharField("名称", max_length=128)
    scope = models.CharField("分类", max_length=16, choices=SCOPE_CHOICES,
                             default="infra")
    kind = models.CharField("类型", max_length=24, choices=KIND_CHOICES,
                            default="host")
    datasource = models.ForeignKey(
        MonitorDatasource, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="resources", verbose_name="数据源")
    labels = models.JSONField(
        "匹配标签", default=dict, blank=True,
        help_text="用于拼接查询条件，如 {\"instance\": \"10.0.0.5:9100\"}")
    log_selector = models.CharField(
        "日志选择器", max_length=512, blank=True, default="",
        help_text="日志源使用，如 {app=\"order-service\"}")
    group = models.CharField("分组", max_length=64, blank=True, default="",
                             help_text="业务组 / 环境，用于筛选")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    order = models.PositiveIntegerField("排序", default=0)
    enabled = models.BooleanField("启用", default=True)

    last_status = models.CharField("最近状态", max_length=10,
                                   choices=STATUS_CHOICES, default="unknown")
    last_checked_at = models.DateTimeField("最近检查时间", null=True, blank=True)
    last_detail = models.JSONField("指标快照", default=dict, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="monitor_resources",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["scope", "order", "id"]
        verbose_name = "监控对象"
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "kind", "name"],
                name="uniq_monitor_resource_name"),
        ]

    def __str__(self):
        return f"{self.name}（{self.get_kind_display()}，{self.get_scope_display()}）"


class MonitorAlertRule(models.Model):
    """告警规则：平台按周期查询数据源并求值。"""

    KIND_CHOICES = [
        ("metric", "指标（PromQL）"),
        ("log", "日志（LogQL）"),
    ]

    name = models.CharField("规则名称", max_length=128, unique=True)
    scope = models.CharField("分类", max_length=16, choices=SCOPE_CHOICES,
                             default="infra")
    kind = models.CharField("规则类型", max_length=10, choices=KIND_CHOICES,
                            default="metric")
    datasource = models.ForeignKey(
        MonitorDatasource, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="rules", verbose_name="数据源")
    expr = models.TextField(
        "查询表达式", help_text="PromQL 或 LogQL，返回值与阈值比较")
    operator = models.CharField("比较", max_length=4,
                                choices=OPERATOR_CHOICES, default="gt")
    threshold = models.FloatField("阈值", default=0)
    for_seconds = models.PositiveIntegerField(
        "持续时长（秒）", default=0,
        help_text="条件持续满足该时长后才真正告警，0 表示立即告警")
    severity = models.CharField("级别", max_length=10,
                                choices=SEVERITY_CHOICES, default="warning")
    summary = models.CharField(
        "告警标题", max_length=255, blank=True, default="",
        help_text="留空时使用规则名称")
    description = models.TextField(
        "告警说明", blank=True, default="",
        help_text="支持 {labels.instance} 占位符")
    labels = models.JSONField("附加标签", default=dict, blank=True)
    channels = models.ManyToManyField(
        "notify.NotifyChannel", blank=True, related_name="monitor_rules",
        verbose_name="通知渠道")
    enabled = models.BooleanField("启用", default=True)
    notify_resolved = models.BooleanField("恢复时通知", default=True)

    last_eval_at = models.DateTimeField("最近求值时间", null=True, blank=True)
    last_state = models.CharField("最近状态", max_length=10, blank=True,
                                  default="", choices=[
                                      ("ok", "正常"), ("firing", "告警"),
                                      ("error", "异常")])
    last_error = models.CharField("最近错误", max_length=500, blank=True,
                                  default="")
    last_value = models.FloatField("最近值", null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="monitor_rules",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-enabled", "name"]
        verbose_name = "监控告警规则"

    def __str__(self):
        return self.name

    def compare(self, value: float) -> bool:
        ops = {
            "gt": value > self.threshold,
            "gte": value >= self.threshold,
            "lt": value < self.threshold,
            "lte": value <= self.threshold,
            "eq": value == self.threshold,
            "ne": value != self.threshold,
        }
        return ops.get(self.operator, False)


class MonitorAlert(models.Model):
    """告警事件：同一 fingerprint 同时只允许一条活跃记录。"""

    SOURCE_CHOICES = [
        ("rule", "规则"),
        ("alertmanager", "Alertmanager"),
    ]

    rule = models.ForeignKey(
        MonitorAlertRule, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="alerts", verbose_name="规则")
    source = models.CharField("来源", max_length=16, choices=SOURCE_CHOICES,
                              default="rule")
    fingerprint = models.CharField("指纹", max_length=64, db_index=True)
    scope = models.CharField("分类", max_length=16, choices=SCOPE_CHOICES,
                             default="infra")
    severity = models.CharField("级别", max_length=10,
                                choices=SEVERITY_CHOICES, default="warning")
    status = models.CharField("状态", max_length=12,
                              choices=ALERT_STATUS_CHOICES, default="firing")
    labels = models.JSONField("标签", default=dict, blank=True)
    annotations = models.JSONField("注解", default=dict, blank=True)
    value = models.FloatField("当前值", null=True, blank=True)
    summary = models.CharField("标题", max_length=255, blank=True, default="")
    description = models.TextField("说明", blank=True, default="")
    started_at = models.DateTimeField("开始时间", default=timezone.now)
    last_seen_at = models.DateTimeField("最近发生", default=timezone.now)
    resolved_at = models.DateTimeField("恢复时间", null=True, blank=True)
    acked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="monitor_acks",
        verbose_name="确认人")
    acked_at = models.DateTimeField("确认时间", null=True, blank=True)
    note = models.CharField("备注", max_length=255, blank=True, default="")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-started_at", "-id"]
        verbose_name = "监控告警"
        constraints = [
            models.UniqueConstraint(
                fields=["fingerprint"],
                condition=Q(status__in=["pending", "firing", "acknowledged"]),
                name="uniq_monitor_active_alert"),
        ]
        indexes = [
            models.Index(fields=["status", "severity"]),
            models.Index(fields=["scope", "started_at"]),
        ]

    def __str__(self):
        return f"{self.summary or self.fingerprint}（{self.get_status_display()}）"

    @property
    def is_active(self) -> bool:
        return self.status in ("pending", "firing", "acknowledged")


class MonitorAlertLog(models.Model):
    """告警时间线。"""

    ACTION_CHOICES = [
        ("fired", "触发"),
        ("notified", "已通知"),
        ("acked", "确认"),
        ("silenced", "静默"),
        ("resolved", "恢复"),
        ("reopened", "重新触发"),
    ]

    alert = models.ForeignKey(
        MonitorAlert, on_delete=models.CASCADE, related_name="timeline",
        verbose_name="告警")
    action = models.CharField("动作", max_length=12, choices=ACTION_CHOICES)
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="操作人")
    detail = models.CharField("说明", max_length=255, blank=True, default="")
    created_at = models.DateTimeField("时间", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "监控告警时间线"


class MonitorSilence(models.Model):
    """静默规则：按标签匹配，命中后不新建告警、不发通知。"""

    name = models.CharField("名称", max_length=128)
    scope = models.CharField("分类", max_length=16, choices=SCOPE_CHOICES,
                             blank=True, default="")
    matchers = models.JSONField(
        "匹配条件", default=list, blank=True,
        help_text='[{"label": "instance", "value": "10.0.0.1:9100", "regex": false}]')
    starts_at = models.DateTimeField("开始时间", default=timezone.now)
    ends_at = models.DateTimeField("结束时间", null=True, blank=True)
    reason = models.CharField("原因", max_length=255, blank=True, default="")
    enabled = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="monitor_silences",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "监控静默"

    def __str__(self):
        return self.name

    def is_active(self, now=None) -> bool:
        now = now or timezone.now()
        if not self.enabled or self.starts_at > now:
            return False
        return self.ends_at is None or self.ends_at > now

    def matches(self, scope: str, labels: dict) -> bool:
        if self.scope and self.scope != scope:
            return False
        if not self.matchers and not self.scope:
            return False
        for matcher in self.matchers or []:
            label = matcher.get("label")
            expected = matcher.get("value", "")
            if not label:
                continue
            actual = str((labels or {}).get(label, ""))
            if matcher.get("regex"):
                try:
                    if not re.search(expected, actual):
                        return False
                except re.error:
                    return False
            elif actual != str(expected):
                return False
        return True
