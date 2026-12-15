"""AI 助手模型。

设计要点：
- 模型配置由管理员在「系统设置 → AI 模型」维护，API Key 只存 secret:// 引用；
- 会话/消息只属于创建者，审计表记录每次工具调用；
- 发布类动作先落 AssistantPendingAction，用户确认后由服务端按保存的参数执行，
  模型无法在确认阶段改参数。
"""

import uuid

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone

from .providers import provider_choices


class AiModelConfig(models.Model):
    PROVIDER_CHOICES = provider_choices()

    name = models.CharField("名称", max_length=64)
    provider = models.CharField(
        "供应商", max_length=32, choices=PROVIDER_CHOICES, default="compatible"
    )
    base_url = models.CharField(
        "接口地址", max_length=255, help_text="如 https://api.deepseek.com/v1"
    )
    model = models.CharField("模型名", max_length=128, help_text="如 deepseek-chat")
    api_key_encrypted = models.TextField(
        "API Key（加密）", blank=True, default="",
        help_text="本模块自行维护，密文落库，接口只回掩码",
    )
    secret_ref = models.CharField(
        "旧版密钥引用", max_length=64, blank=True, default="",
        help_text="兼容早期配置：secret://<id>；新配置请直接填写 API Key",
    )
    temperature = models.FloatField("温度", default=0.2)
    max_tokens = models.PositiveIntegerField("最大输出", default=2048)
    timeout = models.PositiveIntegerField("超时（秒）", default=60)
    extra_params = models.JSONField(
        "高级参数", default=dict, blank=True,
        help_text="透传给模型的额外参数，如 top_p、api_version、extra_headers",
    )
    is_default = models.BooleanField("默认模型", default=False)
    enabled = models.BooleanField("启用", default=True)
    last_test_ok = models.BooleanField("最近测试通过", null=True, blank=True)
    last_test_latency_ms = models.PositiveIntegerField(
        "最近测试耗时（毫秒）", null=True, blank=True
    )
    last_test_at = models.DateTimeField("最近测试时间", null=True, blank=True)
    last_test_error = models.CharField("最近测试错误", max_length=255, blank=True, default="")
    remark = models.CharField("备注", max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="ai_model_configs", verbose_name="创建人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-is_default", "id"]
        verbose_name = "AI 模型配置"

    def __str__(self):
        return f"{self.name}({self.model})"

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if self.is_default:
                AiModelConfig.objects.exclude(pk=self.pk).filter(
                    is_default=True
                ).update(is_default=False)
            elif not AiModelConfig.objects.exclude(pk=self.pk).filter(
                is_default=True
            ).exists():
                # 第一个可用配置自动成为默认
                self.is_default = True
            super().save(*args, **kwargs)

    def resolved_api_key(self):
        """返回明文 Key（只允许服务端使用）。

        新配置走本地密文；旧配置仍可回退到密钥管理里的 secret:// 引用。
        """
        from .crypto import decrypt

        if self.api_key_encrypted:
            return decrypt(self.api_key_encrypted)
        if self.secret_ref:
            from apps.secret.services import resolve_value

            return resolve_value(
                self.secret_ref, source=f"assistant:model:{self.pk}"
            )
        return ""

    @property
    def has_api_key(self):
        return bool(self.api_key_encrypted or self.secret_ref)

    @property
    def api_key_masked(self):
        from .crypto import mask

        if self.api_key_encrypted:
            return mask(self.resolved_api_key())
        return "已引用密钥管理" if self.secret_ref else ""


class AssistantSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="assistant_sessions", verbose_name="用户",
    )
    title = models.CharField("标题", max_length=128, blank=True, default="")
    archived = models.BooleanField("已归档", default=False)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        indexes = [models.Index(fields=["user", "archived"])]
        verbose_name = "AI 会话"

    def __str__(self):
        return self.title or str(self.id)


class AssistantMessage(models.Model):
    ROLE_CHOICES = [
        ("user", "用户"),
        ("assistant", "助手"),
        ("tool", "工具"),
        ("system", "系统"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        AssistantSession, on_delete=models.CASCADE,
        related_name="messages", verbose_name="会话",
    )
    role = models.CharField("角色", max_length=16, choices=ROLE_CHOICES)
    content = models.JSONField("内容", default=dict)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        indexes = [models.Index(fields=["session", "created_at"])]
        verbose_name = "AI 消息"

    @property
    def text(self):
        return (self.content or {}).get("text", "")


class AssistantToolCall(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        AssistantSession, on_delete=models.CASCADE, related_name="tool_calls",
    )
    message = models.ForeignKey(
        AssistantMessage, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="tool_calls",
    )
    tool_name = models.CharField("工具", max_length=64)
    args = models.JSONField("参数", default=dict)
    args_hash = models.CharField("参数摘要", max_length=64, blank=True, default="")
    ok = models.BooleanField("成功", null=True, blank=True)
    result_summary = models.TextField("结果摘要", blank=True, default="")
    error = models.TextField("错误", blank=True, default="")
    latency_ms = models.PositiveIntegerField("耗时（毫秒）", default=0)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "AI 工具调用"


class AssistantPendingAction(models.Model):
    STATUS_CHOICES = [
        ("pending", "待确认"),
        ("confirmed", "已确认"),
        ("cancelled", "已取消"),
        ("expired", "已过期"),
        ("failed", "执行失败"),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    session = models.ForeignKey(
        AssistantSession, on_delete=models.CASCADE, related_name="pending_actions",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        related_name="assistant_pending_actions",
    )
    tool_name = models.CharField("工具", max_length=64)
    title = models.CharField("标题", max_length=128, blank=True, default="")
    payload = models.JSONField("执行参数", default=dict)
    warnings = models.JSONField("风险提示", default=list, blank=True)
    status = models.CharField(
        "状态", max_length=16, choices=STATUS_CHOICES, default="pending"
    )
    result = models.JSONField("执行结果", default=dict, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    expires_at = models.DateTimeField("过期时间")
    confirmed_at = models.DateTimeField("确认时间", null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "AI 待确认动作"

    def is_expired(self):
        return self.status == "pending" and timezone.now() >= self.expires_at
