<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import dayjs from "dayjs";
import {
  NBadge,
  NButton,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import {
  getDoneApprovals,
  getTodoApprovals,
  PRIORITY_TAG_TYPE,
  STATUS_TAG_TYPE,
  type TicketListItem
} from "@/api/ticket";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import TicketDetailDrawer from "../components/TicketDetailDrawer.vue";

defineOptions({ name: "TicketApproval" });

type Tab = "todo" | "done";
const tab = ref<Tab>("todo");

const rows = ref<TicketListItem[]>([]);
const loading = ref(false);
const todoCount = ref(0);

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

async function refreshTodoCount() {
  try {
    const r = await getTodoApprovals({ page: 1, page_size: 1 });
    todoCount.value = r.data?.total || 0;
  } catch {
    // 角标加载失败静默
  }
}

async function load() {
  loading.value = true;
  try {
    const params = { page: pagination.page, page_size: pagination.pageSize };
    const r =
      tab.value === "todo"
        ? await getTodoApprovals(params)
        : await getDoneApprovals(params);
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
    if (tab.value === "todo") todoCount.value = pagination.itemCount;
  } catch {
    // 加载失败由空态兜底
  } finally {
    loading.value = false;
  }
}

function onTabChange() {
  pagination.page = 1;
  load();
}

// ---------------- 详情 ----------------

const drawer = ref(false);
const currentId = ref<number | null>(null);

function openDetail(row: TicketListItem) {
  currentId.value = row.id;
  drawer.value = true;
}

function onRefresh() {
  load();
  refreshTodoCount();
}

const DetailIcon = useRenderIcon("ri:file-list-2-line");
const AuditIcon = useRenderIcon("ri:checkbox-circle-line");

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
    title: "提交时间",
    key: "created_at",
    width: 140,
    render: row => fmtTime(row.created_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 90,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        tab.value === "todo"
          ? h(
              NTooltip,
              { trigger: "hover" },
              {
                default: () => "审批",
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
                    { icon: () => h(AuditIcon) }
                  )
              }
            )
          : h(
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
  load();
  refreshTodoCount();
});
</script>

<template>
  <div class="page">
    <div class="page-header">
      <n-tabs
        v-model:value="tab"
        type="line"
        size="small"
        class="scope-tabs"
        @update:value="onTabChange"
      >
        <n-tab name="todo">
          <n-badge :value="todoCount" :max="99" :offset="[8, -4]">
            待审批
          </n-badge>
        </n-tab>
        <n-tab name="done" tab="已审批" />
      </n-tabs>
      <n-button size="small" quaternary @click="load">刷新</n-button>
    </div>

    <n-data-table
      remote
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      :scroll-x="1250"
      striped
      flex-height
    />

    <TicketDetailDrawer
      v-model:show="drawer"
      :ticket-id="currentId"
      @refresh="onRefresh"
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
  padding-bottom: 12px;
}

.scope-tabs {
  width: 280px;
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
