"""6 种 K8s 资源的内置默认模板（Jinja YAML 文本）。

应用模板 kube_config 的 resources.<kind>.template 留空时使用这里的
默认模板；渲染上下文由 services.render_kube_manifest 注入：
  CFG             已渲染的标量 kube 配置（replicas/ports 等存量标量）
  IMAGE           完整镜像地址 {registry}/{SYSTEM}:{IMAGE_TAG|latest}，
                  registry 取 CFG.image_registry（存量）或 IMAGE_REGISTRY
                  参数，皆无则省略前缀
  ENV_VARS        当前 (origin, env) 的文本型环境变量 {KEY: value}
  SECRET_VARS     保密变量（当前恒为空，模板留占位）
  INIT_CONTAINERS 附加容器渲染出的 initContainer spec 列表（无则不注入）
  SIDECARS        附加容器渲染出的 sidecar 容器 spec 列表（无则不注入）
                  附加容器引用而 Pod 未定义的卷，渲染层自动补 emptyDir
                  并以相同路径挂进业务容器（卷关联，无需模板维护）

命名约定：资源 name 与 app 标签用 SYSTEM，namespace 用 PROJECT
（PROJECT 未设置则不写 namespace）。副本数/端口优先用自定义参数
REPLICAS / APP_PORT（在「参数定义」中声明），未定义时回退到 CFG
标量配置（存量 deploy config）与默认值。健康检查（readiness/
liveness 探针）可用 HEALTH_PATH / HEALTH_PORT / READINESS_DELAY /
LIVENESS_DELAY 参数覆盖。
"""

_NAME = '{{ SYSTEM | default(\'app\', true) }}'

# metadata.namespace 行：PROJECT 未设置则整行省略（Jinja 标签独占一行，
# 避免 trim_blocks 吞掉内容行尾的换行）
_NAMESPACE = '{% if PROJECT %}\n  namespace: "{{ PROJECT }}"\n{% endif %}\n'

# 标准 labels 块（col 0 起，按引用位置用 _indent 缩进）
_LABELS = """\
labels:
  app: "{{ SYSTEM }}"
  system: "{{ SYSTEM }}"
  project: "{{ PROJECT }}"
"""

# 主容器 resources 块：limits/requests，可用 CPU_LIMIT 等参数覆盖默认值
_RESOURCES = """\
resources:
  limits:
    cpu: "{{ CPU_LIMIT | default('500m') }}"
    memory: "{{ MEMORY_LIMIT | default('512Mi') }}"
  requests:
    cpu: "{{ CPU_REQUEST | default('100m') }}"
    memory: "{{ MEMORY_REQUEST | default('128Mi') }}"
"""


# 主容器健康检查块：readiness/liveness 探针，端口/路径/延时可用参数覆盖
_PROBES = """\
readinessProbe:
  httpGet:
    path: {{ HEALTH_PATH | default("/") | quote }}
    port: {{ HEALTH_PORT | default(APP_PORT | default(CFG.ports | default([80]) | first, true), true) }}
  initialDelaySeconds: {{ READINESS_DELAY | default(5) }}
  periodSeconds: 10
  timeoutSeconds: 3
  failureThreshold: 3
livenessProbe:
  httpGet:
    path: {{ HEALTH_PATH | default("/") | quote }}
    port: {{ HEALTH_PORT | default(APP_PORT | default(CFG.ports | default([80]) | first, true), true) }}
  initialDelaySeconds: {{ LIVENESS_DELAY | default(15) }}
  periodSeconds: 10
  timeoutSeconds: 3
  failureThreshold: 3
"""


def _indent(text, width):
    """整块缩进 width 个空格（空行不补空格）。"""
    pad = " " * width
    return "".join(
        (pad + line) if line.strip() else line
        for line in text.splitlines(keepends=True))


# 主容器 resources 块（10 空格缩进）；legacy_translate 迁移时定位替换它
POD_RESOURCES_BLOCK = _indent(_RESOURCES, 10)

# Deployment/StatefulSet 共用的 Pod spec 段（4 空格缩进起）
_POD_SPEC = """\
    spec:
{% if INIT_CONTAINERS %}
      initContainers:
{{ INIT_CONTAINERS | to_yaml | indent(6, true) }}
{% endif %}
      containers:
        - name: "{{ SYSTEM }}"
          image: "{{ IMAGE }}"
{% if CFG.ports | default([]) %}
          ports:
{% for p in CFG.ports %}
          - containerPort: {{ p }}
{% endfor %}
{% elif APP_PORT %}
          ports:
          - containerPort: {{ APP_PORT }}
{% endif %}
""" + POD_RESOURCES_BLOCK + _indent(_PROBES, 10) + """\
{% if SIDECARS %}{{ SIDECARS | to_yaml | indent(8, true) }}{% endif %}
"""


def _workload(kind, extra=""):
    """Deployment/StatefulSet 的工作负载骨架 + 共用 Pod spec。"""
    return f"""\
apiVersion: apps/v1
kind: {kind}
metadata:
  name: "{_NAME}"
{_NAMESPACE}{_indent(_LABELS, 2)}spec:
{extra}  replicas: {{{{ REPLICAS | default(CFG.replicas | default(1, true), true) }}}}
  selector:
    matchLabels:
      app: "{_NAME}"
  template:
    metadata:
{_indent(_LABELS, 6)}""" + _POD_SPEC


DEFAULT_MANIFESTS = {
    "deployment": _workload("Deployment"),
    "statefulset": _workload("StatefulSet",
                             extra=f'  serviceName: "{_NAME}"\n')
    + "  # volumeClaimTemplates: 按需添加持久卷声明\n",
    "service": f"""\
apiVersion: v1
kind: Service
metadata:
  name: "{_NAME}"
{_NAMESPACE}{_indent(_LABELS, 2)}spec:
  type: ClusterIP
  selector:
    app: "{_NAME}"
  ports:
{{% if CFG.ports | default([]) %}}
{{% for p in CFG.ports %}}
    - port: {{{{ p }}}}
      targetPort: {{{{ p }}}}
      protocol: TCP
{{% endfor %}}
{{% else %}}
    - port: {{{{ APP_PORT | default(80, true) }}}}
      targetPort: {{{{ APP_PORT | default(80, true) }}}}
      protocol: TCP
{{% endif %}}
""",
    "ingress": f"""\
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: "{_NAME}"
{_NAMESPACE}{_indent(_LABELS, 2)}spec:
{{% if DOMAIN %}}
  rules:
    - host: "{{{{ DOMAIN }}}}"
      http:
        paths:
          - path: {{{{ INGRESS_PATH | default("/") | quote }}}}
            pathType: Prefix
            backend:
              service:
                name: "{_NAME}"
                port:
                  number: {{{{ APP_PORT | default(CFG.ports | default([80]) | first, true) }}}}
{{% else %}}
  rules: []
{{% endif %}}
""",
    "configmap": f"""\
apiVersion: v1
kind: ConfigMap
metadata:
  name: "{_NAME}"
{_NAMESPACE}{_indent(_LABELS, 2)}data:
{{% for k, v in ENV_VARS.items() %}}
  {{{{ k }}}}: {{{{ v | quote }}}}
{{% endfor %}}
""",
    "secret": f"""\
apiVersion: v1
kind: Secret
metadata:
  name: "{_NAME}"
{_NAMESPACE}{_indent(_LABELS, 2)}type: Opaque
{{% if SECRET_VARS %}}
stringData:
{{% for k, v in SECRET_VARS.items() %}}
  {{{{ k }}}}: {{{{ v | quote }}}}
{{% endfor %}}
{{% else %}}
# 无保密变量；按需在此添加 stringData
stringData: {{}}
{{% endif %}}
""",
}

# render_kube_manifest 按此固定顺序拼装产物
RESOURCE_KIND_ORDER = (
    "configmap", "secret", "deployment", "statefulset", "service", "ingress",
)
