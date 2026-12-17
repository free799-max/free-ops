<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NDataTable,
  NDrawer,
  NDrawerContent,
  NInput,
  NPopconfirm,
  NSelect,
  NSpace,
  NTag,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import {
  workflowInstances,
  type ProcessInstance
} from "@/api/workflow";
import DynamicForm from "@/components/DynamicForm/index.vue";
import { formatTime } from "@/views/ticket/helpers";

defineOptions({ name: "WorkflowInstances" });

const loading = ref(false);
const rows = ref<ProcessInstance[]>([]);
const keyword = ref("");
const statusFilter = ref<string | null>(null);
const detailVisible = ref(false);
const detailLoading = ref(false);
const detail = ref<ProcessInstance | null>(null);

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

const STATUS_OPTIONS = [
  { label: "审批中", value: "running" },
  { label: "已通过", value: "approved" },
  { label: "已驳回", value: "rejected" },
  { label: "已取消", value: "canceled" },
  { label: "已终止", value: "terminated" }
];
const STATUS_TAG: Record<string, "default" | "info" | "success" | "warning" | "error"> = {
  running: "warning",
  approved: "success",
  rejected: "error",
  canceled: "default",
  terminated: "default"
};
const STATUS_LABELS: Record<string, string> = {
  running: "审批中",
  approved: "已通过",
  rejected: "已驳回",
  canceled: "已取消",
  terminated: "已终止"
};
const LOG_ACTION_LABELS: Record<string, string> = {
  submit: "发起",
  approve: "通过",
  reject: "驳回",
  return: "退回",
  transfer: "转办",
  delegate: "委派",
  delegate_done: "委派意见",
  add_sign: "加签",
  remove_sign: "减签",
  withdraw_approval: "撤回审批",
  cancel: "撤销",
  terminate: "终止",
  timeout_approve: "超时通过",
  timeout_reject: "超时驳回",
  auto_approve: "自动通过",
  auto_reject: "自动驳回",
  remind: "提醒",
  cc: "抄送",
  reject_return: "驳回退回",
  timeout_return: "超时退回",
  instance_finished: "流程结束",
  condition_no_match: "条件无匹配"
};

const TASK_STATUS_TAG: Record<string, "default" | "info" | "success" | "warning" | "error"> = {
  pending: "warning",
  approved: "success",
  rejected: "error",
  returned: "warning",
  canceled: "default"
};
const TASK_STATUS_LABELS: Record<string, string> = {
  pending: "待处理",
  approved: "已通过",
  rejected: "已驳回",
  returned: "已退回",
  canceled: "已取消"
};
const ASSIGNEE_STATUS: Record<string, string> = {
  waiting: "等待中",
  pending: "待处理",
  approved: "已通过",
  rejected: "已驳回",
  skipped: "已跳过",
  canceled: "已取消",
  delegated: "委派中"
};

async function load() {
  loading.value = true;
  try {
    const res = await workflowInstances.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      status: statusFilter.value || undefined,
      ordering: "-id"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载流程实例失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

async function openDetail(row: ProcessInstance) {
  detailVisible.value = true;
  detailLoading.value = true;
  detail.value = null;
  try {
    const res = await workflowInstances.get(row.id);
    detail.value = res.data;
  } catch (e: any) {
    message(e?.message || "加载流程详情失败", { type: "error" });
  } finally {
    detailLoading.value = false;
  }
}

async function refreshDetail() {
  if (!detail.value) return;
  try {
    const res = await workflowInstances.get(detail.value.id);
    detail.value = res.data;
    load();
  } catch (e: any) {
    message(e?.message || "刷新失败", { type: "error" });
  }
}

async function cancelInstance() {
  if (!detail.value) return;
  try {
    await workflowInstances.cancel(detail.value.id, "发起人撤销");
    message("流程已撤销", { type: "success" });
    refreshDetail();
  } catch (e: any) {
    message(e?.message || "撤销失败", { type: "error" });
  }
}

async function terminateInstance() {
  if (!detail.value) return;
  try {
    await workflowInstances.terminate(detail.value.id, "管理员终止");
    message("流程已终止", { type: "success" });
    refreshDetail();
  } catch (e: any) {
    message(e?.message || "终止失败", { type: "error" });
  }
}

const columns: DataTableColumns<ProcessInstance> = [
  { title: "标题", key: "title", minWidth: 220 },
  {
    title: "流程标识",
    key: "definition_key",
    width: 150,
    render: row => `${row.definition_key} v${row.definition_version}`
  },
  {
    title: "业务键",
    key: "business_key",
    width: 120,
    render: row => row.business_key || "-"
  },
  {
    title: "状态",
    key: "status",
    width: 90,
    render: row =>
      h(
        NTag,
        { size: "small", type: STATUS_TAG[row.status] || "default" },
        { default: () => STATUS_LABELS[row.status] || row.status }
      )
  },
  {
    title: "发起人",
    key: "start_user_name",
    width: 110,
    render: row => row.start_user_name || "-"
  },
  {
    title: "发起时间",
    key: "started_at",
    width: 170,
    render: row => formatTime(row.started_at)
  },
  {
    title: "结束时间",
    key: "ended_at",
    width: 170,
    render: row => formatTime(row.ended_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 90,
    render: row =>
      h(
        NButton,
        { size: "small", quaternary: true, type: "primary", onClick: () => openDetail(row) },
        { default: () => "查看" }
      )
  }
];

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <div class="page-title">流程实例</div>
        <div class="page-sub">查看所有工单审批流程的运行状态、审批任务与操作日志</div>
      </div>
      <n-space size="small">
        <n-input
          v-model:value="keyword"
          clearable
          size="small"
          placeholder="搜索标题/摘要/业务键"
          style="width: 220px"
          @keyup.enter="search"
          @clear="search"
        />
        <n-select
          v-model:value="statusFilter"
          clearable
          size="small"
          placeholder="状态"
          :options="STATUS_OPTIONS"
          style="width: 120px"
          @update:value="search"
        />
        <n-button size="small" @click="search">查询</n-button>
      </n-space>
    </div>

    <div class="panel">
      <n-data-table
        remote
        size="small"
        :columns="columns"
        :data="rows"
        :loading="loading"
        :pagination="pagination"
        :bordered="false"
      />
    </div>

    <n-drawer v-model:show="detailVisible" :width="760" :max-width="760">
      <n-drawer-content title="流程实例详情" closable>
        <div v-if="detailLoading" style="color:#999">加载中...</div>
        <template v-else-if="detail">
          <div class="detail-head">
            <div class="detail-title">{{ detail.title }}</div>
            <n-space size="small">
              <n-tag size="small" :type="STATUS_TAG[detail.status] || 'default'">
                {{ STATUS_LABELS[detail.status] || detail.status }}
              </n-tag>
              <n-button
                v-if="detail.status === 'running'"
                size="small"
                type="warning"
                secondary
                @click="cancelInstance"
              >
                撤销流程
              </n-button>
              <n-popconfirm
                v-if="detail.status === 'running'"
                @positive-click="terminateInstance"
              >
                <template #trigger>
                  <n-button size="small" type="error" secondary>终止流程</n-button>
                </template>
                确认终止该流程实例？
              </n-popconfirm>
            </n-space>
          </div>

          <div class="meta-grid">
            <div><span>流程</span>{{ detail.definition_name }} ({{ detail.definition_key }} v{{ detail.definition_version }})</div>
            <div><span>发起人</span>{{ detail.start_user_name || "-" }}</div>
            <div><span>业务键</span>{{ detail.business_key || "-" }}</div>
            <div><span>发起时间</span>{{ formatTime(detail.started_at) }}</div>
            <div><span>结束时间</span>{{ formatTime(detail.ended_at) }}</div>
            <div>
              <span>当前节点</span>
              {{ (detail.active_nodes || []).map(node => node.node_name || node.node_id).join("、") || "-" }}
            </div>
          </div>

          <div class="section-title">表单数据</div>
          <div class="form-box">
            <DynamicForm
              :schema="detail.form_schema"
              :model-value="detail.form_data || {}"
              readonly
            />
          </div>

          <div class="section-title">审批任务</div>
          <div class="task-list">
            <div v-for="task in detail.tasks || []" :key="task.id" class="task-row">
              <div class="task-line">
                <strong>{{ task.node_name }}</strong>
                <n-tag size="small" :type="TASK_STATUS_TAG[task.status] || 'default'">
                  {{ TASK_STATUS_LABELS[task.status] || task.status }}
                </n-tag>
                <span class="muted">{{ task.created_at ? formatTime(task.created_at) : "" }}</span>
              </div>
              <div class="assignee-line">
                <span
                  v-for="assignee in task.assignees || []"
                  :key="assignee.id"
                  class="assignee-chip"
                >
                  {{ assignee.label || assignee.nickname || assignee.username }}
                  （{{ ASSIGNEE_STATUS[assignee.status] || assignee.status }}）
                  <template v-if="assignee.comment">：{{ assignee.comment }}</template>
                </span>
              </div>
            </div>
          </div>

          <div class="section-title">操作记录</div>
          <div class="log-list">
            <div v-for="log in detail.logs || []" :key="log.id" class="log-row">
              <div class="log-line">
                <strong>{{ LOG_ACTION_LABELS[log.action] || log.action }}</strong>
                <span class="muted">{{ log.operator_name || "系统" }} · {{ log.node_name || "-" }}</span>
                <span class="muted" style="margin-left:auto">{{ formatTime(log.created_at) }}</span>
              </div>
              <div v-if="log.comment" class="log-comment">{{ log.comment }}</div>
            </div>
          </div>
        </template>
      </n-drawer-content>
    </n-drawer>
  </div>
</template>



<style scoped>
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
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
.detail-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.detail-title {
  font-size: 16px;
  font-weight: 600;
}
.meta-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
  font-size: 13px;
  color: #666;
  margin-bottom: 14px;
}
.meta-grid span {
  color: #999;
  margin-right: 8px;
}
.section-title {
  font-size: 13px;
  font-weight: 600;
  margin: 16px 0 8px;
}
.form-box {
  padding: 12px;
  border: 1px solid rgba(128, 128, 128, 0.18);
  border-radius: 8px;
}
.task-list,
.log-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.task-row,
.log-row {
  padding: 8px 10px;
  border-radius: 6px;
  background: rgba(128, 128, 128, 0.06);
  font-size: 13px;
}
.task-line,
.log-line {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.assignee-line {
  margin-top: 6px;
  color: #555;
}
.assignee-chip {
  display: inline-block;
  margin-right: 12px;
}
.muted {
  color: #999;
  font-size: 12px;
}
.log-comment {
  margin-top: 6px;
  color: #555;
  white-space: pre-wrap;
}
</style>
