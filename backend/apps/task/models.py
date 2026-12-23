"""任务模块领域模型。

控制面只落库状态，执行由独立的 task_worker 进程完成。TaskRun 同时是
数据库队列：worker 通过 SELECT ... FOR UPDATE SKIP LOCKED 领取任务，
用 lease/heartbeat 处理进程异常退出。
"""

from django.conf import settings
from django.db import models
from django.utils import timezone


class TaskProject(models.Model):
    name = models.CharField("项目名称", max_length=128, unique=True)
    description = models.CharField("描述", max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="task_projects",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "任务项目"

    def __str__(self):
        return self.name


class TaskRepository(models.Model):
    """任务仓库；实际执行时固定到 commit SHA。"""

    PROVIDER_CHOICES = [
        ("gitee", "Gitee"), ("github", "GitHub"),
        ("gitlab", "GitLab"), ("other", "其他"),
    ]

    project = models.ForeignKey(
        TaskProject, on_delete=models.CASCADE, related_name="repositories",
        verbose_name="所属项目")
    name = models.CharField("仓库名称", max_length=64)
    description = models.CharField("说明", max_length=255, blank=True,
                                   default="")
    git_url = models.CharField("Git 地址", max_length=512)
    provider = models.CharField("提供商", max_length=16,
                                choices=PROVIDER_CHOICES, default="other")
    credential = models.ForeignKey(
        "secret.Secret", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="task_repositories", verbose_name="访问凭证",
        help_text="支持 HTTPS Token 或 SSH 私钥；凭证通过密钥库解析")
    default_branch = models.CharField("默认分支", max_length=128, default="main")
    subdir = models.CharField("仓库子目录", max_length=255, blank=True,
                              default="")
    sparse_paths = models.JSONField("稀疏检出路径", default=list, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["project_id", "name"]
        unique_together = ("project", "name")
        verbose_name = "任务仓库"

    def __str__(self):
        return f"{self.project.name}/{self.name}"


class TaskEnvironment(models.Model):
    """环境变量集；值可以是敏感值，也可以写 secret://<id> 引用密钥库。"""

    project = models.ForeignKey(
        TaskProject, on_delete=models.CASCADE, related_name="environments",
        verbose_name="所属项目")
    name = models.CharField("环境名称", max_length=64)
    description = models.CharField("描述", max_length=255, blank=True, default="")
    variables = models.JSONField("变量", default=dict, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["project_id", "name"]
        unique_together = ("project", "name")
        verbose_name = "任务环境"

    def __str__(self):
        return f"{self.project.name}/{self.name}"


class TaskInventory(models.Model):
    """独立维护的主机清单，不关联任务模板。"""

    TYPE_CHOICES = [
        ("static", "静态"), ("dynamic", "动态脚本"), ("cmdb", "CMDB"),
    ]

    project = models.ForeignKey(
        TaskProject, on_delete=models.CASCADE, related_name="inventories",
        verbose_name="所属项目")
    name = models.CharField("清单名称", max_length=64)
    inventory_type = models.CharField("类型", max_length=16,
                                      choices=TYPE_CHOICES, default="static")
    content = models.TextField("清单内容", blank=True, default="")
    cmdb_query = models.JSONField("CMDB 查询条件", default=dict, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["project_id", "name"]
        unique_together = ("project", "name")
        verbose_name = "主机清单"

    def __str__(self):
        return f"{self.project.name}/{self.name}"


class TaskTemplate(models.Model):
    ENGINE_CHOICES = [
        ("ansible", "Ansible"), ("terraform", "Terraform"), ("internal", "内部任务"),
    ]
    REF_POLICY_CHOICES = [
        ("branch", "分支"), ("tag", "Tag"), ("commit", "固定 Commit"),
    ]

    project = models.ForeignKey(
        TaskProject, on_delete=models.CASCADE, related_name="templates",
        verbose_name="所属项目")
    name = models.CharField("模板名称", max_length=128)
    engine = models.CharField("执行引擎", max_length=16,
                              choices=ENGINE_CHOICES)
    repository = models.ForeignKey(
        TaskRepository, null=True, blank=True, on_delete=models.PROTECT, related_name="templates",
        verbose_name="任务仓库")
    ref_policy = models.CharField("版本策略", max_length=16,
                                  choices=REF_POLICY_CHOICES, default="branch")
    ref = models.CharField("分支/Tag/Commit", max_length=255, default="main")
    entrypoint = models.CharField(
        "入口", max_length=512, blank=True,
        help_text="Ansible: playbook 路径；Terraform: 工作目录")
    workdir = models.CharField("仓库内工作目录", max_length=255, blank=True,
                               default="")
    environment = models.ForeignKey(
        TaskEnvironment, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="templates", verbose_name="环境变量集")
    variable_schema = models.JSONField("变量定义", default=list, blank=True)
    engine_options = models.JSONField("引擎参数", default=dict, blank=True)
    timeout_seconds = models.PositiveIntegerField("超时（秒）", default=3600)
    concurrency_key = models.CharField(
        "并发键", max_length=255, blank=True, default="",
        help_text="留空时按模板+环境生成；相同并发键的任务串行执行")
    enabled = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="task_templates",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["project_id", "name"]
        unique_together = ("project", "name")
        constraints = [models.CheckConstraint(
            condition=(
                models.Q(engine="internal", repository__isnull=True)
                | models.Q(engine__in=["ansible", "terraform"], repository__isnull=False)
            ), name="task_template_engine_source",
        ), models.UniqueConstraint(
            fields=["engine"], condition=models.Q(engine="internal"), name="one_internal_task_template",
        )]
        verbose_name = "任务模板"

    def __str__(self):
        return f"{self.project.name}/{self.name}"

    def resolved_concurrency_key(self):
        if self.concurrency_key:
            return self.concurrency_key
        env = self.environment.name if self.environment else "-"
        return f"task-template:{self.pk}:{env}"


class WorkPool(models.Model):
    name = models.SlugField(primary_key=True, max_length=64)
    title = models.CharField(max_length=80)
    paused = models.BooleanField(default=False)
    concurrency_limit = models.PositiveSmallIntegerField(default=0, help_text="0 表示共享节点可用并发")


class TaskWorker(models.Model):
    worker_id = models.CharField(max_length=128, primary_key=True)
    pools = models.ManyToManyField(WorkPool, related_name="workers")
    concurrency = models.PositiveSmallIntegerField(default=1)
    hostname = models.CharField(max_length=255)
    started_at = models.DateTimeField(default=timezone.now)
    heartbeat_at = models.DateTimeField(default=timezone.now)
    stopped_at = models.DateTimeField(null=True)


class TaskRun(models.Model):
    """一次任务执行，同时作为数据库队列中的一条作业。"""

    STATUS_CHOICES = [
        ("queued", "排队中"), ("preparing", "准备中"), ("running", "执行中"),
        ("success", "成功"), ("failed", "失败"), ("canceled", "已取消"),
        ("timeout", "超时"),
    ]
    MODE_CHOICES = [("apply", "执行"), ("plan", "预检/计划")]
    TRIGGER_CHOICES = [
        ("manual", "手动"), ("schedule", "定时"),
        ("webhook", "Git Webhook"), ("api", "API"),
        ("hook", "CMDB 触发器"),
    ]

    pool = models.ForeignKey(WorkPool, on_delete=models.PROTECT, default="default", related_name="runs")
    retry_of = models.ForeignKey("self", null=True, on_delete=models.SET_NULL, related_name="retries")
    project = models.ForeignKey(
        TaskProject, null=True, on_delete=models.SET_NULL,
        related_name="runs", verbose_name="项目")
    template = models.ForeignKey(
        TaskTemplate, null=True, on_delete=models.SET_NULL,
        related_name="runs", verbose_name="模板")
    template_name = models.CharField("模板名称快照", max_length=128,
                                     blank=True, default="")
    engine = models.CharField("引擎快照", max_length=16, blank=True, default="")
    mode = models.CharField("执行模式", max_length=8,
                            choices=MODE_CHOICES, default="apply")
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES,
                              default="queued")
    trigger_type = models.CharField("触发方式", max_length=16,
                                    choices=TRIGGER_CHOICES, default="manual")
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="task_runs",
        verbose_name="触发人")
    ref = models.CharField("请求版本", max_length=255, blank=True, default="")
    commit_sha = models.CharField("Commit", max_length=64, blank=True,
                                  default="")
    inputs = models.JSONField("运行时输入", default=dict, blank=True)
    target_hosts = models.JSONField("CMDB 执行目标", default=list, blank=True)
    input_snapshot = models.JSONField("输入快照", default=dict, blank=True)
    workspace = models.CharField("工作目录", max_length=512, blank=True,
                                 default="")
    worker_id = models.CharField("Worker", max_length=128, blank=True, default="")
    available_at = models.DateTimeField("可领取时间", default=timezone.now,
                                        db_index=True)
    lease_expires_at = models.DateTimeField("租约到期", null=True, blank=True)
    heartbeat_at = models.DateTimeField("心跳", null=True, blank=True)
    cancel_requested = models.BooleanField("请求取消", default=False)
    debug = models.BooleanField("调试模式", default=False)
    exit_code = models.IntegerField("退出码", null=True, blank=True)
    summary = models.JSONField("执行摘要", default=dict, blank=True)
    error = models.TextField("错误", blank=True, default="")
    queued_at = models.DateTimeField("入队时间", auto_now_add=True)
    started_at = models.DateTimeField("开始时间", null=True, blank=True)
    finished_at = models.DateTimeField("结束时间", null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["pool", "status", "available_at"]),
            models.Index(fields=["template", "queued_at"]),
        ]
        verbose_name = "任务执行"

    def __str__(self):
        return f"TaskRun#{self.pk} {self.template_name}"

    @property
    def is_terminal(self):
        return self.status in ("success", "failed", "canceled", "timeout")


class TaskStep(models.Model):
    PHASE_CHOICES = [
        ("prepare", "准备"), ("plan", "计划/预检"),
        ("apply", "执行"), ("cleanup", "清理"),
    ]
    STATUS_CHOICES = [
        ("running", "执行中"), ("success", "成功"),
        ("failed", "失败"), ("skipped", "跳过"),
    ]

    run = models.ForeignKey(TaskRun, on_delete=models.CASCADE,
                            related_name="steps", verbose_name="任务")
    phase = models.CharField("阶段", max_length=16, choices=PHASE_CHOICES)
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES,
                              default="running")
    exit_code = models.IntegerField("退出码", null=True, blank=True)
    meta = models.JSONField("元数据", default=dict, blank=True)
    error = models.TextField("错误", blank=True, default="")
    started_at = models.DateTimeField("开始时间", default=timezone.now)
    finished_at = models.DateTimeField("结束时间", null=True, blank=True)

    class Meta:
        ordering = ["run_id", "id"]
        verbose_name = "任务阶段"

    def __str__(self):
        return f"{self.run_id}/{self.phase}"


class TaskLog(models.Model):
    STREAM_CHOICES = [
        ("stdout", "标准输出"), ("stderr", "标准错误"), ("system", "系统"),
    ]

    run = models.ForeignKey(TaskRun, on_delete=models.CASCADE,
                            related_name="logs", verbose_name="任务")
    seq = models.PositiveIntegerField("序号")
    stream = models.CharField("流", max_length=8, choices=STREAM_CHOICES,
                              default="stdout")
    content = models.TextField("内容")
    created_at = models.DateTimeField("时间", auto_now_add=True,
                                      db_index=True)

    class Meta:
        ordering = ["run_id", "seq"]
        unique_together = ("run", "seq")
        indexes = [models.Index(fields=["run", "seq"])]
        verbose_name = "任务日志"

    def __str__(self):
        return f"{self.run_id}/{self.seq}"


class TaskArtifact(models.Model):
    run = models.ForeignKey(TaskRun, on_delete=models.CASCADE,
                            related_name="artifacts", verbose_name="任务")
    kind = models.CharField("类型", max_length=32)
    path = models.CharField("相对路径", max_length=512)
    size = models.BigIntegerField("大小", default=0)
    sha256 = models.CharField("SHA256", max_length=64, blank=True, default="")
    expires_at = models.DateTimeField("过期时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["run_id", "id"]
        verbose_name = "任务产物"

    def __str__(self):
        return f"{self.run_id}/{self.kind}"


class TaskSchedule(models.Model):
    OVERLAP_CHOICES = [
        ("skip", "跳过"), ("queue", "排队"), ("cancel_previous", "取消上一次"),
    ]

    template = models.ForeignKey(TaskTemplate, on_delete=models.CASCADE,
                                 related_name="schedules", verbose_name="模板")
    name = models.CharField("计划名称", max_length=128, blank=True, default="")
    cron = models.CharField("Cron", max_length=100,
                            help_text="5 段 cron：分 时 日 月 周")
    timezone = models.CharField("时区", max_length=64,
                                default=settings.TIME_ZONE)
    enabled = models.BooleanField("启用", default=True)
    input_overrides = models.JSONField("变量覆盖", default=dict, blank=True)
    target_hosts = models.JSONField("CMDB 执行目标", default=list, blank=True)
    overlap_policy = models.CharField("重叠策略", max_length=16,
                                      choices=OVERLAP_CHOICES, default="skip")
    next_run_at = models.DateTimeField("下次执行", null=True, blank=True,
                                       db_index=True)
    last_run_at = models.DateTimeField("上次执行", null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="task_schedules",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["next_run_at", "id"]
        verbose_name = "任务计划"

    def __str__(self):
        return self.name or f"{self.template_id}/{self.cron}"
