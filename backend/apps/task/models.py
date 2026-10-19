from django.conf import settings
from django.db import models


class Task(models.Model):
    """任务：一次配置比对/配置回写/服务初始化的执行记录（状态机落库）。

    创建后由守护线程异步执行，执行进度与结果写回本表与 TaskItem。
    params 为创建时的目标选择快照：
      server 型 {hosts: [{resource, value, label}], config_path}
      kube 型   {docs: [{kind, name, namespace}]}
    """

    TASK_TYPE_CHOICES = [("config_compare", "配置比对"),
                         ("config_writeback", "配置回写"),
                         ("service_init", "服务初始化")]
    TARGET_TYPE_CHOICES = [("server", "服务器"), ("kube", "容器")]
    STATUS_CHOICES = [("pending", "排队中"), ("running", "执行中"),
                      ("success", "成功"), ("failed", "失败"),
                      ("partial", "部分成功")]

    task_type = models.CharField("任务类型", max_length=32,
                                 choices=TASK_TYPE_CHOICES)
    target_type = models.CharField("目标类型", max_length=16,
                                   choices=TARGET_TYPE_CHOICES,
                                   help_text="快照自 app.release_type")
    app = models.ForeignKey("cicd.AppConfig", on_delete=models.CASCADE,
                            related_name="ops_tasks", verbose_name="应用配置")
    deploy_config = models.ForeignKey(
        "cicd.AppDeployConfig", on_delete=models.CASCADE,
        related_name="ops_tasks", verbose_name="发布配置")
    origin = models.CharField("部署区域", max_length=64, blank=True, default="",
                              help_text="冗余快照，便于列表筛选")
    env = models.CharField("环境", max_length=64, blank=True, default="",
                           help_text="冗余快照，便于列表筛选")
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES,
                              default="pending")
    params = models.JSONField(
        "目标快照", default=dict,
        help_text="server={hosts:[{resource,value,label}], config_path}；"
                  "kube={docs:[{kind,name,namespace}]}")
    summary = models.JSONField(
        "结果摘要", default=dict, blank=True,
        help_text="{total, success, failed, changed}；比对类 changed=有差异数")
    message = models.TextField("信息", blank=True, default="",
                               help_text="任务级错误（凭证缺失、目标解析失败等）")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="ops_tasks",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    started_at = models.DateTimeField("开始时间", null=True, blank=True)
    finished_at = models.DateTimeField("结束时间", null=True, blank=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.get_task_type_display()} {self.deploy_config_id} #{self.id}"


class TaskItem(models.Model):
    """任务项：每个目标一行（server=每台主机；kube=每个资源文档）。"""

    STATUS_CHOICES = [("pending", "排队中"), ("running", "执行中"),
                      ("success", "成功"), ("failed", "失败"),
                      ("skipped", "已跳过")]

    task = models.ForeignKey(Task, on_delete=models.CASCADE,
                             related_name="items", verbose_name="所属任务")
    target = models.CharField("目标", max_length=255,
                              help_text="主机标识值 或 kind/name")
    target_label = models.CharField("目标名称", max_length=255, blank=True,
                                    default="", help_text="展示名")
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES,
                              default="pending")
    changed = models.BooleanField("有变更", default=False,
                                  help_text="比对类：是否有差异；初始化类：是否发生变更")
    expected = models.TextField("期望值", blank=True, default="",
                                help_text="平台配置快照；回写时存被覆盖的旧值")
    actual = models.TextField("实际值", blank=True, default="",
                              help_text="采集到的线上配置")
    diff = models.TextField("差异", blank=True, default="",
                            help_text="unified diff 文本")
    message = models.TextField("信息", blank=True, default="",
                               help_text="该项错误信息")
    log = models.TextField("执行日志", blank=True, default="",
                           help_text="ansible 结果摘要 / SDK 操作摘要")
    started_at = models.DateTimeField("开始时间", null=True, blank=True)
    finished_at = models.DateTimeField("结束时间", null=True, blank=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.task_id}:{self.target}"
