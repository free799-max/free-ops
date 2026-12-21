<script setup lang="ts">
import { h, computed, onMounted, reactive, ref, watch } from "vue";
import {
  NA,
  NButton,
  NTag,
  NTooltip,
  useDialog,
  type DataTableColumns,
  type FormInst,
  type FormRules,
  type SelectGroupOption,
  type SelectOption
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  cancelReleaseRecord,
  createReleasePlan,
  executeReleasePlan,
  getAppConfigDetail,
  getAppConfigs,
  getAppGitRefs,
  getPipelines,
  getReleasePlans,
  getReleaseRecords,
  getResourceMappings,
  getResourceOptions,
  type AppConfig,
  type AppConfigDetail,
  type AppDeployConfig,
  type DeployHost,
  type Pipeline,
  type ReleasePlan,
  type ReleaseRecord,
  type ReleaseRecordAction,
  type ReleaseRecordStatus
} from "@/api/cicd";
import ReleaseLogModal from "./ReleaseLogModal.vue";

defineOptions({ name: "CicdAppRelease" });

interface ReleasePlanForm {
  /** 级联辅助：先选项目再选系统 */
  project: string | null;
  /** 系统标识值（同一系统按部署方式区分多条应用配置，提交时解析出配置 id） */
  system: string | null;
  /** 部署方式：server 虚拟机 / kube 容器 */
  releaseType: "server" | "kube" | null;
  pipeline: number | null;
  /** 区域环境组合键：`${origin}-${env}`（提交时按部署配置精确匹配拆分） */
  envKey: string | null;
  /** 部署版本：分支带 `origin/` 前缀（Git Parameter 要求完整引用），标签为原值，允许手输 */
  tagBranch: string | null;
  /** 部署机器：选中的机器组合键 `${resource}::${value}`（仅虚拟机类型） */
  hosts: string[];
  description: string;
}

/** 记录状态 → 文案 + 图标（徽章颜色由 .is-<status> 样式类给出） */
const RECORD_STATUS_MAP: Record<
  ReleaseRecordStatus,
  { label: string; icon: string }
> = {
  pending: { label: "排队中", icon: "ri:time-line" },
  running: { label: "执行中", icon: "ri:loader-4-line" },
  success: { label: "成功", icon: "ri:checkbox-circle-line" },
  failed: { label: "失败", icon: "ri:error-warning-line" },
  unknown: { label: "未知", icon: "ri:question-line" }
};

/** 列表页小标签的状态色（详情区用徽章样式，不走 n-tag） */
const STATUS_TAG_TYPE: Record<ReleaseRecordStatus, any> = {
  pending: "warning",
  running: "info",
  success: "success",
  failed: "error",
  unknown: "default"
};

/** 发布动作 → 中文名 / 标签颜色 */
const ACTION_MAP: Record<ReleaseRecordAction, { label: string; type: any }> = {
  build: { label: "打包", type: "default" },
  release: { label: "发布", type: "success" },
  back: { label: "回退", type: "warning" }
};

/** 发布记录分组：构建打包 / 应用发布 / 版本回退，及每组标题栏的动作按钮 */
const RECORD_GROUPS: {
  action: ReleaseRecordAction;
  title: string;
  actions: ReleaseRecordAction[];
}[] = [
  { action: "build", title: "构建打包", actions: ["build", "release"] },
  { action: "release", title: "应用发布", actions: ["release", "back"] },
  { action: "back", title: "版本回退", actions: ["back"] }
];

/** 动作按钮图标（图标库 remixicon） */
const ACTION_ICONS: Record<ReleaseRecordAction, string> = {
  build: "ri:archive-line",
  release: "ri:rocket-2-line",
  back: "ri:arrow-go-back-line"
};

const RELEASE_TYPE_OPTIONS = [
  { label: "服务器", value: "server" },
  { label: "容器", value: "kube" }
];

/** 环境标识 → 中文名（与应用配置部署环境枚举一致） */
const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

/** 服务器资源类型兜底中文名（资源映射加载失败或未覆盖时用） */
const SERVER_RESOURCE_LABELS: Record<string, string> = {
  vm: "虚拟机",
  physical_machine: "物理机",
  cloud_vm: "云主机"
};

function envLabel(env: string) {
  return ENV_LABELS[env] || env || "-";
}

const blankForm: ReleasePlanForm = {
  project: null,
  system: null,
  releaseType: null,
  pipeline: null,
  envKey: null,
  tagBranch: null,
  hosts: [],
  description: ""
};

const rows = ref<ReleasePlan[]>([]);
const loading = ref(false);
const keyword = ref("");

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
  onUpdatePage(p: number) {
    pagination.page = p;
    load();
  },
  onUpdatePageSize(s: number) {
    pagination.pageSize = s;
    pagination.page = 1;
    load();
  }
});

async function load() {
  loading.value = true;
  try {
    const r = await getReleasePlans({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载发布计划失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

// ---------------- 上线发布 ----------------

const appConfigs = ref<AppConfig[]>([]);
const pipelines = ref<Pipeline[]>([]);

// CMDB 资源标识值 → 中文名（部署区域 / 项目 / 系统）
const regionLabels = ref<Record<string, string>>({});
const projectLabels = ref<Record<string, string>>({});
const systemLabels = ref<Record<string, string>>({});
/** 服务器资源类型（vm/physical_machine/cloud_vm）→ 中文名 */
const resourceTypeLabels = ref<Record<string, string>>({
  ...SERVER_RESOURCE_LABELS
});

/** 中文名（标识值），无中文名时只显示标识值 */
function labeledText(map: Record<string, string>, value: string) {
  const label = map[value];
  return label && label !== value ? `${label}（${value}）` : value || "-";
}

async function loadResourceLabels() {
  const jobs: Array<[string, typeof regionLabels]> = [
    ["region", regionLabels],
    ["project", projectLabels],
    ["system", systemLabels]
  ];
  await Promise.all([
    ...jobs.map(async ([key, target]) => {
      try {
        const r = await getResourceOptions(key);
        const map: Record<string, string> = {};
        for (const o of r.data || []) {
          map[o.value] = o.label && o.label !== o.value ? o.label : o.value;
        }
        target.value = map;
      } catch {
        // 映射未配置时按原值显示
      }
    }),
    (async () => {
      try {
        const r = await getResourceMappings();
        const map: Record<string, string> = { ...SERVER_RESOURCE_LABELS };
        for (const m of r.data || []) {
          map[m.key] = m.key_label || m.default_label || m.key;
        }
        resourceTypeLabels.value = map;
      } catch {
        // 资源映射加载失败时用兜底中文名
      }
    })()
  ]);
}
/** 当前选中应用的部署配置（区域环境选项来源） */
const deployConfigs = ref<AppDeployConfig[]>([]);
/** 当前应用的 Git 分支 / 标签 */
const gitBranches = ref<string[]>([]);
const gitTags = ref<string[]>([]);
const gitRefsLoading = ref(false);

const dialog = ref(false);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<ReleasePlanForm>({ ...blankForm });

const projectOptions = computed(() =>
  [...new Set(appConfigs.value.map(a => a.project).filter(Boolean))].map(p => ({
    label: labeledText(projectLabels.value, p),
    value: p
  }))
);

/** 系统选项：所选项目下的系统按标识值去重（同系统多部署方式只显示一条） */
const systemOptions = computed(() =>
  [
    ...new Set(
      appConfigs.value
        .filter(a => !form.value.project || a.project === form.value.project)
        .map(a => a.system)
        .filter(Boolean)
    )
  ].map(s => ({
    label: labeledText(systemLabels.value, s),
    value: s
  }))
);

/** 部署方式选项：当前项目 + 系统下已配置的 release_type */
const releaseTypeOptions = computed(() =>
  RELEASE_TYPE_OPTIONS.filter(o =>
    appConfigs.value.some(
      a =>
        a.project === form.value.project &&
        a.system === form.value.system &&
        a.release_type === o.value
    )
  )
);

/** 当前选中的应用配置：项目 + 系统 + 部署方式唯一确定 */
const selectedApp = computed(
  () =>
    appConfigs.value.find(
      a =>
        a.project === form.value.project &&
        a.system === form.value.system &&
        a.release_type === form.value.releaseType
    ) || null
);

/** 区域环境分组选项：按 origin 分组（显示区域中文名），子项为环境中文名 */
const envGroupOptions = computed<SelectGroupOption[]>(() => {
  const groups: Record<string, string[]> = {};
  deployConfigs.value.forEach(d => {
    (groups[d.origin] ||= []).push(d.env);
  });
  return Object.entries(groups).map(([origin, envs]) => ({
    type: "group",
    label: regionLabels.value[origin] || origin,
    key: origin,
    children: envs.map(env => ({
      label: envLabel(env),
      value: `${origin}-${env}`
    }))
  }));
});

/** 当前选中的部署配置（区域环境组合键精确匹配） */
const selectedDeployConfig = computed(
  () =>
    deployConfigs.value.find(
      d => `${d.origin}-${d.env}` === form.value.envKey
    ) || null
);

/** 虚拟机类型发布需要选择目标机器 */
const isServerApp = computed(
  () => selectedApp.value?.release_type === "server"
);

/** 机器组合键：标识值在不同资源类型间可能重复（如 IP），带上资源类型 */
function hostKey(t: { resource: string; value: string }) {
  return `${t.resource}::${t.value}`;
}

/** 部署机器分组选项：按资源类型分组（虚拟机 / 物理机 / 云主机） */
const hostGroupOptions = computed<SelectGroupOption[]>(() => {
  const groups: Record<
    string,
    (typeof deployConfigs.value)[number]["deploy_targets"]
  > = {};
  for (const t of selectedDeployConfig.value?.deploy_targets || []) {
    (groups[t.resource] ||= []).push(t);
  }
  return Object.entries(groups).map(([resource, targets]) => ({
    type: "group",
    label: `${resourceTypeLabels.value[resource] || resource}（${targets.length}）`,
    key: resource,
    children: targets.map(t => ({
      label:
        t.label && t.label !== t.value ? `${t.label}（${t.value}）` : t.value,
      value: hostKey(t)
    }))
  }));
});
/** 部署版本分组选项：分支（origin/ 前缀）+ 标签 */
const tagBranchOptions = computed<SelectGroupOption[]>(() => {
  const groups: SelectGroupOption[] = [];
  if (gitBranches.value.length) {
    groups.push({
      type: "group",
      label: "分支",
      key: "branches",
      children: gitBranches.value.map(b => ({
        label: `origin/${b}`,
        value: `origin/${b}`
      }))
    });
  }
  if (gitTags.value.length) {
    groups.push({
      type: "group",
      label: "标签",
      key: "tags",
      children: gitTags.value.map(t => ({ label: t, value: t }))
    });
  }
  return groups;
});

const formRules = computed<FormRules>(() => {
  const r: FormRules = {
    project: { required: true, message: "请选择项目", trigger: "change" },
    system: { required: true, message: "请选择系统", trigger: "change" },
    envKey: {
      validator: () => {
        if (!form.value.releaseType) return new Error("请选择部署方式");
        if (!form.value.envKey) return new Error("请选择区域环境");
        return true;
      },
      trigger: "change"
    },
    hosts: {
      validator: (_rule, value: string[]) => {
        // server 型必须显式选定机器：空 = 一台都不部署，不允许空着提交
        if (!isServerApp.value) return true;
        return Array.isArray(value) && value.length
          ? true
          : new Error("请选择要发布的机器");
      },
      trigger: "change"
    },
    tagBranch: {
      required: true,
      message: "请选择发布版本",
      trigger: ["change", "blur"]
    }
  };
  return r;
});

async function loadMeta() {
  try {
    const r = await getAppConfigs({ page: 1, page_size: 500 });
    appConfigs.value = r.data?.list || [];
  } catch {
    message("加载应用配置失败", { type: "error" });
  }
  try {
    const r = await getPipelines();
    pipelines.value = r.data || [];
  } catch {
    message("加载流水线失败", { type: "error" });
  }
}

async function loadDeployConfigs(appId: number) {
  try {
    const r = await getAppConfigDetail(appId);
    deployConfigs.value = r.data?.deploy_configs || [];
  } catch {
    deployConfigs.value = [];
    message("加载部署配置失败", { type: "error" });
  }
}

/** 拉取应用 Git 分支 / 标签；失败不阻塞，部署版本允许手动输入 */
async function loadGitRefs(appId: number) {
  gitRefsLoading.value = true;
  try {
    const r = await getAppGitRefs(appId);
    gitBranches.value = r.data?.branches || [];
    gitTags.value = r.data?.tags || [];
  } catch (e: any) {
    gitBranches.value = [];
    gitTags.value = [];
    message(e?.message || "标签分支加载失败，可手动输入", { type: "error" });
  } finally {
    gitRefsLoading.value = false;
  }
}

function onProjectChange() {
  form.value.system = null;
  form.value.releaseType = null;
}

function onSystemChange() {
  form.value.releaseType = null;
  // 只有一种部署方式时自动选中
  if (releaseTypeOptions.value.length === 1) {
    form.value.releaseType = releaseTypeOptions.value[0].value as
      | "server"
      | "kube";
  }
}

/** 应用配置（项目+系统+部署方式）变化：清空下游字段并按新配置加载部署配置与 Git 引用 */
watch(
  () => selectedApp.value?.id,
  id => {
    form.value.pipeline = id ? (selectedApp.value?.pipeline ?? null) : null;
    form.value.envKey = null;
    form.value.tagBranch = null;
    form.value.hosts = [];
    deployConfigs.value = [];
    gitBranches.value = [];
    gitTags.value = [];
    if (id) {
      loadDeployConfigs(id);
      loadGitRefs(id);
    }
  }
);

/** 切换区域环境：清空已选机器，手动选择目标机器 */
function onEnvKeyChange() {
  form.value.hosts = [];
}

function openCreate() {
  form.value = { ...blankForm, hosts: [] };
  deployConfigs.value = [];
  gitBranches.value = [];
  gitTags.value = [];
  dialog.value = true;
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  if (!selectedApp.value) {
    message("请选择系统与部署方式", { type: "warning" });
    return;
  }
  const envKey = form.value.envKey || "";
  // 优先按部署配置精确匹配（区域名可能含 -）；兜底按最后一个 - 拆分，
  // 环境枚举 dev/test/staging/prod 本身不含 -
  const dc = deployConfigs.value.find(d => `${d.origin}-${d.env}` === envKey);
  const sep = envKey.lastIndexOf("-");
  const origin = dc?.origin ?? (sep >= 0 ? envKey.slice(0, sep) : "");
  const env = dc?.env ?? (sep >= 0 ? envKey.slice(sep + 1) : "");
  saving.value = true;
  try {
    // 分支按 Jenkins Git Parameter 的要求传完整引用 origin/xxx
    // （标签保持原值）；手动输入的纯分支名也补上前缀
    let tagBranch = form.value.tagBranch || "";
    if (gitBranches.value.includes(tagBranch)) {
      tagBranch = `origin/${tagBranch}`;
    }
    const data: Partial<ReleasePlan> = {
      app: selectedApp.value.id,
      pipeline: form.value.pipeline,
      origin,
      env,
      tag_branch: tagBranch,
      // 虚拟机类型：把选中的机器组合键映射回部署目标快照
      deploy_hosts: isServerApp.value
        ? (dc?.deploy_targets || [])
            .filter(t => form.value.hosts.includes(hostKey(t)))
            .map(t => ({
              resource: t.resource,
              value: t.value,
              label: t.label
            }))
        : [],
      description: form.value.description
    };
    const r = await createReleasePlan(data);
    // 创建发布单后立即触发一次执行：测试等环境直接发布，生产只打包
    const plan = r.data;
    if (plan?.id) {
      const isProd = env === "prod";
      try {
        await executeReleasePlan(plan.id, {
          action: isProd ? "build" : "release"
        });
        message(isProd ? "已创建发布单并触发打包" : "已创建并触发发布", {
          type: "success"
        });
      } catch (e: any) {
        message(`发布单已创建，但触发失败：${e?.message || "未知错误"}`, {
          type: "warning",
          duration: 5000
        });
      }
    } else {
      message("已保存", { type: "success" });
    }
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

// ---------------- 执行动作（打包 / 发布 / 回退） ----------------

const actionDialog = ref(false);
const actionType = ref<ReleaseRecordAction>("release");
const actionSaving = ref(false);
/** 部署版本：生产固定为发布单版本；测试等环境任选；回退选历史版本 */
const actionVersion = ref<string | null>(null);
/** 部署机器：选中的机器组合键 `${resource}::${value}` */
const actionHosts = ref<string[]>([]);
/** 回退可选的历史版本（同应用同区域同环境的发布单版本） */
const backVersionOptions = ref<{ label: string; value: string }[]>([]);
/** 非生产环境任选版本时的分支 / 标签 */
const actionGitBranches = ref<string[]>([]);
const actionGitTags = ref<string[]>([]);
const actionMetaLoading = ref(false);

/** 动作弹窗的版本选项：回退为历史版本平铺列表；非生产为分支 + 标签分组 */
const actionVersionOptions = computed<(SelectOption | SelectGroupOption)[]>(
  () => {
    if (actionType.value === "back") return backVersionOptions.value;
    const groups: SelectGroupOption[] = [];
    if (actionGitBranches.value.length) {
      groups.push({
        type: "group",
        label: "分支",
        key: "branches",
        children: actionGitBranches.value.map(b => ({
          label: `origin/${b}`,
          value: `origin/${b}`
        }))
      });
    }
    if (actionGitTags.value.length) {
      groups.push({
        type: "group",
        label: "标签",
        key: "tags",
        children: actionGitTags.value.map(t => ({ label: t, value: t }))
      });
    }
    return groups;
  }
);

/** 虚拟机类型的发布 / 回退需要选择目标服务器 */
const actionNeedHosts = computed(
  () =>
    planAppDetail.value?.release_type === "server" &&
    ["release", "back"].includes(actionType.value)
);

/** 动作弹窗的机器分组选项：来自当前计划匹配到的部署配置 */
const actionHostGroupOptions = computed<SelectGroupOption[]>(() => {
  const groups: Record<string, AppDeployConfig["deploy_targets"]> = {};
  for (const t of planDeployConfig.value?.deploy_targets || []) {
    (groups[t.resource] ||= []).push(t);
  }
  return Object.entries(groups).map(([resource, targets]) => ({
    type: "group",
    label: `${resourceTypeLabels.value[resource] || resource}（${targets.length}）`,
    key: resource,
    children: targets.map(t => ({
      label:
        t.label && t.label !== t.value ? `${t.label}（${t.value}）` : t.value,
      value: hostKey(t)
    }))
  }));
});

/** 打开动作弹窗：版本与机器的默认值按动作与环境规则初始化 */
function openAction(action: ReleaseRecordAction) {
  const plan = recordPlan.value;
  if (!plan) return;
  actionType.value = action;
  actionDialog.value = true;
  // 机器默认勾选发布计划选定的机器
  actionHosts.value = (plan.deploy_hosts || []).map(hostKey);
  backVersionOptions.value = [];
  actionGitBranches.value = [];
  actionGitTags.value = [];
  if (action === "back") {
    actionVersion.value = null;
    loadBackVersions(plan);
  } else {
    actionVersion.value = plan.tag_branch || null;
    // 非生产环境可任选版本，需要分支 / 标签列表；生产固定版本不必加载
    if (!isProdPlan.value) loadActionGitRefs(plan.app);
  }
}

/** 回退可选版本 = 同应用同区域同环境的发布单版本（排除当前版本） */
async function loadBackVersions(plan: ReleasePlan) {
  actionMetaLoading.value = true;
  try {
    const r = await getReleasePlans({
      app: plan.app,
      origin: plan.origin,
      env: plan.env,
      page_size: 100
    });
    const tags = [
      ...new Set(
        (r.data?.list || [])
          .map(p => p.tag_branch)
          .filter(t => t && t !== plan.tag_branch)
      )
    ];
    backVersionOptions.value = tags.map(t => ({ label: t, value: t }));
  } catch (e: any) {
    message(e?.message || "加载历史版本失败", { type: "error" });
  } finally {
    actionMetaLoading.value = false;
  }
}

/** 非生产环境的 Git 分支 / 标签；失败不阻塞，允许手动输入 */
async function loadActionGitRefs(appId: number) {
  actionMetaLoading.value = true;
  try {
    const r = await getAppGitRefs(appId);
    actionGitBranches.value = r.data?.branches || [];
    actionGitTags.value = r.data?.tags || [];
  } catch (e: any) {
    message(e?.message || "标签分支加载失败，可手动输入", { type: "error" });
  } finally {
    actionMetaLoading.value = false;
  }
}

async function confirmAction() {
  const plan = recordPlan.value;
  if (!plan) return;
  if (!actionVersion.value) {
    message("请选择部署版本", { type: "warning" });
    return;
  }
  if (actionNeedHosts.value && !actionHosts.value.length) {
    message("请选择要部署的服务器", { type: "warning" });
    return;
  }
  actionSaving.value = true;
  try {
    const data: {
      action: ReleaseRecordAction;
      tag_branch?: string;
      deploy_hosts?: DeployHost[];
    } = { action: actionType.value };
    // 版本：生产打包/发布固定为发布单版本（后端强制），其余传所选版本；
    // 手输的纯分支名补上 origin/ 前缀（Git Parameter 要求完整引用）
    if (actionType.value === "back" || !isProdPlan.value) {
      let tag = actionVersion.value;
      if (actionGitBranches.value.includes(tag)) tag = `origin/${tag}`;
      data.tag_branch = tag;
    }
    if (actionNeedHosts.value) {
      const targets = planDeployConfig.value?.deploy_targets || [];
      data.deploy_hosts = targets
        .filter(t => actionHosts.value.includes(hostKey(t)))
        .map(t => ({ resource: t.resource, value: t.value, label: t.label }));
    }
    await executeReleasePlan(plan.id, data);
    message(`已触发${ACTION_MAP[actionType.value].label}`, {
      type: "success"
    });
    actionDialog.value = false;
    loadRecords();
    load();
  } catch (e: any) {
    message(e?.message || "触发失败", { type: "error", duration: 5000 });
  } finally {
    actionSaving.value = false;
  }
}

// ---------------- 发布记录 ----------------

const recordDrawer = ref(false);
const recordPlan = ref<ReleasePlan | null>(null);
const records = ref<ReleaseRecord[]>([]);
const recordsLoading = ref(false);
/** 计划对应的应用详情（部署配置展示用） */
const planAppDetail = ref<AppConfigDetail | null>(null);
const planDetailLoading = ref(false);
/** 有排队/执行中的记录时每 5s 静默刷新 */
let recordsTimer: ReturnType<typeof setInterval> | null = null;

async function loadRecords(silent = false) {
  if (!recordPlan.value) return;
  if (!silent) recordsLoading.value = true;
  try {
    const r = await getReleaseRecords({ plan: recordPlan.value.id });
    records.value = r.data?.list || [];
  } catch (e: any) {
    if (!silent) message(e?.message || "加载发布记录失败", { type: "error" });
  } finally {
    recordsLoading.value = false;
    syncRecordsTimer();
  }
}

/** 存在进行中记录且抽屉打开时启动定时刷新，否则停止 */
function syncRecordsTimer() {
  const active =
    recordDrawer.value &&
    records.value.some(r => r.status === "pending" || r.status === "running");
  if (active && !recordsTimer) {
    recordsTimer = setInterval(() => loadRecords(true), 5000);
  } else if (!active && recordsTimer) {
    clearInterval(recordsTimer);
    recordsTimer = null;
  }
}

watch(recordDrawer, v => {
  if (!v && recordsTimer) {
    clearInterval(recordsTimer);
    recordsTimer = null;
  }
});

async function loadPlanAppDetail(appId: number) {
  planDetailLoading.value = true;
  try {
    const r = await getAppConfigDetail(appId);
    planAppDetail.value = r.data || null;
  } catch {
    planAppDetail.value = null;
  } finally {
    planDetailLoading.value = false;
  }
}

function openRecords(row: ReleasePlan) {
  recordPlan.value = row;
  recordDrawer.value = true;
  planAppDetail.value = null;
  loadRecords();
  loadPlanAppDetail(row.app);
}

/** 当前计划的部署配置（按区域环境匹配，匹配不到取不到配置） */
const planDeployConfig = computed(
  () =>
    planAppDetail.value?.deploy_configs.find(
      d =>
        d.origin === recordPlan.value?.origin && d.env === recordPlan.value?.env
    ) || null
);

/** 部署类型中文名（虚拟机 / 容器） */
function releaseTypeLabel(type?: string) {
  return RELEASE_TYPE_OPTIONS.find(o => o.value === type)?.label || type || "-";
}

/** 部署配置默认折叠，点击「展开配置」查看（参考 veops 发布详情） */
const configExpanded = ref(false);

/** 记录实际部署的机器列表：快照优先，兼容旧记录从触发参数 DEPLOY_HOSTS 取 */
function recordHosts(rec: ReleaseRecord): string[] {
  const hosts = rec.deploy_hosts || [];
  if (hosts.length) return hosts.map(h => h.label || h.value);
  const raw = rec.params?.DEPLOY_HOSTS;
  return typeof raw === "string" ? raw.split(",").filter(Boolean) : [];
}

// ---------------- 发布日志 ----------------

const logShow = ref(false);
const logRecord = ref<ReleaseRecord | null>(null);

function openLog(rec: ReleaseRecord) {
  logRecord.value = rec;
  logShow.value = true;
}

/** 日志轮询到达终态后刷新记录列表（状态/完成时间） */
function onLogFinished() {
  loadRecords(true);
}

/** 当前计划是否生产环境（生产 = 先打包再发布，可回退） */
const isProdPlan = computed(() => recordPlan.value?.env === "prod");

/** 已有成功的打包记录（生产发布的前置条件） */
const hasSuccessBuild = computed(() =>
  records.value.some(r => r.action === "build" && r.status === "success")
);

/** 已有成功的发布记录（回退的前置条件） */
const hasSuccessRelease = computed(() =>
  records.value.some(r => r.action === "release" && r.status === "success")
);

/** 记录按时间倒序平铺（用于空态判断）；分组展示见 recordGroups */
const sortedRecords = computed(() =>
  [...records.value].sort((a, b) => b.id - a.id)
);

/** 发布记录按动作分组：构建打包 / 应用发布 / 版本回退，各组内按时间倒序；
 *  没有记录的组不展示；每组标题栏的动作按钮按当前环境可触发动作过滤 */
const recordGroups = computed(() => {
  const sorted = sortedRecords.value;
  return RECORD_GROUPS.filter(g => headerActions.value.includes(g.action))
    .map(g => {
      const list = sorted.filter(r => r.action === g.action);
      return {
        ...g,
        buttons: g.actions.filter(a => headerActions.value.includes(a)),
        list,
        avgDuration: groupAvgDuration(list)
      };
    })
    .filter(g => g.list.length);
});

/** 记录区块头部的可触发动作：生产 = 打包/发布/回退，其余环境直接发布 */
const headerActions = computed((): ReleaseRecordAction[] =>
  isProdPlan.value ? ["build", "release", "back"] : ["release"]
);

/** 每组默认展示的记录条数，超出折叠；达到上限后该组动作按钮禁止再触发 */
const RECORD_VISIBLE_COUNT = 10;
const RECORD_MAX_COUNT = 20;

/** 各分组的「展开更早记录」状态（key = 动作） */
const expandedGroups = ref<Record<string, boolean>>({});

/** 分组内可见记录：未展开只显示最新 RECORD_VISIBLE_COUNT 条 */
function visibleGroupRecords(group: {
  action: ReleaseRecordAction;
  list: ReleaseRecord[];
}) {
  return expandedGroups.value[group.action]
    ? group.list
    : group.list.slice(0, RECORD_VISIBLE_COUNT);
}

/** 动作按钮禁用规则：生产发布需先打包成功，回退需先发布成功；
 *  该组记录达上限（20 条）后禁止再触发新动作 */
function actionDisabled(action: ReleaseRecordAction, count = 0) {
  if (count >= RECORD_MAX_COUNT) return true;
  if (action === "release") return isProdPlan.value && !hasSuccessBuild.value;
  if (action === "back") return !hasSuccessRelease.value;
  return false;
}

function actionDisabledTip(action: ReleaseRecordAction, count = 0) {
  if (count >= RECORD_MAX_COUNT)
    return `该分组记录已达 ${RECORD_MAX_COUNT} 条上限，不能再触发，请先清理历史记录`;
  if (!actionDisabled(action, count)) return "";
  return action === "release"
    ? "生产发布前需要先完成一次成功的打包"
    : "回退前需要先完成一次成功的发布";
}

/** 动作按钮层级：发布为主按钮（实心），打包描边、回退警示色描边 */
function actionButtonType(action: ReleaseRecordAction) {
  if (action === "release") return "primary";
  if (action === "back") return "warning";
  return "default";
}

/** 排队/执行中才可取消 */
function canCancel(rec: ReleaseRecord) {
  return rec.status === "pending" || rec.status === "running";
}

function canViewLog(rec: ReleaseRecord) {
  return Boolean(
    rec.log_complete || rec.jenkins_build_url || rec.jenkins_queue_url
  );
}

const nDialog = useDialog();
const cancelingId = ref<number | null>(null);

function cancelRecord(rec: ReleaseRecord) {
  nDialog.warning({
    title: "取消发布",
    content: `确定取消这次${ACTION_MAP[rec.action].label}（${
      rec.tag_branch || "-"
    }）吗？`,
    positiveText: "确定取消",
    negativeText: "再想想",
    onPositiveClick: async () => {
      cancelingId.value = rec.id;
      try {
        const r = await cancelReleaseRecord(rec.id);
        if (r.data) Object.assign(rec, r.data);
        message("已取消", { type: "success" });
      } catch (e: any) {
        message(e?.message || "取消失败", { type: "error" });
      } finally {
        cancelingId.value = null;
      }
      syncRecordsTimer();
    }
  });
}

/** 相对时间（悬浮 title 展示绝对时间），超过 7 天直接给日期 */
function relativeTime(t: string | null) {
  if (!t) return "";
  const diff = dayjs().diff(dayjs(t), "second");
  if (diff < 60) return "刚刚";
  if (diff < 3600) return `${Math.floor(diff / 60)} 分钟前`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} 小时前`;
  if (diff < 7 * 86400) return `${Math.floor(diff / 86400)} 天前`;
  return dayjs(t).format("MM-DD HH:mm");
}

/** 记录耗时（秒）：触发 → 完成；执行中算到当前时间（记录 5s 轮询会带动刷新） */
function durationSeconds(rec: ReleaseRecord) {
  if (!rec.triggered_at) return 0;
  const end = rec.finished_at
    ? dayjs(rec.finished_at)
    : rec.status === "running"
      ? dayjs()
      : null;
  if (!end) return 0;
  return Math.max(0, end.diff(dayjs(rec.triggered_at), "second"));
}

/** 耗时格式化：秒 / 分秒 / 小时分 */
function formatDurationSec(sec: number) {
  if (sec < 60) return `${sec} 秒`;
  if (sec < 3600)
    return `${Math.floor(sec / 60)} 分 ${String(sec % 60).padStart(2, "0")} 秒`;
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return m ? `${h} 小时 ${m} 分` : `${h} 小时`;
}

/** 部署时长文案 */
function recordDuration(rec: ReleaseRecord) {
  const sec = durationSeconds(rec);
  return sec ? formatDurationSec(sec) : "";
}

/** 组内已完成记录的平均耗时（秒），作执行中记录的进度估算基准 */
function groupAvgDuration(list: ReleaseRecord[]): number {
  const ds = list
    .filter(r => r.finished_at)
    .map(durationSeconds)
    .filter(d => d > 0);
  return ds.length ? ds.reduce((a, b) => a + b, 0) / ds.length : 0;
}

/** 进度条百分比：完成 = 100%；执行中 = 已运行 ÷ 本组历史平均耗时，
 *  封顶 95%（无历史时满格示意）；排队中 = 0 */
function progressPercent(rec: ReleaseRecord, avgDuration: number) {
  if (rec.status === "pending") return 0;
  if (rec.status !== "running") return 100;
  if (!avgDuration) return 100;
  return Math.min(
    95,
    Math.max(8, Math.round((durationSeconds(rec) / avgDuration) * 100))
  );
}

/** 进度条悬浮说明 */
function progressTip(rec: ReleaseRecord, avgDuration: number) {
  if (rec.status === "pending") return "排队中，尚未开始执行";
  if (rec.status === "running") {
    return avgDuration
      ? `已运行 ${recordDuration(rec)}，历史平均约 ${formatDurationSec(Math.round(avgDuration))}，进度为估算`
      : "执行中，暂无历史耗时可参考";
  }
  const d = durationSeconds(rec);
  return d ? `已完成，耗时 ${formatDurationSec(d)}` : "";
}

/** 排队超过 30 分钟视为长等待：时间字段加警示样式并给出提示文案 */
const PENDING_WARN_SECONDS = 30 * 60;

function pendingTooLong(rec: ReleaseRecord) {
  return (
    rec.status === "pending" &&
    !!rec.triggered_at &&
    dayjs().diff(dayjs(rec.triggered_at), "second") > PENDING_WARN_SECONDS
  );
}

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

const DetailIcon = useRenderIcon("ri:history-line");
const CancelApprovalIcon = useRenderIcon("ri:arrow-go-back-line");
const CloseReleaseIcon = useRenderIcon("ri:close-circle-line");

const columns: DataTableColumns<ReleasePlan> = [
  {
    title: "发布项目名",
    key: "project",
    width: 160,
    ellipsis: { tooltip: true },
    render: row => labeledText(projectLabels.value, row.project)
  },
  {
    title: "发布系统名",
    key: "system",
    width: 160,
    ellipsis: { tooltip: true },
    render: row => labeledText(systemLabels.value, row.system)
  },
  {
    title: "标签分支",
    key: "tag_branch",
    width: 150,
    ellipsis: { tooltip: true },
    render: row =>
      row.tag_branch
        ? h(NA, { style: "cursor: text" }, { default: () => row.tag_branch })
        : "-"
  },
  {
    title: "部署区域",
    key: "origin",
    width: 100,
    align: "center",
    render: row => regionLabels.value[row.origin] || row.origin || "-"
  },
  {
    title: "部署环境",
    key: "env",
    width: 100,
    align: "center",
    render: row => envLabel(row.env)
  },
  {
    title: "部署状态",
    key: "latest_record",
    width: 130,
    align: "center",
    render: row => {
      const rec = row.latest_record;
      if (!rec) return "-";
      const s = RECORD_STATUS_MAP[rec.status] || {
        label: rec.status,
        icon: ""
      };
      return h(
        NTag,
        { size: "small", type: STATUS_TAG_TYPE[rec.status] || "default" },
        { default: () => s.label }
      );
    }
  },
  {
    title: "发布申请人",
    key: "created_by_name",
    width: 120,
    render: row => row.created_by_name || "-"
  },
  {
    title: "创建时间",
    key: "created_at",
    width: 160,
    render: row => formatTime(row.created_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 112,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "发布详情",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "info",
                  onClick: () => openRecords(row)
                },
                { icon: () => h(DetailIcon) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "取消审批",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "warning",
                  onClick: () => message("取消审批功能开发中")
                },
                { icon: () => h(CancelApprovalIcon) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "关闭发布",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "error",
                  onClick: () => message("关闭发布功能开发中")
                },
                { icon: () => h(CloseReleaseIcon) }
              )
          }
        )
      ])
  }
];

onMounted(() => {
  load();
  loadMeta();
  loadResourceLabels();
});
</script>

<template>
  <div class="page">
    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="模糊搜索"
        style="width: 260px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-button size="small" @click="search">查询</n-button>
      <div class="toolbar-right">
        <n-button type="primary" size="small" @click="openCreate">
          上线发布
        </n-button>
      </div>
    </div>

    <n-data-table
      remote
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      :scroll-x="1272"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="app-release-dialog"
      title="应用上线发布"
      style="width: 680px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="formRules"
        size="small"
        label-placement="left"
        label-width="80px"
      >
        <n-form-item label="项目" path="project">
          <n-select
            v-model:value="form.project"
            clearable
            filterable
            :options="projectOptions"
            placeholder="选择项目"
            @update:value="onProjectChange"
          />
        </n-form-item>
        <n-form-item label="系统" path="system">
          <n-select
            v-model:value="form.system"
            clearable
            filterable
            :options="systemOptions"
            :placeholder="form.project ? '选择系统' : '请先选择项目'"
            @update:value="onSystemChange"
          />
        </n-form-item>
        <n-form-item label="区域环境" path="envKey">
          <div class="origin-env-row">
            <n-select
              v-model:value="form.releaseType"
              class="release-type-select"
              clearable
              :disabled="!form.system"
              :options="releaseTypeOptions"
              :placeholder="form.system ? '部署方式' : '请先选择系统'"
            />
            <n-select
              v-model:value="form.envKey"
              class="origin-env-select"
              clearable
              filterable
              :options="envGroupOptions"
              :placeholder="
                form.releaseType ? '选择区域环境' : '请先选择部署方式'
              "
              @update:value="onEnvKeyChange"
            />
          </div>
        </n-form-item>
        <n-form-item label="部署版本" path="tagBranch">
          <n-select
            v-model:value="form.tagBranch"
            clearable
            filterable
            tag
            :loading="gitRefsLoading"
            :options="tagBranchOptions"
            :placeholder="
              selectedApp
                ? '选择需要发版的标签和分支，可手动输入'
                : '请先选择系统与部署方式'
            "
          />
        </n-form-item>
        <n-form-item v-if="isServerApp" label="部署机器" path="hosts">
          <div class="hosts-field">
            <n-select
              v-model:value="form.hosts"
              multiple
              clearable
              filterable
              :options="hostGroupOptions"
              :max-tag-count="3"
              :placeholder="
                form.envKey ? '选择要发布的机器' : '请先选择区域环境'
              "
            />
            <div
              v-if="form.envKey && !hostGroupOptions.length"
              class="hosts-empty-hint"
            >
              该环境未解析到部署机器，请先在应用配置中维护部署目标
            </div>
          </div>
        </n-form-item>

        <n-form-item label="部署说明">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :autosize="{ minRows: 3, maxRows: 7 }"
            placeholder="应用发布版本说明"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="dialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            确认
          </n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="actionDialog"
      preset="card"
      class="app-release-dialog action-dialog"
      :title="ACTION_MAP[actionType].label"
      style="width: 460px; max-width: calc(100vw - 32px)"
    >
      <n-form
        size="small"
        label-placement="left"
        label-width="80px"
        :show-feedback="false"
      >
        <n-form-item label="部署版本">
          <!-- 生产打包/发布：固定为发布单版本，不可改 -->
          <n-input
            v-if="isProdPlan && actionType !== 'back'"
            :value="recordPlan?.tag_branch || ''"
            disabled
          />
          <n-select
            v-else
            v-model:value="actionVersion"
            filterable
            tag
            :loading="actionMetaLoading"
            :options="actionVersionOptions"
            :placeholder="
              actionType === 'back'
                ? '选择要回退到的历史版本（同应用同区域同环境）'
                : '选择需要发布的标签和分支，可手动输入'
            "
          />
        </n-form-item>
        <n-form-item v-if="actionNeedHosts" label="部署服务器">
          <div class="hosts-field">
            <n-select
              v-model:value="actionHosts"
              multiple
              clearable
              filterable
              :options="actionHostGroupOptions"
              :max-tag-count="3"
              placeholder="选择本次要部署的服务器"
            />
            <div v-if="!actionHostGroupOptions.length" class="hosts-empty-hint">
              该环境未解析到部署机器，请先在应用配置中维护部署目标
            </div>
          </div>
        </n-form-item>
      </n-form>
      <n-empty
        v-if="
          actionType === 'back' &&
          !actionMetaLoading &&
          !backVersionOptions.length
        "
        description="暂无历史版本可回退"
        style="margin-top: 8px"
      />
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="actionDialog = false">取消</n-button>
          <n-button
            size="small"
            :type="actionType === 'back' ? 'warning' : 'primary'"
            :disabled="!actionVersion"
            :loading="actionSaving"
            @click="confirmAction"
          >
            确认{{
              actionType === "release" ? "" : ACTION_MAP[actionType].label
            }}
          </n-button>
        </div>
      </template>
    </n-modal>

    <n-drawer v-model:show="recordDrawer" :width="1080">
      <n-drawer-content title="发布详情" closable>
        <template v-if="recordPlan">
          <div class="section-title">发布信息</div>
          <n-descriptions
            bordered
            size="small"
            :column="3"
            label-placement="left"
            :label-style="{ width: '90px' }"
          >
            <n-descriptions-item label="项目">
              {{ labeledText(projectLabels, recordPlan.project) }}
            </n-descriptions-item>
            <n-descriptions-item label="系统">
              {{ labeledText(systemLabels, recordPlan.system) }}
            </n-descriptions-item>
            <n-descriptions-item label="部署类型">
              {{ releaseTypeLabel(planAppDetail?.release_type) }}
            </n-descriptions-item>
            <n-descriptions-item label="部署区域">
              {{ regionLabels[recordPlan.origin] || recordPlan.origin }}
            </n-descriptions-item>
            <n-descriptions-item label="部署环境">
              {{ envLabel(recordPlan.env) }}
            </n-descriptions-item>
            <n-descriptions-item label="部署版本">
              {{ recordPlan.tag_branch || "-" }}
            </n-descriptions-item>
            <n-descriptions-item label="申请人">
              {{ recordPlan.created_by_name || "-" }}
            </n-descriptions-item>
            <n-descriptions-item label="创建时间">
              {{ formatTime(recordPlan.created_at) }}
            </n-descriptions-item>
            <n-descriptions-item label="部署配置">
              <n-a @click="configExpanded = !configExpanded">
                {{ configExpanded ? "收起配置" : "展开配置" }}
              </n-a>
            </n-descriptions-item>
          </n-descriptions>
          <!-- 部署说明可能很长：独立单列一行（naive-ui descriptions 不换行，
               行尾 span 会被截断），最多 2 行，悬浮看全文 -->
          <n-descriptions
            bordered
            size="small"
            :column="1"
            label-placement="left"
            :label-style="{ width: '90px' }"
            class="desc-block"
          >
            <n-descriptions-item label="部署说明">
              <n-ellipsis :line-clamp="2" class="desc-ellipsis">
                {{ recordPlan.description || "-" }}
              </n-ellipsis>
            </n-descriptions-item>
          </n-descriptions>

          <!-- 部署配置默认折叠，由发布信息表格末位的「展开配置」切换 -->
          <n-collapse-transition :show="configExpanded">
            <div class="section-title">部署配置</div>
            <n-spin :show="planDetailLoading">
              <template v-if="planDeployConfig">
                <n-descriptions
                  bordered
                  size="small"
                  :column="2"
                  label-placement="left"
                >
                  <template v-if="planAppDetail?.release_type !== 'kube'">
                    <n-descriptions-item label="部署包路径">
                      <code>{{ planDeployConfig.packet_path || "-" }}</code>
                    </n-descriptions-item>
                    <n-descriptions-item label="发布路径">
                      <code>{{ planDeployConfig.release_path || "-" }}</code>
                    </n-descriptions-item>
                    <n-descriptions-item label="进程管理">
                      {{ planDeployConfig.manage_type || "-" }}
                    </n-descriptions-item>
                    <n-descriptions-item label="重启命令">
                      <code>{{ planDeployConfig.restart_command || "-" }}</code>
                    </n-descriptions-item>
                    <n-descriptions-item label="构建命令" :span="2">
                      <code class="cmd-text">
                        {{ planDeployConfig.build_command || "-" }}
                      </code>
                    </n-descriptions-item>
                  </template>
                  <template v-else>
                    <n-descriptions-item label="镜像仓库">
                      {{ planDeployConfig.image_registry || "-" }}
                    </n-descriptions-item>
                    <n-descriptions-item label="基础镜像">
                      {{ planDeployConfig.base_image || "-" }}
                    </n-descriptions-item>
                    <n-descriptions-item label="K8s 集群">
                      {{ planDeployConfig.kube_cluster || "-" }}
                    </n-descriptions-item>
                    <n-descriptions-item label="副本数">
                      {{ planDeployConfig.replicas ?? "-" }}
                    </n-descriptions-item>
                    <n-descriptions-item label="端口" :span="2">
                      {{ planDeployConfig.ports?.join("、") || "-" }}
                    </n-descriptions-item>
                  </template>
                </n-descriptions>
              </template>
              <n-empty
                v-else-if="!planDetailLoading"
                description="该区域环境暂无部署配置"
                style="margin: 24px 0"
              />
            </n-spin>
          </n-collapse-transition>

          <!-- 区块标题：标题+次数；动作按钮在各分组标题栏右侧 -->
          <div class="section-title">
            发布记录
            <span v-if="records.length" class="section-count">
              共 {{ records.length }} 次
            </span>
          </div>
          <n-spin :show="recordsLoading">
            <div
              v-if="!sortedRecords.length && !recordsLoading"
              class="record-empty"
            >
              <n-empty description="暂无发布记录" />
              <div class="group-actions empty-actions">
                <n-button
                  v-for="act in headerActions"
                  :key="act"
                  size="tiny"
                  round
                  :type="actionButtonType(act)"
                  :secondary="act !== 'release'"
                  :disabled="actionDisabled(act)"
                  :title="actionDisabledTip(act)"
                  @click="openAction(act)"
                >
                  <template #icon>
                    <IconifyIconOnline :icon="ACTION_ICONS[act]" />
                  </template>
                  {{ ACTION_MAP[act].label }}
                </n-button>
              </div>
            </div>
            <div v-else class="record-groups">
              <div
                v-for="group in recordGroups"
                :key="group.action"
                class="record-group"
              >
                <div class="group-title">
                  <span class="group-name">
                    {{ group.title }}
                    <span class="group-count">{{ group.list.length }}</span>
                  </span>
                  <div class="group-actions">
                    <n-button
                      v-for="act in group.buttons"
                      :key="act"
                      size="tiny"
                      round
                      :type="actionButtonType(act)"
                      :secondary="act !== 'release'"
                      :disabled="actionDisabled(act, group.list.length)"
                      :title="actionDisabledTip(act, group.list.length)"
                      @click="openAction(act)"
                    >
                      <template #icon>
                        <IconifyIconOnline :icon="ACTION_ICONS[act]" />
                      </template>
                      {{ ACTION_MAP[act].label }}
                    </n-button>
                  </div>
                </div>
                <div class="record-list">
                  <div
                    v-for="rec in visibleGroupRecords(group)"
                    :key="rec.id"
                    class="record-row"
                    :class="`is-${rec.status}`"
                  >
                    <!-- 时间轴：状态节点 + 连接线；失败原因/排队建议悬浮在节点上查看 -->
                    <div class="rail">
                      <n-tooltip
                        :disabled="!rec.message && !pendingTooLong(rec)"
                        trigger="hover"
                        style="max-width: 360px"
                      >
                        <template #trigger>
                          <span
                            class="rail-node"
                            :class="{
                              'has-tip': rec.message || pendingTooLong(rec)
                            }"
                          >
                            <IconifyIconOnline
                              :icon="
                                (RECORD_STATUS_MAP[rec.status] || { icon: '' })
                                  .icon
                              "
                              :class="{
                                'is-spinning': rec.status === 'running'
                              }"
                            />
                          </span>
                        </template>
                        {{
                          rec.message ||
                          "排队已超过 30 分钟，可检查机器资源或取消后重试"
                        }}
                      </n-tooltip>
                      <span class="rail-line" />
                    </div>
                    <!-- 状态标签：与部署记录列表使用同一套语义色 -->
                    <n-tag
                      class="status-text"
                      size="small"
                      :bordered="false"
                      :type="STATUS_TAG_TYPE[rec.status] || 'default'"
                    >
                      {{
                        (RECORD_STATUS_MAP[rec.status] || { label: rec.status })
                          .label
                      }}
                      <IconifyIconOnline
                        v-if="pendingTooLong(rec)"
                        icon="ri:error-warning-line"
                        class="status-warn"
                      />
                    </n-tag>
                    <!-- 构建编号：有 Jenkins 地址时整号即链接 -->
                    <n-a
                      v-if="rec.jenkins_build_url && rec.jenkins_build_number"
                      :href="rec.jenkins_build_url"
                      target="_blank"
                      class="record-build-no is-link"
                      :title="`查看 Jenkins 构建 #${rec.jenkins_build_number}`"
                    >
                      #{{ rec.jenkins_build_number }}
                    </n-a>
                    <span
                      v-else-if="rec.jenkins_build_number"
                      class="record-build-no"
                    >
                      #{{ rec.jenkins_build_number }}
                    </span>
                    <!-- 未产生构建号（排队/失败前置）也占位，保证版本列上下对齐 -->
                    <span v-else class="record-build-no" />
                    <!-- 版本列：弹性槽位吸收行内剩余空间，chip 适度最小宽、超长省略 -->
                    <span class="version-cell">
                      <span class="record-version" :title="rec.tag_branch">
                        <IconifyIconOnline
                          icon="ri:git-branch-line"
                          class="version-icon"
                        />
                        {{ rec.tag_branch || "-" }}
                      </span>
                    </span>
                    <!-- 部署机器：仅 server 型有机器概念；
                         容器（kube）发布不展示 -->
                    <span
                      v-if="planAppDetail?.release_type === 'server'"
                      class="record-hosts"
                      title="部署机器"
                    >
                      <IconifyIconOnline
                        icon="ri:server-line"
                        class="meta-icon"
                      />
                      <template v-if="recordHosts(rec).length">
                        <n-tag
                          v-for="h in recordHosts(rec).slice(0, 2)"
                          :key="h"
                          size="tiny"
                          :bordered="false"
                          class="host-tag"
                        >
                          {{ h }}
                        </n-tag>
                        <n-popover
                          v-if="recordHosts(rec).length > 2"
                          trigger="hover"
                          :style="{ maxWidth: '360px' }"
                        >
                          <template #trigger>
                            <n-tag
                              size="tiny"
                              :bordered="false"
                              class="host-tag host-tag-more"
                            >
                              +{{ recordHosts(rec).length - 2 }}
                            </n-tag>
                          </template>
                          <div class="host-popover">
                            <n-tag
                              v-for="h in recordHosts(rec)"
                              :key="h"
                              size="tiny"
                              :bordered="false"
                              class="host-tag"
                            >
                              {{ h }}
                            </n-tag>
                          </div>
                        </n-popover>
                      </template>
                      <!-- 老数据兜底：历史上空 = 全部机器 -->
                      <template v-else>全部机器</template>
                    </span>
                    <!-- 操作人：弱化标签 + 名字，固定列宽对齐，悬浮看全名 -->
                    <span
                      class="meta-user"
                      :title="rec.triggered_by_name || ''"
                    >
                      <span class="meta-label">操作人</span>
                      <span class="meta-sep">·</span>
                      <span class="meta-user-name">
                        {{ rec.triggered_by_name || "-" }}
                      </span>
                    </span>
                    <!-- 进度条（Jenkins 不回报真实百分比）：完成 = 满格；
                         执行中按本组历史平均耗时估算（条纹动画）；排队中为空 -->
                    <div
                      class="progress-cell"
                      :title="progressTip(rec, group.avgDuration)"
                    >
                      <span class="meta-label">进度</span>
                      <div class="progress-track">
                        <div
                          class="progress-fill"
                          :class="{ 'is-estimated': rec.status === 'running' }"
                          :style="{
                            width: `${progressPercent(rec, group.avgDuration)}%`
                          }"
                        />
                      </div>
                    </div>
                    <span
                      class="meta-time"
                      :class="{ 'is-warning': pendingTooLong(rec) }"
                      :title="formatTime(rec.triggered_at)"
                    >
                      {{ relativeTime(rec.triggered_at) }}触发
                    </span>
                    <span
                      class="meta-duration"
                      :title="
                        rec.finished_at ? formatTime(rec.finished_at) : '进行中'
                      "
                    >
                      <template v-if="recordDuration(rec)">
                        耗时 {{ recordDuration(rec) }}
                      </template>
                    </span>
                    <!-- 操作列：纯图标按钮，悬浮显示含义 -->
                    <div class="record-ops">
                      <n-tooltip v-if="canViewLog(rec)" trigger="hover">
                        <template #trigger>
                          <n-button
                            quaternary
                            circle
                            size="small"
                            type="primary"
                            aria-label="查看日志"
                            @click="openLog(rec)"
                          >
                            <template #icon>
                              <IconifyIconOnline icon="ri:file-text-line" />
                            </template>
                          </n-button>
                        </template>
                        {{
                          rec.log_unavailable ||
                          (rec.log_complete ? "查看已归档日志" : "查看日志")
                        }}
                      </n-tooltip>
                      <n-tooltip v-if="canCancel(rec)" trigger="hover">
                        <template #trigger>
                          <n-button
                            quaternary
                            circle
                            size="small"
                            type="error"
                            aria-label="取消"
                            :loading="cancelingId === rec.id"
                            @click="cancelRecord(rec)"
                          >
                            <template #icon>
                              <IconifyIconOnline icon="ri:close-circle-line" />
                            </template>
                          </n-button>
                        </template>
                        取消
                      </n-tooltip>
                    </div>
                  </div>
                </div>
                <!-- 超过 10 条折叠：点击展开更早的记录 -->
                <div
                  v-if="group.list.length > RECORD_VISIBLE_COUNT"
                  class="record-fold"
                >
                  <n-a
                    @click="
                      expandedGroups[group.action] =
                        !expandedGroups[group.action]
                    "
                  >
                    {{
                      expandedGroups[group.action]
                        ? "收起"
                        : `展开更早的 ${group.list.length - RECORD_VISIBLE_COUNT} 条`
                    }}
                  </n-a>
                </div>
              </div>
            </div>
          </n-spin>
        </template>
      </n-drawer-content>
    </n-drawer>

    <ReleaseLogModal
      v-model:show="logShow"
      :record="logRecord"
      @finished="onLogFinished"
    />
  </div>
</template>

<style scoped>
@keyframes record-spin {
  to {
    transform: rotate(360deg);
  }
}

/* 执行中节点：呼吸脉冲光环 */
@keyframes node-pulse {
  0% {
    box-shadow: 0 0 0 0 rgb(22 119 255 / 35%);
  }

  70% {
    box-shadow: 0 0 0 7px transparent;
  }

  100% {
    box-shadow: 0 0 0 0 transparent;
  }
}

@keyframes progress-stripes {
  to {
    background-position: 12px 0;
  }
}

.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.toolbar-right {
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

.origin-env-row {
  display: flex;
  flex: 1;
}

.release-type-select {
  width: 40%;
}

.origin-env-select {
  width: 60%;
}

.hosts-field {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
}

.hosts-empty-hint {
  font-size: 12px;
  color: var(--text-muted);
}

/* 记录列表：时间轴容器，节点竖线串联整条发布历史 */
.record-list {
  padding: 8px 14px 8px 10px;
  background: var(--bg-card, #fff);
  border: 1px solid var(--border-color, #ebedf0);
  border-radius: 8px;
}

/* 记录分组：构建打包 / 应用发布 / 版本回退 */
.record-groups {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

/* 分组标题栏：组名+次数居左，该组的动作按钮居右 */
.group-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.group-name {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.group-count {
  font-size: 12px;
  font-weight: normal;
  color: var(--text-muted);
}

.group-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.empty-actions {
  justify-content: center;
}

/* 折叠开关：居中弱化的链接样式 */
.record-fold {
  margin-top: 10px;
  font-size: 12px;
  text-align: center;
}

.section-title {
  position: relative;
  padding-left: 10px;
  margin: 16px 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.section-count {
  margin-left: 8px;
  font-size: 12px;
  font-weight: normal;
  color: var(--text-muted);
}

.section-title::before {
  position: absolute;
  top: 3px;
  left: 0;
  width: 3px;
  height: 14px;
  content: "";
  background: var(--primary-color, #6c5ce7);
  border-radius: 2px;
}

.cmd-text {
  word-break: break-all;
  white-space: pre-wrap;
}

/* 部署说明：最多 2 行，保留手动换行，悬浮 tooltip 看完整内容 */
.desc-ellipsis {
  word-break: break-all;
  white-space: pre-wrap;
}

/* 与上方三列表格衔接：合并相邻边框 */
.desc-block {
  margin-top: -1px;
}

/* 记录行：时间轴节点 + 单行内容，各段固定列宽对齐，hover 浅底 */
.record-row {
  position: relative;
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 46px;
  border-radius: 6px;
  transition: background 0.2s ease;
}

.record-row:hover {
  background: rgb(0 0 0 / 2%);
}

/* 时间轴轨道：节点垂直居中，连接线贯穿到行底，最后一行不画线 */
.rail {
  display: flex;
  flex-shrink: 0;
  flex-direction: column;
  align-items: center;
  align-self: stretch;
  width: 26px;
  padding-top: 11px;
}

.rail-line {
  flex: 1;
  width: 2px;
  margin-top: 3px;
  background: var(--border-color, #ebedf0);
  border-radius: 1px;
}

.record-row:last-child .rail-line {
  display: none;
}

/* 状态节点：24px 软底圆 + 状态色图标 */
.rail-node {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-size: 13px;
  color: var(--text-muted);
  background: rgb(0 0 0 / 6%);
  border-radius: 50%;
}

/* 节点带悬浮提示（失败原因/排队建议）时给出可交互光标 */
.rail-node.has-tip {
  cursor: help;
}

.record-row.is-pending .rail-node {
  color: #f0a020;
  background: rgb(240 160 32 / 12%);
}

.record-row.is-running .rail-node {
  color: #2080f0;
  background: rgb(32 128 240 / 10%);
  animation: node-pulse 1.6s ease-out infinite;
}

.record-row.is-success .rail-node {
  color: #18a058;
  background: rgb(24 160 88 / 10%);
}

.record-row.is-failed .rail-node {
  color: #d03050;
  background: rgb(208 48 80 / 10%);
}

/* 状态标签：使用通用语义色，固定列宽保持记录行对齐 */
.status-text {
  display: inline-flex;
  flex-shrink: 0;
  gap: 2px;
  align-items: center;
  width: 56px;
  font-size: 12px;
  font-weight: 600;
}

.status-warn {
  color: #f0a020;
}

/* 操作人：弱化标签 + 名字，固定列宽对齐 */
.meta-user {
  display: inline-flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: baseline;
  width: 160px;
  overflow: hidden;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
}

.meta-label {
  flex-shrink: 0;
  color: var(--text-muted);
}

.meta-sep {
  flex-shrink: 0;
  color: var(--text-muted);
}

.meta-user-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* 触发时间：固定列宽，行间对齐 */
.meta-time {
  flex-shrink: 0;
  width: 116px;
  font-size: 12px;
  color: var(--text-secondary);
}

/* 排队超阈值：时间警示高亮 */
.meta-time.is-warning {
  font-weight: 500;
  color: #d48806;
}

/* 耗时：固定列宽 + 等宽数字，行间对齐 */
.meta-duration {
  flex-shrink: 0;
  width: 92px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
  white-space: nowrap;
}

/* 部署机器：图标 + 标签，固定收缩 */
.record-hosts {
  display: inline-flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  font-size: 12px;
  color: var(--text-secondary);
}

.meta-icon {
  flex-shrink: 0;
  font-size: 13px;
  color: var(--text-muted);
}

/* 进度：弱化标签 + 轨道；完成 = 满格，
   执行中按历史平均估算（条纹动画），排队中为空轨道 */
.progress-cell {
  display: flex;
  flex-shrink: 0;
  gap: 6px;
  align-items: center;
  width: 200px;
  padding: 0 4px;
  font-size: 12px;
}

.progress-track {
  width: 100%;
  height: 6px;
  overflow: hidden;
  background: rgb(0 0 0 / 5%);
  border-radius: 3px;
}

.progress-fill {
  height: 100%;
  background-color: var(--text-muted);
  border-radius: 3px;
  transition: width 0.5s ease;
}

.record-row.is-success .progress-fill {
  background-color: #18a058;
}

.record-row.is-failed .progress-fill {
  background-color: #d03050;
}

.record-row.is-running .progress-fill {
  background-color: #1677ff;
}

.record-row.is-pending .progress-fill {
  background-color: #fa8c16;
}

/* 执行中的估算进度：斜条纹流动动画，与真实占比区分 */
.progress-fill.is-estimated {
  background-image: linear-gradient(
    45deg,
    rgb(255 255 255 / 25%) 25%,
    transparent 25%,
    transparent 50%,
    rgb(255 255 255 / 25%) 50%,
    rgb(255 255 255 / 25%) 75%,
    transparent 75%
  );
  background-size: 12px 12px;
  animation: progress-stripes 0.8s linear infinite;
}

.is-spinning {
  animation: record-spin 1s linear infinite;
}

/* 版本列：弹性槽位吸收行内剩余空间，把右侧信息组顶到右边 */
.version-cell {
  display: flex;
  flex: 1 1 auto;
  align-items: center;
  min-width: 0;
}

/* 版本：分支 tag——主题色描边浅底 + 等宽文字，
   随内容宽度，在弹性槽位内左对齐，超长省略、悬浮看全名 */
.record-version {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  max-width: 100%;
  padding: 1px 8px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  color: var(--primary-color, #4f46e5);
  white-space: nowrap;
  background: rgb(79 70 229 / 6%);
  border: 1px solid rgb(79 70 229 / 22%);
  border-radius: 10px;
}

.version-icon {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--primary-color, #4f46e5);
  opacity: 0.7;
}

/* 构建编号：加粗等宽数字作为记录主标识；有 Jenkins 地址时整号即链接。
   固定槽位：无构建号的行也占位，保证版本列上下对齐 */
.record-build-no {
  flex-shrink: 0;
  width: 52px;
  font-size: 14px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--text-primary);
}

/* 操作列：纯图标按钮，固定宽度 + 右对齐贴行尾，各行「日志」位置一致。
   宽度按两个图标按钮（28+8+28）刚好容纳 */
.record-ops {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
  justify-content: flex-end;
  width: 64px;
}

.host-tag {
  max-width: 140px;
}

.host-tag :deep(.n-tag__content) {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.host-tag-more {
  color: var(--primary-color);
  cursor: pointer;
}

.record-empty {
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: center;
  margin-top: 24px;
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
} /* 撑满视口剩余高度，让表格紧贴底部（60px 顶栏 + 12/16px 内容 padding） */
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.app-release-dialog .n-card-header__main {
  font-size: 15px;
}

.app-release-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.app-release-dialog .n-form-item-feedback {
  font-size: 12px;
}

.app-release-dialog .n-input,
.app-release-dialog .n-base-selection {
  font-size: 13px;
}

.action-dialog .n-card-header {
  padding: 14px 20px 10px;
}

.action-dialog .n-card__content {
  padding: 8px 20px 4px;
}

.action-dialog .n-card__footer {
  padding: 0 20px 14px;
}

.action-dialog .n-form-item {
  margin-bottom: 0;
}

.action-dialog .n-form-item + .n-form-item {
  margin-top: 12px;
}

.action-dialog .dialog-footer {
  gap: 8px;
}

.action-dialog .dialog-footer .n-button {
  --n-font-size: 15px;
  font-size: 15px;
}

/* 机器弹层内容 teleport 到 body，需全局样式 */
.host-popover {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: 200px;
  overflow-y: auto;
}
</style>
