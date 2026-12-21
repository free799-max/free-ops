from rest_framework import serializers

from apps.notify.models import NotifyChannel

from .models import (
    AppConfig,
    AppContainerTemplate,
    AppDeployConfig,
    AppEnvVar,
    AppResourceTemplate,
    AppTemplate,
    BuildBaseImage,
    BuildNode,
    BuildRegion,
    BuildRuntime,
    CmdbResourceMapping,
    GitConfig,
    JenkinsAgent,
    JenkinsCloud,
    JenkinsInstance,
    JenkinsJobTemplate,
    JenkinsPodTemplate,
    ObjectStorage,
    Pipeline,
    PipelineAtomicNode,
    ProvisionRecord,
    ReleasePlan,
    ReleaseRecord,
)


class PipelineSerializer(serializers.ModelSerializer):
    jenkins_instance_name = serializers.CharField(
        source="jenkins_instance.name", read_only=True, default=None
    )
    job_template_name = serializers.CharField(
        source="job_template.name", read_only=True, default=None
    )
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )
    apps_count = serializers.IntegerField(read_only=True, default=0)
    notify_channels = serializers.PrimaryKeyRelatedField(
        many=True, queryset=NotifyChannel.objects.all(), required=False
    )

    class Meta:
        model = Pipeline
        fields = [
            "id", "name", "description", "jenkins_instance",
            "jenkins_instance_name", "job_template", "job_template_name",
            "graph", "variables", "is_active", "apps_count",
            "notify_on_failure", "notify_on_success", "notify_channels",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]

    def validate_variables(self, value):
        from .services import validate_variables

        errors = validate_variables(value)
        if errors:
            raise serializers.ValidationError(errors)
        return value

    def validate(self, attrs):
        instance = attrs.get(
            "jenkins_instance",
            self.instance.jenkins_instance if self.instance else None)
        job_template = attrs.get(
            "job_template",
            self.instance.job_template if self.instance else None)
        if job_template is not None:
            if instance is None:
                raise serializers.ValidationError(
                    {"job_template": "请先选择接入平台，再关联 Job 模板"})
            if job_template.instance_id != instance.id:
                raise serializers.ValidationError(
                    {"job_template": "Job 模板不属于所选接入平台"})
        return attrs


class PipelineAtomicNodeSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = PipelineAtomicNode
        fields = [
            "id", "code", "name", "icon", "color", "description", "sort",
            "is_active", "created_by", "created_by_name",
            "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]


class AppTemplateSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = AppTemplate
        fields = [
            "id", "name", "dev_language", "description", "origin", "env",
            "variables", "server_config", "kube_config", "is_builtin",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["is_builtin", "created_by"]

    def validate_variables(self, value):
        from .services import validate_variables

        errors = validate_variables(value)
        if errors:
            raise serializers.ValidationError(errors)
        return value

    def validate_server_config(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("server_config 应为对象")
        return value

    def validate_kube_config(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("kube_config 应为对象")
        from .services import validate_jinja_source

        labels = dict(AppResourceTemplate.KIND_CHOICES)
        resources = value.get("resources") or {}
        if isinstance(resources, dict):
            for kind, spec in resources.items():
                template = spec.get("template") if isinstance(spec, dict) else None
                if not isinstance(template, str) or not template.strip():
                    continue
                error = validate_jinja_source(template)
                if error:
                    raise serializers.ValidationError(
                        f"{labels.get(kind, kind)} 模板：{error}")
        return value


class AppContainerTemplateSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = AppContainerTemplate
        fields = [
            "id", "name", "category", "description", "template",
            "is_builtin", "created_by", "created_by_name",
            "created_at", "updated_at",
        ]
        read_only_fields = ["is_builtin", "created_by"]

    def validate_name(self, value):
        import re

        if not re.match(r"^[A-Za-z_][A-Za-z0-9_-]*$", value or ""):
            raise serializers.ValidationError(
                "模板名称须为字母/下划线开头，可含数字、中划线")
        return value

    def validate_template(self, value):
        from .services import validate_jinja_source

        error = validate_jinja_source(value)
        if error:
            raise serializers.ValidationError(error)
        return value


class AppResourceTemplateSerializer(serializers.ModelSerializer):
    kind_label = serializers.CharField(
        source="get_kind_display", read_only=True)
    updated_by_name = serializers.CharField(
        source="updated_by.username", read_only=True, default=None
    )

    class Meta:
        model = AppResourceTemplate
        fields = [
            "id", "kind", "kind_label", "template",
            "updated_by", "updated_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["kind", "updated_by"]

    def validate_template(self, value):
        from .services import validate_jinja_source

        if not (value or "").strip():
            raise serializers.ValidationError("资源模板内容不能为空")
        error = validate_jinja_source(value)
        if error:
            raise serializers.ValidationError(error)
        return value


class AppConfigSerializer(serializers.ModelSerializer):
    pipeline_name = serializers.CharField(
        source="pipeline.name", read_only=True, default=None
    )
    sync_status_label = serializers.CharField(
        source="get_sync_status_display", read_only=True
    )
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = AppConfig
        fields = [
            "id", "name", "project", "system", "git_url", "release_type",
            "dev_language", "dev_stage", "gray_type", "is_offline",
            "build_region", "build_version", "pipeline", "pipeline_name",
            "sync_status", "sync_status_label", "sync_message", "synced_at",
            "description", "step_hooks", "created_by", "created_by_name",
            "created_at", "updated_at",
        ]
        read_only_fields = ["created_by", "sync_status", "sync_message",
                            "synced_at"]

    def validate_git_url(self, value):
        if not value.startswith(("http://", "https://")) \
                or not value.endswith(".git"):
            raise serializers.ValidationError(
                "Git 仓库地址应以 http(s):// 开头并以 .git 结尾")
        return value

    def validate_step_hooks(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("步骤钩子必须是列表")
        for i, hook in enumerate(value, 1):
            prefix = f"第 {i} 个钩子"
            if not isinstance(hook, dict):
                raise serializers.ValidationError(f"{prefix}必须是对象")
            if not str(hook.get("node_id") or "").strip():
                raise serializers.ValidationError(
                    f"{prefix}的 node_id（流水线节点）不能为空")
            if not str(hook.get("name") or "").strip():
                raise serializers.ValidationError(f"{prefix}的名称不能为空")
            if hook.get("position") not in ("pre", "post"):
                raise serializers.ValidationError(
                    f"{prefix}的 position 仅支持 pre（执行前）/ post（执行后）")
            htype = hook.get("type")
            if htype not in ("shell", "http"):
                raise serializers.ValidationError(
                    f"{prefix}的 type 仅支持 shell / http")
            if htype == "shell":
                if not str(hook.get("script") or "").strip():
                    raise serializers.ValidationError(
                        f"{prefix}为 shell 类型时 script 不能为空")
            else:
                url = str(hook.get("url") or "").strip()
                if not url:
                    raise serializers.ValidationError(
                        f"{prefix}为 http 类型时 url 不能为空")
                if not url.startswith(("http://", "https://")):
                    raise serializers.ValidationError(
                        f"{prefix}的 url 应以 http(s):// 开头")
                method = hook.get("method")
                if method is not None and method not in ("GET", "POST",
                                                         "PUT", "DELETE"):
                    raise serializers.ValidationError(
                        f"{prefix}的 method 仅支持 GET/POST/PUT/DELETE")
            on_failure = hook.get("on_failure")
            if on_failure is not None and on_failure not in ("abort",
                                                             "continue"):
                raise serializers.ValidationError(
                    f"{prefix}的 on_failure 仅支持 abort / continue")
        seen = set()
        for hook in value:
            key = (str(hook.get("node_id")), hook.get("position"))
            if key in seen:
                raise serializers.ValidationError(
                    "同一流水线节点的前置/后置各只允许一个钩子"
                    f"（node_id={key[0]}，position={key[1]} 重复）")
            seen.add(key)
        return value


class AppDeployConfigSerializer(serializers.ModelSerializer):
    deploy_targets = serializers.SerializerMethodField()

    class Meta:
        model = AppDeployConfig
        fields = [
            "id", "app", "origin", "env", "deploy_targets", "build_command",
            "packet_path", "release_path", "restart_command", "manage_type",
            "manage_config", "service_name", "config_path", "image_registry",
            "base_image",
            "kube_cluster", "replicas",
            "ports", "manifest_docs",
            "dockerfile", "created_at", "updated_at",
        ]

    def get_deploy_targets(self, obj):
        """server 型的目标主机不再手工维护，按 CMDB 中系统与主机的
        关联关系实时推导（新增/移除主机只需在 CMDB 维护关联）。"""
        if obj.app.release_type != "server":
            return obj.deploy_targets or []
        from .services import resolve_system_deploy_targets
        return resolve_system_deploy_targets(obj.app.system)

    def validate(self, attrs):
        """切换管理方式时清空已保存的服务名/路径，让推导值重新生效。"""
        manage_type = attrs.get("manage_type")
        if (manage_type and self.instance is not None
                and manage_type != self.instance.manage_type):
            attrs.setdefault("service_name", "")
            attrs.setdefault("config_path", "")
        return attrs


class GitConfigSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )
    callback_url = serializers.SerializerMethodField()
    credential = serializers.CharField(
        write_only=True, required=False, allow_blank=True)
    credential_secret_id = serializers.SerializerMethodField()
    has_credential = serializers.SerializerMethodField()
    webhook_events = serializers.ListField(
        child=serializers.CharField(max_length=64), required=False
    )

    class Meta:
        model = GitConfig
        fields = [
            "id", "name", "provider", "base_url", "auth_type", "username",
            "credential", "credential_secret_id", "has_credential",
            "description", "is_default", "is_active", "webhook_enabled",
            "webhook_secret", "webhook_events", "callback_url", "created_by",
            "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]

    def get_callback_url(self, obj):
        if not obj.pk:
            return None
        request = self.context.get("request")
        path = f"/api/cicd/git-configs/{obj.pk}/callback/"
        return request.build_absolute_uri(path) if request else path

    def get_credential_secret_id(self, obj):
        from apps.secret.services import resolve_secret_ref

        return resolve_secret_ref(obj.credential or "")

    def get_has_credential(self, obj):
        return bool(obj.credential)

    def validate(self, attrs):
        auth_type = attrs.get(
            "auth_type", self.instance.auth_type if self.instance else "token")
        username = attrs.get(
            "username", self.instance.username if self.instance else "")
        credential = attrs.get(
            "credential", self.instance.credential if self.instance else "")
        from apps.secret.services import resolve_secret_ref

        secret_id = resolve_secret_ref(credential)
        if secret_id is not None:
            from apps.secret.models import Secret

            secret = Secret.objects.filter(pk=secret_id).first()
            if secret is None:
                raise serializers.ValidationError(
                    {"credential": "引用的认证凭据不存在"})
            accepted_types = {
                "token": {"api_token"},
                "password": {"password", "account_password"},
                "ssh_key": {"ssh_key"},
            }
            if secret.secret_type not in accepted_types[auth_type]:
                raise serializers.ValidationError(
                    {"credential": "认证方式与认证凭据类型不匹配"})
            if auth_type == "password" and not secret.username:
                raise serializers.ValidationError(
                    {"credential": "用户名密码方式的认证凭据需配置用户名"})
        elif auth_type == "password" and not username:
            raise serializers.ValidationError("用户名密码方式需填写用户名")
        return attrs


class CmdbResourceMappingSerializer(serializers.ModelSerializer):
    key_label = serializers.SerializerMethodField()
    default_label = serializers.SerializerMethodField()
    group = serializers.SerializerMethodField()
    group_label = serializers.SerializerMethodField()
    model_code = serializers.SerializerMethodField()
    model_name = serializers.SerializerMethodField()
    value_field_code = serializers.SerializerMethodField()
    value_field_name = serializers.SerializerMethodField()
    name_field_code = serializers.SerializerMethodField()
    name_field_name = serializers.SerializerMethodField()

    class Meta:
        model = CmdbResourceMapping
        fields = [
            "id", "key", "key_label", "default_label", "label",
            "group", "group_label",
            "model", "model_code", "model_name",
            "value_field", "value_field_code", "value_field_name",
            "name_field", "name_field_code", "name_field_name",
            "created_at", "updated_at",
        ]
        read_only_fields = ["key"]

    def get_key_label(self, obj):
        return obj.label or obj.get_key_display()

    def get_default_label(self, obj):
        return obj.get_key_display()

    def get_group(self, obj):
        return CmdbResourceMapping.group_of(obj.key)[0]

    def get_group_label(self, obj):
        return CmdbResourceMapping.group_of(obj.key)[1]

    def get_model_code(self, obj):
        return obj.model.code if obj.model else None

    def get_model_name(self, obj):
        return obj.model.name if obj.model else None

    def get_value_field_code(self, obj):
        return obj.value_field.code if obj.value_field else None

    def get_value_field_name(self, obj):
        return obj.value_field.name if obj.value_field else None

    def get_name_field_code(self, obj):
        return obj.name_field.code if obj.name_field else None

    def get_name_field_name(self, obj):
        return obj.name_field.name if obj.name_field else None

    def validate_label(self, value):
        return (value or "").strip()

    def validate(self, attrs):
        model = attrs.get("model", self.instance.model if self.instance
                          else None)
        value_field = attrs.get(
            "value_field",
            self.instance.value_field if self.instance else None)
        name_field = attrs.get(
            "name_field",
            self.instance.name_field if self.instance else None)
        if value_field is not None:
            if model is None:
                raise serializers.ValidationError(
                    "设置标识字段前需先选择 CMDB 模型")
            if value_field.model_id != model.id:
                raise serializers.ValidationError(
                    "标识字段不属于所选 CMDB 模型")
        if name_field is not None:
            if model is None:
                raise serializers.ValidationError(
                    "设置名称字段前需先选择 CMDB 模型")
            if name_field.model_id != model.id:
                raise serializers.ValidationError(
                    "名称字段不属于所选 CMDB 模型")
        return attrs


class AppEnvVarSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppEnvVar
        fields = [
            "id", "app", "origin", "env", "env_key", "env_value",
            "var_type", "var_options", "created_at", "updated_at",
        ]


class AppConfigDetailSerializer(AppConfigSerializer):
    deploy_configs = AppDeployConfigSerializer(many=True, read_only=True)
    env_vars = AppEnvVarSerializer(many=True, read_only=True)

    class Meta(AppConfigSerializer.Meta):
        fields = AppConfigSerializer.Meta.fields + [
            "deploy_configs", "env_vars",
        ]


class BuildRegionSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )
    node_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = BuildRegion
        fields = [
            "id", "name", "code", "description", "is_active",
            "node_count", "created_by", "created_by_name", "created_at",
            "updated_at",
        ]
        read_only_fields = ["created_by"]


class JenkinsInstanceSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = JenkinsInstance
        fields = [
            "id", "name", "base_url", "username", "api_token",
            "description", "is_default", "is_active",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]


class JenkinsSyncSerializerMixin(serializers.ModelSerializer):
    """可同步到 Jenkins 的配置公共序列化字段。"""

    instance_name = serializers.CharField(
        source="instance.name", read_only=True, default=None
    )
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )
    sync_status_label = serializers.CharField(
        source="get_sync_status_display", read_only=True
    )

    sync_fields = ["sync_status", "sync_status_label", "sync_message",
                   "synced_at"]
    sync_read_only_fields = ["created_by", "sync_status", "sync_message",
                             "synced_at"]


class JenkinsCloudSerializer(JenkinsSyncSerializerMixin):
    credential_content = serializers.CharField(
        write_only=True, required=False, allow_blank=True, default=""
    )
    credential_secret_id = serializers.SerializerMethodField()
    build_region_name = serializers.CharField(
        source="build_region.name", read_only=True, default=None
    )

    class Meta:
        model = JenkinsCloud
        fields = [
            "id", "instance", "instance_name", "name", "build_region",
            "build_region_name", "server_url", "cluster_value",
            "namespace", "jenkins_url", "credentials_id", "credential_type",
            "credential_content", "credential_secret_id", "container_cap",
            "skip_tls_verify",
            "pod_retention", "websocket", "direct_connection",
            "description", "is_active",
            *JenkinsSyncSerializerMixin.sync_fields,
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = JenkinsSyncSerializerMixin.sync_read_only_fields
        extra_kwargs = {
            "build_region": {"required": True, "allow_null": False},
            # 设置 cluster_value 时允许留空，同步时取 CMDB 的 api_server
            "server_url": {"required": False, "allow_blank": True},
        }

    def get_credential_secret_id(self, obj):
        """credential_content 为 secret://<id> 引用时返回密钥 id（编辑回显用）。"""
        from apps.secret.services import resolve_secret_ref

        return resolve_secret_ref(obj.credential_content or "")


class JenkinsPodTemplateSerializer(serializers.ModelSerializer):
    cloud_name = serializers.CharField(
        source="cloud.name", read_only=True, default=None
    )
    instance = serializers.IntegerField(
        source="cloud.instance_id", read_only=True, default=None
    )
    instance_name = serializers.CharField(
        source="cloud.instance.name", read_only=True, default=None
    )
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )
    sync_status_label = serializers.CharField(
        source="get_sync_status_display", read_only=True
    )

    class Meta:
        model = JenkinsPodTemplate
        fields = [
            "id", "cloud", "cloud_name", "instance", "instance_name",
            "name", "config", "variables", "categories",
            "description", "is_active",
            *JenkinsSyncSerializerMixin.sync_fields,
            "last_results",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = [
            *JenkinsSyncSerializerMixin.sync_read_only_fields,
            "last_results",
        ]

    def validate_variables(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("变量应为对象 {key: value}")
        return value

    def validate_categories(self, value):
        if not isinstance(value, list):
            raise serializers.ValidationError("适用类型应为列表")
        valid = {key for key, _ in BuildRuntime.CATEGORY_CHOICES}
        invalid = sorted(set(value) - valid)
        if invalid:
            raise serializers.ValidationError(
                f"不支持的构建环境类型：{', '.join(invalid)}")
        return value

    def validate_config(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("模板配置应为对象")
        containers = value.get("containers") or []
        if not isinstance(containers, list):
            raise serializers.ValidationError("容器配置应为列表")
        for item in containers:
            if not isinstance(item, dict) \
                    or not str(item.get("name") or "").strip() \
                    or not str(item.get("image") or "").strip():
                raise serializers.ValidationError("容器需填写名称和镜像")
            env_vars = item.get("env_vars") or []
            if not isinstance(env_vars, list) \
                    or any(not isinstance(e, dict) for e in env_vars):
                raise serializers.ValidationError("容器环境变量应为对象列表")
        volumes = value.get("volumes") or []
        if not isinstance(volumes, list) \
                or any(not isinstance(v, dict) for v in volumes):
            raise serializers.ValidationError("卷配置应为对象列表")
        secrets = value.get("image_pull_secrets") or []
        if not isinstance(secrets, list):
            raise serializers.ValidationError("镜像拉取密钥应为列表")
        return value


class JenkinsAgentSerializer(JenkinsSyncSerializerMixin):
    mode_label = serializers.CharField(source="get_mode_display",
                                       read_only=True)

    class Meta:
        model = JenkinsAgent
        fields = [
            "id", "instance", "instance_name", "name", "remote_fs",
            "num_executors", "labels", "mode", "mode_label", "description",
            "is_active",
            *JenkinsSyncSerializerMixin.sync_fields,
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = JenkinsSyncSerializerMixin.sync_read_only_fields


class JenkinsJobTemplateSerializer(JenkinsSyncSerializerMixin):
    class Meta:
        model = JenkinsJobTemplate
        fields = [
            "id", "instance", "instance_name", "name",
            "variables", "trigger_variables", "config_xml", "description",
            "is_active",
            *JenkinsSyncSerializerMixin.sync_fields,
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = JenkinsSyncSerializerMixin.sync_read_only_fields

    def validate_trigger_variables(self, value):
        import re

        if not isinstance(value, list):
            raise serializers.ValidationError(
                "触发参数应为定义列表 [{name, label, default, required, "
                "description}]")
        names = []
        for item in value:
            if not isinstance(item, dict):
                raise serializers.ValidationError("触发参数定义应为对象")
            name = str(item.get("name") or "").strip()
            if not name:
                raise serializers.ValidationError("触发参数名不能为空")
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                raise serializers.ValidationError(
                    f"触发参数名「{name}」不合法：字母或下划线开头，"
                    "仅含字母、数字、下划线")
            names.append(name)
            item["name"] = name
            item["label"] = str(item.get("label") or "")
            item["default"] = str(item.get("default") or "")
            item["required"] = bool(item.get("required"))
            item["description"] = str(item.get("description") or "")
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise serializers.ValidationError(
                "触发参数名不能重复：" + ", ".join(dupes))
        return value

    def validate_variables(self, value):
        import re

        if not isinstance(value, list):
            raise serializers.ValidationError(
                "变量应为定义列表 [{name, label, default, required}]")
        names = []
        for item in value:
            if not isinstance(item, dict):
                raise serializers.ValidationError("变量定义应为对象")
            name = str(item.get("name") or "").strip()
            if not name:
                raise serializers.ValidationError("变量名不能为空")
            if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name):
                raise serializers.ValidationError(
                    f"变量名「{name}」不合法：字母或下划线开头，"
                    "仅含字母、数字、下划线")
            names.append(name)
            item["name"] = name
            item["label"] = str(item.get("label") or "")
            item["default"] = str(item.get("default") or "")
            item["required"] = bool(item.get("required"))
        dupes = sorted({n for n in names if names.count(n) > 1})
        if dupes:
            raise serializers.ValidationError(
                "变量名不能重复：" + ", ".join(dupes))
        return value

    def validate(self, attrs):
        import re

        xml = attrs.get("config_xml")
        if xml is None and self.instance is not None:
            xml = self.instance.config_xml
        variables = attrs.get("variables")
        if variables is None and self.instance is not None:
            variables = self.instance.variables
        if xml and variables is not None:
            used = set(re.findall(
                r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", xml))
            declared = {v["name"] for v in variables}
            undeclared = sorted(used - declared)
            if undeclared:
                raise serializers.ValidationError(
                    {"variables": "config.xml 中引用了未声明的变量："
                     + ", ".join(undeclared)})
        return attrs

    def validate_config_xml(self, value):
        import xml.etree.ElementTree as ET

        try:
            ET.fromstring(value)
        except ET.ParseError as e:
            raise serializers.ValidationError(
                f"config.xml 不是合法 XML：{e}") from e
        return value


class BuildNodeSerializer(serializers.ModelSerializer):
    region_name = serializers.CharField(
        source="region.name", read_only=True, default=None
    )
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )
    labels = serializers.ListField(
        child=serializers.CharField(max_length=64), required=False
    )

    class Meta:
        model = BuildNode
        fields = [
            "id", "name", "region", "region_name", "host", "ssh_port",
            "auth_type", "ssh_user", "credential", "labels",
            "max_concurrent", "description", "is_active",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]


class BuildRuntimeSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = BuildRuntime
        fields = [
            "id", "name", "category", "version", "image",
            "cache_host_path", "cache_mount_path", "description",
            "is_default", "is_active",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]


class BuildBaseImageSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = BuildBaseImage
        fields = [
            "id", "name", "category", "image", "description", "is_active",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]


def normalize_deploy_hosts(value):
    """校验并规范化部署机器列表为 [{"resource", "value", "label"}]。

    发布计划与单次发布记录共用；非法输入抛 ValidationError。
    """
    if not isinstance(value, list):
        raise serializers.ValidationError("部署机器应为数组")
    hosts = []
    for item in value:
        if not isinstance(item, dict) or not str(
                item.get("value") or "").strip():
            raise serializers.ValidationError(
                '部署机器元素应为 {"resource", "value", "label"} 对象')
        hosts.append({
            "resource": str(item.get("resource") or ""),
            "value": str(item["value"]),
            "label": str(item.get("label") or ""),
        })
    return hosts


class ReleasePlanSerializer(serializers.ModelSerializer):
    app_name = serializers.CharField(source="app.name", read_only=True)
    project = serializers.CharField(source="app.project", read_only=True)
    system = serializers.CharField(source="app.system", read_only=True)
    pipeline_name = serializers.CharField(
        source="pipeline.name", read_only=True, default=None
    )
    status_label = serializers.CharField(source="get_status_display",
                                         read_only=True)
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )
    latest_record = serializers.SerializerMethodField()

    class Meta:
        model = ReleasePlan
        fields = [
            "id", "name", "app", "app_name", "project", "system",
            "origin", "env", "tag_branch", "pipeline", "pipeline_name",
            "variables", "deploy_hosts",
            "description", "status", "status_label", "latest_record",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]
        extra_kwargs = {"name": {"required": False, "allow_blank": True}}

    def get_latest_record(self, obj):
        record = obj.records.first()
        if record is None:
            return None
        return {
            "id": record.id,
            "action": record.action,
            "status": record.status,
            "build_url": record.jenkins_build_url,
            "build_number": record.jenkins_build_number,
        }

    def validate_variables(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("触发参数取值应为对象 {NAME: value}")
        return value

    def validate_deploy_hosts(self, value):
        return normalize_deploy_hosts(value)


class ProvisionRecordSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source="get_status_display")

    class Meta:
        model = ProvisionRecord
        fields = ("id", "action", "operator", "started_at", "finished_at",
                  "status", "status_label", "version", "message", "build_id")


class ProvisionRecordDetailSerializer(ProvisionRecordSerializer):
    result = serializers.SerializerMethodField()

    def get_result(self, obj):
        return obj.result or None

    class Meta(ProvisionRecordSerializer.Meta):
        fields = ProvisionRecordSerializer.Meta.fields + ("result", "build_log")


class ReleaseRecordSerializer(serializers.ModelSerializer):
    plan_name = serializers.CharField(source="plan.name", read_only=True)
    project = serializers.CharField(source="plan.app.project", read_only=True)
    system = serializers.CharField(source="plan.app.system", read_only=True)
    origin = serializers.CharField(source="plan.origin", read_only=True)
    env = serializers.CharField(source="plan.env", read_only=True)
    status_label = serializers.CharField(source="get_status_display",
                                         read_only=True)
    action_label = serializers.CharField(source="get_action_display",
                                         read_only=True)
    triggered_by_name = serializers.CharField(
        source="triggered_by.username", read_only=True, default=None
    )
    duration = serializers.SerializerMethodField()

    class Meta:
        model = ReleaseRecord
        fields = [
            "id", "plan", "plan_name", "project", "system", "origin", "env",
            "action", "action_label",
            "tag_branch", "deploy_hosts", "status", "status_label",
            "jenkins_queue_url", "jenkins_build_url", "jenkins_build_number",
            "log_complete", "log_unavailable",
            "params", "message", "triggered_by", "triggered_by_name",
            "triggered_at", "finished_at", "duration",
        ]
        read_only_fields = ["triggered_by"]

    def get_duration(self, obj):
        """耗时秒数（finished_at - triggered_at），缺任一时间返回 None。"""
        if obj.triggered_at and obj.finished_at:
            return int((obj.finished_at - obj.triggered_at).total_seconds())
        return None


class ObjectStorageSerializer(serializers.ModelSerializer):
    """deploy-context 用：下发给发布程序的存储配置（含 secret_key）。"""

    class Meta:
        model = ObjectStorage
        fields = [
            "name", "storage_type", "endpoint", "release_endpoint",
            "access_key", "secret_key", "bucket", "secure",
        ]


class ObjectStorageManageSerializer(serializers.ModelSerializer):
    """管理接口用：secret_key 只写不回显。"""

    secret_key = serializers.CharField(max_length=255, write_only=True)

    class Meta:
        model = ObjectStorage
        fields = [
            "id", "name", "storage_type", "endpoint", "release_endpoint",
            "access_key", "secret_key", "bucket", "origin", "env",
            "secure", "is_active", "description", "created_at",
            "updated_at",
        ]
