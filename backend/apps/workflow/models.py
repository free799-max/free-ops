from django.conf import settings as django_settings
from django.db import models
from django.utils import timezone


class WorkflowCategory(models.Model):
    code = models.SlugField("编码", max_length=64, unique=True)
    name = models.CharField("名称", max_length=64)
    sort = models.IntegerField("排序", default=0)
    enabled = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["sort", "id"]
        verbose_name = "流程分类"

    def __str__(self):
        return self.name


class FormDefinition(models.Model):
    name = models.CharField("表单名称", max_length=128)
    code = models.SlugField("表单编码", max_length=64, unique=True, null=True, blank=True)
    description = models.CharField("说明", max_length=255, blank=True, default="")
    schema = models.JSONField("表单定义", default=dict, blank=True)
    settings = models.JSONField("扩展设置", default=dict, blank=True)
    version = models.PositiveIntegerField("版本", default=1)
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="created_forms", verbose_name="创建人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        verbose_name = "动态表单"

    def __str__(self):
        return self.name


class WorkflowDefinition(models.Model):
    STATUS_CHOICES = [
        ("draft", "草稿"),
        ("published", "已发布"),
        ("disabled", "已停用"),
        ("archived", "已归档"),
    ]

    key = models.SlugField("流程标识", max_length=64)
    name = models.CharField("流程名称", max_length=128)
    category = models.ForeignKey(
        WorkflowCategory, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="definitions", verbose_name="分类",
    )
    description = models.CharField("说明", max_length=255, blank=True, default="")
    icon = models.CharField("图标", max_length=64, blank=True, default="")
    version = models.PositiveIntegerField("版本", default=1)
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES, default="draft")
    form = models.ForeignKey(
        FormDefinition, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="workflow_definitions", verbose_name="表单",
    )
    form_schema_snapshot = models.JSONField("表单快照", default=dict, blank=True)
    flow_model = models.JSONField("流程模型", default=dict, blank=True)
    settings = models.JSONField("扩展设置", default=dict, blank=True)
    allow_cancel = models.BooleanField("允许撤销", default=True)
    allow_withdraw = models.BooleanField("允许撤回", default=True)
    published_at = models.DateTimeField("发布时间", null=True, blank=True)
    created_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="created_workflows", verbose_name="创建人",
    )
    updated_by = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="updated_workflows", verbose_name="更新人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-updated_at", "-id"]
        verbose_name = "流程定义"
        constraints = [
            models.UniqueConstraint(
                fields=["key", "version"], name="uniq_workflow_key_version"
            )
        ]
        indexes = [
            models.Index(fields=["key", "status"]),
        ]

    def __str__(self):
        return f"{self.name} v{self.version}"


class UserGroup(models.Model):
    name = models.CharField("名称", max_length=64)
    code = models.SlugField("编码", max_length=64, unique=True)
    description = models.CharField("说明", max_length=255, blank=True, default="")
    enabled = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "用户组"

    def __str__(self):
        return self.name


class UserGroupMember(models.Model):
    group = models.ForeignKey(
        UserGroup, on_delete=models.CASCADE, related_name="members", verbose_name="用户组"
    )
    user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="workflow_groups", verbose_name="用户",
    )
    is_leader = models.BooleanField("负责人", default=False)
    created_at = models.DateTimeField("加入时间", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "用户组成员"
        constraints = [
            models.UniqueConstraint(
                fields=["group", "user"], name="uniq_workflow_group_member"
            )
        ]

    def __str__(self):
        return f"{self.group_id}:{self.user_id}"


class ProcessInstance(models.Model):
    STATUS_CHOICES = [
        ("running", "审批中"),
        ("approved", "已通过"),
        ("rejected", "已驳回"),
        ("canceled", "已取消"),
        ("terminated", "已终止"),
    ]

    definition = models.ForeignKey(
        WorkflowDefinition, on_delete=models.PROTECT,
        related_name="instances", verbose_name="流程定义",
    )
    definition_key = models.CharField("流程标识", max_length=64)
    definition_version = models.PositiveIntegerField("流程版本", default=1)
    business_type = models.CharField("业务类型", max_length=64, blank=True, default="")
    business_id = models.BigIntegerField("业务编号", null=True, blank=True)
    business_key = models.CharField("业务键", max_length=128, blank=True, default="")
    title = models.CharField("标题", max_length=255)
    summary = models.CharField("摘要", max_length=512, blank=True, default="")
    form_data = models.JSONField("表单数据", default=dict, blank=True)
    variables = models.JSONField("流程变量", default=dict, blank=True)
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES, default="running")
    result = models.CharField("结果", max_length=16, blank=True, default="")
    start_user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="started_processes", verbose_name="发起人",
    )
    started_at = models.DateTimeField("发起时间", auto_now_add=True)
    ended_at = models.DateTimeField("结束时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "流程实例"
        indexes = [
            models.Index(fields=["business_type", "business_id"]),
            models.Index(fields=["business_key"]),
            models.Index(fields=["start_user", "status"]),
            models.Index(fields=["status", "updated_at"]),
        ]

    def __str__(self):
        return f"{self.title} [{self.status}]"


class ProcessToken(models.Model):
    STATUS_CHOICES = [
        ("active", "运行中"),
        ("waiting", "等待中"),
        ("completed", "已完成"),
        ("canceled", "已取消"),
        ("skipped", "已跳过"),
    ]

    instance = models.ForeignKey(
        ProcessInstance, on_delete=models.CASCADE,
        related_name="tokens", verbose_name="流程实例",
    )
    node_id = models.CharField("节点标识", max_length=64)
    node_type = models.CharField("节点类型", max_length=32, blank=True, default="")
    node_name = models.CharField("节点名称", max_length=128, blank=True, default="")
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES, default="active")
    parent_token = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="children", verbose_name="父令牌",
    )
    branch_key = models.CharField("分支标识", max_length=64, blank=True, default="")
    wake_at = models.DateTimeField("唤醒时间", null=True, blank=True)
    payload = models.JSONField("令牌数据", default=dict, blank=True)
    entered_at = models.DateTimeField("进入时间", default=timezone.now)
    left_at = models.DateTimeField("离开时间", null=True, blank=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "执行令牌"
        indexes = [
            models.Index(fields=["instance", "status"]),
            models.Index(fields=["instance", "node_id"]),
            models.Index(fields=["status", "wake_at"]),
        ]


class WorkflowTask(models.Model):
    APPROVAL_MODE_CHOICES = [
        ("any", "或签"),
        ("all", "会签"),
        ("sequential", "依次审批"),
    ]
    STATUS_CHOICES = [
        ("pending", "待处理"),
        ("approved", "已通过"),
        ("rejected", "已驳回"),
        ("returned", "已退回"),
        ("canceled", "已取消"),
    ]
    RESULT_CHOICES = [
        ("approve", "通过"),
        ("reject", "驳回"),
        ("return", "退回"),
        ("cancel", "取消"),
    ]

    instance = models.ForeignKey(
        ProcessInstance, on_delete=models.CASCADE,
        related_name="tasks", verbose_name="流程实例",
    )
    token = models.ForeignKey(
        ProcessToken, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="tasks", verbose_name="执行令牌",
    )
    node_id = models.CharField("节点标识", max_length=64)
    node_name = models.CharField("节点名称", max_length=128)
    approval_mode = models.CharField(
        "审批模式", max_length=16, choices=APPROVAL_MODE_CHOICES, default="any"
    )
    candidate_strategy = models.CharField("候选人策略", max_length=32, blank=True, default="")
    candidate_param = models.JSONField("候选人参数", default=dict, blank=True)
    form_permissions = models.JSONField("表单权限", default=dict, blank=True)
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES, default="pending")
    result = models.CharField("结果", max_length=16, choices=RESULT_CHOICES, blank=True, default="")
    due_at = models.DateTimeField("超时时间", null=True, blank=True)
    remind_at = models.DateTimeField("提醒时间", null=True, blank=True)
    remind_repeat_minutes = models.PositiveIntegerField("重复提醒间隔(分钟)", null=True, blank=True)
    remind_count = models.PositiveIntegerField("已提醒次数", default=0)
    timeout_action = models.CharField("超时动作", max_length=16, blank=True, default="")
    config = models.JSONField("节点快照", default=dict, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    completed_at = models.DateTimeField("完成时间", null=True, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "审批任务"
        indexes = [
            models.Index(fields=["instance", "status"]),
            models.Index(fields=["status", "due_at"]),
            models.Index(fields=["status", "remind_at"]),
        ]

    def __str__(self):
        return f"{self.node_name}({self.status})"


class WorkflowTaskAssignee(models.Model):
    STATUS_CHOICES = [
        ("waiting", "等待中"),
        ("pending", "待处理"),
        ("approved", "已通过"),
        ("rejected", "已驳回"),
        ("skipped", "已跳过"),
        ("canceled", "已取消"),
        ("delegated", "委派中"),
    ]
    KIND_CHOICES = [
        ("normal", "正常"),
        ("delegate", "委派"),
    ]

    task = models.ForeignKey(
        WorkflowTask, on_delete=models.CASCADE,
        related_name="assignees", verbose_name="审批任务",
    )
    user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="workflow_assignments", verbose_name="审批人",
    )
    order = models.PositiveIntegerField("顺序", default=0)
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES, default="pending")
    action = models.CharField("动作", max_length=16, blank=True, default="")
    comment = models.TextField("意见", blank=True, default="")
    acted_at = models.DateTimeField("操作时间", null=True, blank=True)
    kind = models.CharField("类型", max_length=16, choices=KIND_CHOICES, default="normal")
    source = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="delegates", verbose_name="原审批人记录",
    )
    delegated_to = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="被委派人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "审批人"
        indexes = [
            models.Index(fields=["user", "status"]),
        ]


class WorkflowCc(models.Model):
    instance = models.ForeignKey(
        ProcessInstance, on_delete=models.CASCADE,
        related_name="ccs", verbose_name="流程实例",
    )
    node_id = models.CharField("节点标识", max_length=64)
    node_name = models.CharField("节点名称", max_length=128, blank=True, default="")
    user = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="workflow_ccs", verbose_name="抄送人",
    )
    read_at = models.DateTimeField("已读时间", null=True, blank=True)
    created_at = models.DateTimeField("抄送时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        verbose_name = "抄送记录"
        constraints = [
            models.UniqueConstraint(
                fields=["instance", "node_id", "user"], name="uniq_workflow_cc"
            )
        ]


class WorkflowOperationLog(models.Model):
    instance = models.ForeignKey(
        ProcessInstance, on_delete=models.CASCADE,
        related_name="logs", verbose_name="流程实例",
    )
    task = models.ForeignKey(
        WorkflowTask, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="logs", verbose_name="审批任务",
    )
    node_id = models.CharField("节点标识", max_length=64, blank=True, default="")
    node_name = models.CharField("节点名称", max_length=128, blank=True, default="")
    operator = models.ForeignKey(
        django_settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="操作人",
    )
    action = models.CharField("动作", max_length=32)
    comment = models.TextField("意见", blank=True, default="")
    detail = models.JSONField("详情", default=dict, blank=True)
    created_at = models.DateTimeField("时间", auto_now_add=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "审批操作记录"


class WorkflowOutboxEvent(models.Model):
    STATUS_CHOICES = [
        ("pending", "待处理"),
        ("processing", "处理中"),
        ("done", "已完成"),
        ("failed", "失败"),
    ]

    event_type = models.CharField("事件类型", max_length=64)
    aggregate_type = models.CharField("聚合类型", max_length=64, blank=True, default="")
    aggregate_id = models.BigIntegerField("聚合编号", null=True, blank=True)
    payload = models.JSONField("载荷", default=dict, blank=True)
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES, default="pending")
    attempts = models.PositiveIntegerField("尝试次数", default=0)
    available_at = models.DateTimeField("可处理时间", default=timezone.now)
    locked_at = models.DateTimeField("锁定时间", null=True, blank=True)
    last_error = models.TextField("错误信息", blank=True, default="")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    processed_at = models.DateTimeField("处理完成时间", null=True, blank=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "流程事件"
        indexes = [
            models.Index(fields=["status", "available_at"]),
        ]
