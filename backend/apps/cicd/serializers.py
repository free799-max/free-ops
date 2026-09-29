from rest_framework import serializers

from .models import (
    AppConfig,
    AppDeployConfig,
    AppEnvVar,
    BuildNode,
    BuildRegion,
    BuildRuntime,
    JenkinsInstance,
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
            "id", "app", "origin", "env", "build_command", "packet_path",
            "release_path", "restart_command", "base_image", "mirror_name",
            "entrypoint", "kube_cluster", "kube_namespace", "replicas",
            "ports", "container", "deployment", "service_yaml", "ingress",
            "build_script", "dockerfile", "created_at", "updated_at",
        ]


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
            "id", "name", "category", "version", "image", "description",
            "is_default", "is_active",
            "created_by", "created_by_name", "created_at", "updated_at",
        ]
        read_only_fields = ["created_by"]
