from django.conf import settings
from django.db import models


def default_graph():
    """Vue Flow 画布序列化结构：{nodes: [], edges: []}。"""
    return {"nodes": [], "edges": []}


class Pipeline(models.Model):
    """流水线：名称 + 可视化编排图（nodes 的 data 中携带节点执行配置）。"""

    name = models.CharField("流水线名称", max_length=128)
    description = models.CharField("描述", max_length=255, blank=True, default="")
    graph = models.JSONField("编排图", default=default_graph)
    variables = models.JSONField(
        "参数定义", default=list,
        help_text="流水线参数列表，元素形如 {name, label, type, default, "
                  "required, choices?, model_code?, description?}；type 为 "
                  "string/text/number/bool/choice/secret/cmdb，cmdb 类型的值"
                  "为 CMDB 实例 ID，执行时解析为实例属性",
    )
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="pipelines",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.name


class PipelineTemplate(models.Model):
    """应用模板：可复用的流水线编排模板，可一键生成流水线。"""

    name = models.CharField("模板名称", max_length=128)
    category = models.CharField("分类", max_length=64, blank=True, default="")
    description = models.CharField("描述", max_length=255, blank=True, default="")
    graph = models.JSONField("编排图", default=default_graph)
    is_builtin = models.BooleanField("内置", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.name


class AppConfig(models.Model):
    """应用发布配置：应用基础信息 + 关联应用模板，发布参数的来源。"""

    RELEASE_TYPE_CHOICES = [("server", "服务器"), ("kube", "容器")]
    DEV_LANGUAGE_CHOICES = [("java", "Java"), ("node", "Node"),
                            ("python", "Python"), ("go", "Go"),
                            ("rust", "Rust")]
    DEV_STAGE_CHOICES = [("TEST", "测试"), ("PROD", "生产")]
    GRAY_TYPE_CHOICES = [("none", "不灰度"), ("canary", "金丝雀"),
                         ("blue_green", "蓝绿"), ("rolling", "滚动")]

    name = models.CharField("配置名称", max_length=255,
                            help_text="发布 Job 名，约定 {项目}/{系统}/{部署类型}")
    project = models.CharField("项目名", max_length=128)
    system = models.CharField("系统名", max_length=128)
    git_url = models.CharField("Git 仓库地址", max_length=512)
    release_type = models.CharField("部署类型", max_length=16,
                                    choices=RELEASE_TYPE_CHOICES)
    dev_language = models.CharField("开发语言", max_length=16,
                                    choices=DEV_LANGUAGE_CHOICES)
    dev_stage = models.CharField("研发阶段", max_length=16,
                                 choices=DEV_STAGE_CHOICES, default="PROD")
    gray_type = models.CharField("灰度类型", max_length=16,
                                 choices=GRAY_TYPE_CHOICES, default="none")
    is_offline = models.BooleanField("是否下线", default=False)
    build_region = models.CharField("构建区域", max_length=64, blank=True,
                                    default="")
    build_version = models.CharField("构建环境", max_length=64, blank=True,
                                     default="")
    template = models.ForeignKey(
        PipelineTemplate, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="app_configs", verbose_name="应用模板",
    )
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="app_configs",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        unique_together = ("project", "system")

    def __str__(self):
        return self.name


class AppDeployConfig(models.Model):
    """区域×环境部署配置：每个 (app, origin, env) 一套完整构建发布配置。"""

    app = models.ForeignKey(AppConfig, on_delete=models.CASCADE,
                            related_name="deploy_configs", verbose_name="应用配置")
    origin = models.CharField("部署区域", max_length=64)
    env = models.CharField("环境", max_length=64)
    # server 型
    build_command = models.CharField("打包命令", max_length=512, blank=True,
                                     default="")
    packet_path = models.CharField("部署包路径", max_length=512, blank=True,
                                   default="")
    release_path = models.CharField("程序路径", max_length=512, blank=True,
                                    default="")
    restart_command = models.CharField("重启命令", max_length=512, blank=True,
                                       default="")
    # kube 型
    base_image = models.CharField("基础镜像", max_length=255, blank=True,
                                  default="")
    mirror_name = models.CharField("镜像名称", max_length=255, blank=True,
                                   default="")
    entrypoint = models.CharField("启动命令", max_length=512, blank=True,
                                  default="")
    kube_cluster = models.CharField("K8s 集群", max_length=128, blank=True,
                                    default="")
    kube_namespace = models.CharField("命名空间", max_length=128, blank=True,
                                      default="")
    replicas = models.PositiveSmallIntegerField("副本数", default=1)
    ports = models.JSONField("端口", default=list,
                             help_text="端口列表，如 [8080, 9090]")
    container = models.JSONField(
        "容器配置", default=dict,
        help_text="{command, args, resources, livenessProbe, readinessProbe}",
    )
    deployment = models.JSONField("Deployment 配置", default=dict)
    service_yaml = models.JSONField("Service 配置", default=dict)
    ingress = models.JSONField("Ingress 配置", default=dict)
    # 通用脚本
    build_script = models.TextField("构建脚本", blank=True, default="")
    dockerfile = models.TextField("Dockerfile", blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["origin", "env"]
        unique_together = ("app", "origin", "env")

    def __str__(self):
        return f"{self.app.name} {self.origin}/{self.env}"


class AppEnvVar(models.Model):
    """环境变量：按 (app, origin, env) 维护，发布时注入。"""

    VAR_TYPE_CHOICES = [("text", "文本"), ("radio", "单选"),
                        ("checkbox", "多选")]

    app = models.ForeignKey(AppConfig, on_delete=models.CASCADE,
                            related_name="env_vars", verbose_name="应用配置")
    origin = models.CharField("部署区域", max_length=64)
    env = models.CharField("环境", max_length=64)
    env_key = models.CharField("变量名", max_length=128)
    env_value = models.TextField("变量值", blank=True, default="")
    var_type = models.CharField("变量类型", max_length=16,
                                choices=VAR_TYPE_CHOICES, default="text")
    var_options = models.JSONField("选项", default=list,
                                   help_text="[{label, value}]，radio/checkbox 用")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["env_key"]
        unique_together = ("app", "origin", "env", "env_key")

    def __str__(self):
        return f"{self.app.name} {self.origin}/{self.env} {self.env_key}"


class BuildRegion(models.Model):
    """构建区域：如 华东-上海 / cn-east-1。"""

    name = models.CharField("区域名称", max_length=64, unique=True)
    code = models.CharField("区域编码", max_length=64, unique=True)
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="build_regions",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class JenkinsInstance(models.Model):
    """Jenkins 接入：服务地址 + 凭据，全表至多一个默认实例。"""

    name = models.CharField("实例名称", max_length=128, unique=True)
    base_url = models.URLField("服务地址", max_length=512)
    username = models.CharField("用户名", max_length=128, blank=True,
                                default="")
    api_token = models.CharField("API Token", max_length=255, blank=True,
                                 default="")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_default = models.BooleanField("默认实例", default=False)
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="jenkins_instances",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "name"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            JenkinsInstance.objects.exclude(pk=self.pk).filter(
                is_default=True).update(is_default=False)

    def __str__(self):
        return self.name


class BuildNode(models.Model):
    """自建节点（构建机）：静态登记，不做连通性检测。"""

    AUTH_TYPE_CHOICES = [("password", "密码"), ("key", "私钥")]

    name = models.CharField("节点名称", max_length=128)
    region = models.ForeignKey(BuildRegion, on_delete=models.PROTECT,
                               related_name="nodes", verbose_name="所属区域")
    host = models.CharField("主机地址", max_length=255)
    ssh_port = models.IntegerField("SSH 端口", default=22)
    auth_type = models.CharField("认证方式", max_length=16,
                                 choices=AUTH_TYPE_CHOICES,
                                 default="password")
    ssh_user = models.CharField("登录用户", max_length=128)
    credential = models.TextField("凭证", blank=True, default="")
    labels = models.JSONField("标签", default=list,
                              help_text='标签列表，如 ["linux", "x86_64", "docker"]')
    max_concurrent = models.IntegerField("最大并发构建数", default=2)
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="build_nodes",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("region", "name")

    def __str__(self):
        return f"{self.region.name}/{self.name}"


class BuildRuntime(models.Model):
    """构建环境（构建运行时）：如 JDK17 + Maven3.9、Node20。"""

    CATEGORY_CHOICES = [("java", "Java"), ("node", "Node.js"), ("go", "Go"),
                        ("python", "Python"), ("custom", "自定义")]

    name = models.CharField("名称", max_length=128, unique=True)
    category = models.CharField("类型", max_length=16,
                                choices=CATEGORY_CHOICES)
    version = models.CharField("版本", max_length=64)
    image = models.CharField("构建镜像", max_length=255, blank=True,
                             default="")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_default = models.BooleanField("默认", default=False)
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="build_runtimes",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return self.name
