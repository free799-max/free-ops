from rest_framework import serializers

from .models import (
    AppConfig,
    AppDeployConfig,
    AppEnvVar,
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
    Pipeline,
    PipelineTemplate,
)


class PipelineSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = Pipeline
        fields = [
            "id", "name", "description", "graph", "variables", "is_active",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]

    def validate_variables(self, value):
        from .services import validate_variables

        errors = validate_variables(value)
        if errors:
            raise serializers.ValidationError(errors)
        return value


class PipelineTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = PipelineTemplate
        fields = [
            "id", "name", "category", "description", "graph",
            "is_builtin", "created_at", "updated_at",
        ]
        read_only_fields = ["is_builtin"]


class AppConfigSerializer(serializers.ModelSerializer):
    template_name = serializers.CharField(
        source="template.name", read_only=True, default=None
    )
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )

    class Meta:
        model = AppConfig
        fields = [
            "id", "name", "project", "system", "git_url", "release_type",
            "dev_language", "dev_stage", "gray_type", "is_offline",
            "build_region", "build_version", "template", "template_name",
            "description", "created_by", "created_by_name",
            "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]

    def validate_git_url(self, value):
        if not value.startswith(("http://", "https://")) \
                or not value.endswith(".git"):
            raise serializers.ValidationError(
                "Git 仓库地址应以 http(s):// 开头并以 .git 结尾")
        return value


class AppDeployConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = AppDeployConfig
        fields = [
            "id", "app", "origin", "env", "deploy_targets", "build_command",
            "packet_path", "release_path", "restart_command", "image_registry",
            "base_image", "mirror_name",
            "entrypoint", "kube_cluster", "kube_namespace", "replicas",
            "ports", "container", "deployment", "service_yaml", "ingress",
            "build_script", "dockerfile", "created_at", "updated_at",
        ]


class GitConfigSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(
        source="created_by.username", read_only=True, default=None
    )
    callback_url = serializers.SerializerMethodField()
    webhook_events = serializers.ListField(
        child=serializers.CharField(max_length=64), required=False
    )

    class Meta:
        model = GitConfig
        fields = [
            "id", "name", "provider", "base_url", "auth_type", "username",
            "credential", "description", "is_default", "is_active",
            "webhook_enabled", "webhook_secret", "webhook_events",
            "callback_url", "created_by", "created_by_name",
            "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]

    def get_callback_url(self, obj):
        if not obj.pk:
            return None
        request = self.context.get("request")
        path = f"/api/cicd/git-configs/{obj.pk}/callback/"
        return request.build_absolute_uri(path) if request else path

    def validate(self, attrs):
        auth_type = attrs.get(
            "auth_type", self.instance.auth_type if self.instance else "token")
        username = attrs.get(
            "username", self.instance.username if self.instance else "")
        if auth_type == "password" and not username:
            raise serializers.ValidationError("用户名密码方式需填写用户名")
        return attrs


class CmdbResourceMappingSerializer(serializers.ModelSerializer):
    key_label = serializers.CharField(source="get_key_display", read_only=True)
    model_code = serializers.SerializerMethodField()
    model_name = serializers.SerializerMethodField()
    value_field_code = serializers.SerializerMethodField()
    value_field_name = serializers.SerializerMethodField()

    class Meta:
        model = CmdbResourceMapping
        fields = [
            "id", "key", "key_label", "model", "model_code", "model_name",
            "value_field", "value_field_code", "value_field_name",
            "created_at", "updated_at",
        ]
        read_only_fields = ["key"]

    def get_model_code(self, obj):
        return obj.model.code if obj.model else None

    def get_model_name(self, obj):
        return obj.model.name if obj.model else None

    def get_value_field_code(self, obj):
        return obj.value_field.code if obj.value_field else None

    def get_value_field_name(self, obj):
        return obj.value_field.name if obj.value_field else None

    def validate(self, attrs):
        model = attrs.get("model", self.instance.model if self.instance
                          else None)
        value_field = attrs.get(
            "value_field",
            self.instance.value_field if self.instance else None)
        if value_field is not None:
            if model is None:
                raise serializers.ValidationError(
                    "设置标识字段前需先选择 CMDB 模型")
            if value_field.model_id != model.id:
                raise serializers.ValidationError(
                    "标识字段不属于所选 CMDB 模型")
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

    class Meta:
        model = BuildRegion
        fields = [
            "id", "name", "code", "description", "is_active",
            "created_by", "created_by_name", "created_at", "updated_at",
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

    class Meta:
        model = JenkinsCloud
        fields = [
            "id", "instance", "instance_name", "name", "server_url",
            "namespace", "jenkins_url", "credentials_id", "credential_type",
            "credential_content", "container_cap", "skip_tls_verify",
            "pod_retention", "websocket", "direct_connection",
            "description", "is_active",
            *JenkinsSyncSerializerMixin.sync_fields,
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = JenkinsSyncSerializerMixin.sync_read_only_fields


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
            "id", "instance", "instance_name", "name", "job_name",
            "variables", "config_xml", "description", "is_active",
            *JenkinsSyncSerializerMixin.sync_fields,
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = JenkinsSyncSerializerMixin.sync_read_only_fields

    def validate_variables(self, value):
        if not isinstance(value, dict):
            raise serializers.ValidationError("变量应为对象 {key: value}")
        return value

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
