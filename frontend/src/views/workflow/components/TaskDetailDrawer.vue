<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
  NButton,
  NDrawer,
  NDrawerContent,
  NInput,
  NModal,
  NSelect,
  NSpace,
  NTag
} from "naive-ui";
import { message } from "@/utils/message";
import { getOptionUsers, workflowTasks, type UserOption, type WorkflowTaskDetail } from "@/api/workflow";
import DynamicForm from "@/components/DynamicForm/index.vue";
import { formatTime } from "@/views/ticket/helpers";

const props = defineProps<{
  show: boolean;
  taskId: number | null;
}>();

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "updated"): void;
}>();

const router = useRouter();
const loading = ref(false);
const detail = ref<WorkflowTaskDetail | null>(null);
const formData = ref<Record<string, any>>({});
const users = ref<UserOption[]>([]);
const actionLoading = ref(false);
const actionType = ref<string | null>(null);
const actionComment = ref("");
const targetUserId = ref<number | null>(null);
const returnTarget = ref<string | null>(null);
const addUserIds = ref<number[]>([]);
const placement = ref<"before" | "after">("after");
const removeAssigneeId = ref<number | null>(null);
const nodeAssignees = ref<Record<string, number[]>>({});

const drawerTitle = computed(() =>
  detail.value ? `任务处理 · ${detail.value.node_name}` : "任务处理"
);
const drawerVisible = computed({
  get: () => props.show,
  set: (value: boolean) => emit("update:show", value)
});
const modalVisible = computed({
  get: () => actionType.value !== null,
  set: (value: boolean) => {
    if (!value) actionType.value = null;
  }
});

const userOptions = computed(() =>
  users.value.map(user => ({
    label: user.label || user.nickname || user.username,
    value: user.id
  }))
);
const myPending = computed(() =>
  (detail.value?.my_assignees || []).some(item => item.status === "pending")
);
const canAct = computed(
  () =>
    !!detail.value &&
    detail.value.status === "pending" &&
    detail.value.instance?.status === "running" &&
    myPending.value
);
const canWithdraw = computed(
  () =>
    !!detail.value &&
    detail.value.status === "pending" &&
    (detail.value.my_assignees || []).some(item => item.status === "approved")
);
const removableAssignees = computed(() =>
  (detail.value?.assignees || [])
    .filter(item => ["pending", "waiting"].includes(item.status))
    .map(item => ({
      label: `${item.label || item.nickname || item.username} (${item.order})`,
      value: item.id
    }))
);
const nextSelectNodes = computed(() => {
  const nodes = detail.value?.instance?.flow_model?.nodes || [];
  return nodes.filter(
    (node: any) =>
      node.type === "approval" &&
      node.id !== detail.value?.node_id &&
      String(node.candidate?.strategy || "").toUpperCase() === "APPROVE_USER_SELECT"
  );
});
const APPROVAL_MODE_LABELS: Record<string, string> = {
  any: "或签",
  all: "会签",
  sequential: "依次审批"
};
const WORKFLOW_STATUS_LABELS: Record<string, string> = {
  running: "审批中",
  approved: "已通过",
  rejected: "已驳回",
  canceled: "已取消",
  terminated: "已终止"
};
const returnNodeOptions = computed(() => {
  const nodes = detail.value?.instance?.flow_model?.nodes || [];
  return nodes
    .filter((node: any) => node.type !== "end")
    .map((node: any) => ({
      label: `${node.name || node.id} (${node.id})`,
      value: node.id
    }));
});

const ACTION_TITLES: Record<string, string> = {
  approve: "审批通过",
  reject: "驳回",
  return: "退回",
  transfer: "转办",
  delegate: "委派",
  addSign: "加签",
  removeSign: "减签",
  withdraw: "撤回审批"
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
const ASSIGNEE_TAG: Record<string, "default" | "info" | "success" | "warning" | "error"> = {
  waiting: "default",
  pending: "warning",
  approved: "success",
  rejected: "error",
  skipped: "default",
  canceled: "default",
  delegated: "info"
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

async function loadUsers() {
  if (users.value.length) return;
  try {
    const res = await getOptionUsers({ limit: 200 });
    users.value = res.data || [];
  } catch {
    users.value = [];
  }
}

async function loadDetail() {
  if (!props.taskId) return;
  loading.value = true;
  try {
    const res = await workflowTasks.get(props.taskId);
    detail.value = res.data;
    formData.value = { ...(res.data.form_context?.form_data || {}) };
  } catch (e: any) {
    message(e?.message || "加载任务失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

watch(
  () => [props.show, props.taskId],
  async ([show]) => {
    if (show && props.taskId) {
      await Promise.all([loadUsers(), loadDetail()]);
    }
  },
  { immediate: true }
);

function goTicket() {
  if (detail.value?.business_type === "ticket" && detail.value.business_id) {
    drawerVisible.value = false;
    router.push(`/ticket/detail/${detail.value.business_id}`);
  }
}

function openAction(type: string) {
  actionType.value = type;
  actionComment.value = "";
  targetUserId.value = null;
  addUserIds.value = [];
  placement.value = "after";
  removeAssigneeId.value = null;
  nodeAssignees.value = {};
  if (type === "return") {
    const startNode = (detail.value?.instance?.flow_model?.nodes || []).find(
      (node: any) => node.type === "start"
    );
    returnTarget.value = startNode?.id || "start";
  }
  if (type === "removeSign") {
    removeAssigneeId.value = removableAssignees.value[0]?.value ?? null;
  }
}

async function submitAction() {
  if (!detail.value || !actionType.value) return;
  const taskId = detail.value.id;
  const type = actionType.value;
  const comment = actionComment.value.trim();
  try {
    if (type === "approve") {
      const selections: Record<string, number[]> = {};
      for (const node of nextSelectNodes.value) {
        const selected = nodeAssignees.value[node.id] || [];
        if (!selected.length) {
          message(`请为节点「${node.name || node.id}」选择审批人`, { type: "warning" });
          return;
        }
        selections[node.id] = selected;
      }
      await workflowTasks.approve(taskId, {
        comment,
        form_data: formData.value,
        node_assignees: Object.keys(selections).length ? selections : null
      });
    } else if (type === "reject") {
      await workflowTasks.reject(taskId, {
        comment,
        form_data: formData.value
      });
    } else if (type === "return") {
      await workflowTasks.returnTo(taskId, {
        comment,
        target_node_id: returnTarget.value
      });
    } else if (type === "transfer") {
      if (!targetUserId.value) {
        message("请选择目标用户", { type: "warning" });
        return;
      }
      await workflowTasks.transfer(taskId, {
        target_user_id: targetUserId.value,
        comment
      });
    } else if (type === "delegate") {
      if (!targetUserId.value) {
        message("请选择目标用户", { type: "warning" });
        return;
      }
      await workflowTasks.delegate(taskId, {
        target_user_id: targetUserId.value,
        comment
      });
    } else if (type === "addSign") {
      if (!addUserIds.value.length) {
        message("请选择加签用户", { type: "warning" });
        return;
      }
      await workflowTasks.addSign(taskId, {
        user_ids: addUserIds.value,
        placement: placement.value,
        comment
      });
    } else if (type === "removeSign") {
      if (!removeAssigneeId.value) {
        message("请选择要减签的审批人", { type: "warning" });
        return;
      }
      await workflowTasks.removeSign(taskId, {
        assignee_id: removeAssigneeId.value,
        comment
      });
    } else if (type === "withdraw") {
      await workflowTasks.withdraw(taskId, { comment });
    }
    message("操作成功", { type: "success" });
    actionType.value = null;
    emit("updated");
    await loadDetail();
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}
</script>

<template>
  <n-drawer v-model:show="drawerVisible" :width="860" :max-width="860">
    <n-drawer-content :title="drawerTitle" closable>
      <div v-if="loading" class="loading-tip">加载中...</div>
      <template v-else-if="detail">
        <div class="task-header">
          <div class="task-title">{{ detail.instance?.title || detail.instance_title }}</div>
          <n-space size="small" align="center">
            <n-tag size="small" type="info">{{ detail.node_name }}</n-tag>
            <n-tag size="small">
              {{ APPROVAL_MODE_LABELS[detail.approval_mode] || detail.approval_mode }}
            </n-tag>
            <n-button
              v-if="detail.business_type === 'ticket' && detail.business_id"
              size="small"
              type="primary"
              secondary
              @click="goTicket"
            >
              查看工单
            </n-button>
          </n-space>
        </div>

        <div class="meta-grid">
          <div><span>发起人</span>{{ detail.start_user_name || "-" }}</div>
          <div><span>发起时间</span>{{ formatTime(detail.started_at) }}</div>
          <div>
            <span>流程状态</span>
            {{ WORKFLOW_STATUS_LABELS[detail.instance?.status || detail.instance_status || ""] || detail.instance?.status || detail.instance_status }}
          </div>
          <div><span>审批状态</span>{{ ASSIGNEE_STATUS[detail.my_assignee_status || ""] || detail.my_assignee_status || "-" }}</div>
        </div>

        <div class="section-title">表单信息</div>
        <div class="form-box">
          <DynamicForm
            v-model="formData"
            :schema="detail.form_context?.schema"
            :readonly="!canAct"
          />
        </div>

        <div class="section-title">审批人</div>
        <div class="assignee-list">
          <div v-for="assignee in detail.assignees" :key="assignee.id" class="assignee-row">
            <div class="assignee-main">
              <span class="name">{{ assignee.label || assignee.nickname || assignee.username }}</span>
              <n-tag v-if="assignee.kind === 'delegate'" size="small" type="info">委派</n-tag>
              <n-tag size="small" :type="ASSIGNEE_TAG[assignee.status] || 'default'">
                {{ ASSIGNEE_STATUS[assignee.status] || assignee.status }}
              </n-tag>
              <span class="time">{{ formatTime(assignee.acted_at) }}</span>
            </div>
            <div v-if="assignee.comment" class="comment">{{ assignee.comment }}</div>
          </div>
        </div>

        <div v-if="canAct || canWithdraw" class="action-bar">
          <template v-if="canAct">
            <n-button type="primary" @click="openAction('approve')">通过</n-button>
            <n-button type="error" secondary @click="openAction('reject')">驳回</n-button>
            <n-button @click="openAction('return')">退回</n-button>
            <n-button @click="openAction('transfer')">转办</n-button>
            <n-button @click="openAction('delegate')">委派</n-button>
            <n-button @click="openAction('addSign')">加签</n-button>
            <n-button
              v-if="removableAssignees.length"
              @click="openAction('removeSign')"
            >
              减签
            </n-button>
          </template>
          <n-button v-if="canWithdraw" @click="openAction('withdraw')">撤回审批</n-button>
        </div>

        <div class="section-title">审批记录</div>
        <div class="log-list">
          <div v-for="log in detail.instance?.logs || []" :key="log.id" class="log-row">
            <div class="log-head">
              <span class="log-action">{{ LOG_ACTION_LABELS[log.action] || log.action }}</span>
              <span class="log-meta">
                {{ log.operator_name || "系统" }} · {{ log.node_name || "-" }} ·
                {{ formatTime(log.created_at) }}
              </span>
            </div>
            <div v-if="log.comment" class="log-comment">{{ log.comment }}</div>
          </div>
        </div>
      </template>
    </n-drawer-content>
  </n-drawer>

  <n-modal
    v-model:show="modalVisible"
    preset="card"
    :title="actionType ? ACTION_TITLES[actionType] || actionType : ''"
    style="width: 520px; max-width: 95vw"
  >
    <div class="modal-field">
      <label>审批意见</label>
      <n-input
        v-model:value="actionComment"
        type="textarea"
        :autosize="{ minRows: 3, maxRows: 6 }"
        placeholder="填写意见（可选）"
      />
    </div>
    <template v-if="actionType === 'approve' && nextSelectNodes.length">
      <div v-for="node in nextSelectNodes" :key="node.id" class="modal-field">
        <label>下一节点「{{ node.name || node.id }}」审批人</label>
        <n-select
          v-model:value="nodeAssignees[node.id]"
          multiple
          filterable
          :options="userOptions"
          placeholder="选择审批人"
        />
      </div>
    </template>
    <div v-if="['transfer', 'delegate'].includes(actionType || '')" class="modal-field">
      <label>{{ actionType === "transfer" ? "转办给" : "委派给" }}</label>
      <n-select
        v-model:value="targetUserId"
        filterable
        :options="userOptions"
        placeholder="选择用户"
      />
    </div>
    <div v-if="actionType === 'return'" class="modal-field">
      <label>退回目标节点</label>
      <n-select
        v-model:value="returnTarget"
        :options="returnNodeOptions"
        placeholder="选择目标节点"
      />
    </div>
    <template v-if="actionType === 'addSign'">
      <div class="modal-field">
        <label>加签用户</label>
        <n-select
          v-model:value="addUserIds"
          multiple
          filterable
          :options="userOptions"
          placeholder="选择用户"
        />
      </div>
      <div class="modal-field">
        <label>加签位置</label>
        <n-select
          v-model:value="placement"
          :options="[
            { label: '当前审批人之后', value: 'after' },
            { label: '当前审批人之前', value: 'before' }
          ]"
        />
      </div>
    </template>
    <div v-if="actionType === 'removeSign'" class="modal-field">
      <label>减签审批人</label>
      <n-select
        v-model:value="removeAssigneeId"
        :options="removableAssignees"
        placeholder="选择审批人"
      />
    </div>
    <template #footer>
      <n-space justify="end">
        <n-button @click="actionType = null">取消</n-button>
        <n-button type="primary" :loading="actionLoading" @click="submitAction">
          确定
        </n-button>
      </n-space>
    </template>
  </n-modal>
</template>

<style scoped>
.loading-tip {
  color: #999;
  padding: 20px 0;
}
.task-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.task-title {
  font-size: 16px;
  font-weight: 600;
}
.meta-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
  font-size: 13px;
  margin-bottom: 16px;
  color: #666;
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
.assignee-list,
.log-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.assignee-row,
.log-row {
  padding: 8px 10px;
  border-radius: 6px;
  background: rgba(128, 128, 128, 0.06);
  font-size: 13px;
}
.assignee-main {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.assignee-main .time {
  color: #999;
  font-size: 12px;
  margin-left: auto;
}
.comment,
.log-comment {
  margin-top: 6px;
  color: #555;
  white-space: pre-wrap;
}
.action-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin: 16px 0 4px;
}
.log-head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.log-action {
  font-weight: 600;
}
.log-meta {
  color: #999;
  font-size: 12px;
}
.modal-field {
  margin-bottom: 12px;
}
.modal-field label {
  display: block;
  font-size: 12px;
  color: #888;
  margin-bottom: 6px;
}
</style>
