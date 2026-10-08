<script setup lang="ts">
import { computed, h, onMounted, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  NTooltip,
  useDialog,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import ShellEditor from "@/components/ShellEditor/index.vue";
import {
  manageConfigExample,
  manageConfigLangLabel
} from "../manageConfigExamples";
import { BUILTIN_VARIABLES } from "../builtinVariables";
import VariableDescTable from "../components/VariableDescTable.vue";
import SnippetManageModal from "./SnippetManageModal.vue";
import {
  createAppTemplate,
  deleteAppTemplate,
  getAppTemplates,
  getBaseImages,
  previewAppTemplate,
  updateAppTemplate,
  type AppTemplate,
  type AppTemplateVariable
} from "@/api/cicd";

defineOptions({ name: "CicdAppTemplate" });

type DevLanguage = AppTemplate["dev_language"];
type VarType = AppTemplateVariable["type"];

/** 编辑中的参数行：choices 以逗号分隔字符串编辑，保存时转 string[] */
interface VariableRow {
  name: string;
  label: string;
  type: VarType;
  default: any;
  required: boolean;
  choicesText: string;
  description: string;
  /** 适用范围：all 通用 / server 仅服务器发布 / kube 仅容器发布 */
  scope: "all" | "server" | "kube";
}

interface ProbeForm {
  path: string;
  /** 端口号或 ${VAR} 参数引用，保存时数字转 number */
  port: string;
  initial_delay: number | null;
  period: number | null;
  timeout: number | null;
  failure: number | null;
}

interface VolumeRow {
  mountPath: string;
  storage: string;
  shared: boolean;
}

interface IngressRow {
  host: string;
  path: string;
  port: string;
}

interface TemplateForm {
  name: string;
  dev_language: DevLanguage;
  description: string;
  variables: VariableRow[];
  server: {
    build_command: string;
    packet_path: string;
    release_path: string;
    restart_command: string;
    manage_type: "systemd" | "supervisor";
    manage_config: string;
  };
  kube: {
    image_registry: string;
    base_image: string;
    kube_cluster: string;
    replicas: number | null;
    /** 端口号或 ${VAR} 参数引用（如 ${APP_PORT}），保存时数字转 number */
    ports: string[];
    command: string;
    args: string;
    limits_cpu: string;
    limits_memory: string;
    requests_cpu: string;
    requests_memory: string;
    liveness: ProbeForm;
    readiness: ProbeForm;
    volumes: VolumeRow[];
    ingress_rules: IngressRow[];
    build_command: string;
    dockerfile: string;
    deploymentText: string;
    serviceYamlText: string;
  };
}

const LANGUAGE_MAP: Record<string, { label: string; type: any }> = {
  java: { label: "Java", type: "warning" },
  node: { label: "Node", type: "success" },
  python: { label: "Python", type: "info" },
  go: { label: "Go", type: "primary" },
  rust: { label: "Rust", type: "error" }
};

const LANGUAGE_OPTIONS = [
  { label: "Java", value: "java" },
  { label: "Node", value: "node" },
  { label: "Python", value: "python" },
  { label: "Go", value: "go" },
  { label: "Rust", value: "rust" }
];

const VAR_TYPE_OPTIONS = [
  { label: "字符串", value: "string" },
  { label: "多行文本", value: "text" },
  { label: "数字", value: "number" },
  { label: "布尔", value: "bool" },
  { label: "单选", value: "choice" }
];

/** 参数适用范围选项 */
const VAR_SCOPE_OPTIONS = [
  { label: "通用", value: "all" },
  { label: "服务器", value: "server" },
  { label: "容器", value: "kube" }
];

const VAR_SCOPE_SUFFIX: Record<VariableRow["scope"], string> = {
  all: "",
  server: "（仅服务器发布）",
  kube: "（仅容器发布）"
};

const fmtTime = (v?: string) =>
  v ? dayjs(v).format("YYYY-MM-DD HH:mm:ss") : "-";

// ---------------- 列表 ----------------

const rows = ref<AppTemplate[]>([]);
const loading = ref(false);
const keyword = ref("");
const devLanguageFilter = ref<string>("");

/** 模板片段管理弹窗 */
const snippetDialog = ref(false);

const filteredRows = computed(() => {
  const kw = keyword.value.trim().toLowerCase();
  return rows.value.filter(r => {
    if (devLanguageFilter.value && r.dev_language !== devLanguageFilter.value)
      return false;
    if (!kw) return true;
    return (
      r.name.toLowerCase().includes(kw) ||
      (r.description || "").toLowerCase().includes(kw)
    );
  });
});

async function load() {
  loading.value = true;
  try {
    const r = await getAppTemplates();
    rows.value = r.data || [];
  } catch (e: any) {
    message(e?.message || "加载应用模板失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

// ---------------- 新建 / 编辑 / 复制 ----------------

const dialog = ref(false);
const editing = ref<AppTemplate | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);

function defaultProbe(): ProbeForm {
  return {
    path: "",
    port: "",
    initial_delay: 60,
    period: 20,
    timeout: 5,
    failure: 1
  };
}

function emptyForm(): TemplateForm {
  return {
    name: "",
    dev_language: "java",
    description: "",
    variables: [],
    server: {
      build_command: "",
      packet_path: "",
      release_path: "",
      restart_command: "",
      manage_type: "systemd",
      manage_config: ""
    },
    kube: {
      image_registry: "",
      base_image: "",
      kube_cluster: "",
      replicas: null,
      ports: [],
      command: "",
      args: "",
      limits_cpu: "",
      limits_memory: "",
      requests_cpu: "",
      requests_memory: "",
      liveness: defaultProbe(),
      readiness: defaultProbe(),
      volumes: [],
      ingress_rules: [],
      build_command: "",
      dockerfile: "",
      deploymentText: "",
      serviceYamlText: ""
    }
  };
}

const form = ref<TemplateForm>(emptyForm());

const manageConfigExampleText = computed(() =>
  manageConfigExample(form.value.server.manage_type)
);

const manageConfigLang = computed(() =>
  manageConfigLangLabel(form.value.server.manage_type)
);

/** 占位符提示区的自定义参数说明项 */
const customVarItems = computed(() =>
  form.value.variables
    .filter(v => v.name.trim())
    .map(v => ({
      name: v.name.trim(),
      desc: (v.description.trim() || "自定义参数") + VAR_SCOPE_SUFFIX[v.scope]
    }))
);

/** 可引用的参数选项：配置项选择后以 ${VAR} 形式存储，应用模板时填写；仅容器发布的下拉不列服务器专用参数 */
const varRefOptions = computed(() =>
  form.value.variables
    .filter(v => v.name.trim() && v.scope !== "server")
    .map(v => ({
      label: `\${${v.name.trim()}}${v.label.trim() ? `（${v.label.trim()}）` : ""}`,
      value: `\${${v.name.trim()}}`
    }))
);

/** 变量说明默认折叠 */
const varDescExpanded = ref<string[]>([]);

const nDialog = useDialog();

const rules: FormRules = {
  name: { required: true, message: "请填写模板名称", trigger: "blur" },
  dev_language: { required: true, message: "请选择开发语言", trigger: "change" }
};

/** JSON 字段统一序列化为多行文本用于编辑 */
function toJsonText(v: any): string {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "string") return v;
  return JSON.stringify(v, null, 2);
}

// ---------------- 容器发布：容器配置（command/args/资源/探针/数据卷/Ingress） ----------------

/** 命令行拆分 / 拼接（空格分隔，引号可包裹带空格的元素） */
function splitTokens(s: string): string[] {
  const tokens: string[] = [];
  const re = /"([^"]*)"|'([^']*)'|(\S+)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(s))) tokens.push(m[1] ?? m[2] ?? m[3]);
  return tokens;
}

function joinTokens(arr?: string[]): string {
  return (arr || []).map(t => (/\s/.test(t) ? `"${t}"` : t)).join(" ");
}

function resetProbe(p: any): ProbeForm {
  const d = defaultProbe();
  if (!p) return d;
  return {
    path: p.httpGet?.path || "",
    port: p.httpGet?.port != null ? String(p.httpGet.port) : "",
    initial_delay: p.initialDelaySeconds ?? d.initial_delay,
    period: p.periodSeconds ?? d.period,
    timeout: p.timeoutSeconds ?? d.timeout,
    failure: p.failureThreshold ?? d.failure
  };
}

function buildProbe(p: ProbeForm) {
  if (!p.path.trim()) return null;
  const port = p.port.trim();
  return {
    httpGet: {
      path: p.path.trim(),
      port: EXACT_VAR_REF_RE.test(port) ? port : Number(port) || 80
    },
    initialDelaySeconds: p.initial_delay ?? 60,
    periodSeconds: p.period ?? 20,
    timeoutSeconds: p.timeout ?? 5,
    failureThreshold: p.failure ?? 1
  };
}

function parseIngressRules(ing: any): IngressRow[] {
  const rows: IngressRow[] = [];
  for (const r of ing?.spec?.rules || []) {
    for (const p of r?.http?.paths || []) {
      const port =
        p?.backend?.service?.port?.number ?? p?.backend?.servicePort ?? "";
      rows.push({
        host: r.host || "",
        path: p.path || "",
        port: port === "" ? "" : String(port)
      });
    }
  }
  return rows;
}

/** 高级配置默认折叠，有内容时自动展开 */
const kubeAdvancedExpanded = ref<string[]>([]);

function syncKubeAdvanced() {
  const k = form.value.kube;
  kubeAdvancedExpanded.value =
    k.volumes.length ||
    k.ingress_rules.length ||
    k.deploymentText.trim() ||
    k.serviceYamlText.trim()
      ? ["advanced"]
      : [];
}

function addVolume(index: number) {
  form.value.kube.volumes.splice(index + 1, 0, {
    mountPath: "",
    storage: "",
    shared: false
  });
}

function removeVolume(index: number) {
  form.value.kube.volumes.splice(index, 1);
}

function addIngressRule(index: number) {
  form.value.kube.ingress_rules.splice(index + 1, 0, {
    host: "",
    path: "",
    port: ""
  });
}

function removeIngressRule(index: number) {
  form.value.kube.ingress_rules.splice(index, 1);
}

/** 表单 → container JSON，全空时返回 undefined（不写入 kube_config） */
function buildContainer(
  k: TemplateForm["kube"]
): Record<string, any> | undefined {
  const c: Record<string, any> = {};
  const command = splitTokens(k.command);
  const args = splitTokens(k.args);
  if (command.length) c.command = command;
  if (args.length) c.args = args;
  const limits = pickConfig({
    cpu: k.limits_cpu.trim(),
    memory: k.limits_memory.trim()
  });
  const requests = pickConfig({
    cpu: k.requests_cpu.trim(),
    memory: k.requests_memory.trim()
  });
  const resources: Record<string, any> = {};
  if (Object.keys(limits).length) resources.limits = limits;
  if (Object.keys(requests).length) resources.requests = requests;
  if (Object.keys(resources).length) c.resources = resources;
  const livenessProbe = buildProbe(k.liveness);
  const readinessProbe = buildProbe(k.readiness);
  if (livenessProbe) c.livenessProbe = livenessProbe;
  if (readinessProbe) c.readinessProbe = readinessProbe;
  const volumes = k.volumes
    .filter(v => v.mountPath.trim())
    .map(v => ({
      mountPath: v.mountPath.trim(),
      storage: v.storage.trim(),
      shared: v.shared
    }));
  if (volumes.length) c.volumes = volumes;
  return Object.keys(c).length ? c : undefined;
}

/** Ingress 规则行 → Ingress JSON（名称用 ${SYSTEM} 占位，应用模板时渲染） */
function buildKubeIngress(rows: IngressRow[]): Record<string, any> | undefined {
  const valid = rows.filter(r => r.host.trim());
  if (!valid.length) return undefined;
  const name = "${SYSTEM}";
  const byHost: Record<string, any[]> = {};
  for (const r of valid) {
    const host = r.host.trim();
    (byHost[host] ||= []).push({
      path: r.path.trim() || "/",
      pathType: "Prefix",
      backend: {
        service: { name, port: { number: Number(r.port) || 80 } }
      }
    });
  }
  return {
    kind: "Ingress",
    metadata: { name, labels: { app: name } },
    spec: {
      rules: Object.entries(byHost).map(([host, paths]) => ({
        host,
        http: { paths }
      }))
    }
  };
}

function fillFromRow(row: AppTemplate): TemplateForm {
  const base = emptyForm();
  const s = row.server_config || {};
  const k = row.kube_config || {};
  const container = k.container || {};
  const resources = container.resources || {};
  return {
    ...base,
    name: row.name,
    dev_language: row.dev_language,
    description: row.description || "",
    variables: (row.variables || []).map(v => ({
      name: v.name,
      label: v.label || "",
      type: v.type,
      default: v.default ?? (v.type === "bool" ? false : ""),
      required: !!v.required,
      choicesText: (v.choices || []).join(","),
      description: v.description || "",
      scope: v.scope ?? "all"
    })),
    server: {
      build_command: s.build_command ?? "",
      packet_path: s.packet_path ?? "",
      release_path: s.release_path ?? "",
      restart_command: s.restart_command ?? "",
      manage_type: s.manage_type ?? "systemd",
      manage_config: s.manage_config ?? ""
    },
    kube: {
      image_registry: k.image_registry ?? "",
      base_image: k.base_image ?? "",
      kube_cluster: k.kube_cluster ?? "",
      replicas: k.replicas ?? null,
      ports: Array.isArray(k.ports) ? k.ports.map(String) : [],
      command: joinTokens(container.command),
      args: joinTokens(container.args),
      limits_cpu: resources.limits?.cpu ?? "",
      limits_memory: resources.limits?.memory ?? "",
      requests_cpu: resources.requests?.cpu ?? "",
      requests_memory: resources.requests?.memory ?? "",
      liveness: resetProbe(container.livenessProbe),
      readiness: resetProbe(container.readinessProbe),
      volumes: (container.volumes || []).map((v: any) => ({
        mountPath: v.mountPath || "",
        storage: v.storage || "",
        shared: !!v.shared
      })),
      ingress_rules: parseIngressRules(k.ingress),
      build_command: k.build_command ?? "",
      dockerfile: k.dockerfile ?? "",
      deploymentText: toJsonText(k.deployment),
      serviceYamlText: toJsonText(k.service_yaml)
    }
  };
}

function openCreate() {
  editing.value = null;
  form.value = emptyForm();
  debugResult.value = null;
  kubeAdvancedExpanded.value = [];
  loadBaseImages();
  dialog.value = true;
}

function openEdit(row: AppTemplate) {
  editing.value = row;
  form.value = fillFromRow(row);
  initDebug();
  syncKubeAdvanced();
  loadBaseImages();
  dialog.value = true;
}

function openCopy(row: AppTemplate) {
  editing.value = null;
  form.value = fillFromRow(row);
  form.value.name = `${row.name}-副本`;
  debugResult.value = null;
  syncKubeAdvanced();
  loadBaseImages();
  dialog.value = true;
}

// ---------------- 基础镜像选项（构建环境 → 基础镜像） ----------------

const baseImageOptions = ref<{ label: string; value: string }[]>([]);
let baseImageLoaded = false;

async function loadBaseImages() {
  if (baseImageLoaded) return;
  baseImageLoaded = true;
  try {
    const r = await getBaseImages({ page_size: 200, is_active: "true" });
    baseImageOptions.value = (r.data?.list || []).map(i => ({
      label: `${i.name}（${i.image}）`,
      value: i.image
    }));
  } catch {
    // 加载失败时仍可手动输入
  }
}

/** 基础镜像选项：已定义参数（${VAR} 引用）+ 构建环境基础镜像，也可手动输入 */
const baseImageMergedOptions = computed(() => [
  ...(varRefOptions.value.length
    ? [
        {
          type: "group" as const,
          label: "参数（应用模板时填写）",
          key: "vars",
          children: varRefOptions.value
        }
      ]
    : []),
  ...(baseImageOptions.value.length
    ? [
        {
          type: "group" as const,
          label: "构建环境基础镜像",
          key: "images",
          children: baseImageOptions.value
        }
      ]
    : [])
]);

// ---------------- 参数定义 ----------------

function addVariable() {
  form.value.variables.push({
    name: "",
    label: "",
    type: "string",
    default: "",
    required: false,
    choicesText: "",
    description: "",
    scope: "all"
  });
}

function removeVariable(idx: number) {
  form.value.variables.splice(idx, 1);
}

function onVarTypeChange(v: VariableRow) {
  v.default = v.type === "bool" ? false : v.type === "number" ? null : "";
}

function parseChoices(text: string): string[] {
  return text
    .split(",")
    .map(s => s.trim())
    .filter(Boolean);
}

// ---------------- 渲染调试 ----------------

const debugReleaseType = ref<"server" | "kube">("server");
const debugParams = ref<Record<string, any>>({});
const debugResult = ref<Record<string, any> | null>(null);
const debugging = ref(false);

function initDebug() {
  const params: Record<string, any> = {};
  for (const v of form.value.variables) {
    if (!v.name.trim()) continue;
    params[v.name.trim()] = v.default ?? (v.type === "bool" ? false : "");
  }
  debugParams.value = params;
  debugResult.value = null;
}

async function runPreview() {
  if (!editing.value) return;
  debugging.value = true;
  try {
    const r = await previewAppTemplate(editing.value.id, {
      release_type: debugReleaseType.value,
      params: debugParams.value
    });
    debugResult.value = r.data;
  } catch (e: any) {
    message(e?.message || "渲染失败", { type: "error" });
  } finally {
    debugging.value = false;
  }
}

// ---------------- 保存 ----------------

/** 组装配置 dict：空字符串 / 空数组 / null 的键省略 */
function pickConfig(obj: Record<string, any>): Record<string, any> {
  const out: Record<string, any> = {};
  for (const [k, v] of Object.entries(obj)) {
    if (v === "" || v === null || v === undefined) continue;
    if (Array.isArray(v) && !v.length) continue;
    out[k] = v;
  }
  return out;
}

/**
 * 解析对象类配置文本框：空文本 → undefined（不写入）；合法 JSON → 解析为
 * 对象；其余按 Jinja/YAML 模板文本原样保存，由后端渲染时校验并解析回对象
 */
function parseJsonField(text: string): any {
  const t = text.trim();
  if (!t) return undefined;
  try {
    return JSON.parse(t);
  } catch {
    return t;
  }
}

/** 整体恰为单个 ${VAR} 参数引用（端口等需保留类型、延后渲染的场景） */
const EXACT_VAR_REF_RE = /^\$\{[A-Za-z_][A-Za-z0-9_]*\}$/;

/** Deployment / Service YAML 文本框使用说明（{{ }} 写在字符串里避免被 Vue 误判为插值） */
const KUBE_TPL_HELP_1 =
  '可填 JSON 或 Jinja + YAML 模板文本：{{ VAR }} 输出参数值，{% if %} / {% for %} 控制结构；引用「模板片段」用 {{ include("片段名") | indent(2, true) }}（indent 数字换成目标层级的缩进空格数）或语句式 {% include "片段名" %}（片段按原样插入，需自行对齐缩进）；渲染结果为空（如 {% if %} 条件未命中）表示不生成该资源';
const KUBE_TPL_HELP_2 =
  '条件开关：kube_config 中加 <key>_enabled 兄弟键（如 deployment_enabled），值为 false / "false" / "0" 或 ${VAR} 引用 bool 参数时不生成该资源；${VAR} 整体引用保留类型（端口等场景）';

/** 扫描 server/kube 配置中引用了但未在「参数定义」里声明的参数名（内置变量除外） */
/** 收集配置对象中引用的全部 ${VAR} 变量名 */
function collectVarRefs(obj: any): Set<string> {
  const refs = new Set<string>();
  const refRe = /\$\{([A-Za-z_][A-Za-z0-9_]*)\}/g;
  const scan = (v: any) => {
    if (typeof v === "string") {
      for (const m of v.matchAll(refRe)) refs.add(m[1]);
    } else if (Array.isArray(v)) {
      v.forEach(scan);
    } else if (v && typeof v === "object") {
      Object.values(v).forEach(scan);
    }
  };
  scan(obj);
  return refs;
}

function findMissingVarRefs(): string[] {
  const defined = new Set([
    ...BUILTIN_VARIABLES.map(v => v.name),
    ...form.value.variables.map(v => v.name.trim()).filter(Boolean)
  ]);
  const refs = new Set([
    ...collectVarRefs(form.value.server),
    ...collectVarRefs(form.value.kube)
  ]);
  return [...refs].filter(n => !defined.has(n));
}

/** 把配置中引用但未声明的参数加入「参数定义」；端口类引用推断为数字类型，适用范围按引用位置推断 */
function addMissingVariables(names: string[]) {
  const k = form.value.kube;
  const numberRefs = new Set([
    ...k.ports.map(p => p.trim()),
    k.liveness.port.trim(),
    k.readiness.port.trim()
  ]);
  const serverRefs = collectVarRefs(form.value.server);
  const kubeRefs = collectVarRefs(form.value.kube);
  for (const name of names) {
    const isNumber = numberRefs.has(`\${${name}}`);
    const scope: VariableRow["scope"] = serverRefs.has(name)
      ? kubeRefs.has(name)
        ? "all"
        : "server"
      : "kube";
    form.value.variables.push({
      name,
      label: "",
      type: isNumber ? "number" : "string",
      default: isNumber ? null : "",
      required: false,
      choicesText: "",
      description: "",
      scope
    });
  }
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  for (const v of form.value.variables) {
    if (!v.name.trim()) {
      message("存在未填写变量名的参数", { type: "warning" });
      return;
    }
  }
  const missingRefs = findMissingVarRefs();
  if (missingRefs.length) {
    nDialog.warning({
      title: "存在未定义的参数",
      content: `配置中引用了未定义的参数：${missingRefs.map(n => `\${${n}}`).join("、")}。可自动加入「参数定义」（端口处引用按数字类型）并继续保存，或取消后手动调整。`,
      positiveText: "自动添加并保存",
      negativeText: "取消",
      onPositiveClick: () => {
        addMissingVariables(missingRefs);
        save();
      }
    });
    return;
  }
  const kubeExtra: Record<string, any> = {};
  const deployment = parseJsonField(form.value.kube.deploymentText);
  const serviceYaml = parseJsonField(form.value.kube.serviceYamlText);
  if (deployment !== undefined) kubeExtra.deployment = deployment;
  if (serviceYaml !== undefined) kubeExtra.service_yaml = serviceYaml;
  const variables: AppTemplateVariable[] = form.value.variables.map(v => ({
    name: v.name.trim(),
    label: v.label.trim(),
    type: v.type,
    default: v.default,
    required: v.required,
    choices: v.type === "choice" ? parseChoices(v.choicesText) : [],
    description: v.description.trim(),
    scope: v.scope
  }));
  const k = form.value.kube;
  const isValidPort = (p: string) =>
    EXACT_VAR_REF_RE.test(p) ||
    (Number.isInteger(Number(p)) && Number(p) > 0 && Number(p) <= 65535);
  const badPort = k.ports
    .map(p => String(p).trim())
    .filter(Boolean)
    .find(p => !isValidPort(p));
  if (badPort) {
    message(`端口「${badPort}」无效：请填端口号或 \${VAR} 参数引用`, {
      type: "warning"
    });
    return;
  }
  const badProbePort = (
    [
      ["存活", k.liveness],
      ["就绪", k.readiness]
    ] as const
  ).find(
    ([, probe]) =>
      probe.path.trim() && probe.port.trim() && !isValidPort(probe.port.trim())
  );
  if (badProbePort) {
    message(
      `健康检查（${badProbePort[0]}）端口「${badProbePort[1].port.trim()}」无效：请填端口号或 \${VAR} 参数引用`,
      { type: "warning" }
    );
    return;
  }
  const ports = k.ports
    .map(p => String(p).trim())
    .filter(Boolean)
    .map(p => (EXACT_VAR_REF_RE.test(p) ? p : Number(p)));
  const server_config = pickConfig(form.value.server);
  const kube_config = pickConfig({
    image_registry: k.image_registry,
    base_image: k.base_image,
    kube_cluster: k.kube_cluster,
    replicas: k.replicas ?? undefined,
    ports,
    container: buildContainer(k),
    ingress: buildKubeIngress(k.ingress_rules),
    build_command: k.build_command,
    dockerfile: k.dockerfile,
    ...kubeExtra
  });
  saving.value = true;
  try {
    const data: Partial<AppTemplate> = {
      name: form.value.name.trim(),
      dev_language: form.value.dev_language,
      description: form.value.description,
      variables,
      server_config,
      kube_config
    };
    if (editing.value) {
      await updateAppTemplate(editing.value.id, data);
    } else {
      await createAppTemplate(data);
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function remove(row: AppTemplate) {
  try {
    await deleteAppTemplate(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

// ---------------- 表格列 ----------------

const EditIcon = useRenderIcon("ri:edit-2-line");
const CopyIcon = useRenderIcon("ri:file-copy-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<AppTemplate> = [
  {
    title: "名称",
    key: "name",
    minWidth: 160,
    render: row => row.name || "-"
  },
  {
    title: "开发语言",
    key: "dev_language",
    width: 100,
    align: "center",
    render: row => {
      const lang = LANGUAGE_MAP[row.dev_language] || {
        label: row.dev_language,
        type: "default"
      };
      return h(
        NTag,
        { size: "small", type: lang.type },
        { default: () => lang.label }
      );
    }
  },
  {
    title: "参数个数",
    key: "variables",
    width: 90,
    align: "center",
    render: row => (row.variables?.length ? row.variables.length : "-")
  },
  {
    title: "描述",
    key: "description",
    minWidth: 200,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "内置",
    key: "is_builtin",
    width: 80,
    align: "center",
    render: row =>
      row.is_builtin
        ? h(NTag, { size: "small", type: "primary" }, { default: () => "内置" })
        : "-"
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => fmtTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 140,
    align: "center",
    fixed: "right",
    render: row => {
      const editBtn = h(
        NTooltip,
        { trigger: "hover" },
        {
          default: () => "编辑",
          trigger: () =>
            h(
              NButton,
              {
                quaternary: true,
                circle: true,
                size: "small",
                type: "primary",
                onClick: () => openEdit(row)
              },
              { icon: () => h(EditIcon) }
            )
        }
      );
      const copyBtn = h(
        NTooltip,
        { trigger: "hover" },
        {
          default: () => "复制",
          trigger: () =>
            h(
              NButton,
              {
                quaternary: true,
                circle: true,
                size: "small",
                type: "primary",
                onClick: () => openCopy(row)
              },
              { icon: () => h(CopyIcon) }
            )
        }
      );
      const deleteTrigger = () =>
        h(
          NButton,
          {
            quaternary: true,
            circle: true,
            size: "small",
            type: "error",
            disabled: row.is_builtin
          },
          { icon: () => h(DeleteIcon) }
        );
      const deleteBtn = row.is_builtin
        ? h(
            NTooltip,
            { trigger: "hover" },
            {
              default: () => "内置模板不允许删除",
              trigger: deleteTrigger
            }
          )
        : h(
            NPopconfirm,
            { onPositiveClick: () => remove(row) },
            {
              default: () => `确认删除应用模板「${row.name}」？`,
              trigger: () =>
                h(
                  NTooltip,
                  { trigger: "hover" },
                  { default: () => "删除", trigger: deleteTrigger }
                )
            }
          );
      return h("div", { class: "action-cell" }, [editBtn, copyBtn, deleteBtn]);
    }
  }
];

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="搜索名称 / 描述"
        style="width: 260px"
      />
      <n-select
        v-model:value="devLanguageFilter"
        clearable
        size="small"
        placeholder="开发语言"
        style="width: 130px"
        :options="LANGUAGE_OPTIONS"
      />
      <div class="toolbar-right">
        <n-button size="small" @click="snippetDialog = true">
          <template #icon>
            <IconifyIconOnline icon="ri:puzzle-line" />
          </template>
          模板片段
        </n-button>
        <n-button type="primary" size="small" @click="openCreate">
          新建应用模板
        </n-button>
      </div>
    </div>

    <n-data-table
      size="small"
      :columns="columns"
      :data="filteredRows"
      :loading="loading"
      :pagination="{ pageSize: 20 }"
      :bordered="false"
      :scroll-x="1100"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="app-template-dialog"
      :title="editing ? '编辑应用模板' : '新建应用模板'"
      style="width: 1200px; max-width: 94vw"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="80px"
      >
        <n-grid :cols="2" :x-gap="20">
          <n-form-item-gi label="名称" path="name">
            <n-input
              v-model:value="form.name"
              placeholder="如 Java Maven 标准模板"
            />
          </n-form-item-gi>
          <n-form-item-gi label="开发语言" path="dev_language">
            <n-radio-group
              v-model:value="form.dev_language"
              :disabled="!!editing?.is_builtin"
            >
              <n-radio-button value="java">Java</n-radio-button>
              <n-radio-button value="node">Node</n-radio-button>
              <n-radio-button value="python">Python</n-radio-button>
              <n-radio-button value="go">Go</n-radio-button>
              <n-radio-button value="rust">Rust</n-radio-button>
            </n-radio-group>
          </n-form-item-gi>
          <n-form-item-gi label="描述" :span="2">
            <n-input
              v-model:value="form.description"
              type="textarea"
              :rows="2"
              placeholder="选填"
            />
          </n-form-item-gi>
        </n-grid>

        <n-form-item label="参数定义" label-width="80px">
          <div class="var-panel">
            <template v-if="form.variables.length">
              <div class="var-row var-row--head">
                <span class="var-cell var-name">变量名</span>
                <span class="var-cell var-label">展示名</span>
                <span class="var-cell var-type">类型</span>
                <span class="var-cell var-scope">适用范围</span>
                <span class="var-cell var-default">默认值</span>
                <span class="var-cell var-required">必填</span>
                <span class="var-cell var-choices">可选项（逗号分隔）</span>
                <span class="var-cell var-desc">参数说明</span>
                <span class="var-cell var-op" />
              </div>
              <div
                v-for="(v, idx) in form.variables"
                :key="idx"
                class="var-row"
              >
                <n-input
                  v-model:value="v.name"
                  placeholder="如 PROFILE"
                  class="var-cell var-name"
                />
                <n-input
                  v-model:value="v.label"
                  placeholder="展示名"
                  class="var-cell var-label"
                />
                <n-select
                  v-model:value="v.type"
                  :options="VAR_TYPE_OPTIONS"
                  class="var-cell var-type"
                  @update:value="onVarTypeChange(v)"
                />
                <n-select
                  v-model:value="v.scope"
                  :options="VAR_SCOPE_OPTIONS"
                  class="var-cell var-scope"
                />
                <n-switch
                  v-if="v.type === 'bool'"
                  v-model:value="v.default"
                  class="var-cell var-default"
                />
                <n-input-number
                  v-else-if="v.type === 'number'"
                  v-model:value="v.default"
                  class="var-cell var-default"
                  :show-button="false"
                />
                <n-input
                  v-else
                  v-model:value="v.default"
                  placeholder="默认值"
                  class="var-cell var-default"
                />
                <n-switch
                  v-model:value="v.required"
                  class="var-cell var-required"
                />
                <n-input
                  v-model:value="v.choicesText"
                  :disabled="v.type !== 'choice'"
                  placeholder="如 test,prod"
                  class="var-cell var-choices"
                />
                <n-input
                  v-model:value="v.description"
                  placeholder="说明该参数的含义与用途"
                  class="var-cell var-desc"
                />
                <n-button
                  quaternary
                  circle
                  size="small"
                  type="error"
                  class="var-cell var-op"
                  @click="removeVariable(idx)"
                >
                  <template #icon>
                    <IconifyIconOnline icon="ri:delete-bin-line" />
                  </template>
                </n-button>
              </div>
            </template>
            <n-empty
              v-else
              description="暂无参数，点击下方按钮添加"
              class="my-4"
            />
            <n-button
              dashed
              block
              size="small"
              class="mt-2"
              @click="addVariable"
            >
              <template #icon>
                <IconifyIconOnline icon="ri:add-line" />
              </template>
              添加参数
            </n-button>
          </div>
        </n-form-item>

        <n-collapse
          v-model:expanded-names="varDescExpanded"
          arrow-placement="right"
          class="var-desc-collapse"
        >
          <n-collapse-item name="desc">
            <template #header>
              <span class="var-desc-header">
                变量说明（内置变量与自定义参数含义，点击变量名复制）
              </span>
            </template>
            <div class="ph-group-title">内置变量（系统自动注入，无需填写）</div>
            <VariableDescTable :items="BUILTIN_VARIABLES" />
            <template v-if="customVarItems.length">
              <div class="ph-group-title ph-group-title--sub">
                自定义参数（在上方「参数定义」中维护）
              </div>
              <VariableDescTable :items="customVarItems" />
            </template>
          </n-collapse-item>
        </n-collapse>

        <n-tabs type="line">
          <n-tab-pane name="server" tab="服务器发布">
            <n-grid :cols="2" :x-gap="20">
              <n-form-item-gi label="构建命令" :span="2">
                <ShellEditor
                  v-model="form.server.build_command"
                  height="160px"
                />
              </n-form-item-gi>
              <n-form-item-gi label="产物路径">
                <n-input
                  v-model:value="form.server.packet_path"
                  placeholder="如 target/*.jar"
                />
              </n-form-item-gi>
              <n-form-item-gi label="发布路径">
                <n-input
                  v-model:value="form.server.release_path"
                  placeholder="如 /opt/apps/${APP_NAME}"
                />
              </n-form-item-gi>
              <n-form-item-gi label="管理方式">
                <n-radio-group
                  v-model:value="form.server.manage_type"
                  size="small"
                >
                  <n-radio-button value="systemd">systemd</n-radio-button>
                  <n-radio-button value="supervisor">
                    supervisor
                  </n-radio-button>
                </n-radio-group>
              </n-form-item-gi>
              <n-form-item-gi label="重启命令">
                <n-input
                  v-model:value="form.server.restart_command"
                  :placeholder="
                    form.server.manage_type === 'supervisor'
                      ? '如 supervisorctl restart ${APP_NAME}'
                      : '如 systemctl restart ${APP_NAME}'
                  "
                />
              </n-form-item-gi>
              <n-form-item-gi label="配置文件" :span="2">
                <ShellEditor
                  v-model="form.server.manage_config"
                  lang="ini"
                  :label="manageConfigLang"
                  placeholder="支持 ${VAR} 占位符，可点右上角「填入示例」生成模板"
                  :example="manageConfigExampleText"
                  height="280px"
                />
              </n-form-item-gi>
            </n-grid>
          </n-tab-pane>
          <n-tab-pane name="kube" tab="容器发布">
            <div class="form-section">
              <div class="section-title">构建配置</div>
              <n-grid :cols="2" :x-gap="20">
                <n-form-item-gi label="基础镜像" :span="2">
                  <n-select
                    v-model:value="form.kube.base_image"
                    filterable
                    tag
                    clearable
                    :options="baseImageMergedOptions"
                    placeholder="选择参数（${VAR}）、基础镜像，或手动输入"
                  />
                </n-form-item-gi>
                <n-form-item-gi label="构建命令" :span="2">
                  <ShellEditor
                    v-model="form.kube.build_command"
                    height="140px"
                  />
                </n-form-item-gi>
                <n-form-item-gi label="Dockerfile" :span="2">
                  <ShellEditor
                    v-model="form.kube.dockerfile"
                    label="DOCKERFILE"
                    placeholder="Dockerfile 内容，支持 ${VAR} 占位符，如 FROM / COPY / RUN ..."
                    height="200px"
                  />
                </n-form-item-gi>
              </n-grid>
            </div>

            <div class="form-section">
              <div class="section-title">部署配置</div>
              <n-grid :cols="2" :x-gap="20">
                <n-form-item-gi label="镜像仓库">
                  <n-select
                    v-model:value="form.kube.image_registry"
                    filterable
                    tag
                    clearable
                    :options="varRefOptions"
                    placeholder="选择参数（${VAR}）或手动输入"
                  />
                </n-form-item-gi>
                <n-form-item-gi label="K8s 集群">
                  <n-select
                    v-model:value="form.kube.kube_cluster"
                    filterable
                    tag
                    clearable
                    :options="varRefOptions"
                    placeholder="选择参数（${VAR}）或手动输入"
                  />
                </n-form-item-gi>
                <n-form-item-gi label="副本数">
                  <n-input-number
                    v-model:value="form.kube.replicas"
                    :min="1"
                    placeholder="如 1"
                    style="width: 100%"
                  />
                </n-form-item-gi>
                <n-form-item-gi>
                  <template #label>
                    端口
                    <n-tooltip>
                      <template #trigger>
                        <IconifyIconOnline
                          icon="ri:question-line"
                          class="hint-icon"
                        />
                      </template>
                      可填端口号或自定义参数（${参数名}）
                    </n-tooltip>
                  </template>
                  <n-dynamic-tags v-model:value="form.kube.ports" :max="20" />
                </n-form-item-gi>
              </n-grid>
            </div>

            <div class="form-section">
              <div class="section-title">容器配置</div>
              <n-grid :cols="2" :x-gap="20">
                <n-form-item-gi label="启动命令">
                  <n-input
                    v-model:value="form.kube.command"
                    placeholder="如 java -Xms512m -Xmx1024m -jar /app/app.jar，可留空"
                  />
                </n-form-item-gi>
                <n-form-item-gi label="启动参数">
                  <n-input
                    v-model:value="form.kube.args"
                    placeholder="如 --spring.profiles.active=prod，可留空"
                  />
                </n-form-item-gi>
                <n-form-item-gi label="资源限额" :span="2">
                  <div class="inline-fields">
                    <span class="sub-label">CPU</span>
                    <n-input
                      v-model:value="form.kube.limits_cpu"
                      class="sub-input"
                      placeholder="如 1"
                    />
                    <span class="sub-label">内存</span>
                    <n-input
                      v-model:value="form.kube.limits_memory"
                      class="sub-input"
                      placeholder="如 1024M"
                    />
                  </div>
                </n-form-item-gi>
                <n-form-item-gi label="资源请求" :span="2">
                  <div class="inline-fields">
                    <span class="sub-label">CPU</span>
                    <n-input
                      v-model:value="form.kube.requests_cpu"
                      class="sub-input"
                      placeholder="如 100m"
                    />
                    <span class="sub-label">内存</span>
                    <n-input
                      v-model:value="form.kube.requests_memory"
                      class="sub-input"
                      placeholder="如 512M"
                    />
                  </div>
                </n-form-item-gi>
                <n-form-item-gi label="健康检查" :span="2">
                  <div class="probe-table">
                    <span class="probe-th" />
                    <span class="probe-th th-grow">检测路径</span>
                    <span class="probe-th">端口</span>
                    <span class="probe-th th-sec">延迟（秒）</span>
                    <span class="probe-th th-sec">频率（秒）</span>
                    <span class="probe-th th-sec">超时（秒）</span>
                    <span class="probe-th">阈值</span>

                    <span class="probe-rh">存活</span>
                    <n-input
                      v-model:value="form.kube.liveness.path"
                      placeholder="如 /healthz，留空则不启用"
                    />
                    <n-input
                      v-model:value="form.kube.liveness.port"
                      placeholder="80"
                    />
                    <n-input-number
                      v-model:value="form.kube.liveness.initial_delay"
                      :show-button="false"
                      :min="0"
                    />
                    <n-input-number
                      v-model:value="form.kube.liveness.period"
                      :show-button="false"
                      :min="1"
                    />
                    <n-input-number
                      v-model:value="form.kube.liveness.timeout"
                      :show-button="false"
                      :min="1"
                    />
                    <n-input-number
                      v-model:value="form.kube.liveness.failure"
                      :show-button="false"
                      :min="1"
                    />

                    <span class="probe-rh">就绪</span>
                    <n-input
                      v-model:value="form.kube.readiness.path"
                      placeholder="如 /healthz，留空则不启用"
                    />
                    <n-input
                      v-model:value="form.kube.readiness.port"
                      placeholder="80"
                    />
                    <n-input-number
                      v-model:value="form.kube.readiness.initial_delay"
                      :show-button="false"
                      :min="0"
                    />
                    <n-input-number
                      v-model:value="form.kube.readiness.period"
                      :show-button="false"
                      :min="1"
                    />
                    <n-input-number
                      v-model:value="form.kube.readiness.timeout"
                      :show-button="false"
                      :min="1"
                    />
                    <n-input-number
                      v-model:value="form.kube.readiness.failure"
                      :show-button="false"
                      :min="1"
                    />
                  </div>
                </n-form-item-gi>
              </n-grid>
            </div>

            <n-collapse
              v-model:expanded-names="kubeAdvancedExpanded"
              arrow-placement="right"
              class="advanced-collapse"
            >
              <n-collapse-item name="advanced">
                <template #header>
                  <div class="section-title collapse-title">高级配置</div>
                </template>
                <n-form-item label="数据卷">
                  <div class="kv-table">
                    <div class="kv-table-head">
                      <span class="col-grow">容器内路径</span>
                      <span class="col-mid">数据卷大小(G)</span>
                      <span class="col-switch">是否共享</span>
                      <span class="col-action" />
                    </div>
                    <div
                      v-for="(row, index) in form.kube.volumes"
                      :key="index"
                      class="kv-table-row"
                    >
                      <n-input
                        v-model:value="row.mountPath"
                        class="col-grow"
                        placeholder="请输入容器内路径"
                      />
                      <n-input
                        v-model:value="row.storage"
                        class="col-mid"
                        placeholder="如 10G"
                      />
                      <n-switch v-model:value="row.shared" class="col-switch" />
                      <span class="col-action">
                        <IconifyIconOnline
                          icon="ri:indeterminate-circle-line"
                          class="row-icon"
                          @click="removeVolume(index)"
                        />
                      </span>
                    </div>
                    <n-button
                      dashed
                      size="small"
                      class="kv-table-add"
                      @click="addVolume(form.kube.volumes.length - 1)"
                    >
                      <template #icon>
                        <IconifyIconOnline icon="ri:add-line" />
                      </template>
                      添加数据卷
                    </n-button>
                  </div>
                </n-form-item>
                <n-form-item label="Ingress">
                  <div class="kv-table">
                    <div class="kv-table-head">
                      <span class="col-grow">域名</span>
                      <span class="col-mid">路径</span>
                      <span class="col-port">端口</span>
                      <span class="col-action" />
                    </div>
                    <div
                      v-for="(row, index) in form.kube.ingress_rules"
                      :key="index"
                      class="kv-table-row"
                    >
                      <n-input
                        v-model:value="row.host"
                        class="col-grow"
                        placeholder="请输入域名"
                      />
                      <n-input
                        v-model:value="row.path"
                        class="col-mid"
                        placeholder="请输入路径，如 /"
                      />
                      <n-input
                        v-model:value="row.port"
                        class="col-port"
                        placeholder="端口"
                      />
                      <span class="col-action">
                        <IconifyIconOnline
                          icon="ri:indeterminate-circle-line"
                          class="row-icon"
                          @click="removeIngressRule(index)"
                        />
                      </span>
                    </div>
                    <n-button
                      dashed
                      size="small"
                      class="kv-table-add"
                      @click="
                        addIngressRule(form.kube.ingress_rules.length - 1)
                      "
                    >
                      <template #icon>
                        <IconifyIconOnline icon="ri:add-line" />
                      </template>
                      添加规则
                    </n-button>
                  </div>
                </n-form-item>
                <n-grid :cols="2" :x-gap="20">
                  <n-form-item-gi label="Deployment" :span="2">
                    <n-input
                      v-model:value="form.kube.deploymentText"
                      type="textarea"
                      :rows="4"
                      class="mono"
                      placeholder="自定义 Deployment，选填：JSON 或 Jinja + YAML 模板文本，支持 ${VAR} 占位符"
                    />
                  </n-form-item-gi>
                  <n-form-item-gi label="Service YAML" :span="2">
                    <n-input
                      v-model:value="form.kube.serviceYamlText"
                      type="textarea"
                      :rows="4"
                      class="mono"
                      placeholder="自定义 Service，选填：JSON 或 Jinja + YAML 模板文本，支持 ${VAR} 占位符"
                    />
                  </n-form-item-gi>
                </n-grid>
                <p class="tpl-help">{{ KUBE_TPL_HELP_1 }}</p>
                <p class="tpl-help">{{ KUBE_TPL_HELP_2 }}</p>
              </n-collapse-item>
            </n-collapse>
          </n-tab-pane>
        </n-tabs>

        <n-collapse class="debug-collapse">
          <n-collapse-item title="渲染调试" name="debug">
            <n-empty v-if="!editing" description="保存后可调试" class="my-4" />
            <template v-else>
              <n-form
                size="small"
                label-placement="left"
                label-width="130"
                :show-feedback="false"
              >
                <n-form-item label="发布类型">
                  <n-radio-group v-model:value="debugReleaseType">
                    <n-radio-button value="server">服务器</n-radio-button>
                    <n-radio-button value="kube">容器</n-radio-button>
                  </n-radio-group>
                </n-form-item>
                <n-form-item
                  v-for="v in form.variables.filter(x => x.name.trim())"
                  :key="v.name"
                  :label="`${v.label || v.name}${v.required ? ' *' : ''}`"
                >
                  <n-select
                    v-if="v.type === 'choice'"
                    v-model:value="debugParams[v.name.trim()]"
                    :options="
                      parseChoices(v.choicesText).map(c => ({
                        label: c,
                        value: c
                      }))
                    "
                    clearable
                  />
                  <n-switch
                    v-else-if="v.type === 'bool'"
                    v-model:value="debugParams[v.name.trim()]"
                  />
                  <n-input-number
                    v-else-if="v.type === 'number'"
                    v-model:value="debugParams[v.name.trim()]"
                  />
                  <n-input v-else v-model:value="debugParams[v.name.trim()]" />
                </n-form-item>
              </n-form>
              <n-button
                type="primary"
                size="small"
                :loading="debugging"
                @click="runPreview"
              >
                渲染
              </n-button>
              <template v-if="debugResult">
                <div class="result-title">渲染结果</div>
                <pre class="result-json">{{
                  JSON.stringify(debugResult, null, 2)
                }}</pre>
              </template>
            </template>
          </n-collapse-item>
        </n-collapse>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="dialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>

    <SnippetManageModal v-model:show="snippetDialog" />
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.hint-icon {
  margin-left: 4px;
  font-size: 14px;
  vertical-align: -2px;
  cursor: help;
  opacity: 0.55;
}

.form-section {
  margin-bottom: 4px;
}

.section-title {
  display: flex;
  gap: 8px;
  align-items: center;
  margin: 8px 0 14px;
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
}

.section-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 14px;
  content: "";
  background: var(--primary-color);
  border-radius: 2px;
}

.collapse-title {
  margin: 0;
}

.advanced-collapse {
  margin-bottom: 8px;
}

.advanced-collapse :deep(.n-collapse-item__header) {
  padding: 8px 0;
}

.advanced-collapse :deep(.n-collapse-item__content-inner) {
  padding: 12px 0 4px;
}

.inline-fields {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  width: 100%;
}

.sub-label {
  flex-shrink: 0;
  font-size: 13px;
  opacity: 0.7;
}

.sub-input {
  width: 180px;
}

.probe-table {
  display: grid;
  grid-template-columns: 40px minmax(200px, 1fr) 92px repeat(3, 66px) 56px;
  gap: 8px 10px;
  align-items: center;
  width: 100%;
}

.probe-th {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  text-align: center;
  white-space: nowrap;
  opacity: 0.6;
}

.probe-th.th-grow {
  padding-left: 8px;
  text-align: left;
}

.probe-rh {
  font-size: 13px;
  font-weight: 500;
}

.kv-table {
  width: 100%;
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.kv-table-head {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 8px 12px;
  font-size: 13px;
  font-weight: 500;
  background: rgba(250, 250, 252, 0.8);
  border-bottom: 1px solid var(--n-border-color, #efeff5);
}

.kv-table-row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 8px 12px;
}

.kv-table-row + .kv-table-row {
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.col-grow {
  flex: 1;
  min-width: 0;
}

.col-mid {
  width: 220px;
}

.col-switch {
  display: flex;
  justify-content: center;
  width: 100px;
}

.col-port {
  width: 100px;
}

.col-action {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: center;
  width: 60px;
}

.row-icon {
  font-size: 18px;
  color: var(--primary-color, #18a058);
  cursor: pointer;
}

.kv-table-add {
  width: 100%;
  border: none;
  border-top: 1px dashed var(--n-border-color, #efeff5);
  border-radius: 0;
}

.toolbar-right {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

/* 表格与 CMDB 模型数据页一致：small 尺寸 + 12px 字号，撑满卡片到底部 */
.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.page :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}

.var-panel {
  width: 100%;
  overflow-x: auto;
}

.var-row {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: max-content;
  margin-bottom: 8px;
}

.var-row--head {
  margin-bottom: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.var-cell {
  flex-shrink: 0;
}

.var-name {
  width: 140px;
}

.var-label {
  width: 110px;
}

.var-type {
  width: 100px;
}

.var-scope {
  width: 96px;
}

.var-default {
  width: 120px;
}

.var-required {
  width: 44px;
  text-align: center;
}

.var-choices {
  width: 150px;
}

.var-desc {
  flex: 1;
  min-width: 140px;
}

.var-op {
  width: 32px;
}

.var-desc-collapse {
  margin-bottom: 12px;
}

.var-desc-collapse :deep(.n-collapse-item__header) {
  padding: 8px 0;
}

.var-desc-collapse :deep(.n-collapse-item__content-inner) {
  padding: 4px 0 8px;
}

.var-desc-header {
  font-size: 13px;
  font-weight: 500;
}

.ph-group-title {
  margin-bottom: 6px;
  font-size: 12px;
  opacity: 0.6;
}

.ph-group-title--sub {
  margin-top: 12px;
}

.mono :deep(textarea) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.tpl-help {
  margin: 2px 0 0;
  font-size: 12px;
  line-height: 1.6;
  opacity: 0.6;
}

.debug-collapse {
  margin-top: 12px;
}

.result-title {
  margin: 12px 0 6px;
  font-size: 13px;
  font-weight: 600;
}

.result-json {
  max-height: 45vh;
  padding: 10px;
  overflow: auto;
  font-size: 12px;
  background: var(--el-fill-color-light, #f5f7fa);
  border-radius: 6px;
}
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.app-template-dialog .n-card-header__main {
  font-size: 15px;
}

.app-template-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.app-template-dialog .n-form-item-feedback {
  font-size: 12px;
}

.app-template-dialog .n-input,
.app-template-dialog .n-base-selection {
  font-size: 13px;
}

/* 单选按钮：选中态改为主题色填充，替代默认的描边样式 */
.app-template-dialog .n-radio-button {
  transition:
    color 0.2s ease,
    background-color 0.2s ease,
    border-color 0.2s ease;
}

.app-template-dialog .n-radio-button.n-radio-button--checked {
  background: var(--primary);
  border-color: var(--primary);
  box-shadow: none;
}

/* 去掉选中态外圈的光晕层（naive 的 focus 环画在 state-border 上，需压过其 :not(:active) 规则的优先级） */
.app-template-dialog
  .n-radio-button.n-radio-button--checked
  .n-radio-button__state-border,
.app-template-dialog
  .n-radio-button.n-radio-button--focus:not(:active)
  .n-radio-button__state-border {
  box-shadow: none;
}

.app-template-dialog .n-radio-button.n-radio-button--checked .n-radio__label {
  font-weight: 500;
  color: #fff;
}

.app-template-dialog .n-radio-button:not(.n-radio-button--checked):hover {
  color: var(--primary);
}
</style>
