<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  NButton,
  NPopconfirm,
  NProgress,
  NTag,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import { useUserStoreHook } from "@/store/modules/user";
import {
  FLOW_STATUS_LABELS,
  FLOW_STATUS_TAG_TYPE,
  taskFlowRuns,
  taskFlows,
  cancelTaskFlowRun,
  type TaskFlowRun,
  type TaskFlowStatus
} from "@/api/task";
import { formatDuration, formatTime } from "../../helpers";
import FlowRunDetailDrawer from "./FlowRunDetailDrawer.vue";

defineOptions({ name: "FlowRunPanel" });

const route = useRoute();
const router = useRouter();
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const rows = ref<TaskFlowRun[]>([]);
const loading = ref(false);
const flowOptions = ref<Array<{ label: string; value: number }>>([]);
const flowFilter = ref<number | null>(Number(route.query.flow) || null);
const statusFilter = ref<TaskFlowStatus | null>(
  (route.query.status as TaskFlowStatus) || null
);

const detailVisible = ref(false);
const detailId = ref<number | null>(null);
let timer: ReturnType<typeof setInterval> | null = null;

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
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

async function load(silent = false) {
  if (!silent) loading.value = true;
  try {
    const res = await taskFlowRuns.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      flow: flowFilter.value || undefined,
      status: statusFilter.value || undefined,
      ordering: "-id"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    if (!silent) message(e?.message || "加载执行记录失败", { type: "error" });
  } finally {
    if (!silent) loading.value = false;
  }
}

async function loadFlowOptions() {
  try {
    const res = await taskFlows.list({ page_size: 500, ordering: "project_id,name" });
    flowOptions.value = (res.data?.list || []).map(item => ({
      label: `${item.project_name} / ${item.name}`,
      value: item.id
    }));
  } catch {
    flowOptions.value = [];
  }
}

function openDetail(id: number) {
  detailId.value = id;
  detailVisible.value = true;
}

async function cancelRow(row: TaskFlowRun) {
  try {
    await cancelTaskFlowRun(row.id);
    message("已请求取消", { type: "success" });
    load(true);
  } catch (e: any) {
    message(e?.message || "取消失败", { type: "error" });
  }
}

watch(
  () => route.query.flow,
  value => {
    const next = Number(value) || null;
    if (next !== flowFilter.value) {
      flowFilter.value = next;
      pagination.page = 1;
      load();
    }
  }
);

onMounted(() => {
  loadFlowOptions();
  load();
  if (Number(route.query.run)) openDetail(Number(route.query.run));
  timer = setInterval(() => {
    if (!document.hidden) load(true);
  }, 5000);
});

onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
});

const STATUS_OPTIONS = (Object.keys(FLOW_STATUS_LABELS) as TaskFlowStatus[]).map(
  value => ({ label: FLOW_STATUS_LABELS[value], value })
);

const columns = computed<DataTableColumns<TaskFlowRun>>(() => [
  {
    title: "ID",
    key: "id",
    width: 80,
    render: row =>
      h(NButton, { text: true, type: "primary", onClick: () => openDetail(row.id) }, {
        default: () => `#${row.id}`
      })
  },
  {
    title: "任务流",
    key: "flow_name",
    minWidth: 190,
    render: row =>
      h(
        NButton,
        { text: true, type: "primary", onClick: () => openDetail(row.id) },
        { default: () => `${row.flow_name} · v${row.version}` }
      )
  },
  {
    title: "状态",
    key: "status",
    width: 105,
    render: row =>
      h(
        NTag,
        { size: "small", bordered: false, type: FLOW_STATUS_TAG_TYPE[row.status] },
        { default: () => FLOW_STATUS_LABELS[row.status] || row.status }
      )
  },
  {
    title: "节点进度",
    key: "progress",
    width: 170,
    render: row =>
      h("div", { class: "progress-cell" }, [
        h(NProgress, {
          type: "line",
          size: "small",
          percentage: row.node_summary.total
            ? Math.round((row.node_summary.finished / row.node_summary.total) * 100)
            : 0,
          showIndicator: false,
          status: row.status === "failed" ? "error" : row.status === "success" ? "success" : "default"
        }),
        h(
          "span",
          { class: "progress-text" },
          `${row.node_summary.finished}/${row.node_summary.total}`
        )
      ])
  },
  {
    title: "当前/活动节点",
    key: "current_nodes",
    minWidth: 160,
    ellipsis: { tooltip: true },
    render: row => row.current_nodes?.join("、") || "-"
  },
  {
    title: "触发",
    key: "trigger_type",
    width: 90,
    render: row =>
      ({ manual: "手动", api: "API", schedule: "定时" }[row.trigger_type] ||
        row.trigger_type)
  },
  {
    title: "重跑来源",
    key: "retry_of",
    width: 100,
    render: row =>
      row.retry_of
        ? h(
            NButton,
            { size: "tiny", text: true, type: "primary", onClick: () => openDetail(row.retry_of!) },
            { default: () => `重跑 #${row.retry_of}` }
          )
        : "—"
  },
  {
    title: "开始时间",
    key: "started_at",
    width: 168,
    render: row => formatTime(row.started_at || row.created_at)
  },
  {
    title: "耗时",
    key: "duration",
    width: 100,
    render: row => formatDuration(row.started_at || row.created_at, row.finished_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 150,
    fixed: "right",
    render: row => {
      const nodes: any[] = [
        h(NButton, { size: "tiny", text: true, type: "primary", onClick: () => openDetail(row.id) }, {
          default: () => "详情"
        })
      ];
      if (isAdmin.value && ["queued", "running"].includes(row.status)) {
        nodes.push(
          h(
            NPopconfirm,
            { onPositiveClick: () => cancelRow(row) },
            {
              trigger: () =>
                h(NButton, { size: "tiny", text: true, type: "warning" }, {
                  default: () => "取消"
                }),
              default: () => "取消该任务流及其在途子任务？"
            }
          )
        );
      }
      return h("div", { class: "action-links" }, nodes);
    }
  }
]);
</script>

<template>
  <div>
    <div class="toolbar">
      <n-select
        v-model:value="flowFilter"
        clearable
        filterable
        size="small"
        placeholder="按任务流筛选"
        style="width: 240px"
        :options="flowOptions"
        @update:value="() => { pagination.page = 1; load(); }"
      />
      <n-select
        v-model:value="statusFilter"
        clearable
        size="small"
        placeholder="状态"
        style="width: 130px"
        :options="STATUS_OPTIONS"
        @update:value="() => { pagination.page = 1; load(); }"
      />
      <n-button size="small" @click="pagination.page = 1; load()">刷新</n-button>
      <div class="toolbar-right">
        <n-button size="small" @click="router.push({ path: '/task/flows', query: { create: 1 } })">
          新建任务流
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
    />

    <flow-run-detail-drawer
      v-model:show="detailVisible"
      :run-id="detailId"
      @open-run="id => (detailId = id)"
      @updated="load(true)"
    />
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
}

.toolbar-right {
  margin-left: auto;
}

.action-links {
  display: flex;
  gap: 10px;
}

:deep(.progress-cell) {
  display: flex;
  gap: 6px;
  align-items: center;
}

:deep(.progress-text) {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--text-secondary);
}
</style>
