<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import {
  NA,
  NBadge,
  NButton,
  NPopover,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import dayjs from "dayjs";
import {
  getAppConfigs,
  getReleaseRecords,
  getResourceOptions,
  type AppConfig,
  type ReleaseRecord,
  type ReleaseRecordQuery,
  type ReleaseRecordStatus
} from "@/api/cicd";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import RecordDetailDrawer from "./components/RecordDetailDrawer.vue";
import HistoryTimelineModal from "./components/HistoryTimelineModal.vue";

defineOptions({ name: "CicdDeployments" });

/** 环境标识 → 中文名（与应用配置部署环境枚举一致） */
const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

const ENV_OPTIONS = Object.entries(ENV_LABELS).map(([value, label]) => ({
  label,
  value
}));

const ACTION_OPTIONS = [
  { label: "打包", value: "build" },
  { label: "发布", value: "release" },
  { label: "回退", value: "back" }
];

const STATUS_OPTIONS = [
  { label: "排队中", value: "pending" },
  { label: "执行中", value: "running" },
  { label: "成功", value: "success" },
  { label: "失败", value: "failed" },
  { label: "未知", value: "unknown" }
];

const STATUS_TAG_TYPE: Record<ReleaseRecordStatus, any> = {
  pending: "warning",
  running: "info",
  success: "success",
  failed: "error",
  unknown: "default"
};

// ---------------- CMDB 标识值 → 中文名 ----------------

const projectLabels = ref<Record<string, string>>({});
const systemLabels = ref<Record<string, string>>({});
const regionLabels = ref<Record<string, string>>({});

/** 中文名（标识值），无中文名时只显示标识值 */
function labeledText(map: Record<string, string>, value: string) {
  const label = map[value];
  return label && label !== value ? `${label}（${value}）` : value || "-";
}

async function loadResourceLabels() {
  const jobs: Array<[string, typeof projectLabels]> = [
    ["project", projectLabels],
    ["system", systemLabels],
    ["region", regionLabels]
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

// ---------------- 筛选 ----------------

const filters = reactive({
  project: null as string | null,
  system: null as string | null,
  env: null as string | null,
  action: null as string | null,
  status: null as string | null,
  tag: "",
  range: null as [number, number] | null
});

const appConfigs = ref<AppConfig[]>([]);

const projectOptions = computed(() =>
  [...new Set(appConfigs.value.map(a => a.project).filter(Boolean))].map(p => ({
    label: labeledText(projectLabels.value, p),
    value: p
  }))
);

/** 系统选项：所选项目下的系统按标识值去重 */
const systemOptions = computed(() =>
  [
    ...new Set(
      appConfigs.value
        .filter(a => !filters.project || a.project === filters.project)
        .map(a => a.system)
        .filter(Boolean)
    )
  ].map(s => ({
    label: labeledText(systemLabels.value, s),
    value: s
  }))
);

async function loadApps() {
  try {
    const r = await getAppConfigs({ page: 1, page_size: 500 });
    appConfigs.value = r.data?.list || [];
  } catch {
    // 筛选项加载失败不阻断页面
  }
}

/** 版本 Tag 输入防抖 */
let tagTimer: ReturnType<typeof setTimeout> | null = null;

function onTagInput() {
  if (tagTimer) clearTimeout(tagTimer);
  tagTimer = setTimeout(search, 400);
}

function buildQuery(): ReleaseRecordQuery {
  const q: ReleaseRecordQuery = {
    page: pagination.page,
    page_size: pagination.pageSize
  };
  if (filters.project) q.plan__app__project = filters.project;
  if (filters.system) q.plan__app__system = filters.system;
  if (filters.env) q.plan__env = filters.env;
  if (filters.action) q.action = filters.action as ReleaseRecordQuery["action"];
  if (filters.status) q.status = filters.status as ReleaseRecordQuery["status"];
  if (filters.tag.trim()) q.tag_branch = filters.tag.trim();
  if (filters.range) {
    q.triggered_at_after = dayjs(filters.range[0]).format(
      "YYYY-MM-DDT00:00:00"
    );
    q.triggered_at_before = dayjs(filters.range[1]).format(
      "YYYY-MM-DDT23:59:59"
    );
  }
  return q;
}

function search() {
  pagination.page = 1;
  load();
}

/** 切换项目后清掉不再属于该项目的系统筛选 */
function onProjectChange() {
  if (
    filters.system &&
    !appConfigs.value.some(
      a => a.project === filters.project && a.system === filters.system
    )
  ) {
    filters.system = null;
  }
  search();
}

function reset() {
  filters.project = null;
  filters.system = null;
  filters.env = null;
  filters.action = null;
  filters.status = null;
  filters.tag = "";
  filters.range = null;
  search();
}

// ---------------- 列表 ----------------

const rows = ref<ReleaseRecord[]>([]);
const loading = ref(false);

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
    const r = await getReleaseRecords(buildQuery());
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch {
    // 加载失败由 n-data-table 空态兜底
  } finally {
    loading.value = false;
  }
}

// ---------------- 详情抽屉 / 历史版本 ----------------

const drawer = ref(false);
const current = ref<ReleaseRecord | null>(null);

function openDetail(rec: ReleaseRecord) {
  current.value = rec;
  drawer.value = true;
}

const historyShow = ref(false);
const historyRecord = ref<ReleaseRecord | null>(null);

function openHistory(rec: ReleaseRecord) {
  historyRecord.value = rec;
  historyShow.value = true;
}

// ---------------- 表格 ----------------

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

/** 耗时格式化：秒 / 分秒 / 小时分 */
function formatDuration(sec: number | null) {
  if (sec === null || sec === undefined) return "-";
  if (sec < 60) return `${sec} 秒`;
  if (sec < 3600)
    return `${Math.floor(sec / 60)} 分 ${String(sec % 60).padStart(2, "0")} 秒`;
  const hours = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return m ? `${hours} 小时 ${m} 分` : `${hours} 小时`;
}

const DetailIcon = useRenderIcon("ri:file-list-2-line");
const HistoryIcon = useRenderIcon("ri:history-line");
const SearchIcon = useRenderIcon("ri:search-line", {
  width: "14px",
  height: "14px"
});
const ResetIcon = useRenderIcon("ri:refresh-line", {
  width: "14px",
  height: "14px"
});
const FilterIcon = useRenderIcon("ri:filter-3-line", {
  width: "14px",
  height: "14px"
});

/** 更多筛选（动作/状态）中已生效的数量，用于触发按钮角标 */
const advCount = computed(
  () => Number(!!filters.action) + Number(!!filters.status)
);

const columns: DataTableColumns<ReleaseRecord> = [
  {
    title: "项目",
    key: "project",
    width: 170,
    ellipsis: { tooltip: true },
    render: row => labeledText(projectLabels.value, row.project)
  },
  {
    title: "系统",
    key: "system",
    width: 170,
    ellipsis: { tooltip: true },
    render: row => labeledText(systemLabels.value, row.system)
  },
  {
    title: "部署区域",
    key: "origin",
    width: 100,
    align: "center",
    render: row => regionLabels.value[row.origin] || row.origin || "-"
  },
  {
    title: "环境",
    key: "env",
    width: 80,
    align: "center",
    render: row => ENV_LABELS[row.env] || row.env || "-"
  },
  {
    title: "动作",
    key: "action",
    width: 70,
    align: "center",
    render: row => row.action_label
  },
  {
    title: "版本 / 分支",
    key: "tag_branch",
    width: 160,
    ellipsis: { tooltip: true },
    render: row =>
      row.tag_branch
        ? h(
            NA,
            { style: "cursor: text", class: "version-text" },
            { default: () => row.tag_branch }
          )
        : "-"
  },
  {
    title: "状态",
    key: "status",
    width: 90,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: STATUS_TAG_TYPE[row.status] || "default",
          bordered: false
        },
        { default: () => row.status_label }
      )
  },
  {
    title: "操作人",
    key: "triggered_by_name",
    width: 100,
    render: row => row.triggered_by_name || "-"
  },
  {
    title: "耗时",
    key: "duration",
    width: 100,
    render: row => formatDuration(row.duration)
  },
  {
    title: "触发时间",
    key: "triggered_at",
    width: 160,
    render: row => formatTime(row.triggered_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 104,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "部署详情",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "info",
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
            default: () => "历史版本",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => openHistory(row)
                },
                { icon: () => h(HistoryIcon) }
              )
          }
        )
      ])
  }
];

onMounted(() => {
  loadApps();
  loadResourceLabels();
  load();
});

onBeforeUnmount(() => {
  if (tagTimer) clearTimeout(tagTimer);
});
</script>

<template>
  <div class="page deployments-page">
    <div class="toolbar">
      <div class="toolbar-filters">
        <n-select
          v-model:value="filters.project"
          clearable
          filterable
          size="small"
          :options="projectOptions"
          placeholder="项目"
          class="f-project"
          @update:value="onProjectChange"
        />
        <n-select
          v-model:value="filters.system"
          clearable
          filterable
          size="small"
          :options="systemOptions"
          placeholder="系统"
          class="f-system"
          @update:value="search"
        />
        <n-select
          v-model:value="filters.env"
          clearable
          size="small"
          :options="ENV_OPTIONS"
          placeholder="环境"
          class="f-env"
          @update:value="search"
        />
        <n-input
          v-model:value="filters.tag"
          clearable
          size="small"
          placeholder="搜索版本 Tag / 分支"
          class="f-tag"
          @update:value="onTagInput"
          @clear="search"
        />
        <n-date-picker
          v-model:value="filters.range"
          type="daterange"
          clearable
          size="small"
          class="f-range"
          @update:value="search"
        />
      </div>

      <div class="toolbar-actions">
        <n-popover
          trigger="click"
          placement="bottom-end"
          :show-arrow="false"
          class="adv-popover"
        >
          <template #trigger>
            <n-badge :value="advCount" :show="advCount > 0" :offset="[-4, 0]">
              <n-button size="small" quaternary :render-icon="() => h(FilterIcon)">
                更多筛选
              </n-button>
            </n-badge>
          </template>
          <div class="adv-panel">
            <div class="adv-item">
              <span class="adv-label">动作</span>
              <n-select
                v-model:value="filters.action"
                clearable
                size="small"
                :options="ACTION_OPTIONS"
                placeholder="全部"
                @update:value="search"
              />
            </div>
            <div class="adv-item">
              <span class="adv-label">状态</span>
              <n-select
                v-model:value="filters.status"
                clearable
                size="small"
                :options="STATUS_OPTIONS"
                placeholder="全部"
                @update:value="search"
              />
            </div>
          </div>
        </n-popover>
        <n-button
          size="small"
          type="primary"
          :render-icon="() => h(SearchIcon)"
          @click="search"
        >
          查询
        </n-button>
        <n-button
          size="small"
          quaternary
          :render-icon="() => h(ResetIcon)"
          @click="reset"
        >
          重置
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
      :scroll-x="1400"
      striped
      flex-height
    />

    <RecordDetailDrawer v-model:show="drawer" :record="current" />

    <HistoryTimelineModal v-model:show="historyShow" :record="historyRecord" />
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 12px;
}

.toolbar-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.toolbar-filters .f-project,
.toolbar-filters .f-system {
  width: 180px;
}

.toolbar-filters .f-env {
  width: 96px;
}

.toolbar-filters .f-tag {
  width: 180px;
}

.toolbar-filters .f-range {
  width: 226px;
}

.toolbar-actions {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

/* 表格与应用发布页一致：small 尺寸 + 12px 字号，撑满页面到底部 */
.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.version-text {
  font-family:
    "JetBrains Mono", "Fira Code", Consolas, Monaco, monospace;
  font-weight: 600;
}

.action-cell {
  display: flex;
  gap: 4px;
  justify-content: center;
}
</style>

<!-- 更多筛选弹层经 teleport 渲染到 body，需用全局样式（下拉选项字号已在全局 style.css 统一） -->
<style>
.adv-popover .adv-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 220px;
  padding: 4px 2px;
}

.adv-popover .adv-item {
  display: flex;
  gap: 10px;
  align-items: center;
}

.adv-popover .adv-label {
  flex-shrink: 0;
  width: 32px;
  font-size: 13px;
  color: var(--text-muted, #909399);
  text-align: right;
}
</style>
