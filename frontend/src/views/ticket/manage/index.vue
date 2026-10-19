<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import dayjs from "dayjs";
import { NButton, NTag, NTooltip, type DataTableColumns } from "naive-ui";
import {
  getCategories,
  getTickets,
  PRIORITY_OPTIONS,
  PRIORITY_TAG_TYPE,
  STATUS_OPTIONS,
  STATUS_TAG_TYPE,
  type TicketCategory,
  type TicketListItem
} from "@/api/ticket";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import TicketDetailDrawer from "../components/TicketDetailDrawer.vue";

defineOptions({ name: "TicketManage" });

const filters = reactive({
  status: null as string | null,
  category: null as number | null,
  priority: null as string | null,
  search: "",
  range: null as [number, number] | null
});

const categories = ref<TicketCategory[]>([]);

async function loadCategories() {
  try {
    const r = await getCategories();
    categories.value = r.data || [];
  } catch {
    // 筛选项加载失败不阻断页面
  }
}

const rows = ref<TicketListItem[]>([]);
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
    const r = await getTickets({
      scope: "manage",
      status: (filters.status as any) || undefined,
      category: filters.category ?? undefined,
      priority: (filters.priority as any) || undefined,
      search: filters.search.trim() || undefined,
      created_after: filters.range
        ? dayjs(filters.range[0]).format("YYYY-MM-DDT00:00:00")
        : undefined,
      created_before: filters.range
        ? dayjs(filters.range[1]).format("YYYY-MM-DDT23:59:59")
        : undefined,
      page: pagination.page,
      page_size: pagination.pageSize
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch {
    // 加载失败由空态兜底
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

function reset() {
  filters.status = null;
  filters.category = null;
  filters.priority = null;
  filters.search = "";
  filters.range = null;
  search();
}

// ---------------- 详情 ----------------

const drawer = ref(false);
const currentId = ref<number | null>(null);

function openDetail(row: TicketListItem) {
  currentId.value = row.id;
  drawer.value = true;
}

const DetailIcon = useRenderIcon("ri:file-list-2-line");
const SearchIcon = useRenderIcon("ri:search-line", {
  width: "14px",
  height: "14px"
});
const ResetIcon = useRenderIcon("ri:refresh-line", {
  width: "14px",
  height: "14px"
});

const fmtTime = (t: string | null) =>
  t ? dayjs(t).format("YYYY-MM-DD HH:mm") : "-";

const columns: DataTableColumns<TicketListItem> = [
  {
    title: "单号",
    key: "sn",
    width: 170,
    render: row => h("span", { class: "sn-text" }, row.sn)
  },
  {
    title: "标题",
    key: "title",
    minWidth: 180,
    ellipsis: { tooltip: true }
  },
  { title: "分类", key: "category_name", width: 100, align: "center" },
  {
    title: "流程",
    key: "process_name",
    width: 140,
    ellipsis: { tooltip: true },
    render: row => `${row.process_name} v${row.process_version}`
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
    title: "当前节点",
    key: "current_node_name",
    width: 100,
    align: "center",
    render: row => row.current_node_name || "-"
  },
  {
    title: "当前处理人",
    key: "current_assignee_names",
    width: 140,
    ellipsis: { tooltip: true },
    render: row => row.current_assignee_names?.join("、") || "-"
  },
  { title: "提交人", key: "creator_name", width: 100, align: "center" },
  {
    title: "优先级",
    key: "priority",
    width: 80,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: PRIORITY_TAG_TYPE[row.priority] || "default",
          bordered: false
        },
        { default: () => row.priority_label }
      )
  },
  {
    title: "创建时间",
    key: "created_at",
    width: 140,
    render: row => fmtTime(row.created_at)
  },
  {
    title: "完成时间",
    key: "finished_at",
    width: 140,
    render: row => fmtTime(row.finished_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 70,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "详情",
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
        )
      ])
  }
];

onMounted(() => {
  loadCategories();
  load();
});
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>工单管理</h2>
    </div>

    <div class="toolbar">
      <div class="toolbar-filters">
        <n-select
          v-model:value="filters.status"
          clearable
          size="small"
          :options="STATUS_OPTIONS"
          placeholder="状态"
          class="f-status"
          @update:value="search"
        />
        <n-select
          v-model:value="filters.category"
          clearable
          filterable
          size="small"
          :options="categories.map(c => ({ label: c.name, value: c.id }))"
          placeholder="分类"
          class="f-category"
          @update:value="search"
        />
        <n-select
          v-model:value="filters.priority"
          clearable
          size="small"
          :options="PRIORITY_OPTIONS"
          placeholder="优先级"
          class="f-priority"
          @update:value="search"
        />
        <n-input
          v-model:value="filters.search"
          clearable
          size="small"
          placeholder="搜索单号 / 标题"
          class="f-search"
          @keyup.enter="search"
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
      :scroll-x="1500"
      striped
      flex-height
    />

    <TicketDetailDrawer
      v-model:show="drawer"
      :ticket-id="currentId"
      @refresh="load"
    />
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.page-header {
  margin-bottom: 16px;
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
}

.f-status,
.f-priority {
  width: 110px;
}

.f-category {
  width: 140px;
}

.f-search {
  width: 190px;
}

.f-range {
  width: 226px;
}

.toolbar-actions {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

.sn-text {
  font-family: "JetBrains Mono", Consolas, monospace;
  font-size: 12px;
}

.action-cell {
  display: flex;
  gap: 4px;
  justify-content: center;
}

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
