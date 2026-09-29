from django.contrib.auth.models import AbstractUser
from django.db import models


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
