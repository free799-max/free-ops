from django.conf import settings
from django.db import models


class NotifyChannel(models.Model):
    CHANNEL_TYPES = (
        ("dingtalk", "钉钉"),
        ("wecom", "企业微信"),
        ("feishu", "飞书"),
        ("email", "邮件"),
        ("webhook", "自定义Webhook"),
    )

    name = models.CharField("名称", max_length=50)
    channel_type = models.CharField(
        "渠道类型", max_length=20, choices=CHANNEL_TYPES)
    config = models.JSONField("配置", default=dict)
    enabled = models.BooleanField("启用", default=True)
    remark = models.CharField("备注", max_length=200, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return self.name


class NotifyRecord(models.Model):
    STATUS_CHOICES = (
        ("success", "成功"),
        ("failed", "失败"),
    )

    channel = models.ForeignKey(
        NotifyChannel, null=True, on_delete=models.SET_NULL,
        related_name="records", verbose_name="渠道")
    title = models.CharField("标题", max_length=200)
    content = models.TextField("内容", blank=True, default="")
    status = models.CharField(
        "状态", max_length=10, choices=STATUS_CHOICES)
    error = models.TextField("错误信息", blank=True, default="")
    source = models.CharField(
        "来源", max_length=50, blank=True, default="",
        help_text="触发来源，如 cicd.pipeline")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.title} ({self.status})"
