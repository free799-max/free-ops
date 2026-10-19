from django.conf import settings
from django.db import models


class Secret(models.Model):
    """密钥条目：value 只存 Fernet 密文，任何接口不回传明文（reveal 除外）。"""

    TYPE_CHOICES = [("password", "密码"), ("ssh_key", "SSH 私钥"),
                    ("api_token", "API 令牌"), ("kubeconfig", "Kubeconfig"),
                    ("custom", "自定义")]

    name = models.CharField("名称", max_length=64)
    secret_type = models.CharField("类型", max_length=16,
                                   choices=TYPE_CHOICES, default="password")
    value = models.TextField("密文", help_text="Fernet 密文，禁止存明文")
    description = models.CharField("用途说明", max_length=255, blank=True,
                                   default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="secrets",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-id"]
        unique_together = ("name", "created_by")

    def __str__(self):
        return self.name


class SecretAccessLog(models.Model):
    """密钥访问审计：create/update/delete/view（查看明文）/use（被引用使用）。

    secret 用 SET_NULL + secret_name 快照：密钥删除后审计仍可追溯名称。
    operator 为空表示系统调用（任务/CICD 执行链路）。
    """

    ACTION_CHOICES = [("create", "创建"), ("update", "更新"),
                      ("delete", "删除"), ("view", "查看明文"),
                      ("use", "引用使用"), ("bind", "绑定资源"),
                      ("rebind", "换绑资源"), ("unbind", "解绑资源")]

    secret = models.ForeignKey(
        Secret, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="access_logs", verbose_name="密钥")
    secret_name = models.CharField("密钥名称快照", max_length=64, blank=True,
                                   default="")
    action = models.CharField("动作", max_length=16, choices=ACTION_CHOICES)
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="secret_access_logs",
        verbose_name="操作人")
    source = models.CharField("来源", max_length=128, blank=True, default="",
                              help_text="如 ui / task:123 / cicd:git:5")
    detail = models.CharField("补充说明", max_length=255, blank=True,
                              default="", help_text="如改动的字段名，不含值")
    created_at = models.DateTimeField("时间", auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.get_action_display()} {self.secret_name}"


class SecretResource(models.Model):
    """已接入密钥管理的 CMDB 资源模型：模型接入后才能为其配置凭证绑定。"""

    model = models.ForeignKey(
        "cmdb.AssetModel", on_delete=models.CASCADE,
        related_name="secret_resources", verbose_name="资源模型")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="secret_resources",
        verbose_name="接入人")
    created_at = models.DateTimeField("接入时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["model"],
                                    name="uniq_secret_resource"),
        ]

    def __str__(self):
        return self.model.code


class SecretBinding(models.Model):
    """密钥与 CMDB 资源的凭证关联：instance 为空表示模型级默认绑定。

    凭证用途（usage）与 CMDB 字段解耦，资源模型无需定义 password 字段。
    执行链路解析优先级：实例绑定 > 模型默认；实例级绑定要求实例所属
    模型已接入密钥管理（SecretResource）。实例删除时绑定随之 CASCADE
    清理。
    """

    USAGE_CHOICES = [("password", "登录密码"), ("ssh_key", "SSH 私钥"),
                     ("api_token", "API 令牌"), ("kubeconfig", "Kubeconfig")]

    secret = models.ForeignKey(
        Secret, on_delete=models.CASCADE, related_name="bindings",
        verbose_name="密钥")
    model = models.ForeignKey(
        "cmdb.AssetModel", on_delete=models.CASCADE,
        related_name="secret_bindings", verbose_name="资源模型")
    instance = models.ForeignKey(
        "cmdb.AssetInstance", null=True, blank=True,
        on_delete=models.CASCADE, related_name="secret_bindings",
        verbose_name="资源实例", help_text="为空表示模型级默认绑定")
    usage = models.CharField("凭证用途", max_length=16,
                             choices=USAGE_CHOICES, default="password")
    remark = models.CharField("备注", max_length=255, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="secret_bindings",
        verbose_name="绑定人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            # 同一实例同一用途只绑一个密钥（换绑=更新）
            models.UniqueConstraint(
                fields=["model", "instance", "usage"],
                name="uniq_binding_instance_usage"),
            # NULL 实例不走普通唯一约束，模型默认需部分索引兜底
            models.UniqueConstraint(
                fields=["model", "usage"], condition=models.Q(instance=None),
                name="uniq_binding_model_default"),
        ]

    def __str__(self):
        target = str(self.instance_id) if self.instance_id else "默认"
        return f"{self.secret.name} -> {self.model.code}:{target}.{self.usage}"
