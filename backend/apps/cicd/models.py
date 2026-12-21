from django.conf import settings
from django.db import models


def default_graph():
    """Vue Flow 画布序列化结构：{nodes: [], edges: []}。"""
    return {"nodes": [], "edges": []}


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


class Pipeline(models.Model):
    """流水线：名称 + 接入平台 + 可视化编排图（nodes 的 data 中携带节点执行配置）。"""

    name = models.CharField("流水线名称", max_length=128)
    jenkins_instance = models.ForeignKey(
        "JenkinsInstance", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="pipelines", verbose_name="接入平台",
        help_text="流水线执行的接入平台（Jenkins 实例），在基本设置中维护",
    )
    job_template = models.ForeignKey(
        "JenkinsJobTemplate", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="pipelines",
        verbose_name="Job 模板",
        help_text="应用配置同步 Jenkins Job 时使用的模板，须属于本流水线的"
                  "接入平台；未关联时应用配置不同步",
    )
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
    notify_on_failure = models.BooleanField(
        "失败时通知", default=True,
        help_text="任一节点失败导致流水线终止时发送通知",
    )
    notify_on_success = models.BooleanField("成功时通知", default=False)
    notify_channels = models.ManyToManyField(
        "notify.NotifyChannel", verbose_name="通知渠道", blank=True,
        related_name="pipelines")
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


class PipelineAtomicNode(models.Model):
    """流水线原子节点类型：设计器左侧面板可拖拽的节点定义，纯编排元数据。

    节点的执行控制（脚本、调度等）不在这里维护，仅维护节点类型的
    名称/图标/颜色等展示信息。
    """

    code = models.CharField("节点编码", max_length=64, unique=True,
                            help_text="唯一标识，如 git-checkout")
    name = models.CharField("节点名称", max_length=64)
    icon = models.CharField("图标", max_length=128,
                            default="ri:terminal-box-line",
                            help_text="Iconify 图标名，如 ri:git-branch-line")
    color = models.CharField("颜色", max_length=16, default="#64748b")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    sort = models.IntegerField("排序", default=0,
                               help_text="面板中从小到大排列")
    is_active = models.BooleanField("启用", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="pipeline_atomic_nodes",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort", "id"]

    def __str__(self):
        return self.name


class AppConfig(JenkinsSyncMixin):
    """应用发布配置：应用基础信息 + 关联流水线，发布参数的来源。

    发布配置（AppDeployConfig）一律由「从模板创建」产生：创建时
    选择对应开发语言的应用模板并填写参数，渲染结果按 (origin, env)
    写入；应用配置本身不绑定模板。
    关联流水线的接入平台是 Jenkins 时，创建/编辑应用配置会以配置名称
    为 Job 名、按流水线关联的 Job 模板同步 Jenkins Job，同步状态记录
    在 sync_* 字段。
    """

    RELEASE_TYPE_CHOICES = [("server", "服务器"), ("kube", "容器")]
    DEV_LANGUAGE_CHOICES = [("java", "Java"), ("node", "Node"),
                            ("python", "Python"), ("go", "Go"),
                            ("rust", "Rust")]
    DEV_STAGE_CHOICES = [("TEST", "测试"), ("PROD", "生产")]
    GRAY_TYPE_CHOICES = [("none", "不灰度"), ("canary", "金丝雀"),
                         ("blue_green", "蓝绿"), ("rolling", "滚动")]

    name = models.CharField("配置名称", max_length=255,
                            help_text="发布 Job 名，约定 {项目}/{系统}/{部署类型}，"
                                      "/ 对应 Jenkins 目录层级")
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
    pipeline = models.ForeignKey(
        "Pipeline", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="app_configs", verbose_name="关联流水线",
    )
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    step_hooks = models.JSONField("步骤钩子", default=list, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="app_configs",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        unique_together = ("project", "system", "release_type")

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
    service_name = models.CharField(
        "服务名称", max_length=128, blank=True, default="",
        help_text="systemd unit / supervisor program 名；空则按 CMDB 系统名"
                  "推导，配置初始化时写回")
    config_path = models.CharField(
        "配置文件路径", max_length=512, blank=True, default="",
        help_text="目标机上的远程配置文件路径；空则按管理方式推导，"
                  "配置初始化时写回")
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
    manifest_docs = models.JSONField(
        "资源清单", default=list,
        help_text="按应用模板渲染出的 K8s 资源文档列表 "
                  "[{kind, name, yaml}]；每个资源独立展示与编辑，"
                  "重新渲染会覆盖")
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

    配置文本支持 ${VAR} 占位符与 Jinja 语法（{{ VAR }}、{% if %} 等）；
    kube_config 另含 resources（6 种 K8s 资源的开关 + 模板）与
    containers（附加容器模板名列表，见 AppContainerTemplate），应用
    模板时渲染成 K8s 资源文档列表写入 AppDeployConfig.manifest_docs。
    """

    LANGUAGE_CHOICES = AppConfig.DEV_LANGUAGE_CHOICES

    name = models.CharField("模板名称", max_length=128)
    dev_language = models.CharField("开发语言", max_length=16,
                                    choices=LANGUAGE_CHOICES)
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    origin = models.CharField(
        "适用区域", max_length=64, blank=True, default="",
        help_text="CMDB 区域标识；空 = 不限区域",
    )
    env = models.CharField(
        "适用环境", max_length=32, blank=True, default="",
        help_text="如 dev/test/staging/prod；空 = 不限环境",
    )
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
        help_text="标量键对齐 AppDeployConfig：image_registry/base_image/"
                  "kube_cluster/replicas/ports/build_command/dockerfile；"
                  "resources 为 6 种 K8s 资源的 {enabled, template} 开关组合，"
                  "containers 为附加容器模板名列表",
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


class AppContainerTemplate(models.Model):
    """容器模板：可复用的容器 spec 片段（初始化容器 / 边车容器）。

    template 为 Jinja YAML 文本，描述一个容器 spec 列表项，如：
      - name: filebeat
        image: "..."
    应用模板 kube_config 的 containers 列表按名称引用，渲染进
    Deployment/StatefulSet 的 Pod spec（init 类进 initContainers，
    sidecar 类追加到 containers）。容器 volumeMounts 引用而 Pod
    未定义的卷由渲染层自动补 emptyDir 并以相同路径挂进业务容器
    （如日志收集 sidecar 的 app-logs 卷），无需在资源模板里手工
    维护 volumes；挂载路径跟随容器渲染后的 mountPath，可在模板里
    参数化（如内置 filebeat 的 {{ APP_LOG_PATH }}，默认
    /var/log/app），在应用模板「参数定义」中声明即可调整。
    """

    CATEGORY_CHOICES = [("init", "初始化容器"), ("sidecar", "边车容器")]

    name = models.CharField("模板名称", max_length=64, unique=True,
                            help_text="字母/下划线开头，可含数字、中划线")
    category = models.CharField("类型", max_length=16,
                                choices=CATEGORY_CHOICES, default="sidecar")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    template = models.TextField(
        "容器模板",
        help_text="Jinja YAML 文本，一个容器 spec 列表项；可引用渲染"
                  "上下文变量（{{ VAR }}/${VAR}、CFG/IMAGE 等）",
    )
    is_builtin = models.BooleanField("内置", default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="app_container_templates",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return self.name


class AppResourceTemplate(models.Model):
    """资源模板：6 种 K8s 资源的平台级默认模板，每种资源至多一条。

    template 为 Jinja YAML 文本。渲染优先级：应用模板自定义
    （kube_config.resources.<kind>.template）> 本表的平台级模板 >
    default_manifests 的内置默认模板；本表无记录即未自定义。
    """

    KIND_CHOICES = [
        ("configmap", "ConfigMap"),
        ("secret", "Secret"),
        ("deployment", "Deployment"),
        ("statefulset", "StatefulSet"),
        ("service", "Service"),
        ("ingress", "Ingress"),
    ]

    kind = models.CharField("资源类型", max_length=32, unique=True,
                            choices=KIND_CHOICES)
    template = models.TextField(
        "资源模板",
        help_text="Jinja YAML 文本；可引用渲染上下文变量"
                  "（{{ VAR }}/${VAR}、CFG/IMAGE/ENV_VARS 等）",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="app_resource_templates",
        verbose_name="更新人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind"]

    def __str__(self):
        return self.kind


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
    cluster_value = models.CharField(
        "CMDB 集群标识", max_length=128, blank=True, default="",
        help_text="资源映射 k8s_cluster 对应的集群实例标识；设置后同步时"
                  "自动解析 API 地址/TLS/凭证",
    )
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
    """Jenkins Job 模板：config.xml + {{变量}}，同步时创建/更新 Jenkins job。

    应用配置同步 Jenkins Job 时使用其关联流水线上配置的 Job 模板渲染。
    """

    instance = models.ForeignKey(
        JenkinsInstance, on_delete=models.CASCADE, related_name="job_templates",
        verbose_name="Jenkins 实例",
    )
    name = models.CharField("模板名称", max_length=128)
    variables = models.JSONField("变量", default=dict,
                                 help_text="config_xml 中 {{key}} 占位符的取值")
    trigger_variables = models.JSONField(
        "触发参数", default=list,
        help_text="触发构建时传给 Jenkins 的参数定义，元素形如 "
                  "{name, label, default, required, description}；"
                  "default 支持 {{变量}} 占位符（内置变量或发布计划变量，"
                  "如 {{TAG_BRANCH}}、{{ORIGIN}}）")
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


class ReleasePlan(models.Model):
    """发布计划：应用 × 区域 × 环境的一次发布定义（含触发参数取值快照）。

    pipeline 为创建时从 app.pipeline 快照下来的流水线，发布时使用；
    应用配置后续改关联流水线不影响已建计划。
    """

    STATUS_CHOICES = [("draft", "草稿"), ("ready", "待发布"),
                      ("released", "已发布")]

    name = models.CharField("计划名称", max_length=128)
    app = models.ForeignKey(AppConfig, on_delete=models.CASCADE,
                            related_name="release_plans",
                            verbose_name="应用配置")
    origin = models.CharField("部署区域", max_length=64)
    env = models.CharField("环境", max_length=64)
    tag_branch = models.CharField("标签/分支", max_length=255, blank=True,
                                  default="",
                                  help_text="发布用的 git 标签或分支名；"
                                            "触发构建时以 TAG_BRANCH 参数传入")
    pipeline = models.ForeignKey(
        Pipeline, null=True, blank=True, on_delete=models.SET_NULL,
        related_name="release_plans", verbose_name="流水线",
        help_text="创建时默认取应用配置关联的流水线，快照保存")
    variables = models.JSONField("触发参数取值", default=dict,
                                 help_text="触发参数取值快照 {NAME: value}")
    deploy_hosts = models.JSONField(
        "部署机器", default=list, blank=True,
        help_text="本次发布的目标机器快照 "
                  '[{"resource": "vm"|"physical_machine"|"cloud_vm", '
                  '"value": "CMDB 实例标识值", "label": "展示名"}]；'
                  "server 型发布必选（空 = 一台都不部署），容器型不使用")
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    is_auto = models.BooleanField(
        "自动创建", default=False,
        help_text="配置初始化打包时自动创建的内部计划："
                  "按所选版本构建，不参与发布单版本约束")
    status = models.CharField("状态", max_length=16,
                              choices=STATUS_CHOICES, default="draft")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="release_plans",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return self.name


class ReleaseRecord(models.Model):
    """发布记录：一次 打包/发布/回退 触发产生的 Jenkins 构建追踪记录。"""

    STATUS_CHOICES = [("pending", "排队中"), ("running", "执行中"),
                      ("success", "成功"), ("failed", "失败"),
                      ("unknown", "未知")]
    ACTION_CHOICES = [("build", "打包"), ("release", "发布"),
                      ("back", "回退")]

    plan = models.ForeignKey(ReleasePlan, on_delete=models.CASCADE,
                             related_name="records", verbose_name="发布计划")
    action = models.CharField("动作", max_length=16,
                              choices=ACTION_CHOICES, default="release")
    tag_branch = models.CharField("标签/分支快照", max_length=255, blank=True,
                                  default="",
                                  help_text="本次动作实际使用的 git 标签/分支；"
                                            "回退时为回退到的历史版本")
    deploy_hosts = models.JSONField(
        "部署机器快照", default=list, blank=True,
        help_text="本次动作实际部署的机器 [{resource, value, label}]；"
                  "server 型发布必选（空 = 一台都不部署），容器型不使用")
    status = models.CharField("状态", max_length=16,
                              choices=STATUS_CHOICES, default="pending")
    jenkins_queue_url = models.CharField("Jenkins 队列地址", max_length=512,
                                         blank=True, default="")
    jenkins_build_url = models.CharField("Jenkins 构建地址", max_length=512,
                                         blank=True, default="")
    jenkins_build_number = models.PositiveIntegerField(
        "Jenkins 构建号", null=True, blank=True)
    log_offset = models.PositiveBigIntegerField("Jenkins 日志偏移", default=0)
    log_complete = models.BooleanField("日志已归档", default=False)
    log_unavailable = models.CharField("日志停止归档原因", max_length=255, blank=True, default="")
    log_retry_at = models.DateTimeField("日志重试时间", null=True, blank=True)
    params = models.JSONField("触发参数快照", default=dict,
                              help_text="实际传给 Jenkins 的参数 {NAME: value}")
    message = models.TextField("信息", blank=True, default="")
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="release_records",
        verbose_name="触发人",
    )
    triggered_at = models.DateTimeField("触发时间", auto_now_add=True)
    finished_at = models.DateTimeField("结束时间", null=True, blank=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.plan.name} #{self.jenkins_build_number or '-'}"


class ReleaseLogChunk(models.Model):
    """按 Jenkins 返回的游标追加，避免每次轮询重写整份日志。"""

    record = models.ForeignKey(ReleaseRecord, on_delete=models.CASCADE,
                               related_name="log_chunks")
    end = models.PositiveBigIntegerField("结束偏移")
    text = models.TextField("日志正文", blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["record", "end"],
                                    name="cicd_release_log_end"),
        ]


class ProvisionRecord(models.Model):
    """某条部署配置的一次初始化操作，打包和服务下发共用同一条记录。"""

    deploy_config = models.ForeignKey(
        AppDeployConfig, on_delete=models.CASCADE,
        related_name="provision_records", verbose_name="部署配置")
    action = models.CharField("操作", max_length=24, choices=[
        ("config_compare", "配置比对"), ("config_writeback", "配置回写"),
        ("service_init", "服务初始化")])
    operator = models.CharField("执行人", max_length=150)
    started_at = models.DateTimeField("开始时间", auto_now_add=True)
    finished_at = models.DateTimeField("结束时间", null=True, blank=True)
    status = models.CharField("状态", max_length=16, default="running", choices=[
        ("building", "已触发构建"), ("built", "已构建，未初始化"),
        ("running", "执行中"), ("success", "成功"),
        ("partial", "部分成功"), ("failed", "失败")])
    version = models.CharField("构建版本", max_length=512, blank=True)
    build = models.OneToOneField(
        ReleaseRecord, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="provision_record", verbose_name="构建记录")
    build_log = models.TextField("构建日志", blank=True)
    build_offset = models.PositiveBigIntegerField("构建日志偏移", default=0)
    message = models.TextField("执行摘要", blank=True)
    result = models.JSONField("执行结果", default=dict, blank=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["deploy_config", "action", "-id"],
                                name="cicd_provision_history")]


class ObjectStorage(models.Model):
    """对象存储（MinIO/S3）：发布产物上传与临时下载链接的存储配置。

    按 (origin, env, storage_type) 匹配发布计划。endpoint 供构建端
    （K8s Job 里的发布程序）上传产物，release_endpoint 供发布服务器
    下载产物（构建机与发布机网络不同时配置），为空时发布侧也用 endpoint。
    """

    STORAGE_TYPE_CHOICES = [("minio", "MinIO")]

    name = models.CharField("名称", max_length=128, unique=True)
    storage_type = models.CharField("存储类型", max_length=16,
                                    choices=STORAGE_TYPE_CHOICES,
                                    default="minio")
    endpoint = models.CharField("构建端 Endpoint", max_length=255,
                                help_text="不带协议，如 127.0.0.1:9000")
    release_endpoint = models.CharField(
        "发布端 Endpoint", max_length=255, blank=True, default="",
        help_text="发布服务器下载产物用的地址；空 = 与构建端相同")
    access_key = models.CharField("Access Key", max_length=128)
    secret_key = models.CharField("Secret Key", max_length=255)
    bucket = models.CharField("Bucket", max_length=128)
    origin = models.CharField("部署区域", max_length=64)
    env = models.CharField("环境", max_length=64)
    secure = models.BooleanField("HTTPS", default=False)
    is_active = models.BooleanField("启用", default=True)
    description = models.CharField("描述", max_length=255, blank=True,
                                   default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True,
        on_delete=models.SET_NULL, related_name="object_storages",
        verbose_name="创建人",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["origin", "env"]
        unique_together = ("origin", "env", "storage_type")

    def __str__(self):
        return f"{self.name} {self.origin}/{self.env}"
