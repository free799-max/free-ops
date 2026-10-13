<script setup lang="ts">
import { computed, h, nextTick, onMounted, ref, watch } from "vue";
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
import Sortable from "sortablejs";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import ShellEditor from "@/components/ShellEditor/index.vue";
import CmdbResourceSelect from "../components/CmdbResourceSelect.vue";
import {
  manageConfigExample,
  manageConfigLangLabel
} from "../manageConfigExamples";
import { BUILTIN_VARIABLES } from "../builtinVariables";
import VariableDescTable from "../components/VariableDescTable.vue";
import ContainerTemplateManageModal from "./ContainerTemplateManageModal.vue";
import ResourceTemplateManageModal from "./ResourceTemplateManageModal.vue";
import {
  createAppTemplate,
  deleteAppTemplate,
  getAppTemplates,
  getBaseImages,
  getContainerTemplates,
  getKubeResourceDefaults,
  getResourceMappings,
  getResourceOptions,
  previewAppTemplate,
  updateAppTemplate,
  validateJinjaTemplate,
  type AppContainerTemplate,
  type AppTemplate,
  type AppTemplatePreviewKubeResult,
  type AppTemplateVariable,
  type KubeResourceKind,
  type KubeResourcesConfig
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
  /** type=choice 时的选项数据源（CMDB 资源类型 key），空 = 手动输入 choices */
  resourceKey: string;
  description: string;
  /** 适用范围：all 通用 / server 仅服务器发布 / kube 仅容器发布 */
  scope: "all" | "server" | "kube";
}

interface TemplateForm {
  name: string;
  dev_language: DevLanguage;
  description: string;
  /** 适用区域（CMDB 区域标识），空 = 不限 */
  origin: string;
  /** 适用环境，空 = 不限 */
  env: string;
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
    base_image: string;
    build_command: string;
    dockerfile: string;
    /** 镜像仓库 / K8s 集群（CMDB 资源标识） */
    image_registry: string;
    kube_cluster: string;
    /** 6 种 K8s 资源开关与自定义模板（template 空串 = 用默认模板：平台级自定义优先，其次内置默认） */
    resources: KubeResourcesConfig;
    /** 附加容器：容器模板 name 列表 */
    containers: string[];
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

/** 适用环境选项（与应用发布的环境一致） */
const ENV_OPTIONS = [
  { label: "开发", value: "dev" },
  { label: "测试", value: "test" },
  { label: "预发", value: "staging" },
  { label: "生产", value: "prod" }
];

/** 表单里的适用环境选项：「全部」存空串，应用模板时不限环境 */
const ENV_FORM_OPTIONS = [{ label: "全部", value: "" }, ...ENV_OPTIONS];

/** 适用环境标识值 → 中文名 */
function envLabel(value: string) {
  return ENV_OPTIONS.find(o => o.value === value)?.label || value;
}

/** CMDB 区域标识值 → 中文名（与应用发布页同一数据源） */
const regionLabels = ref<Record<string, string>>({});

/** 中文名（标识值），无中文名时只显示标识值 */
function labeledText(map: Record<string, string>, value: string) {
  const label = map[value];
  return label && label !== value ? `${label}（${value}）` : value;
}

async function loadRegionLabels() {
  try {
    const r = await getResourceOptions("region");
    const map: Record<string, string> = {};
    for (const o of r.data || []) {
      map[o.value] = o.label && o.label !== o.value ? o.label : o.value;
    }
    regionLabels.value = map;
  } catch {
    // 映射未配置时按原值显示
  }
}

/** 资源清单：6 种 K8s 资源（顺序即展示顺序） */
const KUBE_RESOURCE_KINDS: KubeResourceKind[] = [
  "deployment",
  "service",
  "ingress",
  "statefulset",
  "configmap",
  "secret"
];

const KUBE_RESOURCE_LABELS: Record<KubeResourceKind, string> = {
  deployment: "Deployment",
  service: "Service",
  ingress: "Ingress",
  statefulset: "StatefulSet",
  configmap: "ConfigMap",
  secret: "Secret"
};

/** 新建模板的默认资源组合：Deployment / Service 默认启用，模板空 = 用内置默认模板 */
function defaultResources(): KubeResourcesConfig {
  return {
    deployment: { enabled: true, template: "" },
    service: { enabled: true, template: "" },
    ingress: { enabled: false, template: "" },
    statefulset: { enabled: false, template: "" },
    configmap: { enabled: false, template: "" },
    secret: { enabled: false, template: "" }
  };
}

const fmtTime = (v?: string) =>
  v ? dayjs(v).format("YYYY-MM-DD HH:mm:ss") : "-";

// ---------------- 列表 ----------------

const rows = ref<AppTemplate[]>([]);
const loading = ref(false);
const keyword = ref("");
const devLanguageFilter = ref<string>("");
/** 适用范围过滤：区域 / 环境（空 = 不过滤；模板对应列表为空即「不限」时视为匹配） */
const originFilter = ref<string | null>(null);
const envFilter = ref<string | null>(null);

const filteredRows = computed(() => {
  const kw = keyword.value.trim().toLowerCase();
  return rows.value.filter(r => {
    if (devLanguageFilter.value && r.dev_language !== devLanguageFilter.value)
      return false;
    if (originFilter.value && r.origin && r.origin !== originFilter.value)
      return false;
    if (envFilter.value && r.env && r.env !== envFilter.value) return false;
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

function emptyForm(): TemplateForm {
  return {
    name: "",
    dev_language: "java",
    description: "",
    origin: "",
    env: "",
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
      base_image: "",
      build_command: "",
      dockerfile: "",
      image_registry: "",
      kube_cluster: "",
      resources: defaultResources(),
      containers: []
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

/** 可引用的自定义参数选项：配置项选择后以 ${VAR} 形式存储，应用模板时填写；仅容器发布的下拉不列服务器专用参数 */
const varRefOptions = computed(() =>
  form.value.variables
    .filter(v => v.name.trim() && v.scope !== "server")
    .map(v => ({
      label: `\${${v.name.trim()}}`,
      value: `\${${v.name.trim()}}`
    }))
);

/** 自定义参数分组：镜像仓库 / K8s 集群等 CMDB 下拉中可引用 ${VAR} 参数 */
const varRefGroup = computed(() =>
  varRefOptions.value.length
    ? [
        {
          type: "group" as const,
          label: "自定义参数",
          key: "vars",
          children: varRefOptions.value
        }
      ]
    : []
);

/** choice 参数的选项数据源：空 = 手动输入，其余为 CMDB 资源类型 */
const resourceMappingOptions = ref<{ label: string; value: string }[]>([
  { label: "手动输入", value: "" }
]);
let resourceMappingsLoaded = false;

async function loadResourceMappings() {
  if (resourceMappingsLoaded) return;
  resourceMappingsLoaded = true;
  try {
    const r = await getResourceMappings();
    resourceMappingOptions.value = [
      { label: "手动输入", value: "" },
      ...(r.data || []).map(m => ({ label: m.key_label, value: m.key }))
    ];
  } catch {
    // 加载失败时仅保留手动输入
  }
}

// ---------------- 参数定义：拖拽排序 ----------------

const varListEl = ref<HTMLElement | null>(null);
let varSortable: Sortable | null = null;

function destroyVarSortable() {
  varSortable?.destroy();
  varSortable = null;
}

watch(dialog, async show => {
  destroyVarSortable();
  if (!show) return;
  await nextTick();
  if (!varListEl.value) return;
  varSortable = Sortable.create(varListEl.value, {
    animation: 150,
    handle: ".var-drag",
    onEnd: evt => {
      const { oldIndex, newIndex } = evt;
      if (oldIndex == null || newIndex == null || oldIndex === newIndex) return;
      // 还原 sortable 的 DOM 改动，统一由 Vue 依据最新数据重渲染
      (evt.from as HTMLElement).insertBefore(
        evt.item,
        evt.from.children[oldIndex] ?? null
      );
      const moved = form.value.variables.splice(oldIndex, 1)[0];
      form.value.variables.splice(newIndex, 0, moved);
    }
  });
});

/** 变量说明默认折叠 */
const varDescExpanded = ref<string[]>([]);

const nDialog = useDialog();

const rules: FormRules = {
  name: { required: true, message: "请填写模板名称", trigger: "blur" },
  dev_language: { required: true, message: "请选择开发语言", trigger: "change" }
};

// ---------------- 资源清单：自定义模板编辑 ----------------

const resourceTplDialog = ref(false);
const resourceTplKind = ref<KubeResourceKind>("deployment");

/** 有效默认资源模板（平台级自定义优先于内置默认；首次打开弹窗时拉取，缓存全量 6 种） */
const resourceDefaults = ref<Record<KubeResourceKind, string> | null>(null);

async function loadResourceDefaults() {
  if (resourceDefaults.value) return;
  try {
    const r = await getKubeResourceDefaults();
    resourceDefaults.value = r.data || null;
  } catch {
    // 加载失败时退化为空白编辑
  }
}

/** 弹窗编辑缓冲：自定义模板原文，或默认模板的副本 */
const resourceTplText = ref("");

async function openResourceTemplate(kind: KubeResourceKind) {
  resourceTplKind.value = kind;
  resourceTplDialog.value = true;
  await loadResourceDefaults();
  const custom = form.value.kube.resources[kind].template;
  resourceTplText.value =
    custom.trim() || !resourceDefaults.value
      ? custom
      : resourceDefaults.value[kind];
}

/** 当前弹窗内容是否与默认模板一致（一致则保存时仍记为默认模板） */
const resourceTplIsDefault = computed(
  () =>
    !!resourceDefaults.value &&
    resourceTplText.value === resourceDefaults.value[resourceTplKind.value]
);

/** 恢复默认：把编辑内容重置为默认模板副本 */
function resetResourceTemplate() {
  resourceTplText.value = resourceDefaults.value
    ? resourceDefaults.value[resourceTplKind.value]
    : "";
}

/** 完成：未修改默认内容或留空 → 存空串（继续用默认模板），否则存自定义文本；
 *  存自定义文本前先做 Jinja 语法校验（语法错误直接拦截），再校验 ${VAR}
 *  引用是否都已定义，缺失则就地提示可自动补登 */
const resourceTplChecking = ref(false);

async function commitResourceTemplate() {
  const text = resourceTplText.value;
  const kind = resourceTplKind.value;
  const store = () => {
    form.value.kube.resources[kind].template =
      !text.trim() || resourceTplIsDefault.value ? "" : text;
    resourceTplDialog.value = false;
  };
  if (!text.trim() || resourceTplIsDefault.value) {
    store();
    return;
  }
  resourceTplChecking.value = true;
  try {
    const r = await validateJinjaTemplate(text);
    if (r.data?.error) {
      message(`${KUBE_RESOURCE_LABELS[kind]} 模板：${r.data.error}`, {
        type: "error"
      });
      return;
    }
  } catch (e: any) {
    message(e?.message || "模板语法校验失败，请重试", { type: "error" });
    return;
  } finally {
    resourceTplChecking.value = false;
  }
  const defined = new Set([
    ...BUILTIN_VARIABLES.map(v => v.name),
    ...form.value.variables.map(v => v.name.trim()).filter(Boolean)
  ]);
  const missing = [...collectVarRefs(text)].filter(n => !defined.has(n));
  if (!missing.length) {
    store();
    return;
  }
  nDialog.warning({
    title: "存在未定义的参数",
    content: `${KUBE_RESOURCE_LABELS[kind]} 模板引用了未定义的参数：${missing
      .map(n => `\${${n}}`)
      .join("、")}。可自动加入「参数定义」并完成，或取消后手动调整。`,
    positiveText: "自动添加并完成",
    negativeText: "取消",
    onPositiveClick: () => {
      addMissingVariables(missing);
      store();
    }
  });
}

// ---------------- 附加容器：容器模板选项 ----------------

const containerTplOptions = ref<AppContainerTemplate[]>([]);
let containerTplLoaded = false;

async function loadContainerTemplates(force = false) {
  if (containerTplLoaded && !force) return;
  containerTplLoaded = true;
  try {
    const r = await getContainerTemplates();
    containerTplOptions.value = r.data || [];
  } catch {
    // 加载失败时仅不展示选项
  }
}

/** 按 init/sidecar 分组的附加容器选项（value 用 name，模板按名引用） */
const containerSelectOptions = computed(() => {
  const groups = [
    { label: "初始化容器", key: "init", category: "init" },
    { label: "边车容器", key: "sidecar", category: "sidecar" }
  ] as const;
  return groups
    .map(g => ({
      type: "group" as const,
      label: g.label,
      key: g.key,
      children: containerTplOptions.value
        .filter(t => t.category === g.category)
        .map(t => ({
          label: t.description ? `${t.name}（${t.description}）` : t.name,
          value: t.name
        }))
    }))
    .filter(g => g.children.length);
});

/** 容器模板管理弹窗 */
const containerTplDialog = ref(false);

/** 资源模板管理弹窗 */
const resourceTplManageDialog = ref(false);

/** 平台级资源模板变更后，清空默认模板缓存（下次打开「查看/自定义」重新拉取） */
function onResourceTemplatesChanged() {
  resourceDefaults.value = null;
}

function fillFromRow(row: AppTemplate): TemplateForm {
  const base = emptyForm();
  const s = row.server_config || {};
  const k = row.kube_config || {};
  const resources = defaultResources();
  for (const kind of KUBE_RESOURCE_KINDS) {
    const r = k.resources?.[kind];
    if (r && typeof r === "object") {
      resources[kind] = {
        enabled: r.enabled !== false,
        template: typeof r.template === "string" ? r.template : ""
      };
    }
  }
  return {
    ...base,
    name: row.name,
    dev_language: row.dev_language,
    description: row.description || "",
    origin: row.origin || "",
    env: row.env || "",
    variables: (row.variables || []).map(v => ({
      name: v.name,
      label: v.label || "",
      type: v.type,
      default: v.default ?? (v.type === "bool" ? false : ""),
      required: !!v.required,
      choicesText: (v.choices || []).join(","),
      resourceKey: v.resource_key || "",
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
      base_image: k.base_image ?? "",
      build_command: k.build_command ?? "",
      dockerfile: k.dockerfile ?? "",
      image_registry: k.image_registry ?? "",
      kube_cluster: k.kube_cluster ?? "",
      resources,
      containers: Array.isArray(k.containers) ? [...k.containers] : []
    }
  };
}

function openCreate() {
  editing.value = null;
  form.value = emptyForm();
  releaseTab.value = "server";
  debugResult.value = null;
  loadBaseImages();
  loadContainerTemplates();
  loadResourceMappings();
  dialog.value = true;
}

function openEdit(row: AppTemplate) {
  editing.value = row;
  form.value = fillFromRow(row);
  releaseTab.value = "server";
  debugResult.value = null;
  loadBaseImages();
  loadContainerTemplates();
  loadResourceMappings();
  dialog.value = true;
}

function openCopy(row: AppTemplate) {
  editing.value = null;
  form.value = fillFromRow(row);
  form.value.name = `${row.name}-副本`;
  releaseTab.value = "server";
  debugResult.value = null;
  loadBaseImages();
  loadContainerTemplates();
  loadResourceMappings();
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

/** 基础镜像选项：自定义参数（${VAR} 引用）+ 构建环境基础镜像，也可手动输入 */
const baseImageMergedOptions = computed(() => [
  ...(varRefOptions.value.length
    ? [
        {
          type: "group" as const,
          label: "自定义参数",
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
    resourceKey: "",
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

/** 当前发布配置 tab（server/kube），渲染调试跟随它 */
const releaseTab = ref<"server" | "kube">("server");
const debugDialog = ref(false);
const debugParams = ref<Record<string, any>>({});
/** 内置变量：真实发布时由系统注入，调试时手动指定 */
const debugContext = ref<Record<string, any>>({});
const debugResult = ref<Record<string, any> | null>(null);
const debugging = ref(false);

/** 调试时可填的内置变量及演示值（与 build_template_context 注入一致 + IMAGE_TAG） */
const DEBUG_BUILTIN_DEFAULTS: Record<string, string> = {
  PROJECT: "demo-project",
  SYSTEM: "demo-system",
  APP_NAME: "demo-app",
  ORIGIN: "cn-east-1",
  ENV: "test"
};

/** 参数在当前发布类型下是否可见（与真实发布一致：all 通用，server/kube 专用） */
function debugScopeVisible(v: VariableRow) {
  const scope = v.scope ?? "all";
  return scope === "all" || scope === releaseTab.value;
}

const debugVariables = computed(() =>
  form.value.variables.filter(v => v.name.trim() && debugScopeVisible(v))
);

/** 切换发布类型时清空上次结果，避免 server/kube 结果混显 */
watch(releaseTab, () => {
  debugResult.value = null;
});

/** 参数/内置变量变化自动重新渲染（防抖），弹窗打开时才生效 */
let debugTimer: ReturnType<typeof setTimeout> | null = null;
watch(
  [debugParams, debugContext],
  () => {
    if (!debugDialog.value) return;
    if (debugTimer) clearTimeout(debugTimer);
    debugTimer = setTimeout(runPreview, 500);
  },
  { deep: true }
);

function openDebug() {
  const params: Record<string, any> = {};
  for (const v of form.value.variables) {
    if (!v.name.trim() || !debugScopeVisible(v)) continue;
    params[v.name.trim()] = v.default ?? (v.type === "bool" ? false : "");
  }
  debugParams.value = params;
  const ctx: Record<string, any> = {};
  for (const b of BUILTIN_VARIABLES) {
    ctx[b.name] = DEBUG_BUILTIN_DEFAULTS[b.name] ?? "";
  }
  debugContext.value = ctx;
  debugResult.value = null;
  debugDialog.value = true;
  runPreview();
}

async function runPreview() {
  if (!editing.value) return;
  debugging.value = true;
  try {
    const r = await previewAppTemplate(editing.value.id, {
      release_type: releaseTab.value,
      params: debugParams.value,
      context: debugContext.value
    });
    debugResult.value = r.data;
  } catch (e: any) {
    message(e?.message || "渲染失败", { type: "error" });
  } finally {
    debugging.value = false;
  }
}

/** kube 渲染结果：{config, manifest_yaml, documents} */
const debugKubeResult = computed(() =>
  releaseTab.value === "kube" && debugResult.value
    ? (debugResult.value as AppTemplatePreviewKubeResult)
    : null
);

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

/** 服务器发布各字段展示名（用于定位未定义参数的引用位置） */
const SERVER_FIELD_LABELS: Record<string, string> = {
  build_command: "构建命令",
  packet_path: "产物路径",
  release_path: "发布路径",
  restart_command: "重启命令",
  manage_config: "配置文件"
};

/** 容器发布各字段展示名（resources 按资源类型单独标注） */
const KUBE_FIELD_LABELS: Record<string, string> = {
  base_image: "基础镜像",
  build_command: "构建命令",
  dockerfile: "Dockerfile",
  image_registry: "镜像仓库",
  kube_cluster: "K8s 集群",
  containers: "附加容器"
};

/** 扫描 server/kube 配置中引用了但未在「参数定义」里声明的参数（内置变量除外），
 *  返回参数名及其引用位置列表 */
function findMissingVarRefs(): Array<{ name: string; locations: string[] }> {
  const defined = new Set([
    ...BUILTIN_VARIABLES.map(v => v.name),
    ...form.value.variables.map(v => v.name.trim()).filter(Boolean)
  ]);
  const found = new Map<string, Set<string>>();
  const addRefs = (value: unknown, where: string) => {
    for (const n of collectVarRefs(value)) {
      if (defined.has(n)) continue;
      if (!found.has(n)) found.set(n, new Set());
      found.get(n)!.add(where);
    }
  };
  for (const [key, label] of Object.entries(SERVER_FIELD_LABELS)) {
    addRefs(
      form.value.server[key as keyof typeof form.value.server],
      `服务器发布·${label}`
    );
  }
  for (const [key, label] of Object.entries(KUBE_FIELD_LABELS)) {
    addRefs(
      form.value.kube[key as keyof typeof form.value.kube],
      `容器发布·${label}`
    );
  }
  for (const kind of KUBE_RESOURCE_KINDS) {
    const tpl = form.value.kube.resources[kind].template;
    if (tpl.trim()) {
      addRefs(tpl, `容器发布·资源清单 ${KUBE_RESOURCE_LABELS[kind]}`);
    }
  }
  return [...found.entries()].map(([name, locs]) => ({
    name,
    locations: [...locs]
  }));
}

/** 把配置中引用但未声明的参数加入「参数定义」；适用范围按引用位置推断 */
function addMissingVariables(names: string[]) {
  const serverRefs = collectVarRefs(form.value.server);
  const kubeRefs = collectVarRefs(form.value.kube);
  for (const name of names) {
    const scope: VariableRow["scope"] = serverRefs.has(name)
      ? kubeRefs.has(name)
        ? "all"
        : "server"
      : "kube";
    form.value.variables.push({
      name,
      label: "",
      type: "string",
      default: "",
      required: false,
      choicesText: "",
      resourceKey: "",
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
    const detail = missingRefs
      .map(m => `\${${m.name}}（${m.locations.join("、")}）`)
      .join("；");
    nDialog.warning({
      title: "存在未定义的参数",
      content: `配置中引用了未定义的参数：${detail}。可自动加入「参数定义」并继续保存，或取消后手动调整。`,
      positiveText: "自动添加并保存",
      negativeText: "取消",
      onPositiveClick: () => {
        addMissingVariables(missingRefs.map(m => m.name));
        save();
      }
    });
    return;
  }
  const variables: AppTemplateVariable[] = form.value.variables.map(v => ({
    name: v.name.trim(),
    label: v.label.trim(),
    type: v.type,
    default: v.default,
    required: v.required,
    choices:
      v.type === "choice" && !v.resourceKey ? parseChoices(v.choicesText) : [],
    ...(v.type === "choice" && v.resourceKey
      ? { resource_key: v.resourceKey }
      : {}),
    description: v.description.trim(),
    scope: v.scope
  }));
  const k = form.value.kube;
  const server_config = pickConfig(form.value.server);
  const resources: KubeResourcesConfig = {
    deployment: { enabled: false, template: "" },
    service: { enabled: false, template: "" },
    ingress: { enabled: false, template: "" },
    statefulset: { enabled: false, template: "" },
    configmap: { enabled: false, template: "" },
    secret: { enabled: false, template: "" }
  };
  for (const kind of KUBE_RESOURCE_KINDS) {
    resources[kind] = {
      enabled: k.resources[kind].enabled,
      template: k.resources[kind].template.trim()
    };
  }
  const kube_config = pickConfig({
    base_image: k.base_image,
    build_command: k.build_command,
    dockerfile: k.dockerfile,
    image_registry: k.image_registry,
    kube_cluster: k.kube_cluster,
    resources,
    containers: k.containers
  });
  saving.value = true;
  try {
    const data: Partial<AppTemplate> = {
      name: form.value.name.trim(),
      dev_language: form.value.dev_language,
      description: form.value.description,
      origin: form.value.origin,
      env: form.value.env,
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
    width: 180,
    ellipsis: { tooltip: true },
    render: row => row.name || "-"
  },
  {
    title: "开发语言",
    key: "dev_language",
    width: 90,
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
    title: "适用区域",
    key: "origin",
    width: 130,
    align: "center",
    ellipsis: { tooltip: true },
    render: row =>
      row.origin ? labeledText(regionLabels.value, row.origin) : "不限"
  },
  {
    title: "适用环境",
    key: "env",
    width: 90,
    align: "center",
    render: row => (row.env ? envLabel(row.env) : "不限")
  },
  {
    title: "参数个数",
    key: "variables",
    width: 80,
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
    width: 70,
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

onMounted(() => {
  load();
  loadRegionLabels();
});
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
      <CmdbResourceSelect
        :value="originFilter"
        resource-key="region"
        size="small"
        placeholder="适用区域"
        style="width: 160px"
        @update:value="v => (originFilter = (v as string) || null)"
      />
      <n-select
        v-model:value="envFilter"
        clearable
        size="small"
        placeholder="适用环境"
        style="width: 120px"
        :options="ENV_OPTIONS"
      />
      <div class="toolbar-right">
        <n-button size="small" @click="containerTplDialog = true">
          <template #icon>
            <IconifyIconOnline icon="ri:instance-line" />
          </template>
          容器模板
        </n-button>
        <n-button size="small" @click="resourceTplManageDialog = true">
          <template #icon>
            <IconifyIconOnline icon="ri:file-list-3-line" />
          </template>
          资源模板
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
      :scroll-x="1150"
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
          <n-form-item-gi label="适用区域">
            <CmdbResourceSelect
              :value="form.origin"
              resource-key="region"
              :extra-options="[{ label: '全部', value: '' }]"
              placeholder="全部 = 不限区域"
              @update:value="v => (form.origin = (v as string) || '')"
            />
          </n-form-item-gi>
          <n-form-item-gi label="适用环境">
            <n-select
              :value="form.env"
              clearable
              :options="ENV_FORM_OPTIONS"
              placeholder="全部 = 不限环境"
              @update:value="v => (form.env = (v as string) || '')"
            />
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
                <span class="var-cell var-drag" />
                <span class="var-cell var-name">变量名</span>
                <span class="var-cell var-label">展示名</span>
                <span class="var-cell var-type">类型</span>
                <span class="var-cell var-scope">适用范围</span>
                <span class="var-cell var-default">默认值</span>
                <span class="var-cell var-required">必填</span>
                <span class="var-cell var-choices">可选项</span>
                <span class="var-cell var-op" />
              </div>
              <div ref="varListEl">
                <div
                  v-for="(v, idx) in form.variables"
                  :key="idx"
                  class="var-row"
                >
                  <span class="var-cell var-drag" title="拖拽排序">
                    <IconifyIconOnline icon="ri:draggable" />
                  </span>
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
                  <div class="var-cell var-choices">
                    <template v-if="v.type === 'choice'">
                      <n-select
                        v-model:value="v.resourceKey"
                        :options="resourceMappingOptions"
                        placeholder="来源"
                        class="var-choices-source"
                      />
                      <n-input
                        v-if="!v.resourceKey"
                        v-model:value="v.choicesText"
                        placeholder="如 test,prod"
                        class="var-choices-text"
                      />
                    </template>
                    <n-input v-else disabled placeholder="单选类型可配" />
                  </div>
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

        <n-tabs v-model:value="releaseTab" type="line">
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
                    placeholder="选择自定义参数（${VAR}）、基础镜像，或手动输入"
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
                  <CmdbResourceSelect
                    :value="form.kube.image_registry"
                    resource-key="image_registry"
                    :extra-options="varRefGroup"
                    placeholder="选择自定义参数（${VAR}）或镜像仓库（CMDB）"
                    @update:value="
                      v => (form.kube.image_registry = (v as string) || '')
                    "
                  />
                </n-form-item-gi>
                <n-form-item-gi label="K8s 集群">
                  <CmdbResourceSelect
                    :value="form.kube.kube_cluster"
                    resource-key="k8s_cluster"
                    :extra-options="varRefGroup"
                    placeholder="选择自定义参数（${VAR}）或 K8s 集群（CMDB）"
                    @update:value="
                      v => (form.kube.kube_cluster = (v as string) || '')
                    "
                  />
                </n-form-item-gi>
              </n-grid>
            </div>

            <div class="form-section">
              <div class="section-title">
                资源清单
                <n-tooltip :style="{ maxWidth: '340px' }">
                  <template #trigger>
                    <n-icon class="help-icon">
                      <IconifyIconOnline icon="ri:information-line" />
                    </n-icon>
                  </template>
                  勾选需要生成的资源，默认按平台级资源模板渲染，点「查看/自定义」为本模板单独修改。模板支持
                  ${VAR} 占位符与 Jinja
                  语法；副本数、端口等在「参数定义」中声明为自定义参数（如
                  REPLICAS、APP_PORT），在资源模板中直接引用。
                </n-tooltip>
              </div>
              <div class="resource-table">
                <div
                  v-for="kind in KUBE_RESOURCE_KINDS"
                  :key="kind"
                  class="resource-row"
                >
                  <span class="resource-name">
                    {{ KUBE_RESOURCE_LABELS[kind] }}
                  </span>
                  <n-switch
                    v-model:value="form.kube.resources[kind].enabled"
                    size="small"
                  />
                  <n-tag
                    v-if="form.kube.resources[kind].template.trim()"
                    size="small"
                    type="warning"
                    :bordered="false"
                  >
                    自定义
                  </n-tag>
                  <n-tag v-else size="small" :bordered="false">默认模板</n-tag>
                  <n-button
                    size="tiny"
                    secondary
                    @click="openResourceTemplate(kind)"
                  >
                    查看/自定义
                  </n-button>
                </div>
              </div>
            </div>

            <div class="form-section">
              <div class="section-title">附加容器</div>
              <n-select
                v-model:value="form.kube.containers"
                multiple
                filterable
                :options="containerSelectOptions"
                placeholder="选择容器模板，渲染进 Deployment/StatefulSet 的 Pod（在列表页「容器模板」中维护）；挂载的未定义卷自动创建 emptyDir 并挂进业务容器同路径，日志收集路径可在「参数定义」声明 APP_LOG_PATH 调整"
              />
            </div>
          </n-tab-pane>
        </n-tabs>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-tooltip :disabled="!!editing">
            <template #trigger>
              <n-button
                size="small"
                class="mr-auto"
                :disabled="!editing"
                @click="openDebug"
              >
                渲染调试
              </n-button>
            </template>
            保存后可调试
          </n-tooltip>
          <n-button size="small" @click="dialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="debugDialog"
      preset="card"
      :title="`渲染调试（${releaseTab === 'kube' ? '容器' : '服务器'}）`"
      style="width: 900px; max-width: 94vw"
    >
      <n-form
        size="small"
        label-placement="left"
        label-width="130"
        :show-feedback="false"
        class="debug-form"
      >
        <div class="debug-group-title">
          内置变量（真实发布时由系统注入，调试时手动指定）
        </div>
        <n-grid :cols="3" :x-gap="16">
          <n-form-item-gi
            v-for="b in BUILTIN_VARIABLES"
            :key="b.name"
            :label="b.name"
          >
            <n-input
              v-model:value="debugContext[b.name]"
              :placeholder="b.desc"
            />
          </n-form-item-gi>
        </n-grid>
        <template v-if="debugVariables.length">
          <div class="debug-group-title debug-group-title--sub">模板参数</div>
          <n-grid :cols="2" :x-gap="16">
            <n-form-item-gi
              v-for="v in debugVariables"
              :key="v.name"
              :label="`${v.label || v.name}${v.required ? ' *' : ''}`"
            >
              <CmdbResourceSelect
                v-if="v.type === 'choice' && v.resourceKey"
                :value="debugParams[v.name.trim()]"
                :resource-key="v.resourceKey"
                size="small"
                @update:value="
                  val => (debugParams[v.name.trim()] = (val as string) || '')
                "
              />
              <n-select
                v-else-if="v.type === 'choice'"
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
            </n-form-item-gi>
          </n-grid>
        </template>
      </n-form>
      <n-spin :show="debugging">
        <template v-if="debugKubeResult">
          <div class="result-title">
            资源清单
            <n-tag
              v-for="doc in debugKubeResult.documents || []"
              :key="`${doc.kind}/${doc.name}`"
              size="small"
              :bordered="false"
              class="doc-tag"
            >
              {{ doc.kind }} / {{ doc.name }}
            </n-tag>
          </div>
          <ShellEditor
            :model-value="debugKubeResult.manifest_yaml"
            lang="yaml"
            label="MANIFEST"
            readonly
            height="420px"
          />
        </template>
        <template v-else-if="debugResult">
          <div class="result-title">渲染结果</div>
          <pre class="result-json">{{
            JSON.stringify(debugResult, null, 2)
          }}</pre>
        </template>
        <n-empty v-else description="填写参数后自动渲染" class="my-4" />
      </n-spin>
    </n-modal>

    <ContainerTemplateManageModal
      v-model:show="containerTplDialog"
      @changed="loadContainerTemplates(true)"
    />

    <ResourceTemplateManageModal
      v-model:show="resourceTplManageDialog"
      @changed="onResourceTemplatesChanged"
    />

    <n-modal
      v-model:show="resourceTplDialog"
      preset="card"
      :title="`资源模板 - ${KUBE_RESOURCE_LABELS[resourceTplKind]}`"
      style="width: 860px; max-width: 94vw"
    >
      <ShellEditor
        v-model="resourceTplText"
        lang="yaml"
        :lint="false"
        label="YAML + JINJA"
        placeholder="Jinja + YAML 模板文本，支持 ${VAR} 占位符"
        height="70vh"
      />
      <template #footer>
        <div class="dialog-footer">
          <n-tag
            v-if="resourceDefaults"
            size="small"
            :type="resourceTplIsDefault ? 'default' : 'warning'"
            :bordered="false"
            class="mr-auto"
          >
            {{ resourceTplIsDefault ? "默认模板（未修改）" : "已自定义" }}
          </n-tag>
          <n-popconfirm @positive-click="resetResourceTemplate">
            <template #trigger>
              <n-button size="small">恢复默认</n-button>
            </template>
            重置为默认模板内容？
          </n-popconfirm>
          <n-button
            size="small"
            type="primary"
            :loading="resourceTplChecking"
            @click="commitResourceTemplate"
          >
            完成
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
/* 撑满视口剩余高度，让表格紧贴底部（60px 顶栏 + 12/16px 内容 padding） */
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
}

.page :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}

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

.resource-table {
  width: 100%;
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.resource-row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 8px 12px;
}

.resource-row + .resource-row {
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.resource-name {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  font-weight: 500;
}

.doc-tag {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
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

.var-drag {
  width: 24px;
  color: var(--el-text-color-secondary, #909399);
  text-align: center;
  cursor: grab;
}

.var-row--head .var-drag {
  cursor: default;
}

.var-choices {
  display: flex;
  gap: 6px;
  width: 280px;
}

.var-choices > :only-child {
  flex: 1;
}

.var-choices-source {
  flex-shrink: 0;
  width: 110px;
}

.var-choices-text {
  flex: 1;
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

.help-icon {
  font-size: 14px;
  color: var(--text-color-3, #999);
  cursor: help;
}

.mr-auto {
  margin-right: auto;
}

/* show-feedback=false 后表单项无底部间距，这里统一补上 */
.debug-form :deep(.n-form-item) {
  margin-bottom: 14px;
}

.debug-group-title {
  margin: 0 0 12px;
  font-size: 12px;
  font-weight: 600;
  opacity: 0.7;
}

.debug-group-title--sub {
  padding-top: 6px;
  border-top: 1px dashed var(--n-border-color, #efeff5);
}

.result-title {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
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
