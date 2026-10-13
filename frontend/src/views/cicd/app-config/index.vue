<script setup lang="ts">
import { h, computed, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  NTooltip,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createAppConfig,
  deleteAppConfig,
  getAppConfigs,
  getBuildRegions,
  getBuildRuntimes,
  getPipelines,
  getResourceOptions,
  syncAppConfigJenkins,
  updateAppConfig,
  type AppConfig,
  type BuildRuntime,
  type Pipeline
} from "@/api/cicd";
import AppConfigDetail from "./detail/index.vue";
import CmdbResourceSelect from "../components/CmdbResourceSelect.vue";
import SyncStatusTag from "../basic-config/components/jenkins/SyncStatusTag.vue";

defineOptions({ name: "CicdAppConfig" });

interface AppConfigForm {
  project: string;
  system: string;
  name: string;
  git_url: string;
  release_type: "server" | "kube";
  dev_language: "java" | "node" | "python" | "go" | "rust";
  dev_stage: "TEST" | "PROD";
  gray_type: "none" | "canary" | "blue_green" | "rolling";
  build_region: string;
  build_version: string;
  pipeline: number | null;
  description: string;
}

const GIT_URL_RE = /^https?:\/\/.+\.git$/;

const LANGUAGE_MAP: Record<string, { label: string; type: any }> = {
  java: { label: "Java", type: "warning" },
  node: { label: "Node", type: "success" },
  python: { label: "Python", type: "info" },
  go: { label: "Go", type: "primary" },
  rust: { label: "Rust", type: "error" }
};

const rows = ref<AppConfig[]>([]);
const loading = ref(false);
const keyword = ref("");
const releaseTypeFilter = ref<string>("");
const devStageFilter = ref<string>("");

/** CMDB 资源标识值 → 中文名（项目 / 系统，与应用发布页同一数据源） */
const projectLabels = ref<Record<string, string>>({});
const systemLabels = ref<Record<string, string>>({});

/** 中文名（标识值），无中文名时只显示标识值 */
function labeledText(map: Record<string, string>, value: string) {
  const label = map[value];
  return label && label !== value ? `${label}（${value}）` : value || "-";
}

async function loadResourceLabels() {
  const jobs: Array<[string, typeof projectLabels]> = [
    ["project", projectLabels],
    ["system", systemLabels]
  ];
  await Promise.all(
    jobs.map(async ([key, target]) => {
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
    })
  );
}

const pipelines = ref<Pipeline[]>([]);

/** 关联流水线选项（标注接入平台，Jenkins 平台会同步 Job） */
const pipelineOptions = computed(() =>
  pipelines.value.map(p => ({
    label: p.jenkins_instance_name
      ? `${p.name}（${p.jenkins_instance_name}）`
      : p.name,
    value: p.id
  }))
);

const regionOptions = ref<Array<{ label: string; value: string }>>([]);
const runtimes = ref<BuildRuntime[]>([]);

/** 开发语言 → 构建环境类型；rust 暂无专属类型，走自定义 */
const LANGUAGE_CATEGORY_MAP: Record<string, string> = {
  java: "java",
  node: "node",
  python: "python",
  go: "go",
  rust: "custom"
};

/** 构建环境选项：按当前开发语言过滤，自定义类型各语言通用 */
const runtimeOptions = computed(() => {
  const cat = LANGUAGE_CATEGORY_MAP[form.value.dev_language];
  return runtimes.value
    .filter(x => x.category === cat || x.category === "custom")
    .map(x => ({ label: x.name, value: x.name }));
});

const dialog = ref(false);
const editing = ref<AppConfig | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<AppConfigForm>({
  project: "",
  system: "",
  name: "",
  git_url: "",
  release_type: "server",
  dev_language: "java",
  dev_stage: "TEST",
  gray_type: "none",
  build_region: "",
  build_version: "",
  pipeline: null,
  description: ""
});

const rules: FormRules = {
  project: { required: true, message: "请选择项目", trigger: "change" },
  system: { required: true, message: "请选择系统", trigger: "change" },
  git_url: [
    { required: true, message: "请填写 Git 地址", trigger: "blur" },
    {
      pattern: GIT_URL_RE,
      message: "Git 地址需以 http(s):// 开头且以 .git 结尾",
      trigger: "blur"
    }
  ]
};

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
    const r = await getAppConfigs({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      release_type: releaseTypeFilter.value || undefined,
      dev_stage: devStageFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载应用配置失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadPipelines() {
  try {
    const r = await getPipelines();
    pipelines.value = r.data || [];
  } catch {
    message("加载流水线失败", { type: "error" });
  }
}

async function loadBuildMeta() {
  try {
    const r = await getBuildRegions({ page_size: 200, is_active: "true" });
    regionOptions.value = (r.data?.list || []).map(x => ({
      label: x.code && x.code !== x.name ? `${x.name}（${x.code}）` : x.name,
      value: x.name
    }));
  } catch {
    message("加载构建区域失败", { type: "error" });
  }
  try {
    const r = await getBuildRuntimes({ page_size: 200, is_active: "true" });
    runtimes.value = r.data?.list || [];
  } catch {
    message("加载构建环境失败", { type: "error" });
  }
}

/** 切换开发语言后，若已选构建环境不再适用则清空 */
function onLanguageChange() {
  if (
    form.value.build_version &&
    !runtimeOptions.value.some(o => o.value === form.value.build_version)
  ) {
    form.value.build_version = "";
  }
}

function search() {
  pagination.page = 1;
  load();
}

function openCreate() {
  editing.value = null;
  form.value = {
    project: "",
    system: "",
    name: "",
    git_url: "",
    release_type: "server",
    dev_language: "java",
    dev_stage: "TEST",
    gray_type: "none",
    build_region: "",
    build_version: "",
    pipeline: null,
    description: ""
  };
  dialog.value = true;
}

function openEdit(row: AppConfig) {
  editing.value = row;
  form.value = {
    project: row.project,
    system: row.system,
    name: row.name,
    git_url: row.git_url,
    release_type: row.release_type,
    dev_language: row.dev_language,
    dev_stage: row.dev_stage,
    gray_type: row.gray_type,
    build_region: row.build_region,
    build_version: row.build_version,
    pipeline: row.pipeline,
    description: row.description
  };
  dialog.value = true;
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  const name =
    form.value.name.trim() ||
    `${form.value.project.trim()}/${form.value.system.trim()}/${form.value.release_type}`;
  saving.value = true;
  try {
    let saved: AppConfig;
    if (editing.value) {
      const res = await updateAppConfig(editing.value.id, {
        name,
        git_url: form.value.git_url.trim(),
        dev_language: form.value.dev_language,
        dev_stage: form.value.dev_stage,
        gray_type: form.value.gray_type,
        build_region: form.value.build_region,
        build_version: form.value.build_version,
        pipeline: form.value.pipeline,
        description: form.value.description
      });
      saved = res.data;
    } else {
      const res = await createAppConfig({
        name,
        project: form.value.project.trim(),
        system: form.value.system.trim(),
        git_url: form.value.git_url.trim(),
        release_type: form.value.release_type,
        dev_language: form.value.dev_language,
        dev_stage: form.value.dev_stage,
        gray_type: form.value.gray_type,
        build_region: form.value.build_region,
        build_version: form.value.build_version,
        pipeline: form.value.pipeline,
        description: form.value.description
      });
      saved = res.data;
    }
    if (saved?.sync_status === "failed") {
      message(`已保存，但 Jenkins Job 同步失败：${saved.sync_message}`, {
        type: "warning",
        duration: 5000
      });
    } else if (saved?.sync_status === "success") {
      message(`已保存，${saved.sync_message || "Jenkins Job 已同步"}`, {
        type: "success"
      });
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

async function remove(row: AppConfig) {
  try {
    await deleteAppConfig(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleOffline(row: AppConfig, value: boolean) {
  try {
    await updateAppConfig(row.id, { is_offline: value });
    row.is_offline = value;
    message(value ? "已下线" : "已上线", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const syncingId = ref<number | null>(null);

async function resyncJenkins(row: AppConfig) {
  syncingId.value = row.id;
  try {
    const res = await syncAppConfigJenkins(row.id);
    Object.assign(row, res.data);
    message(res.message || "Jenkins Job 已同步", { type: "success" });
  } catch (e: any) {
    message(e?.message || "同步失败", { type: "error", duration: 5000 });
    load();
  } finally {
    syncingId.value = null;
  }
}

// ---------------- 配置详情抽屉 ----------------

const detailRef = ref<InstanceType<typeof AppConfigDetail> | null>(null);

function openDetail(row: AppConfig) {
  detailRef.value?.open(row.id);
}

const DetailIcon = useRenderIcon("ri:settings-3-line");
const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");
const SyncIcon = useRenderIcon("ri:refresh-line");

const columns: DataTableColumns<AppConfig> = [
  {
    title: "项目",
    key: "project",
    width: 200,
    ellipsis: { tooltip: true },
    render: row => labeledText(projectLabels.value, row.project)
  },
  {
    title: "系统",
    key: "system",
    width: 200,
    ellipsis: { tooltip: true },
    render: row => labeledText(systemLabels.value, row.system)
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
    title: "部署类型",
    key: "release_type",
    width: 100,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.release_type === "kube" ? "success" : "info"
        },
        { default: () => (row.release_type === "kube" ? "容器" : "服务器") }
      )
  },
  {
    title: "研发阶段",
    key: "dev_stage",
    width: 100,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.dev_stage === "PROD" ? "error" : "default"
        },
        { default: () => (row.dev_stage === "PROD" ? "生产" : "测试") }
      )
  },
  {
    title: "构建环境",
    key: "build_version",
    width: 110,
    render: row => row.build_version || "-"
  },
  {
    title: "Git 地址",
    key: "git_url",
    minWidth: 220,
    ellipsis: { tooltip: true },
    render: row => row.git_url || "-"
  },
  {
    title: "关联流水线",
    key: "pipeline_name",
    width: 140,
    render: row => row.pipeline_name || "-"
  },
  {
    title: "Jenkins 同步",
    key: "sync_status",
    width: 130,
    align: "center",
    render: row =>
      h(SyncStatusTag, {
        status: row.sync_status,
        message: row.sync_message,
        syncedAt: row.synced_at
      })
  },
  {
    title: "是否下线",
    key: "is_offline",
    width: 90,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.is_offline,
        onUpdateValue: (v: boolean) => toggleOffline(row, v)
      })
  },
  {
    title: "操作",
    key: "actions",
    width: 160,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "配置详情",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => openDetail(row)
                },
                { icon: () => h(DetailIcon) }
              )
          }
        ),
        h(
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
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () =>
              row.pipeline_name ? "同步 Jenkins Job" : "未关联流水线，无法同步",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: row.sync_status === "failed" ? "warning" : "primary",
                  disabled: !row.pipeline,
                  loading: syncingId.value === row.id,
                  onClick: () => resyncJenkins(row)
                },
                { icon: () => h(SyncIcon) }
              )
          }
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => remove(row) },
          {
            default: () => `确认删除应用配置「${row.name}」？`,
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => "删除",
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "error"
                      },
                      { icon: () => h(DeleteIcon) }
                    )
                }
              )
          }
        )
      ])
  }
];

onMounted(() => {
  load();
  loadPipelines();
  loadBuildMeta();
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
        placeholder="搜索名称 / 项目 / 系统 / Git 地址"
        style="width: 260px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-select
        v-model:value="releaseTypeFilter"
        clearable
        size="small"
        placeholder="部署类型"
        style="width: 130px"
        :options="[
          { label: '服务器', value: 'server' },
          { label: '容器', value: 'kube' }
        ]"
        @update:value="search"
      />
      <n-select
        v-model:value="devStageFilter"
        clearable
        size="small"
        placeholder="研发阶段"
        style="width: 130px"
        :options="[
          { label: '测试', value: 'TEST' },
          { label: '生产', value: 'PROD' }
        ]"
        @update:value="search"
      />
      <n-button size="small" @click="search">查询</n-button>
      <div class="toolbar-right">
        <n-button type="primary" size="small" @click="openCreate">
          新建应用配置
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
      :scroll-x="1560"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="app-config-dialog"
      :title="editing ? '编辑应用配置' : '新建应用配置'"
      style="width: 760px"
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
          <n-form-item-gi label="项目名" path="project">
            <CmdbResourceSelect
              :value="form.project"
              resource-key="project"
              :disabled="!!editing"
              placeholder="选择 CMDB 项目"
              @update:value="v => (form.project = (v as string) || '')"
            />
          </n-form-item-gi>
          <n-form-item-gi label="系统名" path="system">
            <CmdbResourceSelect
              :value="form.system"
              resource-key="system"
              :disabled="!!editing"
              placeholder="选择 CMDB 系统"
              parent-key="project"
              :parent-value="form.project"
              parent-placeholder="请先选择项目"
              @update:value="v => (form.system = (v as string) || '')"
            />
          </n-form-item-gi>
          <n-form-item-gi label="配置名称" path="name">
            <n-input v-model:value="form.name" placeholder="留空则自动生成" />
          </n-form-item-gi>
          <n-form-item-gi label="关联流水线">
            <n-select
              v-model:value="form.pipeline"
              clearable
              filterable
              :options="pipelineOptions"
              placeholder="选择关联的流水线"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Git 地址" path="git_url" :span="2">
            <n-input
              v-model:value="form.git_url"
              placeholder="https://github.com/xxx/xxx.git"
            />
          </n-form-item-gi>
          <n-form-item-gi label="部署类型">
            <n-radio-group
              v-model:value="form.release_type"
              :disabled="!!editing"
            >
              <n-radio-button value="server">服务器</n-radio-button>
              <n-radio-button value="kube">容器</n-radio-button>
            </n-radio-group>
          </n-form-item-gi>
          <n-form-item-gi label="研发阶段">
            <n-radio-group v-model:value="form.dev_stage">
              <n-radio-button value="TEST">测试</n-radio-button>
              <n-radio-button value="PROD">生产</n-radio-button>
            </n-radio-group>
          </n-form-item-gi>
          <n-form-item-gi label="开发语言" :span="2">
            <n-radio-group
              v-model:value="form.dev_language"
              @update:value="onLanguageChange"
            >
              <n-radio-button value="java">Java</n-radio-button>
              <n-radio-button value="node">Node</n-radio-button>
              <n-radio-button value="python">Python</n-radio-button>
              <n-radio-button value="go">Go</n-radio-button>
              <n-radio-button value="rust">Rust</n-radio-button>
            </n-radio-group>
          </n-form-item-gi>
          <n-form-item-gi label="灰度类型" :span="2">
            <n-radio-group v-model:value="form.gray_type">
              <n-radio-button value="none">不灰度</n-radio-button>
              <n-radio-button value="canary">金丝雀</n-radio-button>
              <n-radio-button value="blue_green">蓝绿</n-radio-button>
              <n-radio-button value="rolling">滚动</n-radio-button>
            </n-radio-group>
          </n-form-item-gi>
          <n-form-item-gi label="构建区域">
            <n-select
              :value="form.build_region || null"
              clearable
              filterable
              :options="regionOptions"
              placeholder="选择构建区域"
              @update:value="v => (form.build_region = (v as string) || '')"
            />
          </n-form-item-gi>
          <n-form-item-gi label="构建环境">
            <n-select
              :value="form.build_version || null"
              clearable
              filterable
              :options="runtimeOptions"
              placeholder="选择构建环境"
              @update:value="v => (form.build_version = (v as string) || '')"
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

    <AppConfigDetail ref="detailRef" />
  </div>
</template>

<style scoped>
/* 撑满视口剩余高度，让表格紧贴底部（60px 顶栏 + 12/16px 内容 padding） */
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
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.app-config-dialog .n-card-header__main {
  font-size: 15px;
}

.app-config-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.app-config-dialog .n-form-item-feedback {
  font-size: 12px;
}

.app-config-dialog .n-input,
.app-config-dialog .n-base-selection {
  font-size: 13px;
}

/* 单选按钮：选中态改为主题色填充，替代默认的描边样式 */
.app-config-dialog .n-radio-button {
  transition:
    color 0.2s ease,
    background-color 0.2s ease,
    border-color 0.2s ease;
}

.app-config-dialog .n-radio-button.n-radio-button--checked {
  background: var(--primary);
  border-color: var(--primary);
  box-shadow: none;
}

/* 去掉选中态外圈的光晕层（naive 的 focus 环画在 state-border 上，需压过其 :not(:active) 规则的优先级） */
.app-config-dialog
  .n-radio-button.n-radio-button--checked
  .n-radio-button__state-border,
.app-config-dialog
  .n-radio-button.n-radio-button--focus:not(:active)
  .n-radio-button__state-border {
  box-shadow: none;
}

.app-config-dialog .n-radio-button.n-radio-button--checked .n-radio__label {
  font-weight: 500;
  color: #fff;
}

.app-config-dialog .n-radio-button:not(.n-radio-button--checked):hover {
  color: var(--primary);
}
</style>
