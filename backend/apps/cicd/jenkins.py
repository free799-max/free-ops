"""Jenkins Remote Access API 客户端与配置同步。

同步方式（针对 Jenkins 2.475+ 实测调整）：
- Cloud（Kubernetes 插件）：新版 Jenkins 全局 /config.xml 已不可用（会路由到
  主视图），改用 /scriptText Groovy 脚本就地更新 jenkins.clouds（保留已有 Pod 模板）
- Pod 模板：/scriptText Groovy upsert（结构化公共配置 + 构建环境变量渲染，
  payload 以 base64 内嵌避免引号/编码问题）
- 节点（JNLP inbound agent）：/computer/doCreateItem 只接受表单、节点也没有
  config.xml 接口，同样用 /scriptText Groovy（removeNode + addNode）
- Job：名称中的 / 映射为目录层级（cloudbees-folder 插件，缺失目录自动创建），
  渲染 config.xml 模板后 /createItem（新建）或 /job/<name>/config.xml
  （更新；注意更新走 XSLT 转换，XML 声明需归一化为 1.0）

POST 请求需要 CSRF crumb（/crumbIssuer/api/json），未启用 crumbIssuer 时自动降级。
"""
import base64
import json
import re
from urllib.parse import quote

import requests


class JenkinsError(Exception):
    """Jenkins 调用失败（网络异常或 HTTP 错误），message 可直接展示。"""


def _groovy_str(value) -> str:
    """转义为 Groovy 单引号字符串字面量。"""
    return "'" + str(value or "").replace("\\", "\\\\").replace("'", "\\'") + "'"


# config_xml 中的 {{ var }} 占位符（允许花括号内空白）
_VARIABLE_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def normalize_variable_defs(variables) -> list:
    """变量定义归一化为 [{name, label, default, required}]，丢弃无名项。"""
    defs = []
    for item in variables or []:
        name = str(item.get("name") or "").strip()
        if not name:
            continue
        defs.append({
            "name": name,
            "label": str(item.get("label") or ""),
            "default": str(item.get("default") or ""),
            "required": bool(item.get("required")),
        })
    return defs


def render_job_xml(template, values=None) -> str:
    """渲染 job config.xml 模板并归一化 XML 声明为 1.0。

    模板只维护变量定义（名称/说明/默认值/必填），取值在创建 Jenkins job
    时才确定：默认值打底，values（创建时由应用配置传入）覆盖。校验：
    config_xml 中的 {{var}} 必须已声明、必填变量必须有值、渲染后不得
    残留 {{...}}。XML 1.1 声明需改写为 1.0——更新接口（/job/<name>/
    config.xml）会先做一次 XSLT 转换，JDK 的转换器不接受 1.1。
    """
    defs = normalize_variable_defs(template.variables)
    merged = {d["name"]: d["default"] for d in defs}
    merged.update({str(k): str(v) for k, v in (values or {}).items()})

    used = set(_VARIABLE_RE.findall(template.config_xml))
    undeclared = sorted(used - set(merged))
    if undeclared:
        raise JenkinsError(
            "config.xml 中存在未声明的变量：" + ", ".join(undeclared))
    missing = sorted(d["name"] for d in defs
                     if d["required"] and not merged[d["name"]].strip())
    if missing:
        raise JenkinsError("必填变量未提供取值：" + ", ".join(missing))

    xml = _VARIABLE_RE.sub(lambda m: merged[m.group(1)], template.config_xml)
    leftover = sorted(set(_VARIABLE_RE.findall(xml)))
    if leftover:
        raise JenkinsError(
            "变量取值中不允许包含占位符：" + ", ".join(leftover))
    return re.sub(r"^(<\?xml[^?]*version=['\"])1\.1(['\"])",
                  r"\g<1>1.0\g<2>", xml)


def _credential_script(cloud) -> tuple:
    """凭证类型非空时，生成在 Jenkins 创建/更新凭证的 Groovy 片段。

    返回 (groovy 片段, 生效的 credentialsId)。凭证 ID 按 Cloud 名派生，
    幂等更新；内容由 base64 内嵌避免引号/编码问题。
    """
    if not cloud.credential_type or not cloud.credential_content.strip():
        return "", cloud.credentials_id
    if cloud.pk:
        cred_id = f"freeops-k8s-{cloud.pk}"
    else:
        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", cloud.name).strip("-")
        cred_id = "freeops-k8s-" + (slug or "cloud")
    content_b64 = base64.b64encode(
        cloud.credential_content.encode("utf-8")).decode("ascii")
    if cloud.credential_type == "token":
        create = (
            "import org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl\n"
            "import hudson.util.Secret\n"
            f"def newCred = new StringCredentialsImpl(CredentialsScope.GLOBAL, {_groovy_str(cred_id)}, "
            "'managed by free-ops', "
            f"Secret.fromString(new String(Base64.getDecoder().decode({_groovy_str(content_b64)}), 'UTF-8')))\n"
        )
    else:
        create = (
            "import org.jenkinsci.plugins.plaincredentials.impl.FileCredentialsImpl\n"
            "import com.cloudbees.plugins.credentials.SecretBytes\n"
            f"def newCred = new FileCredentialsImpl(CredentialsScope.GLOBAL, {_groovy_str(cred_id)}, "
            "'managed by free-ops', 'kubeconfig', "
            f"SecretBytes.fromBytes(Base64.getDecoder().decode({_groovy_str(content_b64)})))\n"
        )
    return (
        "import com.cloudbees.plugins.credentials.CredentialsScope\n"
        "import com.cloudbees.plugins.credentials.SystemCredentialsProvider\n"
        "import com.cloudbees.plugins.credentials.domains.Domain\n"
        + create
        + "def credStore = SystemCredentialsProvider.getInstance().getStore()\n"
        f"def existingCred = credStore.getCredentials(Domain.global()).find {{ it.id == {_groovy_str(cred_id)} }}\n"
        "if (existingCred != null) {\n"
        "  credStore.updateCredentials(Domain.global(), existingCred, newCred)\n"
        "} else {\n"
        "  credStore.addCredentials(Domain.global(), newCred)\n"
        "}\n"
    ), cred_id


def build_cloud_script(cloud) -> str:
    """生成同步 KubernetesCloud 的 Groovy 脚本（幂等，就地更新）。

    只更新 Cloud 自身字段，不触碰 templates —— Pod 模板由
    build_pod_template_script 独立 upsert，避免 Cloud 重建时把它们清掉。
    """
    cred_script, credentials_id = _credential_script(cloud)
    retention = cloud.pod_retention if cloud.pod_retention in (
        "Always", "Never", "OnFailure") else "Default"
    return (
        "import jenkins.model.Jenkins\n"
        "import org.csanchez.jenkins.plugins.kubernetes.KubernetesCloud\n"
        + cred_script
        + "def j = Jenkins.get()\n"
        f"def cloud = j.clouds.getByName({_groovy_str(cloud.name)})\n"
        "if (cloud != null && !(cloud instanceof KubernetesCloud)) {\n"
        "  throw new IllegalArgumentException('cloud exists and is not KubernetesCloud')\n"
        "}\n"
        "def existed = cloud != null\n"
        "if (cloud == null) {\n"
        f"  cloud = new KubernetesCloud({_groovy_str(cloud.name)})\n"
        "  j.clouds.add(cloud)\n"
        "}\n"
        f"cloud.serverUrl = {_groovy_str(cloud.server_url)}\n"
        f"cloud.skipTlsVerify = {str(bool(cloud.skip_tls_verify)).lower()}\n"
        f"cloud.namespace = {_groovy_str(cloud.namespace)}\n"
        f"cloud.jenkinsUrl = {_groovy_str(cloud.jenkins_url)}\n"
        f"cloud.credentialsId = {_groovy_str(credentials_id)}\n"
        f"cloud.containerCap = {int(cloud.container_cap)}\n"
        f"cloud.webSocket = {str(bool(cloud.websocket)).lower()}\n"
        f"cloud.directConnection = {str(bool(cloud.direct_connection)).lower()}\n"
        "cloud.podRetention = new org.csanchez.jenkins.plugins.kubernetes"
        f".pod.retention.{retention}()\n"
        "cloud.retentionTimeout = 5\n"
        "cloud.connectTimeout = 5\n"
        "cloud.readTimeout = 15\n"
        "j.save()\n"
        "existed ? 'updated' : 'created'\n"
    )


def _substitute(value, variables):
    """递归替换字符串中的 {{ key }} 占位符。"""
    if isinstance(value, str):
        for key, val in variables.items():
            value = value.replace("{{ " + str(key) + " }}", str(val))
            value = value.replace("{{" + str(key) + "}}", str(val))
        return value
    if isinstance(value, list):
        return [_substitute(item, variables) for item in value]
    if isinstance(value, dict):
        return {key: _substitute(item, variables) for key, item in value.items()}
    return value


def render_pod_template(pod_template, runtime) -> dict:
    """用构建环境变量渲染结构化配置，返回 upsert Pod 模板的 payload。

    变量合并顺序：模板 variables（自定义常量）< 构建环境变量。
    渲染后丢弃 hostPath 为空的卷（无缓存的构建环境自动不挂缓存卷），
    空字符串的可选字段不下发（Groovy 端按 null 跳过）。
    """
    region = pod_template.cloud.build_region
    variables = dict(pod_template.variables or {})
    variables.update({
        "runtime_code": runtime.name,
        "version": runtime.version,
        "category": runtime.category,
        "image": runtime.image,
        "cache_host_path": runtime.cache_host_path,
        "cache_mount_path": runtime.cache_mount_path,
        "region_code": region.code if region else "",
        "region_name": region.name if region else "",
    })
    config = _substitute(pod_template.config or {}, variables)

    payload = {"name": runtime.name}

    def put(key, value):
        if value is not None and str(value) != "":
            payload[key] = str(value)

    put("namespace", config.get("namespace"))
    put("label", config.get("labels"))
    put("usage", config.get("usage"))
    put("retention", config.get("retention"))
    put("serviceAccount", config.get("service_account"))
    put("schedulerName", config.get("scheduler_name"))
    put("nodeSelector", config.get("node_selector"))
    put("inheritFrom", config.get("inherit_from"))
    put("runAsUser", config.get("run_as_user"))
    put("runAsGroup", config.get("run_as_group"))
    for cfg_key, payload_key in (("idle_minutes", "idleMinutes"),
                                 ("instance_cap", "instanceCap"),
                                 ("connect_timeout", "slaveConnectTimeout")):
        value = config.get(cfg_key)
        if value:
            payload[payload_key] = int(value)

    workspace = str(config.get("workspace_host_path") or "").strip()
    if workspace:
        payload["workspaceVolume"] = {"hostPath": workspace}

    secrets = [str(s).strip() for s in config.get("image_pull_secrets") or []]
    secrets = [s for s in secrets if s]
    if secrets:
        payload["imagePullSecrets"] = secrets

    containers = []
    for item in config.get("containers") or []:
        name = str(item.get("name") or "").strip()
        image = str(item.get("image") or "").strip()
        if not name or not image:
            continue
        container = {"name": name, "image": image}
        if item.get("always_pull_image") is not None:
            container["alwaysPullImage"] = bool(item["always_pull_image"])
        for cfg_key, payload_key in (("working_dir", "workingDir"),
                                     ("command", "command"),
                                     ("args", "args")):
            value = str(item.get(cfg_key) or "").strip()
            if value:
                container[payload_key] = value
        env_vars = []
        for ev in item.get("env_vars") or []:
            ev_name = str(ev.get("name") or "").strip()
            if not ev_name:
                continue
            entry = {"name": ev_name}
            secret_name = str(ev.get("secret_name") or "").strip()
            secret_key = str(ev.get("secret_key") or "").strip()
            if secret_name and secret_key:
                entry["secret_name"] = secret_name
                entry["secret_key"] = secret_key
            else:
                entry["value"] = str(ev.get("value") or "")
            env_vars.append(entry)
        if env_vars:
            container["envVars"] = env_vars
        containers.append(container)
    if containers:
        payload["containers"] = containers

    volumes = []
    for item in config.get("volumes") or []:
        host_path = str(item.get("host_path") or "").strip()
        mount_path = str(item.get("mount_path") or "").strip()
        if not host_path or not mount_path:
            continue
        volumes.append({"hostPath": host_path, "mountPath": mount_path,
                        "readOnly": bool(item.get("read_only"))})
    if volumes:
        payload["volumes"] = volumes

    raw_yaml = str(config.get("raw_yaml") or "").strip()
    if raw_yaml:
        payload["rawYaml"] = raw_yaml
        payload["showRawYaml"] = True

    return payload


# upsert Pod 模板的 Groovy 脚本（占位符 __CLOUD__ / __PAYLOAD__ 由
# build_pod_template_script 替换；payload 为 base64 编码的 JSON）。
_POD_TEMPLATE_GROOVY = """
import groovy.json.JsonSlurperClassic
import hudson.model.Node
import jenkins.model.Jenkins
import org.csanchez.jenkins.plugins.kubernetes.ContainerTemplate
import org.csanchez.jenkins.plugins.kubernetes.KubernetesCloud
import org.csanchez.jenkins.plugins.kubernetes.PodImagePullSecret
import org.csanchez.jenkins.plugins.kubernetes.PodTemplate
import org.csanchez.jenkins.plugins.kubernetes.model.KeyValueEnvVar
import org.csanchez.jenkins.plugins.kubernetes.model.SecretEnvVar
import org.csanchez.jenkins.plugins.kubernetes.pod.retention.Always
import org.csanchez.jenkins.plugins.kubernetes.pod.retention.Never
import org.csanchez.jenkins.plugins.kubernetes.pod.retention.OnFailure
import org.csanchez.jenkins.plugins.kubernetes.volumes.HostPathVolume
import org.csanchez.jenkins.plugins.kubernetes.volumes.workspace.HostPathWorkspaceVolume

def payload = new JsonSlurperClassic().parseText(
    new String(Base64.getDecoder().decode('__PAYLOAD__'), 'UTF-8'))
def instance = Jenkins.get()
def cloud = instance.clouds.getByName(__CLOUD__)
if (cloud == null) {
    throw new IllegalArgumentException("cloud not found")
}
if (!(cloud instanceof KubernetesCloud)) {
    throw new IllegalArgumentException("cloud is not KubernetesCloud")
}

def templateName = payload.name
if (!templateName) {
    throw new IllegalArgumentException("template name is required")
}

def matchedTemplates = cloud.getTemplates().findAll { it.getName() == templateName }
matchedTemplates.each { cloud.removeTemplate(it) }
def replacedExisting = !matchedTemplates.isEmpty()
def oldTemplate = matchedTemplates ? matchedTemplates[0] : null
if (oldTemplate != null && payload.id == null && oldTemplate.metaClass.respondsTo(oldTemplate, 'getId')) {
    payload.id = oldTemplate.getId()
}

def normalizeUsage = { value ->
    if (value == null) {
        return null
    }
    def usageValue = String.valueOf(value).trim()
    if (usageValue == '只允许运行绑定到这台机器的Job') {
        return 'EXCLUSIVE'
    }
    if (usageValue == '尽可能使用这个节点') {
        return 'NORMAL'
    }
    return usageValue
}

def buildWorkspaceVolume = { item ->
    if (item == null) {
        return null
    }
    if (!item.hostPath) {
        throw new IllegalArgumentException("workspaceVolume.hostPath is required")
    }
    try {
        return new HostPathWorkspaceVolume(String.valueOf(item.hostPath))
    } catch (Exception ignored) {
        def workspaceVolume = HostPathWorkspaceVolume.getDeclaredConstructor().newInstance()
        if (workspaceVolume.metaClass.respondsTo(workspaceVolume, 'setHostPath', String)) {
            workspaceVolume.setHostPath(String.valueOf(item.hostPath))
        }
        return workspaceVolume
    }
}

def template = new PodTemplate()
template.setName(templateName)
if (template.metaClass.respondsTo(template, 'setId', String)) template.setId(payload.id != null ? String.valueOf(payload.id) : templateName)
if (payload.label != null) template.setLabel(payload.label)
if (payload.labels != null) template.setLabel(payload.labels.join(' '))
if (payload.namespace != null) template.setNamespace(payload.namespace)
if (payload.inheritFrom != null) template.setInheritFrom(payload.inheritFrom)
if (payload.instanceCap != null) template.setInstanceCap(Integer.parseInt(String.valueOf(payload.instanceCap)))
if (payload.idleMinutes != null) template.setIdleMinutes(Integer.parseInt(String.valueOf(payload.idleMinutes)))
if (payload.slaveConnectTimeout != null && template.metaClass.respondsTo(template, 'setSlaveConnectTimeout', Integer.TYPE)) template.setSlaveConnectTimeout(Integer.parseInt(String.valueOf(payload.slaveConnectTimeout)))
if (payload.nodeUsageMode != null) template.setNodeUsageMode(Node.Mode.valueOf(normalizeUsage(payload.nodeUsageMode)))
if (payload.usage != null) template.setNodeUsageMode(Node.Mode.valueOf(normalizeUsage(payload.usage)))
if (payload.serviceAccount != null) template.setServiceAccount(payload.serviceAccount)
if (payload.schedulerName != null) template.setSchedulerName(payload.schedulerName)
if (payload.nodeSelector != null) template.setNodeSelector(payload.nodeSelector)
if (payload.workingDir != null) template.setWorkingDir(payload.workingDir)
if (payload.yaml != null) template.setYaml(payload.yaml)
if (payload.rawYaml != null) template.setYaml(payload.rawYaml)
if (payload.showRawYaml != null) template.setShowRawYaml(Boolean.valueOf(String.valueOf(payload.showRawYaml)))
if (payload.rawYaml != null && payload.showRawYaml == null) template.setShowRawYaml(true)
if (payload.runAsUser != null) template.setRunAsUser(String.valueOf(payload.runAsUser))
if (payload.runAsGroup != null) template.setRunAsGroup(String.valueOf(payload.runAsGroup))
if (payload.workspaceVolume != null) template.setWorkspaceVolume(buildWorkspaceVolume(payload.workspaceVolume))
if (payload.retention != null) {
    def retentionValue = String.valueOf(payload.retention).trim()
    if (retentionValue == 'OnFailure') {
        template.setPodRetention(new OnFailure())
    } else if (retentionValue == 'Always') {
        template.setPodRetention(new Always())
    } else if (retentionValue == 'Never') {
        template.setPodRetention(new Never())
    }
}

if (payload.containers != null) {
    def containers = payload.containers.collect { item ->
        def container = new ContainerTemplate(
            String.valueOf(item.name),
            String.valueOf(item.image),
        )
        if (item.alwaysPullImage != null) container.setAlwaysPullImage(Boolean.valueOf(String.valueOf(item.alwaysPullImage)))
        if (item.workingDir != null) container.setWorkingDir(String.valueOf(item.workingDir))
        if (item.command != null && container.metaClass.respondsTo(container, 'setCommand', String)) container.setCommand(String.valueOf(item.command))
        if (item.args != null && container.metaClass.respondsTo(container, 'setArgs', String)) container.setArgs(String.valueOf(item.args))
        if (item.envVars != null) {
            def envVars = item.envVars.collect { ev ->
                if (ev.secret_name != null && ev.secret_key != null) {
                    return new SecretEnvVar(String.valueOf(ev.name), String.valueOf(ev.secret_name), String.valueOf(ev.secret_key), Boolean.FALSE)
                }
                return new KeyValueEnvVar(String.valueOf(ev.name), String.valueOf(ev.value ?: ''))
            }
            container.setEnvVars(envVars)
        }
        return container
    }
    template.setContainers(containers)
}

if (payload.volumes != null) {
    def volumes = payload.volumes.collect { item ->
        new HostPathVolume(
            String.valueOf(item.hostPath),
            String.valueOf(item.mountPath),
            Boolean.valueOf(String.valueOf(item.readOnly ?: false))
        )
    }
    template.setVolumes(volumes)
}

if (payload.imagePullSecrets != null) {
    def imagePullSecrets = payload.imagePullSecrets.collect { item ->
        new PodImagePullSecret(String.valueOf(item))
    }
    template.setImagePullSecrets(imagePullSecrets)
}

cloud.addTemplate(template)
instance.save()
replacedExisting ? 'updated' : 'created'
"""


def build_pod_template_script(cloud_name, payload) -> str:
    """生成 upsert Pod 模板的 Groovy 脚本（幂等：同名先删后建）。"""
    encoded = base64.b64encode(
        json.dumps(payload, ensure_ascii=False).encode("utf-8")).decode()
    return _POD_TEMPLATE_GROOVY.replace(
        "__CLOUD__", _groovy_str(cloud_name)).replace("__PAYLOAD__", encoded)


def build_node_script(agent) -> str:
    """生成同步 JNLP agent 节点的 Groovy 脚本（幂等：同名先删后建）。"""
    return (
        "import jenkins.model.Jenkins\n"
        "import hudson.model.Node\n"
        "import hudson.slaves.DumbSlave\n"
        "import hudson.slaves.JNLPLauncher\n"
        "import hudson.slaves.RetentionStrategy\n"
        "def j = Jenkins.get()\n"
        f"def old = j.getNode({_groovy_str(agent.name)})\n"
        "def existed = old != null\n"
        "if (existed) { j.removeNode(old) }\n"
        f"def node = new DumbSlave({_groovy_str(agent.name)},"
        f" {_groovy_str(agent.description)},"
        f" {_groovy_str(agent.remote_fs)},"
        f" '{int(agent.num_executors)}',"
        f" Node.Mode.valueOf({_groovy_str(agent.mode)}),"
        f" {_groovy_str(agent.labels)},"
        " new JNLPLauncher(), new RetentionStrategy.Always(), [])\n"
        "j.addNode(node)\n"
        "j.save()\n"
        "existed ? 'updated' : 'created'\n"
    )


# 目录（Folder）的 config.xml，用于自动创建 Job 名中的目录层级
_FOLDER_XML = (
    "<?xml version='1.0' encoding='UTF-8'?>\n"
    '<com.cloudbees.hudson.plugins.folder.Folder plugin="cloudbees-folder">\n'
    "  <properties/>\n"
    '  <icon class="com.cloudbees.hudson.plugins.folder.icons.StockFolderIcon"/>\n'
    "</com.cloudbees.hudson.plugins.folder.Folder>"
)


class JenkinsClient:
    def __init__(self, instance, timeout=15):
        self.base_url = instance.base_url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        if instance.username:
            from apps.secret.services import resolve_value

            try:
                token = resolve_value(
                    instance.api_token,
                    source=f"cicd:jenkins:{instance.id}")
            except ValueError as e:
                raise JenkinsError(str(e)) from None
            self.session.auth = (instance.username, token)
        self._crumb = None

    # ---------- 基础 ----------

    def _headers(self):
        if self._crumb is None:
            try:
                r = self.session.get(
                    f"{self.base_url}/crumbIssuer/api/json",
                    timeout=self.timeout,
                )
                if r.status_code == 200:
                    data = r.json()
                    self._crumb = {data["crumbRequestField"]: data["crumb"]}
                else:
                    self._crumb = {}
            except requests.RequestException:
                self._crumb = {}
        return dict(self._crumb)

    @staticmethod
    def _error_detail(text):
        """从 HTML 错误页中提取可读文本（Groovy 堆栈嵌在 HTML 里）。"""
        text = re.sub(r"<script[\s\S]*?</script>", " ", text)
        text = re.sub(r"<style[\s\S]*?</style>", " ", text)
        text = re.sub(r"<[^>]+>", " ", text)
        return re.sub(r"\s+", " ", text).strip()[:300]

    def _request(self, method, path, **kwargs):
        kwargs.setdefault("timeout", self.timeout)
        kwargs["headers"] = {**self._headers(), **kwargs.pop("headers", {})}
        try:
            r = self.session.request(method, f"{self.base_url}{path}", **kwargs)
        except requests.RequestException as e:
            raise JenkinsError(f"无法连接 Jenkins：{e}") from e
        if r.status_code >= 400:
            detail = self._error_detail(r.text)
            raise JenkinsError(
                f"Jenkins 返回 HTTP {r.status_code}"
                + (f"：{detail}" if detail else "")
            )
        return r

    def test_connection(self) -> str:
        """返回 Jenkins 版本号。"""
        r = self._request("GET", "/api/json")
        return r.headers.get("X-Jenkins") or r.json().get("mode", "unknown")

    def has_plugin(self, short_name) -> bool:
        r = self._request(
            "GET", "/pluginManager/api/json?depth=1&tree=plugins[shortName]")
        return any(p["shortName"] == short_name
                   for p in r.json()["plugins"])

    def _run_script(self, script: str) -> str:
        """通过 /scriptText 执行 Groovy 脚本，返回脚本结果字符串。

        注意 /scriptText 即使脚本抛异常也返回 HTTP 200（异常堆栈作为正文），
        且成功时正文带 "Result: " 前缀；结果不是预期的 'created'/'updated'
        时视为失败。
        """
        result = self._request(
            "POST", "/scriptText", data={"script": script}).text.strip()
        result = re.sub(r"^Result:\s*", "", result)
        if result not in ("created", "updated"):
            reason = " ".join(result.splitlines()[:2])[:300]
            raise JenkinsError(f"脚本执行失败：{reason}")
        return result

    # ---------- Cloud ----------

    def sync_kubernetes_cloud(self, cloud) -> str:
        if not self.has_plugin("kubernetes"):
            raise JenkinsError("Jenkins 未安装 kubernetes 插件，无法同步 Cloud")
        from .services import apply_cloud_cluster_config

        try:
            apply_cloud_cluster_config(cloud)
        except ValueError as e:
            raise JenkinsError(str(e))
        result = self._run_script(build_cloud_script(cloud))
        action = "更新" if result == "updated" else "创建"
        return f"Cloud「{cloud.name}」已{action}"

    # ---------- Pod 模板 ----------

    def sync_pod_template(self, cloud_name, payload) -> str:
        if not self.has_plugin("kubernetes"):
            raise JenkinsError("Jenkins 未安装 kubernetes 插件，无法同步 Pod 模板")
        result = self._run_script(
            build_pod_template_script(cloud_name, payload))
        action = "更新" if result == "updated" else "创建"
        return f"Pod 模板「{payload.get('name')}」已{action}"

    # ---------- 节点 ----------

    def sync_node(self, agent) -> str:
        result = self._run_script(build_node_script(agent))
        action = "更新" if result == "updated" else "创建"
        return f"节点「{agent.name}」已{action}"

    # ---------- Job ----------

    @staticmethod
    def _job_path(name) -> str:
        """Job 名（/ 为目录层级）转换为 URL 路径：a/b/c → /job/a/job/b/job/c。"""
        return "".join(
            f"/job/{quote(seg.strip(), safe='')}"
            for seg in str(name).split("/")
            if seg.strip()
        )

    def _path_exists(self, path) -> bool:
        try:
            self._request("GET", f"{path}/api/json")
            return True
        except JenkinsError as e:
            if "HTTP 404" in str(e):
                return False
            raise

    def _ensure_folders(self, segments) -> None:
        """逐级确保目录存在（需要 cloudbees-folder 插件）。"""
        if not segments:
            return
        if not self.has_plugin("cloudbees-folder"):
            raise JenkinsError(
                "Job 名包含目录层级（/），但 Jenkins 未安装 "
                "cloudbees-folder 插件")
        path = ""
        for seg in segments:
            parent = path
            path += f"/job/{quote(seg, safe='')}"
            if self._path_exists(path):
                continue
            self._request(
                "POST",
                f"{parent}/createItem",
                params={"name": seg},
                data=_FOLDER_XML.encode("utf-8"),
                headers={"Content-Type": "application/xml; charset=UTF-8"},
            )

    def create_or_update_job(self, job_name, xml) -> str:
        """按名称创建或更新 Job；名称中的 / 映射为目录层级，缺失目录自动创建。"""
        segments = [s.strip() for s in str(job_name).split("/") if s.strip()]
        if not segments:
            raise JenkinsError("Job 名称不能为空")
        self._ensure_folders(segments[:-1])
        headers = {"Content-Type": "application/xml; charset=UTF-8"}
        parent_path = self._job_path("/".join(segments[:-1]))
        job_path = f"{parent_path}/job/{quote(segments[-1], safe='')}"
        if self._path_exists(job_path):
            self._request(
                "POST",
                f"{job_path}/config.xml",
                data=xml.encode("utf-8"),
                headers=headers,
            )
            return f"Job「{job_name}」已更新"
        self._request(
            "POST",
            f"{parent_path}/createItem",
            params={"name": segments[-1]},
            data=xml.encode("utf-8"),
            headers=headers,
        )
        return f"Job「{job_name}」已创建"

    def delete_job(self, job_name) -> None:
        """删除 Job（不存在时静默跳过）。"""
        path = self._job_path(job_name)
        if path and self._path_exists(path):
            self._request("POST", f"{path}/doDelete")

    def sync_job(self, template) -> str:
        xml = render_job_xml(template)
        return self.create_or_update_job(template.name, xml)

    # ---------- 构建触发 ----------

    def _get_url(self, url):
        """GET 完整 URL（queue/build 等 Jenkins 返回的绝对地址）。"""
        try:
            r = self.session.get(url, timeout=self.timeout)
        except requests.RequestException as e:
            raise JenkinsError(f"无法连接 Jenkins：{e}") from e
        if r.status_code >= 400:
            detail = self._error_detail(r.text)
            raise JenkinsError(
                f"Jenkins 返回 HTTP {r.status_code}"
                + (f"：{detail}" if detail else "")
            )
        return r

    def _post_url(self, url):
        """POST 完整 URL（queue/build 等 Jenkins 返回的绝对地址）。"""
        try:
            r = self.session.post(
                url, headers=self._headers(), timeout=self.timeout)
        except requests.RequestException as e:
            raise JenkinsError(f"无法连接 Jenkins：{e}") from e
        if r.status_code >= 400:
            detail = self._error_detail(r.text)
            raise JenkinsError(
                f"Jenkins 返回 HTTP {r.status_code}"
                + (f"：{detail}" if detail else "")
            )
        return r

    def trigger_build(self, job_name, params=None) -> str:
        """触发构建，返回 Jenkins 队列地址（Location 响应头）。

        params 非空走 buildWithParameters，否则走 build；
        Jenkins 成功返回 201，_request 不会抛错。
        """
        path = self._job_path(job_name)
        if params:
            r = self._request("POST", f"{path}/buildWithParameters",
                              data=params)
        else:
            r = self._request("POST", f"{path}/build")
        queue_url = r.headers.get("Location")
        if not queue_url:
            raise JenkinsError("触发构建失败：Jenkins 未返回队列地址")
        return queue_url

    def _get_build_json(self, url):
        try:
            data = self._get_url(f"{url.rstrip('/')}/api/json").json()
        except ValueError as exc:
            raise JenkinsError("Jenkins 未返回有效的构建信息") from exc
        if not isinstance(data, dict):
            raise JenkinsError("Jenkins 未返回有效的构建信息")
        return data

    def get_queue_item(self, queue_url) -> dict:
        """查询队列项状态：返回 {"cancelled": bool, "build_url": str|None}。"""
        data = self._get_build_json(queue_url)
        executable = data.get("executable") or {}
        return {"cancelled": bool(data.get("cancelled")),
                "build_url": executable.get("url")}

    def get_build_status(self, build_url) -> dict:
        """同时读取触发参数 DEPLOY_ID，防止重建 Job 后构建号复用。"""
        data = self._get_build_json(build_url)
        deploy_id = next((
            param.get("value") for action in data.get("actions") or []
            for param in (action or {}).get("parameters") or []
            if param.get("name") == "DEPLOY_ID"
        ), None)
        return {
            "deploy_id": deploy_id,
            "building": bool(data.get("building")),
            "result": data.get("result"),
            "number": data.get("number"),
            "duration": data.get("duration"),
            "timestamp": data.get("timestamp"),
        }

    def get_build_log(self, build_url, start=0) -> dict:
        """增量拉取构建控制台日志（logText/progressiveText）。

        返回 {"text", "size", "more"}：size 为下次轮询应传的 start 偏移，
        more 表示日志仍在增长（构建未结束）。Jenkins 以 UTF-8 输出但
        不带 charset，requests 会误判为 ISO-8859-1，需显式指定编码。
        """
        r = self._get_url(
            f"{build_url.rstrip('/')}/logText/progressiveText"
            f"?start={int(start)}")
        r.encoding = "utf-8"
        try:
            size = int(r.headers["X-Text-Size"])
        except (KeyError, ValueError) as exc:
            raise JenkinsError("Jenkins 未返回有效的日志偏移") from exc
        if size < start:
            raise JenkinsError("Jenkins 日志偏移已回退")
        return {
            "text": r.text,
            "size": size,
            "more": r.headers.get("X-More-Data", "").lower() == "true",
        }

    def cancel_queue_item(self, queue_url) -> None:
        """取消排队中的构建（queue/cancelItem）。"""
        self._post_url(f"{queue_url.rstrip('/')}/cancelItem")

    def stop_build(self, build_url) -> None:
        """终止执行中的构建（build/stop）。"""
        self._post_url(f"{build_url.rstrip('/')}/stop")
