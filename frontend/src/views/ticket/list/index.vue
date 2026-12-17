<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import {
  NButton,
  NDataTable,
  NIcon,
  NInput,
  NSelect,
  NSpace,
  NTag,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import IconAdd from "~icons/ri/add-line";
import IconRefresh from "~icons/ri/refresh-line";
import {
  PRIORITY_LABELS,
  PRIORITY_TAG_TYPE,
  STATUS_LABELS,
  STATUS_TAG_TYPE,
  TICKET_STATUS_OPTIONS,
  ticketApi,
  ticketTypes,
  type ListQuery,
  type Ticket,
  type TicketStats,
  type TicketType
} from "@/api/ticket";
import { PRIORITY_OPTIONS, formatTime } from "../helpers";

defineOptions({ name: "TicketList" });

const router = useRouter();
const rows = ref<Ticket[]>([]);
const loading = ref(false);
const stats = ref<TicketStats | null>(null);
const types = ref<TicketType[]>([]);
const mode = ref<"all" | "assigned" | "reported" | "unassigned">("all");
const keyword = ref("");
const statusFilter = ref<string | null>(null);
const priorityFilter = ref<string | null>(null);
const typeFilter = ref<number | null>(null);

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  onUpdatePage(page: number) {
    pagination.page = page;
    load();
  },
  onUpdatePageSize(size: number) {
    pagination.pageSize = size;
    pagination.page = 1;
    load();
  }
});

const typeOptions = ref<Array<{ label: string; value: number }>>([]);
const statusOptions = TICKET_STATUS_OPTIONS;

const modeCards = [
  { key: "all", label: "全部工单", hint: "当前可见的全部工单", stat: "total" },
  { key: "assigned", label: "分配给我", hint: "处理人为我的工单", stat: "my_assigned" },
  { key: "reported", label: "我上报的", hint: "由我提交的工单", stat: "my_reported" },
  { key: "unassigned", label: "待分派", hint: "尚未分配处理人", stat: "unassigned" }
] as const;

function buildParams(): ListQuery {
  const params: ListQuery = {
    page: pagination.page,
    page_size: pagination.pageSize,
    search: keyword.value.trim() || undefined,
    ordering: "-updated_at"
  };
  if (statusFilter.value) params.status = statusFilter.value;
  if (priorityFilter.value) params.priority = priorityFilter.value;
  if (typeFilter.value) params.type = typeFilter.value;
  if (mode.value === "assigned") params.assignee = "me";
  if (mode.value === "reported") params.reporter = "me";
  if (mode.value === "unassigned") params.unassigned = "1";
  return params;
}

async function load() {
  loading.value = true;
  try {
    const res = await ticketApi.list(buildParams());
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载工单失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadStats() {
  try {
    const res = await ticketApi.stats();
    stats.value = res.data;
  } catch {
    // ignore
  }
}

async function loadOptions() {
  try {
    const res = await ticketTypes.list({ page_size: 200, ordering: "sort,id" });
    types.value = res.data?.list || [];
    typeOptions.value = types.value
      .filter(item => item.is_active)
      .map(item => ({ label: item.name, value: item.id }));
  } catch {
    typeOptions.value = [];
  }
}

function search() {
  pagination.page = 1;
  load();
}

function resetFilters() {
  keyword.value = "";
  statusFilter.value = null;
  priorityFilter.value = null;
  typeFilter.value = null;
  search();
}

function switchMode(next: typeof mode.value) {
  mode.value = next;
  pagination.page = 1;
  load();
}

function openDetail(row: Ticket) {
  router.push(`/ticket/detail/${row.id}`);
}

function refreshAll() {
  load();
  loadStats();
}

const columns: DataTableColumns<Ticket> = [
  {
    title: "工单号",
    key: "ticket_no",
    width: 170,
    render: row => h("span", { class: "ticket-no" }, row.ticket_no)
  },
  {
    title: "标题",
    key: "title",
    minWidth: 240,
    render: row =>
      h("div", { class: "title-cell" }, [
        h("span", { class: "title-text" }, row.title),
        row.assignee_group_name
          ? h("span", { class: "title-sub" }, `处理组：${row.assignee_group_name}`)
          : null
      ])
  },
  {
    title: "类型",
    key: "type_name",
    width: 130,
    render: row => row.type_name || "-"
  },
  {
    title: "状态",
    key: "status",
    width: 100,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: STATUS_TAG_TYPE[row.status] || "default",
          bordered: false
        },
        { default: () => row.status_label || STATUS_LABELS[row.status] || row.status }
      )
  },
  {
    title: "优先级",
    key: "priority",
    width: 90,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: PRIORITY_TAG_TYPE[row.priority] || "default",
          bordered: false
        },
        { default: () => row.priority_label || PRIORITY_LABELS[row.priority] || row.priority }
      )
  },
  {
    title: "上报人",
    key: "reporter_name",
    width: 100,
    render: row => row.reporter_name || "系统"
  },
  {
    title: "处理人",
    key: "assignee_name",
    width: 110,
    render: row => row.assignee_name || row.assignee_group_name || "未分派"
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => formatTime(row.updated_at || row.created_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 90,
    fixed: "right",
    render: row =>
      h(
        NButton,
        {
          size: "small",
          type: "primary",
          quaternary: true,
          onClick: (event: MouseEvent) => {
            event.stopPropagation();
            openDetail(row);
          }
        },
        { default: () => "查看" }
      )
  }
];

onMounted(async () => {
  await Promise.all([loadOptions(), load(), loadStats()]);
});
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <div class="page-title">工单中心</div>
        <div class="page-sub">提交工单、跟踪审批进度，并处理分配给你的运维工单</div>
      </div>
      <n-space size="small">
        <n-button size="small" @click="refreshAll">
          <template #icon><n-icon><IconRefresh /></n-icon></template>
          刷新
        </n-button>
        <n-button size="small" type="primary" @click="router.push('/ticket/create')">
          <template #icon><n-icon><IconAdd /></n-icon></template>
          提交工单
        </n-button>
      </n-space>
    </div>

    <div class="stat-grid">
      <button
        v-for="card in modeCards"
        :key="card.key"
        type="button"
        class="stat-card"
        :class="{ active: mode === card.key }"
        @click="switchMode(card.key)"
      >
        <div class="stat-label">{{ card.label }}</div>
        <div class="stat-value">{{ (stats as any)?.[card.stat] ?? 0 }}</div>
        <div class="stat-hint">{{ card.hint }}</div>
      </button>
    </div>

    <div class="panel">
      <div class="filter-bar">
        <n-input
          v-model:value="keyword"
          size="small"
          clearable
          placeholder="搜索工单号、标题、描述"
          style="width: 240px"
          @keyup.enter="search"
          @clear="search"
        />
        <n-select
          v-model:value="statusFilter"
          size="small"
          clearable
          placeholder="状态"
          :options="statusOptions"
          style="width: 120px"
          @update:value="search"
        />
        <n-select
          v-model:value="priorityFilter"
          size="small"
          clearable
          placeholder="优先级"
          :options="PRIORITY_OPTIONS"
          style="width: 110px"
          @update:value="search"
        />
        <n-select
          v-model:value="typeFilter"
          size="small"
          clearable
          placeholder="工单类型"
          :options="typeOptions"
          style="width: 150px"
          @update:value="search"
        />
        <n-button size="small" type="primary" secondary @click="search">查询</n-button>
        <n-button size="small" quaternary @click="resetFilters">重置</n-button>
      </div>
      <n-data-table
        remote
        size="small"
        :columns="columns"
        :data="rows"
        :loading="loading"
        :pagination="pagination"
        :bordered="false"
        :row-props="row => ({ onClick: () => openDetail(row), style: 'cursor: pointer' })"
      />
    </div>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
}
.page-sub {
  margin-top: 4px;
  font-size: 12px;
  color: #8a8f99;
}
.stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
@media (max-width: 900px) {
  .stat-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
.stat-card {
  padding: 14px 16px;
  text-align: left;
  cursor: pointer;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.16);
  border-radius: 10px;
  transition: all 0.15s;
}
.stat-card:hover {
  border-color: #93c5fd;
  box-shadow: 0 4px 14px rgb(37 99 235 / 8%);
}
.stat-card.active {
  background: rgba(37, 99, 235, 0.06);
  border-color: #2563eb;
}
.stat-label {
  font-size: 12px;
  color: #64748b;
}
.stat-value {
  margin-top: 4px;
  font-size: 24px;
  font-weight: 600;
  line-height: 1.2;
}
.stat-hint {
  margin-top: 4px;
  font-size: 11px;
  color: #94a3b8;
}
.panel {
  padding: 12px;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.14);
  border-radius: 10px;
}
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 10px;
}
:deep(.ticket-no) {
  font-size: 12px;
  color: #64748b;
}
:deep(.title-cell) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
:deep(.title-text) {
  font-size: 13px;
  font-weight: 500;
}
:deep(.title-sub) {
  font-size: 11px;
  color: #94a3b8;
}
</style>
