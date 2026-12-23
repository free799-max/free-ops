import json
import re
from datetime import datetime, time

from django.conf import settings
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models.functions import Upper
from django.utils import timezone


class ModelGroup(models.Model):
    """资产模型分组，如「云资源」「基础设施」。"""

    code = models.SlugField("分组编码", max_length=64, unique=True)
    name = models.CharField("分组名称", max_length=64)
    order = models.PositiveIntegerField("排序", default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class AssetModel(models.Model):
    """资产模型（元数据），如 虚拟机 / 物理机 / 项目 / 系统。"""

    code = models.SlugField("模型编码", max_length=64, unique=True)
    name = models.CharField("模型名称", max_length=64)
    icon = models.CharField("图标", max_length=64, blank=True, default="")
    group = models.ForeignKey(
        ModelGroup, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="models", verbose_name="分组",
    )
    description = models.CharField("描述", max_length=255, blank=True, default="")
    display_field = models.ForeignKey(
        "ModelField", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="展示字段",
        help_text="实例对外展示名（引用、关系图等）取该字段的值；未设置时回退为唯一字段",
    )
    default_fields = models.JSONField(
        "默认展示字段", default=list, blank=True,
        help_text="资产数据列表默认展示的字段编码（有序）；为空时展示全部启用字段，"
                  "用户在资产数据页的列设置只保存在浏览器，优先级高于此默认值",
    )
    order = models.PositiveIntegerField("排序", default=0)
    is_active = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class ModelFieldGroup(models.Model):
    """模型内字段分组（字段卡片分节，不支持折叠）。"""

    model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="field_groups",
        verbose_name="所属模型",
    )
    name = models.CharField("分组名称", max_length=64)
    order = models.PositiveIntegerField("排序", default=0)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["model", "name"], name="uniq_field_group_name_per_model"
            )
        ]

    def __str__(self):
        return f"{self.model.code}.{self.name}"


class ModelField(models.Model):
    """模型字段定义（EAV 的属性元数据）。"""

    class FieldType(models.TextChoices):
        CHAR = "char", "短文本"
        TEXT = "text", "长文本"
        INT = "int", "整数"
        FLOAT = "float", "浮点数"
        BOOL = "bool", "布尔"
        DATE = "date", "日期"
        DATETIME = "datetime", "日期时间"
        TIME = "time", "时间"
        JSON = "json", "JSON"
        PASSWORD = "password", "密码"
        URL = "url", "链接"
        REF = "ref", "引用"
        ENUM = "enum", "单选枚举"
        ENUM_MULTI = "enum_multi", "多选枚举"

    model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="fields", verbose_name="所属模型"
    )
    group = models.ForeignKey(
        ModelFieldGroup, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="fields", verbose_name="字段分组",
    )
    code = models.SlugField("字段编码", max_length=64)
    name = models.CharField("字段名称", max_length=64)
    field_type = models.CharField("字段类型", max_length=20, choices=FieldType.choices)
    required = models.BooleanField("必填", default=False)
    unique_in_model = models.BooleanField("模型内唯一", default=False)
    default = models.JSONField("默认值", null=True, blank=True)
    options = models.JSONField("枚举选项", null=True, blank=True,
                               help_text='如 [{"label": "运行中", "value": "running"}]')
    ref_model = models.ForeignKey(
        AssetModel, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="referencing_fields", verbose_name="引用模型",
        help_text="field_type=ref 时指向的目标模型",
    )
    order = models.PositiveIntegerField("排序", default=0)
    is_active = models.BooleanField("启用", default=True)

    class Meta:
        ordering = ["order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["model", "code"], name="uniq_field_code_per_model"
            ),
        ]

    def __str__(self):
        return f"{self.model.code}.{self.code}"

    # 该字段类型的值落在 InstanceValue 的哪一列
    VALUE_COLUMN = {
        "char": "value_char", "text": "value_char",
        "int": "value_int", "float": "value_float",
        "bool": "value_bool", "date": "value_datetime",
        "datetime": "value_datetime",
        "time": "value_char", "json": "value_json",
        "password": "value_char", "url": "value_char",
        "enum": "value_char", "enum_multi": "value_json",
        "ref": "value_int",
    }

    @property
    def value_column(self):
        return self.VALUE_COLUMN[self.field_type]


class FieldTemplate(models.Model):
    """公共字段库：与任何模型无关的常用字段模板。

    新增模型字段时可从库中选取，选中后复制为模型的普通字段，
    之后模板与字段互不影响。
    """

    code = models.SlugField("字段编码", max_length=64, unique=True)
    name = models.CharField("字段名称", max_length=64)
    field_type = models.CharField(
        "字段类型", max_length=20, choices=ModelField.FieldType.choices
    )
    required = models.BooleanField("必填", default=False)
    unique_in_model = models.BooleanField("模型内唯一", default=False)
    default = models.JSONField("默认值", null=True, blank=True)
    options = models.JSONField("枚举选项", null=True, blank=True,
                               help_text='如 [{"label": "运行中", "value": "running"}]')
    ref_model = models.ForeignKey(
        AssetModel, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="引用模型",
        help_text="field_type=ref 时指向的目标模型",
    )
    description = models.CharField("说明", max_length=255, blank=True, default="")
    order = models.PositiveIntegerField("排序", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"模板.{self.code}"


class ModelRelation(models.Model):
    """通用关系类型定义，如 contain(包含) / connect(连接) / depend(依赖)。

    纯类型字典，不绑定任何模型；模型间的可用关系由 ModelRelationBinding 定义。
    """

    code = models.SlugField("关系编码", max_length=64, unique=True)
    name = models.CharField("关系名称", max_length=64)
    inverse_name = models.CharField(
        "反向名称", max_length=64, blank=True, default="",
        help_text="从目标视角看的关系名（如 contain 的反向是「被包含」），留空则展示回退为关系名称",
    )
    is_symmetric = models.BooleanField(
        "对称关系", default=False,
        help_text="无方向关系（如「连接」），两个方向展示同一名称",
    )
    color = models.CharField(
        "边颜色", max_length=20, blank=True, default="",
        help_text="关系图中该类型边的颜色，如 #5470c6",
    )
    description = models.CharField("描述", max_length=255, blank=True, default="")

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.code}({self.name})"


class ModelRelationBinding(models.Model):
    """模型关联：把通用关系类型绑定到具体的 源模型 -> 目标模型。

    创建实例关系时要求存在对应绑定，并按 cardinality 校验基数约束。
    """

    class Cardinality(models.TextChoices):
        ONE_TO_ONE = "one_to_one", "一对一"
        ONE_TO_MANY = "one_to_many", "一对多"
        MANY_TO_ONE = "many_to_one", "多对一"
        MANY_TO_MANY = "many_to_many", "多对多"

    relation = models.ForeignKey(
        ModelRelation, on_delete=models.CASCADE, related_name="bindings",
        verbose_name="关系类型",
    )
    source_model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="outgoing_bindings",
        verbose_name="源模型",
    )
    target_model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="incoming_bindings",
        verbose_name="目标模型",
    )
    cardinality = models.CharField(
        "基数约束", max_length=20,
        choices=Cardinality.choices, default=Cardinality.MANY_TO_MANY,
        help_text="相对 源 -> 目标：一对多=一个源实例可关联多个目标，"
                  "每个目标只能关联一个源",
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["relation", "source_model", "target_model"],
                name="uniq_relation_binding",
            )
        ]

    def __str__(self):
        return f"{self.source_model.code} -{self.relation.code}-> {self.target_model.code}"


class AssetInstance(models.Model):
    """资产实例。字段值存放在 InstanceValue（EAV）。"""

    model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="instances", verbose_name="模型"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="创建人",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="更新人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.model.code}#{self.pk}"

    @property
    def display_name(self):
        """展示名优先级：模型指定的展示字段 > 唯一字段 > name 字段 > str()。

        列表接口已 prefetch values__field，优先走 prefetch 缓存避免逐实例查库；
        无缓存时（详情接口）退化为一次定向查询。
        """
        if "values" in getattr(self, "_prefetched_objects_cache", {}):
            values = self.values.all()
        else:
            values = self.values.select_related("field").all()
        picked = self._pick_display(values)
        return picked if picked is not None else str(self)

    def readable_name(self, fields, *, prefer_name=False):
        allowed = {f.id for f in fields if f.field_type != "password"}
        values = (v for v in self.values.all() if v.field_id in allowed)
        return self._pick_display(values, prefer_name=prefer_name) or f"{self.model.name} #{self.pk}"

    def _pick_display(self, values, *, prefer_name=False):
        display_field_id = self.model.display_field_id
        uniq_val = name_val = None
        for v in values:
            val = v.value
            if val is None or val == "":
                continue
            if display_field_id and v.field_id == display_field_id:
                return self._fmt_display(val)
            if v.field.unique_in_model and uniq_val is None:
                uniq_val = val
            if v.field.code == "name" and name_val is None:
                name_val = val
        for val in ((name_val, uniq_val) if prefer_name else (uniq_val, name_val)):
            if val is not None:
                return self._fmt_display(val)
        return None

    @staticmethod
    def _fmt_display(val):
        """展示字段可能是任意类型，统一转成可读文本。"""
        if isinstance(val, bool):
            return "是" if val else "否"
        if isinstance(val, datetime):
            local = timezone.localtime(val)
            if local.time() == time(0, 0):
                return local.strftime("%Y-%m-%d")
            return local.strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(val, (dict, list)):
            return json.dumps(val, ensure_ascii=False)
        return str(val)


class InstanceValue(models.Model):
    """EAV 值表：一个实例一个字段一行，按字段类型写入对应的值列。"""

    instance = models.ForeignKey(
        AssetInstance, on_delete=models.CASCADE, related_name="values", verbose_name="实例"
    )
    field = models.ForeignKey(
        ModelField, on_delete=models.CASCADE, related_name="values", verbose_name="字段"
    )
    value_char = models.TextField(null=True, blank=True)
    value_int = models.BigIntegerField(null=True, blank=True)
    value_float = models.FloatField(null=True, blank=True)
    value_bool = models.BooleanField(null=True, blank=True)
    value_datetime = models.DateTimeField(null=True, blank=True)
    value_json = models.JSONField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["instance", "field"], name="uniq_value_per_instance_field"
            )
        ]
        indexes = [
            models.Index(fields=["field", "value_char"]),
            models.Index(fields=["field", "value_int"]),
            models.Index(fields=["field", "value_float"]),
            models.Index(fields=["field", "value_bool"]),
            models.Index(fields=["field", "value_datetime"]),
            # pg_trgm：Django icontains 生成 UPPER(col) LIKE ...，
            # 因此索引建在 upper(value_char) 上，模糊匹配才能走索引
            GinIndex(
                OpClass(Upper("value_char"), name="gin_trgm_ops"),
                name="idx_value_char_trgm",
            ),
        ]

    def __str__(self):
        return f"{self.instance_id}.{self.field_id}"

    @property
    def value(self):
        return getattr(self, self.field.value_column)

    @value.setter
    def value(self, v):
        for col in ("value_char", "value_int", "value_float", "value_bool",
                    "value_datetime", "value_json"):
            setattr(self, col, None)
        setattr(self, self.field.value_column, v)


class InstanceRelation(models.Model):
    """实例间的关系。"""

    relation = models.ForeignKey(
        ModelRelation, on_delete=models.CASCADE, related_name="instances",
        verbose_name="关系类型",
    )
    source = models.ForeignKey(
        AssetInstance, on_delete=models.CASCADE, related_name="outgoing",
        verbose_name="源实例",
    )
    target = models.ForeignKey(
        AssetInstance, on_delete=models.CASCADE, related_name="incoming",
        verbose_name="目标实例",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["relation", "source", "target"], name="uniq_instance_relation"
            )
        ]


class ModelSubscription(models.Model):
    """订阅：用户或角色订阅模型后，才能查看该模型的实例数据。"""

    model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="subscriptions",
        verbose_name="模型",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.CASCADE, related_name="model_subscriptions",
        verbose_name="用户",
    )
    role = models.ForeignKey(
        "users.Role", null=True, blank=True,
        on_delete=models.CASCADE, related_name="model_subscriptions",
        verbose_name="角色",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["model", "user"], name="uniq_sub_model_user"
            ),
            models.UniqueConstraint(
                fields=["model", "role"], name="uniq_sub_model_role"
            ),
        ]


class ModelPermission(models.Model):
    """角色对模型的操作权限。"""

    role = models.ForeignKey(
        "users.Role", on_delete=models.CASCADE, related_name="model_permissions",
        verbose_name="角色",
    )
    model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="role_permissions",
        verbose_name="模型",
    )
    can_view = models.BooleanField("可查看", default=False)
    can_add = models.BooleanField("可新增", default=False)
    can_change = models.BooleanField("可编辑", default=False)
    can_delete = models.BooleanField("可删除", default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "model"], name="uniq_perm_role_model")
        ]


class FieldPermission(models.Model):
    """角色对字段的读写权限（粒度：可读 / 可写）。"""

    role = models.ForeignKey(
        "users.Role", on_delete=models.CASCADE, related_name="field_permissions",
        verbose_name="角色",
    )
    field = models.ForeignKey(
        ModelField, on_delete=models.CASCADE, related_name="role_permissions",
        verbose_name="字段",
    )
    can_read = models.BooleanField("可读", default=True)
    can_write = models.BooleanField("可写", default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role", "field"], name="uniq_perm_role_field")
        ]


class InstanceChange(models.Model):
    """实例字段变更记录：create/delete 存全量快照，update/rollback 存字段差异。"""

    class Action(models.TextChoices):
        CREATE = "create", "新增"
        UPDATE = "update", "编辑"
        DELETE = "delete", "删除"
        ROLLBACK = "rollback", "回退"

    instance = models.ForeignKey(
        AssetInstance, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="changes", verbose_name="实例",
    )
    model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="instance_changes",
        verbose_name="模型",
    )
    action = models.CharField("操作类型", max_length=16, choices=Action.choices)
    changes = models.JSONField(
        "字段差异", default=list, blank=True,
        help_text='update/rollback 时记录，如 [{"field", "field_name", "old", "new"}]',
    )
    snapshot = models.JSONField(
        "字段快照", default=dict, blank=True,
        help_text="create/delete 时记录全量字段值",
    )
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="cmdb_instance_changes",
        verbose_name="操作人",
    )
    created_at = models.DateTimeField("操作时间", auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "实例变更记录"
        verbose_name_plural = "实例变更记录"

    def __str__(self):
        return f"{self.model.code}#{self.instance_id} {self.action}"


class ModelHook(models.Model):
    """模型触发器：实例新增/更新/删除后异步触发 HTTP 接口或任务模板。"""

    class ActionType(models.TextChoices):
        HTTP = "http", "请求接口"
        TASK = "task", "执行任务"

    EVENT_CHOICES = [
        ("create", "新增"), ("update", "更新"), ("delete", "删除"),
    ]
    SOURCE_CHOICES = [
        ("manual", "手动/API 变更"), ("sync", "资产同步"),
    ]

    model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE, related_name="hooks", verbose_name="所属模型"
    )
    name = models.CharField("触发器名称", max_length=64)
    action_type = models.CharField(
        "动作类型", max_length=16, choices=ActionType.choices, default=ActionType.HTTP
    )
    events = models.JSONField("触发事件", default=list)
    sources = models.JSONField("触发来源", default=list)
    watch_fields = models.JSONField(
        "监听字段", default=list, blank=True,
        help_text="仅对更新事件生效：至少一个字段变化才触发，空为任意字段变化",
    )
    conditions = models.JSONField(
        "触发条件", default=list, blank=True,
        help_text='如 [{"field": "status", "op": "eq", "value": "running"}]，全部满足才触发',
    )
    action_config = models.JSONField("动作配置", default=dict)
    template = models.ForeignKey(
        "task.TaskTemplate", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cmdb_hooks", verbose_name="任务模板",
    )
    timeout_seconds = models.PositiveIntegerField("HTTP 超时（秒）", default=30)
    is_active = models.BooleanField("启用", default=True)
    order = models.PositiveIntegerField("排序", default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+", verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "触发器"
        verbose_name_plural = "触发器"

    def __str__(self):
        return f"{self.model.code}:{self.name}"


class HookExecution(models.Model):
    """触发器执行记录：instance_id 用普通列保留，实例删除后仍可追溯。"""

    class Status(models.TextChoices):
        QUEUED = "queued", "排队中"
        RUNNING = "running", "执行中"
        SUCCESS = "success", "成功"
        FAILED = "failed", "失败"
        CANCELED = "canceled", "已取消"
        TIMEOUT = "timeout", "超时"

    hook = models.ForeignKey(
        ModelHook, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="executions", verbose_name="触发器",
    )
    hook_name = models.CharField("触发器名称快照", max_length=64)
    model = models.ForeignKey(
        AssetModel, on_delete=models.CASCADE,
        related_name="hook_executions", verbose_name="模型",
    )
    instance_id = models.BigIntegerField("实例 ID", db_index=True)
    instance_label = models.CharField("实例名称快照", max_length=255, blank=True, default="")
    event = models.CharField("触发事件", max_length=16)
    action_type = models.CharField("动作类型", max_length=16)
    source = models.CharField("触发来源", max_length=16, default="manual")
    status = models.CharField(
        "状态", max_length=16, choices=Status.choices,
        default=Status.QUEUED, db_index=True,
    )
    context_snapshot = models.JSONField("触发数据快照", default=dict, blank=True)
    request_data = models.JSONField("请求/任务参数快照", default=dict, blank=True)
    response_status = models.IntegerField("响应状态码", null=True, blank=True)
    response_body = models.TextField("响应内容", blank=True, default="")
    error = models.TextField("错误信息", blank=True, default="")
    duration_ms = models.PositiveIntegerField("耗时（ms）", null=True, blank=True)
    operator = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="cmdb_hook_executions", verbose_name="操作人",
    )
    task_run = models.ForeignKey(
        "task.TaskRun", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="cmdb_hook_executions", verbose_name="关联任务执行",
    )
    retry_of = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="retries"
    )
    created_at = models.DateTimeField("触发时间", auto_now_add=True, db_index=True)
    started_at = models.DateTimeField("开始时间", null=True, blank=True)
    finished_at = models.DateTimeField("结束时间", null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["model", "instance_id"], name="idx_hookexec_model_inst"),
            models.Index(fields=["hook", "created_at"], name="idx_hookexec_hook_time"),
        ]
        verbose_name = "触发器执行记录"
        verbose_name_plural = "触发器执行记录"

    def __str__(self):
        return f"{self.hook_name} {self.instance_id} {self.status}"


def split_regions(value):
    """地域或网络域支持逗号分隔的多个取值，返回去空白后的列表。"""
    return [r.strip() for r in value.split(",") if r.strip()]


def validate_regions(value):
    regions = split_regions(value)
    if not regions:
        raise ValidationError("请至少填写一个地域或网络域")
    if any(not re.fullmatch(r"[\w-]{1,64}", r) for r in regions):
        raise ValidationError("地域或网络域仅支持字母、数字、下划线和短横线，多个用英文逗号分隔")
    if len(set(regions)) != len(regions):
        raise ValidationError("地域或网络域重复")


class SyncSource(models.Model):
    """一个独立的采集范围。账号和地域不随凭证轮换变化。地域可为逗号分隔的多个。"""

    PROVIDERS = [
        ("aliyun", "阿里云"), ("tencent", "腾讯云"), ("huawei", "华为云"),
        ("aws", "AWS"), ("openstack", "OpenStack"), ("inventory", "机房管理清单"), ("netbox", "NetBox"),
    ]
    name = models.CharField(max_length=80, unique=True)
    provider = models.CharField(max_length=16, choices=PROVIDERS)
    account = models.SlugField(max_length=100, verbose_name="账号、项目或机房")
    region = models.CharField(max_length=1024, verbose_name="地域或网络域", validators=[validate_regions])
    endpoint = models.URLField(blank=True)
    secret = models.ForeignKey("secret.Secret", null=True, blank=True, on_delete=models.SET_NULL)
    networks = models.JSONField(default=list, blank=True)
    excluded = models.JSONField(default=list, blank=True)
    enabled = models.BooleanField(default=True)
    kinds = models.JSONField(default=list)
    auto_update = models.BooleanField(default=True)
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["provider", "account", "region", "endpoint"], name="uniq_cmdb_sync_scope",
        )]


class SyncPlatformMapping(models.Model):
    """同一接入平台的所有采集范围共用一份字段映射。"""

    provider = models.CharField(max_length=16, choices=SyncSource.PROVIDERS, primary_key=True)
    mapping = models.JSONField(default=dict, blank=True)
    target_models = models.JSONField(default=dict, blank=True)


class SyncRun(models.Model):
    task_run = models.OneToOneField("task.TaskRun", on_delete=models.PROTECT, null=True, related_name="sync_run")
    source = models.ForeignKey(SyncSource, on_delete=models.PROTECT)
    operator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    trigger = models.CharField(max_length=16, default="manual")
    status = models.CharField(max_length=16, default="queued", db_index=True)
    revision = models.JSONField(default=dict)
    input_rows = models.JSONField(default=list)
    summary = models.JSONField(default=dict)
    error = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    heartbeat = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True,
                                     on_delete=models.SET_NULL, related_name="+")
    confirmed_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["source"], condition=models.Q(status__in=["queued", "running"]),
            name="uniq_active_cmdb_sync_source",
        )]


class SyncBinding(models.Model):
    """原生资源身份与 CMDB 实例的稳定映射，保留被手工删除的绑定以便复核。"""

    identity = models.CharField(max_length=640, unique=True)
    instance = models.OneToOneField(AssetInstance, null=True, on_delete=models.SET_NULL)
    baseline = models.JSONField(default=dict)
    last_seen = models.DateTimeField(auto_now=True)


class SyncObservation(models.Model):
    binding = models.ForeignKey(SyncBinding, on_delete=models.CASCADE, related_name="observations")
    source = models.ForeignKey(SyncSource, on_delete=models.PROTECT)
    kind = models.CharField(max_length=32)
    missing_count = models.PositiveIntegerField(default=0)
    missing_since = models.DateTimeField(null=True)
    last_run = models.ForeignKey(SyncRun, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["binding", "source"], name="uniq_cmdb_sync_observation",
        )]


class SyncDiff(models.Model):
    run = models.ForeignKey(SyncRun, on_delete=models.CASCADE, related_name="diffs")
    kind = models.CharField(max_length=32)
    # 多地域数据源中同一原生 ID 按地域区分，物理机与单地域数据源为空串。
    region = models.CharField(max_length=64, blank=True, default="")
    external_id = models.CharField(max_length=255)
    action = models.CharField(max_length=16)
    reason = models.CharField(max_length=500, blank=True)
    instance = models.ForeignKey(AssetInstance, null=True, on_delete=models.SET_NULL)
    change = models.ForeignKey(InstanceChange, null=True, on_delete=models.SET_NULL)
    # 只保留白名单属性和受影响的旧值，不保存厂商原始报文。
    attrs = models.JSONField(default=dict)
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    version = models.CharField(max_length=64, blank=True)
    applied = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["run", "kind", "region", "external_id"], name="uniq_cmdb_sync_diff",
        )]


class ServiceTree(models.Model):
    """命名的模型路径。实例始终从实际关联中读取。"""

    class Status(models.TextChoices):
        DRAFT = "draft", "草稿"
        PUBLISHED = "published", "已发布"
        DISABLED = "disabled", "已停用"

    name = models.CharField("名称", max_length=48, unique=True)
    root = models.ForeignKey(AssetModel, null=True, on_delete=models.SET_NULL)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.DRAFT)
    order = models.PositiveIntegerField(default=0)
    version = models.PositiveIntegerField(default=1)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["order", "id"]


class ServiceTreeStep(models.Model):
    tree = models.ForeignKey(ServiceTree, related_name="steps", on_delete=models.CASCADE)
    level = models.PositiveSmallIntegerField()
    binding = models.ForeignKey(ModelRelationBinding, null=True, on_delete=models.SET_NULL)
    reverse = models.BooleanField(default=False)

    class Meta:
        ordering = ["level"]
        constraints = [
            models.UniqueConstraint(fields=["tree", "level"], name="uniq_service_tree_level")
        ]
