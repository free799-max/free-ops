<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import {
  NButton,
  NDataTable,
  NSpace,
  NTabPane,
  NTabs,
  NTag,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import {
  workflowCcs,
  workflowTasks,
  type WorkflowCc,
  type WorkflowTask
} from "@/api/workflow";
import { formatTime } from "@/views/ticket/helpers";
import TaskDetailDrawer from "../components/TaskDetailDrawer.vue";

defineOptions({ name: "WorkflowTasks" });

const router = useRouter();
const activeTab = ref("todo");
const loading = ref(false);
const rows = ref<WorkflowTask[]>([]);
const ccRows = ref<WorkflowCc[]>([]);
const drawerVisible = ref(false);
const activeTaskId = ref<number | null>(null);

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

const TASK_STATUS_LABELS: Record<string, string> = {
  pending: "待处理",
  approved: "已通过",
  rejected: "已驳回",
  returned: "已退回",
  canceled: "已取消"
};
const TASK_STATUS_TAG: Record<string, "default" | "info" | "success" | "warning" | "error"> = {
  pending: "warning",
  approved: "success",
  rejected: "error",
  returned: "warning",
  canceled: "default"
};
const APPROVAL_MODE_LABELS: Record<string, string> = {
  any: "或签",
  all: "会签",
  sequential: "依次审批"
};

async function load() {
  loading.value = true;
  try {
    if (activeTab.value === "cc") {
      const res = await workflowCcs.list({
        page: pagination.page,
        page_size: pagination.pageSize,
        ordering: "-id"
      });
      ccRows.value = res.data?.list || [];
      pagination.itemCount = res.data?.total || 0;
    } else {
      const res = await workflowTasks.list({
        scope: activeTab.value,
        page: pagination.page,
        page_size: pagination.pageSize,
        ordering: "-id"
      });
      rows.value = res.data?.list || [];
      pagination.itemCount = res.data?.total || 0;
    }
  } catch (e: any) {
    message(e?.message || "加载任务失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function changeTab() {
  pagination.page = 1;
  pagination.itemCount = 0;
  rows.value = [];
  ccRows.value = [];
  load();
}

function openTask(row: WorkflowTask) {
  activeTaskId.value = row.id;
  drawerVisible.value = true;
}

function goBusiness(row: { business_type?: string; business_id?: number | null }) {
  if (row.business_type === "ticket" && row.business_id) {
    router.push(`/ticket/detail/${row.business_id}`);
  }
}

async function markRead(row: WorkflowCc) {
  try {
    await workflowCcs.read(row.id);
    message("已标记已读", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const taskColumns: DataTableColumns<WorkflowTask> = [
  {
    title: "流程 / 业务",
    key: "instance_title",
    minWidth: 220,
    render: row =>
      h("div", [
        h("div", row.instance_title || "-"),
        h(
          "div",
          { style: "color:#999;font-size:12px" },
          `${row.definition_key || ""}${row.business_key ? ` · ${row.business_key}` : ""}`
        )
      ])
  },
  { title: "节点", key: "node_name", minWidth: 140 },
  {
    title: "审批模式",
    key: "approval_mode",
    width: 100,
    render: row => APPROVAL_MODE_LABELS[row.approval_mode] || row.approval_mode
  },
  {
    title: "审批人",
    key: "assignees",
    minWidth: 160,
    render: row =>
      (row.assignees || [])
        .map(item => item.label || item.nickname || item.username)
        .filter(Boolean)
        .join("、") || "-"
  },
  {
    title: "状态",
    key: "status",
    width: 90,
    render: row =>
      h(
        NTag,
        { size: "small", type: TASK_STATUS_TAG[row.status] || "default" },
        { default: () => TASK_STATUS_LABELS[row.status] || row.status }
      )
  },
  {
    title: "发起人",
    key: "start_user_name",
    width: 100,
    render: row => row.start_user_name || "-"
  },
  {
    title: "操作",
    key: "actions",
    width: 150,
    render: row =>
      h(NSpace, { size: "small" }, {
        default: () => [
          h(
            NButton,
            { size: "small", type: "primary", quaternary: true, onClick: () => openTask(row) },
            { default: () => (row.status === "pending" ? "处理" : "查看") }
          ),
          row.business_type === "ticket" && row.business_id
            ? h(
                NButton,
                { size: "small", quaternary: true, onClick: () => goBusiness(row) },
                { default: () => "工单" }
              )
            : null
        ]
      })
  }
];

const ccColumns: DataTableColumns<WorkflowCc> = [
  { title: "流程", key: "instance_title", minWidth: 220 },
  { title: "抄送节点", key: "node_name", width: 150 },
  { title: "发起人", key: "start_user_name", width: 110 },
  { title: "抄送时间", key: "created_at", width: 170, render: row => formatTime(row.created_at) },
  {
    title: "状态",
    key: "read_at",
    width: 90,
    render: row =>
      h(
        NTag,
        { size: "small", type: row.read_at ? "default" : "warning" },
        { default: () => (row.read_at ? "已读" : "未读") }
      )
  },
  {
    title: "操作",
    key: "actions",
    width: 180,
    render: row =>
      h(NSpace, { size: "small" }, {
        default: () => [
          row.business_type === "ticket" && row.business_id
            ? h(
                NButton,
                { size: "small", quaternary: true, type: "primary", onClick: () => goBusiness(row) },
                { default: () => "查看工单" }
              )
            : null,
          !row.read_at
            ? h(
                NButton,
                { size: "small", quaternary: true, onClick: () => markRead(row) },
                { default: () => "标记已读" }
              )
            : null
        ]
      })
  }
];

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <div class="page-title">审批中心</div>
        <div class="page-sub">处理待办审批任务，查看已办、我发起的流程与抄送通知</div>
      </div>
    </div>
    <div class="panel">
    <n-tabs v-model:value="activeTab" type="line" size="small" @update:value="changeTab">
      <n-tab-pane name="todo" tab="我的待办">
        <n-data-table
          remote
          size="small"
          :columns="taskColumns"
          :data="rows"
          :loading="loading"
          :pagination="pagination"
          :bordered="false"
          striped
        />
      </n-tab-pane>
      <n-tab-pane name="done" tab="我的已办">
        <n-data-table
          remote
          size="small"
          :columns="taskColumns"
          :data="rows"
          :loading="loading"
          :pagination="pagination"
          :bordered="false"
          striped
        />
      </n-tab-pane>
      <n-tab-pane name="created" tab="我发起的">
        <n-data-table
          remote
          size="small"
          :columns="taskColumns"
          :data="rows"
          :loading="loading"
          :pagination="pagination"
          :bordered="false"
          striped
        />
      </n-tab-pane>
      <n-tab-pane name="cc" tab="抄送我的">
        <n-data-table
          remote
          size="small"
          :columns="ccColumns"
          :data="ccRows"
          :loading="loading"
          :pagination="pagination"
          :bordered="false"
          striped
        />
      </n-tab-pane>
    </n-tabs>
    </div>

    <TaskDetailDrawer
      v-model:show="drawerVisible"
      :task-id="activeTaskId"
      @updated="load"
    />
  </div>
</template>

<style scoped>
.page-header {
  margin-bottom: 12px;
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
.panel {
  padding: 10px 14px;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.14);
  border-radius: 10px;
}
</style>
