from django.conf import settings
from django.db import models


class TicketCategory(models.Model):
    """工单分类：如服务器申请、权限申请、变更发布、故障处理。"""

    code = models.SlugField("分类编码", max_length=64, unique=True)
    name = models.CharField("分类名称", max_length=64)
    icon = models.CharField(
        "图标", max_length=64, blank=True, default="",
        help_text="Iconify 图标名，如 ri:server-line")
    order = models.IntegerField("排序", default=0)
    description = models.CharField("描述", max_length=255, blank=True, default="")
    enabled = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class TicketProcess(models.Model):
    """流程定义：表单字段 + vue-flow 审批流图 + 通知渠道。"""

    name = models.CharField("流程名称", max_length=128)
    category = models.ForeignKey(
        TicketCategory, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="processes", verbose_name="所属分类")
    description = models.CharField("描述", max_length=255, blank=True, default="")
    form_fields = models.JSONField(
        "表单字段", default=list,
        help_text="元素形如 {key, label, type: text|textarea|number|select|date, "
                  "required: bool, options: [str]}")
    structure = models.JSONField(
        "流程结构", default=dict,
        help_text="vue-flow 图：{nodes: [{id, type: start|approval|cc|end, "
                  "position: {x, y}, data: {label, assigneeType: user|role, "
                  "assignees: [int]}}], edges: [{id, source, target}]}")
    version = models.IntegerField("版本", default=1)
    is_active = models.BooleanField("启用", default=True)
    notify_channels = models.ManyToManyField(
        "notify.NotifyChannel", verbose_name="通知渠道", blank=True,
        related_name="ticket_processes")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="创建人")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return self.name


class Ticket(models.Model):
    """工单：提交时快照流程定义，按快照流转，流程后续变更不影响在途工单。"""

    class Priority(models.TextChoices):
        LOW = "low", "低"
        NORMAL = "normal", "普通"
        HIGH = "high", "高"
        URGENT = "urgent", "紧急"

    class Status(models.TextChoices):
        RUNNING = "running", "审批中"
        COMPLETED = "completed", "已完成"
        REJECTED = "rejected", "已拒绝"
        CANCELED = "canceled", "已撤销"

    sn = models.CharField("工单号", max_length=32, unique=True, db_index=True)
    title = models.CharField("标题", max_length=200)
    category = models.ForeignKey(
        TicketCategory, null=True, blank=True, on_delete=models.SET_NULL,
        verbose_name="分类")
    process = models.ForeignKey(
        TicketProcess, null=True, blank=True, on_delete=models.SET_NULL,
        verbose_name="流程")
    process_name = models.CharField(
        "流程名称快照", max_length=128, blank=True, default="")
    process_version = models.IntegerField("流程版本快照", default=1)
    form_schema = models.JSONField("表单定义快照", default=list)
    form_data = models.JSONField("表单数据", default=dict)
    flow_snapshot = models.JSONField("流程结构快照", default=dict)
    priority = models.CharField(
        "优先级", max_length=16, choices=Priority.choices,
        default=Priority.NORMAL)
    status = models.CharField(
        "状态", max_length=16, choices=Status.choices,
        default=Status.RUNNING, db_index=True)
    current_node_id = models.CharField(
        "当前节点ID", max_length=64, null=True, blank=True)
    current_node_name = models.CharField(
        "当前节点名称", max_length=128, null=True, blank=True)
    current_assignees = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name="todo_tickets",
        verbose_name="当前处理人")
    creator = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="created_tickets",
        verbose_name="发起人")
    last_urge_at = models.DateTimeField("最近催办时间", null=True, blank=True)
    finished_at = models.DateTimeField("完成时间", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.sn} {self.title}"


class TicketFlowRecord(models.Model):
    """工单流转记录：提交/审批/拒绝/转交/催办/撤销/评论/抄送。"""

    class Action(models.TextChoices):
        SUBMIT = "submit", "提交"
        APPROVE = "approve", "通过"
        REJECT = "reject", "拒绝"
        TRANSFER = "transfer", "转交"
        URGE = "urge", "催办"
        CANCEL = "cancel", "撤销"
        COMMENT = "comment", "评论"
        CC = "cc", "抄送"

    ticket = models.ForeignKey(
        Ticket, on_delete=models.CASCADE, related_name="records",
        verbose_name="工单")
    node_id = models.CharField(
        "节点ID", max_length=64, null=True, blank=True)
    node_name = models.CharField(
        "节点名称", max_length=128, null=True, blank=True)
    action = models.CharField("动作", max_length=16, choices=Action.choices)
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="操作人")
    operator_name = models.CharField(
        "操作人名称", max_length=64, blank=True, default="")
    comment = models.TextField("意见", blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["created_at", "id"]

    def __str__(self):
        return f"{self.ticket.sn} {self.get_action_display()}"


class TicketNotification(models.Model):
    """工单站内信：待办/结果/催办/抄送。"""

    class Type(models.TextChoices):
        TODO = "todo", "待办"
        RESULT = "result", "结果"
        URGE = "urge", "催办"
        CC = "cc", "抄送"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="ticket_notifications", verbose_name="接收人")
    ticket = models.ForeignKey(
        Ticket, null=True, blank=True, on_delete=models.SET_NULL,
        verbose_name="工单")
    type = models.CharField("类型", max_length=16, choices=Type.choices)
    title = models.CharField("标题", max_length=200)
    content = models.TextField("内容", blank=True, default="")
    is_read = models.BooleanField("已读", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["user", "is_read"])]

    def __str__(self):
        return f"{self.user} {self.title}"
