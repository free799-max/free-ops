<script setup lang="ts">
import { h, onActivated, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import {
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { getResourceOptions } from "@/api/cicd";
import {
  cancelTask,
  getTasks,
  TARGET_TYPE_LABELS,
  TASK_STATUS_LABELS,
  TASK_STATUS_TAG_TYPE,
  TASK_TYPE_LABELS,
  type Task,
  type TaskQuery,
  type TaskStatus,
  type TaskSummary,
  type TaskTargetType,
  type TaskType
} from "@/api/task";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import TaskDetailDrawer from "./TaskDetailDrawer.vue";

defineOptions({ name: "TaskList" });

const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

const TASK_TYPE_OPTIONS = Object.entries(TASK_TYPE_LABELS).map(
  ([value, label]) => ({ label, value })
);

const TARGET_TYPE_OPTIONS = Object.entries(TARGET_TYPE_LABELS).map(
  ([value, label]) => ({ label, value })
);

const STATUS_OPTIONS = Object.entries(TASK_STATUS_LABELS).map(
  ([value, label]) => ({ label, value })
);

// ---------------- CMDB 区域标识值 → 中文名 ----------------

const regionLabels = ref<Record<string, string>>({});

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

// ---------------- 筛选 ----------------

const route = useRoute();

const filters = reactive({
  task_type: (route.query.task_type as TaskType) || null,
  target_type: null as TaskTargetType | null,
  status: null as TaskStatus | null,
  search: "",
  range: null as [number, number] | null,
  /** 来自初始化面板「查看全部」跳转的发布配置过滤 */
  deploy_config: route.query.deploy_config
    ? Number(route.query.deploy_config)
    : null
});

/**
 * 初始化面板「查看全部」跳转时暂存的预选条件（与 InitPanel 约定同一 key），
 * 读取后立即删除；存在则覆盖筛选并返回 true
 */
function applyStoredFilter(): boolean {
  try {
    const raw = sessionStorage.getItem("task-list-filter");
    if (!raw) return false;
    sessionStorage.removeItem("task-list-filter");
    const f = JSON.parse(raw) || {};
    filters.task_type = (f.task_type as TaskType) || null;
    filters.deploy_config = f.deploy_config ? Number(f.deploy_config) : null;
    return true;
  } catch {
    return false;
  }
}

/** 应用名搜索防抖 */
let searchTimer: ReturnType<typeof setTimeout> | null = null;

function onSearchInput() {
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(search, 400);
}

function buildQuery(): TaskQuery {
  const q: TaskQuery = {
    page: pagination.page,
    page_size: pagination.pageSize
  };
  if (filters.task_type) q.task_type = filters.task_type;
  if (filters.target_type) q.target_type = filters.target_type;
  if (filters.status) q.status = filters.status;
  if (filters.search.trim()) q.search = filters.search.trim();
  if (filters.deploy_config) q.deploy_config = filters.deploy_config;
  if (filters.range) {
    q.created_at_after = dayjs(filters.range[0]).format("YYYY-MM-DDT00:00:00");
    q.created_at_before = dayjs(filters.range[1]).format("YYYY-MM-DDT23:59:59");
  }
  return q;
}

function search() {
  pagination.page = 1;
  load();
}

function reset() {
  filters.task_type = null;
  filters.target_type = null;
  filters.status = null;
  filters.search = "";
  filters.range = null;
  filters.deploy_config = null;
  search();
}

// ---------------- 列表 ----------------

const rows = ref<Task[]>([]);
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
    const r = await getTasks(buildQuery());
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch {
    // 加载失败由 n-data-table 空态兜底
  } finally {
    loading.value = false;
  }
}

// ---------------- 详情抽屉 / 取消 ----------------

const drawer = ref(false);
const currentId = ref<number | null>(null);

function openDetail(row: Task) {
  currentId.value = row.id;
  drawer.value = true;
}

async function onCancel(row: Task) {
  try {
    await cancelTask(row.id);
    message("已取消", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "取消失败", { type: "error" });
  }
}

// ---------------- 表格 ----------------

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

/** 耗时：开始→完成；执行中按当前时间实时计算 */
function durationSeconds(row: Task): number | null {
  if (!row.started_at) return null;
  const start = dayjs(row.started_at).valueOf();
  const end = row.finished_at ? dayjs(row.finished_at).valueOf() : Date.now();
  return Math.max(0, Math.round((end - start) / 1000));
}

function formatDuration(sec: number | null) {
  if (sec === null) return "-";
  if (sec < 60) return `${sec} 秒`;
  if (sec < 3600)
    return `${Math.floor(sec / 60)} 分 ${String(sec % 60).padStart(2, "0")} 秒`;
  const hours = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return m ? `${hours} 小时 ${m} 分` : `${hours} 小时`;
}

function summaryText(s: TaskSummary) {
  if (!s) return "-";
  return `共 ${s.total} · 成功 ${s.success} · 失败 ${s.failed}`;
}

const DetailIcon = useRenderIcon("ri:file-list-2-line");
const CancelIcon = useRenderIcon("ri:close-circle-line");
const SearchIcon = useRenderIcon("ri:search-line", {
  width: "14px",
  height: "14px"
});
const ResetIcon = useRenderIcon("ri:refresh-line", {
  width: "14px",
  height: "14px"
});

const columns: DataTableColumns<Task> = [
  {
    title: "ID",
    key: "id",
    width: 70,
    render: row => `#${row.id}`
  },
  {
    title: "类型",
    key: "task_type",
    width: 100,
    render: row => TASK_TYPE_LABELS[row.task_type] || row.task_type
  },
  {
    title: "应用",
    key: "app_name",
    width: 160,
    ellipsis: { tooltip: true },
    render: row => row.app_name || "-"
  },
  {
    title: "区域 / 环境",
    key: "origin",
    width: 130,
    render: row =>
      `${regionLabels.value[row.origin] || row.origin || "-"} / ${ENV_LABELS[row.env] || row.env || "-"}`
  },
  {
    title: "目标类型",
    key: "target_type",
    width: 90,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.target_type === "kube" ? "info" : "default",
          bordered: false
        },
        { default: () => TARGET_TYPE_LABELS[row.target_type] || row.target_type }
      )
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
          type: TASK_STATUS_TAG_TYPE[row.status] || "default",
          bordered: false
        },
        { default: () => TASK_STATUS_LABELS[row.status] || row.status }
      )
  },
  {
    title: "摘要",
    key: "summary",
    width: 180,
    ellipsis: { tooltip: true },
    render: row =>
      h("span", {}, [
        summaryText(row.summary),
        row.summary?.changed
          ? h(
              "span",
              { style: "color: var(--primary-color, #18a058)" },
              ` · 变更 ${row.summary.changed}`
            )
          : null
      ])
  },
  {
    title: "创建人",
    key: "created_by_name",
    width: 90,
    render: row => row.created_by_name || "-"
  },
  {
    title: "创建时间",
    key: "created_at",
    width: 160,
    render: row => formatTime(row.created_at)
  },
  {
    title: "耗时",
    key: "duration",
    width: 100,
    render: row => formatDuration(durationSeconds(row))
  },
  {
    title: "操作",
    key: "actions",
    width: 100,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "任务详情",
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
        row.status === "pending"
          ? h(
              NPopconfirm,
              { onPositiveClick: () => onCancel(row) },
              {
                default: () => "确认取消该任务？",
                trigger: () =>
                  h(
                    NTooltip,
                    { trigger: "hover" },
                    {
                      default: () => "取消",
                      trigger: () =>
                        h(
                          NButton,
                          {
                            quaternary: true,
                            circle: true,
                            size: "small",
                            type: "error"
                          },
                          { icon: () => h(CancelIcon) }
                        )
                    }
                  )
              }
            )
          : null
      ])
  }
];

onMounted(() => {
  loadRegionLabels();
  applyStoredFilter();
  load();
});

// keep-alive 复用组件时，再次激活也要读取暂存的预选条件
onActivated(() => {
  if (applyStoredFilter()) search();
});

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer);
});
</script>

<template>
  <div class="page task-list-page">
    <div class="toolbar">
      <div class="toolbar-filters">
        <n-select
          v-model:value="filters.task_type"
          clearable
          size="small"
          :options="TASK_TYPE_OPTIONS"
          placeholder="任务类型"
          class="f-type"
          @update:value="search"
        />
        <n-select
          v-model:value="filters.target_type"
          clearable
          size="small"
          :options="TARGET_TYPE_OPTIONS"
          placeholder="目标类型"
          class="f-target"
          @update:value="search"
        />
        <n-select
          v-model:value="filters.status"
          clearable
          size="small"
          :options="STATUS_OPTIONS"
          placeholder="状态"
          class="f-status"
          @update:value="search"
        />
        <n-input
          v-model:value="filters.search"
          clearable
          size="small"
          placeholder="搜索应用名"
          class="f-search"
          @update:value="onSearchInput"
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
        <n-tag
          v-if="filters.deploy_config"
          closable
          size="small"
          :bordered="false"
          @close="((filters.deploy_config = null), search())"
        >
          发布配置 #{{ filters.deploy_config }}
        </n-tag>
      </div>

      <div class="toolbar-actions">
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
      :scroll-x="1280"
      striped
      flex-height
    />

    <TaskDetailDrawer
      v-model:show="drawer"
      :task-id="currentId"
      :region-labels="regionLabels"
      @finished="load()"
    />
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

.toolbar-filters .f-type,
.toolbar-filters .f-target {
  width: 130px;
}

.toolbar-filters .f-status {
  width: 110px;
}

.toolbar-filters .f-search {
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

.action-cell {
  display: flex;
  gap: 4px;
  justify-content: center;
}
</style>
