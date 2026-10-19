<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import {
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import {
  cancelTicket,
  getTickets,
  urgeTicket,
  PRIORITY_OPTIONS,
  PRIORITY_TAG_TYPE,
  STATUS_OPTIONS,
  STATUS_TAG_TYPE,
  type TicketListItem
} from "@/api/ticket";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import TicketDetailDrawer from "../components/TicketDetailDrawer.vue";

defineOptions({ name: "TicketMine" });

const router = useRouter();

type Scope = "mine" | "done" | "cc";
const scope = ref<Scope>("mine");

const filters = reactive({
  status: null as string | null,
  priority: null as string | null,
  search: ""
});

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
      scope: scope.value,
      status: (filters.status as any) || undefined,
      priority: (filters.priority as any) || undefined,
      search: filters.search.trim() || undefined,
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

function onTabChange() {
  filters.status = null;
  filters.priority = null;
  filters.search = "";
  search();
}

function goCreate() {
  router.push("/ticket/create");
}

// ---------------- 详情 ----------------

const drawer = ref(false);
const currentId = ref<number | null>(null);

function openDetail(row: TicketListItem) {
  currentId.value = row.id;
  drawer.value = true;
}

async function doUrge(row: TicketListItem) {
  await urgeTicket(row.id);
  message("已催办", { type: "success" });
}

async function doCancel(row: TicketListItem) {
  await cancelTicket(row.id);
  message("已撤销", { type: "success" });
  load();
}

const DetailIcon = useRenderIcon("ri:file-list-2-line");
const UrgeIcon = useRenderIcon("ri:alarm-warning-line");
const CancelIcon = useRenderIcon("ri:close-circle-line");
const AddIcon = useRenderIcon("ri:add-line", { width: "14px", height: "14px" });
const SearchIcon = useRenderIcon("ri:search-line", {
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
    title: "操作",
    key: "actions",
    width: 120,
    align: "center",
    fixed: "right",
    render: row => {
      const btns = [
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
      ];
      // 催办 / 撤销：仅「我创建的」进行中工单
      if (scope.value === "mine" && row.status === "running") {
        btns.push(
          h(
            NPopconfirm,
            { onPositiveClick: () => doUrge(row) },
            {
              default: () => "催办当前处理人？",
              trigger: () =>
                h(
                  NTooltip,
                  { trigger: "hover" },
                  {
                    default: () => "催办",
                    trigger: () =>
                      h(
                        NButton,
                        {
                          quaternary: true,
                          circle: true,
                          size: "small",
                          type: "warning"
                        },
                        { icon: () => h(UrgeIcon) }
                      )
                  }
                )
            }
          ),
          h(
            NPopconfirm,
            { onPositiveClick: () => doCancel(row) },
            {
              default: () => "确认撤销该工单？",
              trigger: () =>
                h(
                  NTooltip,
                  { trigger: "hover" },
                  {
                    default: () => "撤销",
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
        );
      }
      return h("div", { class: "action-cell" }, btns);
    }
  }
];

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-header">
      <n-tabs
        v-model:value="scope"
        type="line"
        size="small"
        class="scope-tabs"
        @update:value="onTabChange"
      >
        <n-tab name="mine" tab="我创建的" />
        <n-tab name="done" tab="我经手的" />
        <n-tab name="cc" tab="抄送我的" />
      </n-tabs>
      <n-button
        type="primary"
        size="small"
        :render-icon="() => h(AddIcon)"
        @click="goCreate"
      >
        新建工单
      </n-button>
    </div>

    <div class="toolbar">
      <div class="toolbar-filters">
        <n-select
          v-model:value="filters.status"
          clearable
          size="small"
          :options="STATUS_OPTIONS"
          placeholder="状态"
          class="f-item"
          @update:value="search"
        />
        <n-select
          v-model:value="filters.priority"
          clearable
          size="small"
          :options="PRIORITY_OPTIONS"
          placeholder="优先级"
          class="f-item"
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
      :scroll-x="1300"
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
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.scope-tabs {
  width: 280px;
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

.f-item {
  width: 120px;
}

.f-search {
  width: 200px;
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
