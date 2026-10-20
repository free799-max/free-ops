from django.conf import settings
from django.db import models

from .constants import SECRET_TYPE_CHOICES, USAGE_CHOICES as CREDENTIAL_USAGES


class Secret(models.Model):
    """密钥条目：敏感值只存 Fernet 密文，任何接口不回传明文（reveal 除外）。

    username 与 metadata 是非敏感描述信息（账号、端口、AccessKey ID 等），
    列表/选择器直接展示，无需解密；敏感字段统一放在加密的 value 中。
    """

    TYPE_CHOICES = SECRET_TYPE_CHOICES

    name = models.CharField("名称", max_length=64)
    secret_type = models.CharField("类型", max_length=24,
                                   choices=TYPE_CHOICES, default="password")
    value = models.TextField("密文", help_text="Fernet 密文，禁止存明文")
    # 账号类凭证的用户名；主机凭证优先于 CMDB 的 ssh_user
    username = models.CharField("账号", max_length=128, blank=True,
                                default="")
    # 非敏感元数据：端口、AccessKey ID、集群标识等；禁止写入密码/令牌
    metadata = models.JSONField("元数据", default=dict, blank=True)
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

    USAGE_CHOICES = CREDENTIAL_USAGES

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


class CredentialTemplate(models.Model):
    """凭证模板：自带加密内容的可复用凭证，关联到一个或多个 CMDB 模型。

    与 Secret 的区别：模板只服务于模型级缺省（实例未单独绑定时生效），
    不出现在凭证库选择器里；同一模型同一用途只能关联一个模板。
    模板内容独立加密保存，模型关联见 CredentialTemplateModel。
    """

    TYPE_CHOICES = SECRET_TYPE_CHOICES
    USAGE_CHOICES = CREDENTIAL_USAGES

    name = models.CharField("名称", max_length=64)
    secret_type = models.CharField("类型", max_length=24,
                                   choices=TYPE_CHOICES, default="password")
    usage = models.CharField("用途", max_length=16, choices=USAGE_CHOICES,
                             default="password")
    value = models.TextField("密文", help_text="Fernet 密文，禁止存明文")
    username = models.CharField("账号", max_length=128, blank=True,
                                default="")
    metadata = models.JSONField("元数据", default=dict, blank=True)
    description = models.CharField("说明", max_length=255, blank=True,
                                   default="")
    asset_models = models.ManyToManyField(
        "cmdb.AssetModel", through="CredentialTemplateModel",
        related_name="credential_templates", verbose_name="关联模型")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="credential_templates",
        verbose_name="创建人")
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        ordering = ["-id"]
        unique_together = ("name", "created_by")

    def __str__(self):
        return f"{self.name}（{self.get_usage_display()}）"


class CredentialTemplateModel(models.Model):
    """模板与 CMDB 模型的关联；usage 冗余一份用于唯一约束与快速解析。"""

    template = models.ForeignKey(
        CredentialTemplate, on_delete=models.CASCADE,
        related_name="model_links", verbose_name="凭证模板")
    model = models.ForeignKey(
        "cmdb.AssetModel", on_delete=models.CASCADE,
        related_name="credential_template_links", verbose_name="资源模型")
    usage = models.CharField("用途", max_length=16, choices=CREDENTIAL_USAGES,
                             default="password")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="credential_template_links",
        verbose_name="关联人")
    created_at = models.DateTimeField("关联时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["template", "model"],
                name="uniq_template_model"),
            # 一个模型同一用途只能有一个模板生效，保证解析结果唯一
            models.UniqueConstraint(
                fields=["model", "usage"],
                name="uniq_model_usage_template"),
        ]

    def __str__(self):
        return f"{self.template.name} -> {self.model.code}.{self.usage}"

