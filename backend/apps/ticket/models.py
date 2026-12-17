import os
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone


def ticket_attachment_path(instance, filename):
    ext = os.path.splitext(filename)[1][:20]
    name = f"{timezone.now():%Y/%m/%d}/{uuid.uuid4().hex}{ext}"
    return f"ticket_attachments/{name}"


PRIORITY_CHOICES = [
    ("urgent", "紧急"),
    ("high", "高"),
    ("medium", "中"),
    ("low", "低"),
]
PRIORITY_ORDER = {"urgent": 0, "high": 1, "medium": 2, "low": 3}


class BusinessCalendar(models.Model):
    name = models.CharField("名称", max_length=64)
    timezone = models.CharField("时区", max_length=64, default="Asia/Shanghai")
    workdays = models.JSONField(
        "工作日",
        default=list,
        blank=True,
        help_text="0=周一 ... 6=周日，如 [0,1,2,3,4]",
    )
    work_hours = models.JSONField(
        "工作时间段",
        default=list,
        blank=True,
        help_text='如 [["09:00","12:00"],["13:30","18:00"]]',
    )
    holidays = models.JSONField(
        "节假日", default=list, blank=True, help_text='["2026-10-01"]'
    )
    enabled = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "工作日历"

    def __str__(self):
        return self.name


class SLAPolicy(models.Model):
    name = models.CharField("名称", max_length=64)
    description = models.CharField("说明", max_length=255, blank=True, default="")
    calendar = models.ForeignKey(
        BusinessCalendar, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="sla_policies", verbose_name="工作日历",
    )
    response_rules = models.JSONField(
        "响应时限(分钟)", default=dict, blank=True,
        help_text='如 {"urgent": 15, "high": 30, "medium": 120, "low": 480}',
    )
    resolve_rules = models.JSONField(
        "解决时限(分钟)", default=dict, blank=True,
        help_text='如 {"urgent": 240, "high": 480, "medium": 1440, "low": 4320}',
    )
    pause_statuses = models.JSONField(
        "暂停状态", default=list, blank=True, help_text='如 ["pending"]'
    )
    escalation_rules = models.JSONField(
        "升级规则", default=list, blank=True,
        help_text='[{"event":"resolve_breach","raise_priority":true,"reassign_group_id":1}]',
    )
    enabled = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "SLA 策略"

    def __str__(self):
        return self.name


class TicketType(models.Model):
    CATEGORY_CHOICES = [
        ("incident", "故障"),
        ("problem", "问题"),
        ("change", "变更"),
        ("release", "发布"),
        ("service_request", "服务请求"),
        ("access", "权限申请"),
        ("other", "其他"),
    ]

    code = models.SlugField("编码", max_length=64, unique=True)
    name = models.CharField("名称", max_length=64)
    category = models.CharField("分类", max_length=32, choices=CATEGORY_CHOICES, default="other")
    description = models.CharField("说明", max_length=255, blank=True, default="")
    icon = models.CharField("图标", max_length=64, blank=True, default="")
    workflow_definition = models.ForeignKey(
        "workflow.WorkflowDefinition", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="ticket_types", verbose_name="流程定义",
    )
    form = models.ForeignKey(
        "workflow.FormDefinition", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="ticket_types", verbose_name="表单",
    )
    sla_policy = models.ForeignKey(
        SLAPolicy, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="ticket_types", verbose_name="SLA 策略",
    )
    default_priority = models.CharField(
        "默认优先级", max_length=16, choices=PRIORITY_CHOICES, default="medium"
    )
    assignment_config = models.JSONField(
        "分派配置", default=dict, blank=True,
        help_text='如 {"assignee_id": 1, "assignee_group_id": 2}',
    )
    handler_role_codes = models.JSONField(
        "处理人角色编码", default=list, blank=True,
        help_text='如 ["ops", "sre"]，为空且未配置处理组时允许任意登录用户处理',
    )
    notify_channels = models.ManyToManyField(
        "notify.NotifyChannel", blank=True, related_name="ticket_types", verbose_name="通知渠道"
    )
    is_active = models.BooleanField("启用", default=True)
    sort = models.IntegerField("排序", default=0)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["sort", "id"]
        verbose_name = "工单类型"

    def __str__(self):
        return self.name


class Ticket(models.Model):
    STATUS_CHOICES = [
        ("pending_approval", "审批中"),
        ("open", "待处理"),
        ("in_progress", "处理中"),
        ("pending", "挂起"),
        ("resolved", "已解决"),
        ("closed", "已关闭"),
        ("canceled", "已取消"),
        ("rejected", "已驳回"),
    ]
    SOURCE_CHOICES = [
        ("web", "页面"),
        ("alert", "告警"),
        ("api", "API"),
        ("system", "系统"),
    ]
    ACTIVE_STATUSES = ["pending_approval", "open", "in_progress", "pending"]
    TERMINAL_STATUSES = ["closed", "canceled"]

    ticket_no = models.CharField("工单号", max_length=64, unique=True)
    type = models.ForeignKey(
        TicketType, on_delete=models.PROTECT, related_name="tickets", verbose_name="工单类型"
    )
    title = models.CharField("标题", max_length=255)
    description = models.TextField("描述", blank=True, default="")
    status = models.CharField("状态", max_length=20, choices=STATUS_CHOICES, default="open")
    priority = models.CharField("优先级", max_length=16, choices=PRIORITY_CHOICES, default="medium")
    impact = models.CharField("影响范围", max_length=16, blank=True, default="")
    urgency = models.CharField("紧急程度", max_length=16, blank=True, default="")
    source = models.CharField("来源", max_length=16, choices=SOURCE_CHOICES, default="web")
    source_key = models.CharField("去重键", max_length=128, blank=True, default="", db_index=True)
    source_payload = models.JSONField("来源数据", default=dict, blank=True)
    form_data = models.JSONField("表单数据", default=dict, blank=True)
    form_schema_snapshot = models.JSONField("表单快照", default=dict, blank=True)
    workflow_instance = models.ForeignKey(
        "workflow.ProcessInstance", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="tickets", verbose_name="流程实例",
    )
    workflow_status = models.CharField("审批状态", max_length=16, blank=True, default="")
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="reported_tickets", verbose_name="上报人",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="assigned_tickets", verbose_name="处理人",
    )
    assignee_group = models.ForeignKey(
        "workflow.UserGroup", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="tickets", verbose_name="处理组",
    )
    project = models.ForeignKey(
        "cmdb.AssetInstance", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="tickets", verbose_name="关联项目",
    )
    alert = models.ForeignKey(
        "monitor.MonitorAlert", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="tickets", verbose_name="关联告警",
    )
    parent = models.ForeignKey(
        "self", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="children", verbose_name="父工单",
    )
    watchers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="watched_tickets", verbose_name="关注人"
    )
    sla_policy = models.ForeignKey(
        SLAPolicy, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="tickets", verbose_name="SLA 策略",
    )
    response_due_at = models.DateTimeField("响应截止", null=True, blank=True)
    resolve_due_at = models.DateTimeField("解决截止", null=True, blank=True)
    first_response_at = models.DateTimeField("首次响应", null=True, blank=True)
    resolved_at = models.DateTimeField("解决时间", null=True, blank=True)
    closed_at = models.DateTimeField("关闭时间", null=True, blank=True)
    sla_paused_at = models.DateTimeField("SLA 暂停时间", null=True, blank=True)
    sla_paused_seconds = models.PositiveIntegerField("SLA 累计暂停秒数", default=0)
    response_breached = models.BooleanField("响应超时", default=False)
    resolve_breached = models.BooleanField("解决超时", default=False)
    sla_breached = models.BooleanField("SLA 超时", default=False)
    pending_reason = models.CharField("挂起原因", max_length=64, blank=True, default="")
    pending_note = models.CharField("挂起说明", max_length=255, blank=True, default="")
    reopen_count = models.PositiveIntegerField("重开次数", default=0)
    satisfaction_score = models.SmallIntegerField("满意度评分", null=True, blank=True)
    satisfaction_comment = models.TextField("满意度评价", blank=True, default="")
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="关闭人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "工单"
        indexes = [
            models.Index(fields=["status", "priority"]),
            models.Index(fields=["assignee", "status"]),
            models.Index(fields=["reporter", "status"]),
            models.Index(fields=["assignee_group", "status"]),
            models.Index(fields=["type", "status"]),
            models.Index(fields=["created_at"]),
            models.Index(fields=["resolve_due_at"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["source", "source_key"],
                condition=Q(source_key__gt="")
                & Q(status__in=["pending_approval", "open", "in_progress", "pending"]),
                name="uniq_ticket_active_source_key",
            )
        ]

    def __str__(self):
        return f"{self.ticket_no} {self.title}"

    @property
    def is_terminal(self) -> bool:
        return self.status in ("resolved", "closed", "canceled", "rejected")

    @property
    def is_overdue(self) -> bool:
        if self.status in ("resolved", "closed", "canceled", "rejected"):
            return self.resolve_breached or self.response_breached
        if self.sla_paused_at:
            return False
        now = timezone.now()
        if self.response_due_at and not self.first_response_at and self.response_due_at <= now:
            return True
        if self.resolve_due_at and self.resolve_due_at <= now:
            return True
        return self.sla_breached


class TicketCounter(models.Model):
    prefix = models.CharField("前缀", max_length=16)
    date = models.DateField("日期")
    value = models.PositiveIntegerField("计数", default=0)

    class Meta:
        verbose_name = "工单编号计数"
        constraints = [
            models.UniqueConstraint(fields=["prefix", "date"], name="uniq_ticket_counter")
        ]


class TicketComment(models.Model):
    ticket = models.ForeignKey(
        Ticket, on_delete=models.CASCADE, related_name="comments", verbose_name="工单"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="ticket_comments", verbose_name="作者",
    )
    content = models.TextField("内容")
    is_internal = models.BooleanField("内部备注", default=False)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "工单评论"


class TicketAttachment(models.Model):
    ticket = models.ForeignKey(
        Ticket, on_delete=models.CASCADE, related_name="attachments", verbose_name="工单"
    )
    comment = models.ForeignKey(
        TicketComment, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="attachments", verbose_name="评论",
    )
    uploader = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="ticket_attachments", verbose_name="上传人",
    )
    file = models.FileField("文件", upload_to=ticket_attachment_path)
    original_name = models.CharField("文件名", max_length=255)
    content_type = models.CharField("类型", max_length=128, blank=True, default="")
    size = models.PositiveBigIntegerField("大小", default=0)
    created_at = models.DateTimeField("上传时间", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "工单附件"


class TicketTimeline(models.Model):
    ticket = models.ForeignKey(
        Ticket, on_delete=models.CASCADE, related_name="timeline", verbose_name="工单"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="操作人",
    )
    event_type = models.CharField("事件类型", max_length=48)
    summary = models.CharField("摘要", max_length=255)
    detail = models.JSONField("详情", default=dict, blank=True)
    created_at = models.DateTimeField("时间", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "工单时间线"


class TicketLink(models.Model):
    LINK_TYPES = [
        ("related", "相关"),
        ("duplicate", "重复"),
        ("blocks", "阻塞"),
        ("blocked_by", "被阻塞"),
        ("parent", "父工单"),
        ("child", "子工单"),
    ]

    from_ticket = models.ForeignKey(
        Ticket, on_delete=models.CASCADE, related_name="links_out", verbose_name="源工单"
    )
    to_ticket = models.ForeignKey(
        Ticket, on_delete=models.CASCADE, related_name="links_in", verbose_name="目标工单"
    )
    link_type = models.CharField("关系", max_length=16, choices=LINK_TYPES, default="related")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="创建人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "工单关联"
        constraints = [
            models.UniqueConstraint(
                fields=["from_ticket", "to_ticket", "link_type"],
                name="uniq_ticket_link",
            )
        ]


class TicketAsset(models.Model):
    RELATION_CHOICES = [
        ("affected", "影响资产"),
        ("change_target", "变更目标"),
        ("linked", "关联资产"),
    ]

    ticket = models.ForeignKey(
        Ticket, on_delete=models.CASCADE, related_name="ticket_assets", verbose_name="工单"
    )
    asset = models.ForeignKey(
        "cmdb.AssetInstance", on_delete=models.CASCADE,
        related_name="ticket_links", verbose_name="资产",
    )
    relation = models.CharField(
        "关系", max_length=16, choices=RELATION_CHOICES, default="affected"
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "工单资产"
        constraints = [
            models.UniqueConstraint(
                fields=["ticket", "asset", "relation"], name="uniq_ticket_asset"
            )
        ]


class TicketAssignmentRule(models.Model):
    name = models.CharField("名称", max_length=64)
    sort = models.IntegerField("排序", default=0)
    conditions = models.JSONField(
        "匹配条件", default=dict, blank=True,
        help_text='使用条件 DSL，如 {"field":"priority","op":"eq","value":"urgent"}',
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="指派给用户",
    )
    assignee_group = models.ForeignKey(
        "workflow.UserGroup", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="指派给用户组",
    )
    enabled = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["sort", "id"]
        verbose_name = "分派规则"

    def __str__(self):
        return self.name


class TicketNotification(models.Model):
    TYPE_CHOICES = [
        ("todo", "待办"),
        ("urge", "催办"),
        ("result", "结果"),
        ("cc", "抄送"),
        ("info", "通知"),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="ticket_notifications", verbose_name="接收人",
    )
    ticket = models.ForeignKey(
        Ticket, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="notifications", verbose_name="工单",
    )
    task_id = models.BigIntegerField("审批任务", null=True, blank=True)
    type = models.CharField("类型", max_length=16, choices=TYPE_CHOICES, default="info")
    title = models.CharField("标题", max_length=200)
    content = models.TextField("内容", blank=True, default="")
    is_read = models.BooleanField("已读", default=False)
    read_at = models.DateTimeField("已读时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "工单通知"
        indexes = [
            models.Index(fields=["user", "is_read"]),
        ]
