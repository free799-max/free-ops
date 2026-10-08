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
    """流水线模板：可复用的流水线编排模板，可一键生成流水线。"""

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
        "AppTemplate", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="app_configs", verbose_name="应用模板",
    )
    template_params = models.JSONField(
        "模板参数值", default=dict, blank=True,
        help_text="绑定应用模板时填写的参数值 {NAME: value}，渲染时注入",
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
    deploy_targets = models.JSONField(
        "部署目标", default=list,
        help_text='目标主机列表，元素形如 {"resource": "vm"|"physical_machine"|'
                  '"cloud_vm", "value": "CMDB 实例标识值"}',
    )
    build_command = models.TextField(
        "构建命令", blank=True, default="",
        help_text="可以是一条命令，也可以是多行 Shell 脚本")
    packet_path = models.CharField("部署包路径", max_length=512, blank=True,
                                   default="")
    release_path = models.CharField("程序路径", max_length=512, blank=True,
                                    default="")
    restart_command = models.CharField("重启命令", max_length=512, blank=True,
                                       default="")
    MANAGE_TYPE_CHOICES = [("systemd", "systemd"), ("supervisor", "supervisor")]
    manage_type = models.CharField(
        "管理方式", max_length=16, choices=MANAGE_TYPE_CHOICES,
        default="systemd", help_text="进程管理方式：systemd / supervisor")
    manage_config = models.TextField(
        "配置文件", blank=True, default="",
        help_text="systemd unit 或 supervisor 配置文件内容；发布时写入 "
                  "/etc/systemd/system/ 或 /etc/supervisor/conf.d/")
    # kube 型
    image_registry = models.CharField("镜像仓库", max_length=255, blank=True,
                                      default="")
    base_image = models.CharField("基础镜像", max_length=255, blank=True,
                                  default="")
    kube_cluster = models.CharField("K8s 集群", max_length=128, blank=True,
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


class AppTemplate(models.Model):
    """应用模板：按开发语言预置 服务器/容器 两套构建发布配置。

    配置文本支持 ${VAR} 占位符与 Jinja 语法（{{ VAR }}、{% if %}、
    {% include "片段" %}，见 AppTemplateSnippet），对象类配置键还可
    通过 <key>_enabled 开关条件生成；应用配置绑定模板后按参数渲染出
    真实的 AppDeployConfig。
    """

    LANGUAGE_CHOICES = AppConfig.DEV_LANGUAGE_CHOICES

    name = models.CharField("模板名称", max_length=128)
    dev_language = models.CharField("开发语言", max_length=16,
                                    choices=LANGUAGE_CHOICES)
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    variables = models.JSONField(
        "参数定义", default=list,
        help_text="模板参数列表，元素形如 {name, label, type, default, "
                  "required, choices?, description?}；type 为 "
                  "string/text/number/bool/choice",
    )
    server_config = models.JSONField(
        "服务器发布配置", default=dict,
        help_text="键对齐 AppDeployConfig：build_command/packet_path/"
                  "release_path/restart_command/manage_type/manage_config",
    )
    kube_config = models.JSONField(
        "容器发布配置", default=dict,
        help_text="键对齐 AppDeployConfig：image_registry/base_image/"
                  "kube_cluster/"
                  "replicas/ports/container/deployment/service_yaml/ingress/"
                  "build_command/dockerfile",
    )
    is_builtin = models.BooleanField("内置", default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="app_templates",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.name}({self.dev_language})"


class AppTemplateSnippet(models.Model):
    """模板片段：可复用的 Jinja 片段，对应 Helm _helpers.tpl 的复用思想。

    应用模板配置文本中用 {% include "片段名" %} 引用，渲染时共享上下文
    变量；片段内容里也可再 include 其它片段（禁止循环引用）。
    """

    name = models.CharField("片段名称", max_length=64, unique=True,
                            help_text="字母/下划线开头，可含数字、中划线")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    body = models.TextField(
        "片段内容",
        help_text="Jinja 模板文本，可引用渲染上下文变量（{{ VAR }}/"
                  "${VAR}），也可 {% include %} 其它片段",
    )
    is_builtin = models.BooleanField("内置", default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="app_template_snippets",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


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


class JenkinsSyncMixin(models.Model):
    """可同步到 Jenkins 的配置公共同步状态字段。"""

    SYNC_STATUS_CHOICES = [("never", "未同步"), ("success", "同步成功"),
                           ("failed", "同步失败")]

    sync_status = models.CharField("同步状态", max_length=16,
                                   choices=SYNC_STATUS_CHOICES,
                                   default="never")
    sync_message = models.TextField("同步信息", blank=True, default="")
    synced_at = models.DateTimeField("最近同步时间", null=True, blank=True)

    class Meta:
        abstract = True


class JenkinsCloud(JenkinsSyncMixin):
    """Jenkins Cloud（Kubernetes 插件）：同步时合并进全局 config.xml。"""

    POD_RETENTION_CHOICES = [
        ("Default", "Default（插件默认）"),
        ("Always", "Always"),
        ("Never", "Never"),
        ("OnFailure", "OnFailure"),
    ]
    CREDENTIAL_TYPE_CHOICES = [
        ("", "使用已有凭证 ID"),
        ("kubeconfig", "kubeconfig 文件"),
        ("token", "Token"),
    ]

    instance = models.ForeignKey(
        JenkinsInstance, on_delete=models.CASCADE, related_name="clouds",
        verbose_name="Jenkins 实例",
    )
    name = models.CharField("Cloud 名称", max_length=128)
    build_region = models.ForeignKey(
        BuildRegion, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="jenkins_clouds", verbose_name="构建区域",
    )
    server_url = models.CharField("K8s API 地址", max_length=512)
    namespace = models.CharField("命名空间", max_length=128,
                                 default="jenkins")
    jenkins_url = models.CharField("Jenkins 地址", max_length=512,
                                   help_text="K8s 内 agent 回连 Jenkins 的地址")
    credentials_id = models.CharField("凭证 ID", max_length=128, blank=True,
                                      default="",
                                      help_text="Jenkins 中已有的 K8s 凭证 ID，留空使用 Pod ServiceAccount")
    credential_type = models.CharField("凭证类型", max_length=16,
                                       choices=CREDENTIAL_TYPE_CHOICES,
                                       blank=True, default="",
                                       help_text="选择后同步时自动在 Jenkins 创建/更新凭证")
    credential_content = models.TextField("凭证内容", blank=True, default="",
                                          help_text="kubeconfig 文件内容或 API Token")
    container_cap = models.IntegerField("容器上限", default=10)
    skip_tls_verify = models.BooleanField("跳过 TLS 校验", default=False)
    pod_retention = models.CharField("Pod Retention", max_length=16,
                                     choices=POD_RETENTION_CHOICES,
                                     default="Default")
    websocket = models.BooleanField("WebSocket", default=False,
                                    help_text="agent 通过 WebSocket 回连 Jenkins")
    direct_connection = models.BooleanField(
        "Direct Connection", default=False,
        help_text="Jenkins 直连 K8s API，不经过代理")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="jenkins_clouds",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("instance", "name")

    def __str__(self):
        return f"{self.instance.name}/{self.name}"


class JenkinsAgent(JenkinsSyncMixin):
    """Jenkins 节点（JNLP inbound agent）。"""

    MODE_CHOICES = [("NORMAL", "尽量使用"), ("EXCLUSIVE", "仅绑定任务")]

    instance = models.ForeignKey(
        JenkinsInstance, on_delete=models.CASCADE, related_name="agents",
        verbose_name="Jenkins 实例",
    )
    name = models.CharField("节点名称", max_length=128)
    remote_fs = models.CharField("远程工作目录", max_length=255,
                                 default="/home/jenkins/agent")
    num_executors = models.IntegerField("执行器数", default=2)
    labels = models.CharField("标签", max_length=255, blank=True, default="",
                              help_text="空格分隔，如 linux docker")
    mode = models.CharField("使用模式", max_length=16, choices=MODE_CHOICES,
                            default="NORMAL")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="jenkins_agents",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("instance", "name")

    def __str__(self):
        return f"{self.instance.name}/{self.name}"


class JenkinsJobTemplate(JenkinsSyncMixin):
    """Jenkins Job 模板：config.xml + {{变量}}，同步时创建/更新 Jenkins job。"""

    instance = models.ForeignKey(
        JenkinsInstance, on_delete=models.CASCADE, related_name="job_templates",
        verbose_name="Jenkins 实例",
    )
    name = models.CharField("模板名称", max_length=128)
    job_name = models.CharField("Job 名称", max_length=255, blank=True,
                                default="",
                                help_text="Jenkins 上实际的 job 名，留空用模板名称")
    variables = models.JSONField("变量", default=dict,
                                 help_text="config_xml 中 {{key}} 占位符的取值")
    config_xml = models.TextField("config.xml 模板")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="jenkins_job_templates",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("instance", "name")

    def __str__(self):
        return f"{self.instance.name}/{self.name}"


class JenkinsPodTemplate(JenkinsSyncMixin):
    """Cloud 下的公共 Pod 模板：结构化配置 + {{变量}}，按构建环境渲染后同步。"""

    cloud = models.ForeignKey(
        JenkinsCloud, on_delete=models.CASCADE, related_name="pod_templates",
        verbose_name="所属 Cloud",
    )
    name = models.CharField("模板名称", max_length=128)
    config = models.JSONField(
        "模板配置", default=dict,
        help_text="表单化的 Pod 模板配置（命名空间/容器/卷/保留策略等），"
                  "字符串值支持 {{name}}/{{image}} 等占位符",
    )
    variables = models.JSONField(
        "模板变量", default=dict, blank=True,
        help_text="自定义占位符取值（如 raw_yaml 中引用的变量）；构建环境变量优先",
    )
    categories = models.JSONField(
        "适用构建环境类型", default=list, blank=True,
        help_text='如 ["java", "node"]，空表示全部类型',
    )
    last_results = models.JSONField(
        "最近同步明细", default=list, blank=True,
        help_text="每个构建环境的同步结果",
    )
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="jenkins_pod_templates",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("cloud", "name")

    def __str__(self):
        return f"{self.cloud.name}/{self.name}"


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
    cache_host_path = models.CharField(
        "缓存宿主机目录", max_length=255, blank=True, default="",
        help_text="如 /opt/jenkins/maven/maven-3.9-jdk-17，留空则不挂缓存卷",
    )
    cache_mount_path = models.CharField(
        "缓存容器挂载点", max_length=255, blank=True, default="",
        help_text="如 /root/.m2、/root/.npm",
    )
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


class BuildBaseImage(models.Model):
    """基础镜像：应用打包（Dockerfile FROM）使用的运行基础镜像。"""

    CATEGORY_CHOICES = BuildRuntime.CATEGORY_CHOICES

    name = models.CharField("名称", max_length=128, unique=True)
    category = models.CharField("类型", max_length=16,
                                choices=CATEGORY_CHOICES)
    image = models.CharField("镜像地址", max_length=255, unique=True,
                             help_text="完整镜像地址，如 openjdk:17-jre-slim")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="build_base_images",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return self.name


class GitConfig(models.Model):
    """Git 服务接入：服务地址 + 凭据 + Webhook 回调配置，全表至多一个默认。"""

    PROVIDER_CHOICES = [("gitlab", "GitLab"), ("github", "GitHub"),
                        ("gitee", "Gitee"), ("other", "其他")]
    AUTH_TYPE_CHOICES = [("token", "Access Token"),
                         ("password", "用户名密码"), ("ssh_key", "SSH 私钥")]

    name = models.CharField("配置名称", max_length=128, unique=True)
    provider = models.CharField("服务商", max_length=16,
                                choices=PROVIDER_CHOICES, default="gitlab")
    base_url = models.URLField("服务地址", max_length=512)
    auth_type = models.CharField("认证方式", max_length=16,
                                 choices=AUTH_TYPE_CHOICES, default="token")
    username = models.CharField("用户名", max_length=128, blank=True,
                                default="",
                                help_text="用户名密码方式必填，其余方式选填")
    credential = models.TextField("凭证", blank=True, default="",
                                  help_text="Token / 密码 / SSH 私钥")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_default = models.BooleanField("默认配置", default=False)
    is_active = models.BooleanField("启用", default=True)
    # Webhook 回调
    webhook_enabled = models.BooleanField("启用回调", default=False)
    webhook_secret = models.CharField("回调密钥", max_length=255, blank=True,
                                      default="",
                                      help_text="GitLab/Gitee 的 Secret Token，"
                                                "GitHub 的 Webhook Secret")
    webhook_events = models.JSONField(
        "回调事件", default=list,
        help_text='订阅的事件列表，如 ["push", "tag", "merge_request"]')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="git_configs",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "name"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if self.is_default:
            GitConfig.objects.exclude(pk=self.pk).filter(
                is_default=True).update(is_default=False)

    def __str__(self):
        return self.name


class CmdbResourceMapping(models.Model):
    """CI/CD 资源类型 -> CMDB 模型映射。

    CMDB 模型是动态配置的，CI/CD 通过本表确定「项目/系统/区域…」等
    资源对应哪个 CMDB 模型、取哪个字段作为标识值；未配置时调用方
    回退为「模型编码 == key」的模型。

    资源类型按 KEY_GROUPS 分组展示（业务/容器发布/服务器发布）；
    label 可自定义中文显示名（留空用 KEY_CHOICES 默认名）；
    name_field 为展示/识别用名称字段，value_field 为存库标识字段。
    """

    KEY_CHOICES = [
        ("project", "项目"),
        ("system", "系统"),
        ("region", "区域"),
        ("image_registry", "镜像仓库"),
        ("k8s_cluster", "Kubernetes 集群"),
        ("vm", "虚拟机"),
        ("physical_machine", "物理机"),
        ("cloud_vm", "云主机"),
    ]

    KEY_GROUPS = [
        ("business", "业务", ["project", "system", "region"]),
        ("container", "容器发布", ["image_registry", "k8s_cluster"]),
        ("server", "服务器发布", ["vm", "physical_machine", "cloud_vm"]),
    ]

    @classmethod
    def group_of(cls, key):
        """资源类型所属分组，返回 (group_code, group_label)。"""
        for group_code, group_label, keys in cls.KEY_GROUPS:
            if key in keys:
                return group_code, group_label
        return "", ""

    key = models.CharField("资源类型", max_length=32, choices=KEY_CHOICES,
                           unique=True)
    label = models.CharField(
        "显示名", max_length=32, blank=True, default="",
        help_text="自定义中文显示名；留空使用默认名称",
    )
    model = models.ForeignKey(
        "cmdb.AssetModel", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="CMDB 模型",
        help_text="留空表示未配置，按模型编码 == 资源类型兜底",
    )
    value_field = models.ForeignKey(
        "cmdb.ModelField", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="标识字段",
        help_text="存库取值所用字段；留空取模型的唯一字段，其次展示字段",
    )
    name_field = models.ForeignKey(
        "cmdb.ModelField", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="+", verbose_name="名称字段",
        help_text="展示/识别所用字段；留空取模型展示字段",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return f"{self.get_key_display()} -> {self.model or '默认'}"
