import hashlib
import secrets

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


class Role(models.Model):
    """角色，权限与订阅均可挂在角色上。"""

    code = models.SlugField("角色编码", max_length=64, unique=True)
    name = models.CharField("角色名称", max_length=64)
    description = models.CharField("描述", max_length=255, blank=True, default="")
    is_builtin = models.BooleanField("内置", default=False)
    menu_codes = models.JSONField(
        "可见菜单",
        default=list,
        blank=True,
        help_text="前端路由 name 列表，[\"*\"] 表示全部菜单，[] 表示无可见菜单",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class User(AbstractUser):
    nickname = models.CharField("昵称", max_length=64, blank=True, default="")
    roles = models.ManyToManyField(Role, blank=True, related_name="users", verbose_name="角色")

    def __str__(self):
        return self.nickname or self.username


class ApiKey(models.Model):
    """API Key，供脚本/CI 等程序调用接口，明文只在创建时返回一次。"""

    KEY_PREFIX = "fok_"

    user = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name="api_keys", verbose_name="所属用户"
    )
    name = models.CharField("名称", max_length=64, help_text="用途备注，如 Jenkins 发布程序")
    prefix = models.CharField("密钥前缀", max_length=16, db_index=True, editable=False)
    key_hash = models.CharField("密钥摘要", max_length=64, unique=True, editable=False)
    is_active = models.BooleanField("启用", default=True)
    expires_at = models.DateTimeField("过期时间", null=True, blank=True)
    last_used_at = models.DateTimeField("最近使用时间", null=True, blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.name}({self.prefix})"

    @classmethod
    def generate(cls):
        """生成密钥，返回 (明文, 前缀, sha256 摘要)，明文不落库。"""
        raw_key = cls.KEY_PREFIX + secrets.token_urlsafe(32)
        prefix = raw_key[:12]
        key_hash = hashlib.sha256(raw_key.encode()).hexdigest()
        return raw_key, prefix, key_hash

    def is_valid(self):
        """启用且未过期。"""
        if not self.is_active:
            return False
        return self.expires_at is None or self.expires_at > timezone.now()


class ProjectMember(models.Model):
    """项目成员：绑定 CMDB 项目实例与平台用户，决定谁能通过 Agent 发布。"""

    project = models.ForeignKey(
        "cmdb.AssetInstance", on_delete=models.CASCADE,
        related_name="project_members", verbose_name="项目实例",
    )
    user = models.ForeignKey(
        User, on_delete=models.CASCADE,
        related_name="project_memberships", verbose_name="用户",
    )
    can_release = models.BooleanField("可发布", default=True)
    created_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="+", verbose_name="创建人",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        ordering = ["project_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "user"], name="uniq_project_member"
            )
        ]
        verbose_name = "项目成员"

    def __str__(self):
        return f"{self.project_id}:{self.user_id}"
