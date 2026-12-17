<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  NButton,
  NCheckbox,
  NForm,
  NFormItem,
  NIcon,
  NInput,
  NModal,
  NSelect,
  NSpace,
  NSpin,
  NTabPane,
  NTabs,
  NTag
} from "naive-ui";
import { message } from "@/utils/message";
import IconArrowLeft from "~icons/ri/arrow-left-line";
import IconPlus from "~icons/ri/add-line";
import {
  PRIORITY_LABELS,
  PRIORITY_TAG_TYPE,
  STATUS_LABELS,
  STATUS_TAG_TYPE,
  ticketApi,
  type Ticket
} from "@/api/ticket";
import {
  getOptionGroups,
  getOptionUsers,
  workflowInstances,
  workflowTasks,
  type GroupOption,
  type ProcessInstance,
  type UserOption,
  type WorkflowTask
} from "@/api/workflow";
import DynamicForm from "@/components/DynamicForm/index.vue";
import TaskDetailDrawer from "@/views/workflow/components/TaskDetailDrawer.vue";
import { formatSize, formatTime } from "../helpers";

defineOptions({ name: "TicketDetail" });

const route = useRoute();
const router = useRouter();
const ticketId = Number(route.params.id);

const loading = ref(true);
const ticket = ref<Ticket | null>(null);
const workflowInstance = ref<ProcessInstance | null>(null);
const users = ref<UserOption[]>([]);
const groups = ref<GroupOption[]>([]);
const pendingTasks = ref<WorkflowTask[]>([]);
const taskDrawerVisible = ref(false);
const activeTaskId = ref<number | null>(null);
const activeTab = ref("info");

const commentText = ref("");
const commentInternal = ref(false);
const commenting = ref(false);
const fileInput = ref<HTMLInputElement | null>(null);
const uploading = ref(false);

const actionModal = ref<string | null>(null);
const actionLoading = ref(false);
const actionForm = reactive({
  assignee_id: null as number | null,
  group_id: null as number | null,
  comment: "",
  note: "",
  reason: ""
});

const editVisible = ref(false);
const editSaving = ref(false);
const editForm = reactive({
  title: "",
  description: "",
  form_data: {} as Record<string, any>
});

const newLink = reactive({
  to_ticket: null as number | null,
  link_type: "related"
});
const newAsset = reactive({
  asset_id: null as number | null,
  relation: "affected"
});

const userOptions = computed(() =>
  users.value.map(user => ({
    label: user.label || user.nickname || user.username,
    value: user.id
  }))
);
const groupOptions = computed(() =>
  groups.value.map(group => ({ label: group.name, value: group.id }))
);
const modalVisible = computed({
  get: () => actionModal.value !== null,
  set: (value: boolean) => {
    if (!value) actionModal.value = null;
  }
});
const allowed = computed(() => ticket.value?.allowed_actions || {});
const workflowRunning = computed(
  () =>
    ticket.value?.workflow_instance_status === "running" ||
    workflowInstance.value?.status === "running"
);
const schemaFields = computed(() => ticket.value?.form_schema_snapshot?.fields || []);

const ACTION_TITLES: Record<string, string> = {
  assign: "分派工单",
  pending: "挂起工单",
  resolve: "解决工单",
  close: "关闭工单",
  reopen: "重开工单",
  cancel: "取消工单"
};
const LOG_ACTION_LABELS: Record<string, string> = {
  submit: "提交",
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
const WORKFLOW_STATUS_LABELS: Record<string, string> = {
  running: "审批中",
  approved: "已通过",
  rejected: "已驳回",
  canceled: "已取消",
  terminated: "已终止"
};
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
const ASSIGNEE_STATUS_LABELS: Record<string, string> = {
  waiting: "等待中",
  pending: "待处理",
  approved: "已通过",
  rejected: "已驳回",
  skipped: "已跳过",
  canceled: "已取消",
  delegated: "委派中"
};
const APPROVAL_MODE_LABELS: Record<string, string> = {
  any: "或签",
  all: "会签",
  sequential: "依次审批"
};

async function loadOptions() {
  try {
    const [userRes, groupRes] = await Promise.all([
      getOptionUsers({ limit: 200 }),
      getOptionGroups()
    ]);
    users.value = userRes.data || [];
    groups.value = groupRes.data || [];
  } catch {
    // ignore
  }
}

async function loadInstance() {
  const instanceId = ticket.value?.workflow_instance;
  if (!instanceId) {
    workflowInstance.value = null;
    return;
  }
  try {
    const res = await workflowInstances.get(instanceId);
    workflowInstance.value = res.data;
  } catch {
    workflowInstance.value = null;
  }
}

async function loadPendingTasks() {
  try {
    const res = await workflowTasks.list({
      scope: "todo",
      business_type: "ticket",
      business_id: ticketId,
      page_size: 20,
      ordering: "-id"
    });
    pendingTasks.value = res.data?.list || [];
  } catch {
    pendingTasks.value = [];
  }
}

async function fetchTicket() {
  const res = await ticketApi.get(ticketId);
  ticket.value = res.data;
}

async function load() {
  loading.value = true;
  try {
    await fetchTicket();
    await Promise.all([loadInstance(), loadPendingTasks()]);
  } catch (e: any) {
    message(e?.message || "加载工单失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function refresh() {
  try {
    await fetchTicket();
    await Promise.all([loadInstance(), loadPendingTasks()]);
  } catch (e: any) {
    message(e?.message || "刷新失败", { type: "error" });
  }
}

async function claim() {
  try {
    await ticketApi.claim(ticketId);
    message("已认领工单", { type: "success" });
    refresh();
  } catch (e: any) {
    message(e?.message || "认领失败", { type: "error" });
  }
}

function openAction(type: string) {
  actionModal.value = type;
  actionForm.assignee_id = null;
  actionForm.group_id = null;
  actionForm.comment = "";
  actionForm.note = "";
  actionForm.reason = "";
}

async function submitAction() {
  if (!actionModal.value) return;
  const type = actionModal.value;
  actionLoading.value = true;
  try {
    if (type === "assign") {
      if (!actionForm.assignee_id && !actionForm.group_id) {
        message("请选择处理人或处理组", { type: "warning" });
        return;
      }
      await ticketApi.assign(ticketId, {
        assignee_id: actionForm.assignee_id,
        group_id: actionForm.group_id,
        comment: actionForm.comment
      });
    } else if (type === "pending") {
      await ticketApi.pending(ticketId, {
        reason: actionForm.reason,
        note: actionForm.note
      });
    } else if (type === "resolve") {
      await ticketApi.resolve(ticketId, actionForm.note);
    } else if (type === "close") {
      await ticketApi.close(ticketId, actionForm.comment);
    } else if (type === "reopen") {
      await ticketApi.reopen(ticketId, actionForm.reason);
    } else if (type === "cancel") {
      await ticketApi.cancel(ticketId, actionForm.reason);
    }
    message("操作成功", { type: "success" });
    actionModal.value = null;
    await refresh();
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  } finally {
    actionLoading.value = false;
  }
}

async function resume() {
  try {
    await ticketApi.resume(ticketId);
    message("已恢复处理", { type: "success" });
    refresh();
  } catch (e: any) {
    message(e?.message || "恢复失败", { type: "error" });
  }
}

function openEdit() {
  if (!ticket.value) return;
  editForm.title = ticket.value.title;
  editForm.description = ticket.value.description || "";
  editForm.form_data = JSON.parse(JSON.stringify(ticket.value.form_data || {}));
  editVisible.value = true;
}

async function saveEdit() {
  if (!ticket.value) return;
  editSaving.value = true;
  try {
    const payload: Record<string, any> = {
      title: editForm.title.trim(),
      description: editForm.description
    };
    if (!workflowRunning.value && schemaFields.value.length) {
      payload.form_data = editForm.form_data;
    }
    await ticketApi.update(ticketId, payload);
    message("已保存", { type: "success" });
    editVisible.value = false;
    await refresh();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    editSaving.value = false;
  }
}

async function submitComment() {
  const content = commentText.value.trim();
  if (!content) {
    message("请填写回复内容", { type: "warning" });
    return;
  }
  commenting.value = true;
  try {
    await ticketApi.comments.create(ticketId, {
      content,
      is_internal: commentInternal.value
    });
    commentText.value = "";
    commentInternal.value = false;
    message("回复已提交", { type: "success" });
    await refresh();
  } catch (e: any) {
    message(e?.message || "提交失败", { type: "error" });
  } finally {
    commenting.value = false;
  }
}

function pickFile() {
  fileInput.value?.click();
}

async function onFileChange(event: Event) {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  uploading.value = true;
  try {
    await ticketApi.attachments.upload(ticketId, file);
    message("附件已上传", { type: "success" });
    await refresh();
  } catch (e: any) {
    message(e?.message || "上传失败", { type: "error" });
  } finally {
    uploading.value = false;
    input.value = "";
  }
}

async function downloadAttachment(attachmentId: number, name: string) {
  try {
    const blob = await ticketApi.downloadAttachment(attachmentId);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = name || "attachment";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (e: any) {
    message(e?.message || "下载失败", { type: "error" });
  }
}

async function addLink() {
  if (!newLink.to_ticket) {
    message("请填写目标工单 ID", { type: "warning" });
    return;
  }
  try {
    await ticketApi.links.create(ticketId, {
      to_ticket: Number(newLink.to_ticket),
      link_type: newLink.link_type
    });
    newLink.to_ticket = null;
    message("已关联", { type: "success" });
    await refresh();
  } catch (e: any) {
    message(e?.message || "关联失败", { type: "error" });
  }
}

async function addAsset() {
  if (!newAsset.asset_id) {
    message("请填写资产 ID", { type: "warning" });
    return;
  }
  try {
    await ticketApi.assets.add(ticketId, {
      asset_id: Number(newAsset.asset_id),
      relation: newAsset.relation
    });
    newAsset.asset_id = null;
    message("已关联资产", { type: "success" });
    await refresh();
  } catch (e: any) {
    message(e?.message || "关联资产失败", { type: "error" });
  }
}

async function removeAsset(assetId: number, relation: string) {
  try {
    await ticketApi.assets.remove(ticketId, assetId, relation);
    message("已移除", { type: "success" });
    await refresh();
  } catch (e: any) {
    message(e?.message || "移除失败", { type: "error" });
  }
}

function openTask(task: WorkflowTask) {
  activeTaskId.value = task.id;
  taskDrawerVisible.value = true;
}

async function onTaskUpdated() {
  taskDrawerVisible.value = false;
  await refresh();
}

onMounted(async () => {
  await Promise.all([loadOptions(), load()]);
});
</script>

<template>
  <div class="detail-page">
    <div class="top-bar">
      <n-button quaternary size="small" @click="router.push('/ticket/list')">
        <template #icon><n-icon><IconArrowLeft /></n-icon></template>
        返回工单中心
      </n-button>
      <n-button size="small" quaternary @click="router.push('/workflow/tasks')">
        审批中心
      </n-button>
    </div>

    <div v-if="loading" class="loading-box">
      <n-spin size="large" />
    </div>
    <template v-else-if="ticket">
      <div class="panel head-panel">
        <div class="head-row">
          <div class="head-main">
            <div class="ticket-no">{{ ticket.ticket_no }}</div>
            <div class="ticket-title">{{ ticket.title }}</div>
            <n-space size="small" align="center" style="margin-top: 8px">
              <n-tag size="small" :type="STATUS_TAG_TYPE[ticket.status] || 'default'">
                {{ ticket.status_label || STATUS_LABELS[ticket.status] || ticket.status }}
              </n-tag>
              <n-tag size="small" :type="PRIORITY_TAG_TYPE[ticket.priority] || 'default'">
                {{ ticket.priority_label || PRIORITY_LABELS[ticket.priority] || ticket.priority }}
              </n-tag>
              <n-tag v-if="ticket.workflow_instance_status" size="small" type="info">
                审批：{{ WORKFLOW_STATUS_LABELS[ticket.workflow_instance_status] || ticket.workflow_instance_status }}
              </n-tag>
              <n-tag v-if="ticket.source && ticket.source !== 'web'" size="small">
                来源：{{ ticket.source }}
              </n-tag>
            </n-space>
          </div>
          <n-space size="small" wrap class="action-row">
            <n-button
              v-if="allowed.can_claim"
              size="small"
              type="primary"
              @click="claim"
            >
              认领工单
            </n-button>
            <n-button v-if="allowed.can_assign" size="small" @click="openAction('assign')">
              分派
            </n-button>
            <n-button v-if="allowed.can_pending" size="small" @click="openAction('pending')">
              挂起
            </n-button>
            <n-button v-if="allowed.can_resume" size="small" type="primary" @click="resume">
              恢复处理
            </n-button>
            <n-button
              v-if="allowed.can_resolve"
              size="small"
              type="success"
              @click="openAction('resolve')"
            >
              解决
            </n-button>
            <n-button
              v-if="allowed.can_close"
              size="small"
              type="success"
              secondary
              @click="openAction('close')"
            >
              关闭
            </n-button>
            <n-button v-if="allowed.can_reopen" size="small" @click="openAction('reopen')">
              重开
            </n-button>
            <n-button v-if="allowed.can_edit" size="small" @click="openEdit">编辑</n-button>
            <n-button
              v-if="allowed.can_cancel"
              size="small"
              type="error"
              secondary
              @click="openAction('cancel')"
            >
              取消工单
            </n-button>
          </n-space>
        </div>

        <div class="meta-grid">
          <div><span>工单类型</span>{{ ticket.type_name || "-" }}</div>
          <div><span>上报人</span>{{ ticket.reporter_name || "系统" }}</div>
          <div><span>处理人</span>{{ ticket.assignee_name || "未分派" }}</div>
          <div><span>处理组</span>{{ ticket.assignee_group_name || "-" }}</div>
          <div><span>关联项目</span>{{ ticket.project_name || "-" }}</div>
          <div><span>创建时间</span>{{ formatTime(ticket.created_at) }}</div>
          <div><span>更新时间</span>{{ formatTime(ticket.updated_at) }}</div>
          <div><span>解决时间</span>{{ formatTime(ticket.resolved_at) }}</div>
          <div><span>关闭时间</span>{{ formatTime(ticket.closed_at) }}</div>
        </div>

        <div v-if="ticket.pending_reason || ticket.pending_note" class="pending-tip">
          挂起原因：{{ ticket.pending_reason || "-" }}
          <template v-if="ticket.pending_note"> · {{ ticket.pending_note }}</template>
        </div>
      </div>

      <div v-if="pendingTasks.length" class="panel todo-panel">
        <div class="todo-title">待我审批</div>
        <div v-for="task in pendingTasks" :key="task.id" class="todo-row">
          <div>
            <div class="todo-node">{{ task.node_name }}</div>
            <div class="todo-sub">
              {{ APPROVAL_MODE_LABELS[task.approval_mode] || task.approval_mode }}
              <template v-if="task.assignees?.length">
                · 审批人：{{ task.assignees.map(a => a.label || a.nickname || a.username).join("、") }}
              </template>
            </div>
          </div>
          <n-button size="small" type="primary" @click="openTask(task)">
            立即处理
          </n-button>
        </div>
      </div>
      <div
        v-else-if="workflowRunning && workflowInstance?.active_nodes?.length"
        class="panel waiting-panel"
      >
        当前等待节点：
        <strong>
          {{ workflowInstance.active_nodes.map(node => node.node_name || node.node_id).join("、") }}
        </strong>
        审批中，审批完成后工单将进入处理阶段。
      </div>
      <div
        v-else-if="workflowRunning && ticket.workflow_status === 'running'"
        class="panel waiting-panel"
      >
        流程审批中，请等待审批人处理。
      </div>

      <div class="content-grid">
        <div class="main-col">
          <div class="panel">
            <n-tabs v-model:value="activeTab" type="line" size="small">
              <n-tab-pane name="info" tab="工单信息">
                <div class="section-label">问题描述</div>
                <div class="description">{{ ticket.description || "无描述" }}</div>
                <template v-if="schemaFields.length">
                  <div class="section-label" style="margin-top: 16px">表单信息</div>
                  <DynamicForm
                    :schema="ticket.form_schema_snapshot"
                    :model-value="ticket.form_data || {}"
                    readonly
                  />
                </template>
              </n-tab-pane>
              <n-tab-pane name="approval" tab="审批记录">
                <template v-if="workflowInstance">
                  <div class="flow-head">
                    <strong>{{ workflowInstance.definition_name }}</strong>
                    <n-tag size="small" type="info">v{{ workflowInstance.definition_version }}</n-tag>
                    <n-tag size="small">
                      {{ WORKFLOW_STATUS_LABELS[workflowInstance.status] || workflowInstance.status }}
                    </n-tag>
                  </div>
                  <div class="task-flow">
                    <div
                      v-for="task in workflowInstance.tasks || []"
                      :key="task.id"
                      class="task-node"
                    >
                      <div class="task-node-head">
                        <span class="task-node-name">{{ task.node_name }}</span>
                        <n-tag
                          size="tiny"
                          :type="TASK_STATUS_TAG[task.status] || 'default'"
                          :bordered="false"
                        >
                          {{ TASK_STATUS_LABELS[task.status] || task.status }}
                        </n-tag>
                        <span class="task-node-mode">
                          {{ APPROVAL_MODE_LABELS[task.approval_mode] || task.approval_mode }}
                        </span>
                      </div>
                      <div
                        v-for="assignee in task.assignees || []"
                        :key="assignee.id"
                        class="task-assignee-row"
                      >
                        <span class="assignee-name">
                          {{ assignee.label || assignee.nickname || assignee.username }}
                        </span>
                        <span class="assignee-state">
                          {{ ASSIGNEE_STATUS_LABELS[assignee.status] || assignee.status }}
                        </span>
                        <span v-if="assignee.comment" class="assignee-comment">
                          {{ assignee.comment }}
                        </span>
                        <span class="assignee-time">{{ formatTime(assignee.acted_at) }}</span>
                      </div>
                    </div>
                    <div v-if="!(workflowInstance.tasks || []).length" class="muted">
                      暂无审批节点
                    </div>
                  </div>
                  <div class="section-label" style="margin-top: 16px">流程操作日志</div>
                  <div class="log-list">
                    <div
                      v-for="log in workflowInstance.logs || []"
                      :key="log.id"
                      class="log-row"
                    >
                      <div class="log-line">
                        <strong>{{ LOG_ACTION_LABELS[log.action] || log.action }}</strong>
                        <span class="muted">
                          {{ log.operator_name || "系统" }} · {{ log.node_name || "-" }}
                        </span>
                        <span class="muted log-time">{{ formatTime(log.created_at) }}</span>
                      </div>
                      <div v-if="log.comment" class="log-comment">{{ log.comment }}</div>
                    </div>
                  </div>
                </template>
                <div v-else class="muted">该工单未配置审批流程</div>
              </n-tab-pane>
              <n-tab-pane name="comments" :tab="`回复记录（${(ticket.comments || []).length}）`">
                <div class="comment-list">
                  <div
                    v-for="comment in ticket.comments || []"
                    :key="comment.id"
                    class="comment-item"
                  >
                    <div class="comment-head">
                      <strong>{{ comment.author_name || "系统" }}</strong>
                      <n-tag v-if="comment.is_internal" size="tiny" type="warning">内部备注</n-tag>
                      <span class="muted">{{ formatTime(comment.created_at) }}</span>
                    </div>
                    <div class="comment-body">{{ comment.content }}</div>
                  </div>
                  <div v-if="!(ticket.comments || []).length" class="muted">暂无回复</div>
                </div>
                <div class="comment-editor">
                  <n-input
                    v-model:value="commentText"
                    type="textarea"
                    :autosize="{ minRows: 3, maxRows: 8 }"
                    placeholder="输入回复内容"
                  />
                  <div class="editor-footer">
                    <n-checkbox v-if="allowed.can_handle" v-model:checked="commentInternal">
                      内部备注（仅处理人可见）
                    </n-checkbox>
                    <span v-else />
                    <n-button type="primary" :loading="commenting" @click="submitComment">
                      提交回复
                    </n-button>
                  </div>
                </div>
              </n-tab-pane>
            </n-tabs>
          </div>
        </div>

        <div class="side-col">
          <div class="panel">
            <div class="side-title">附件</div>
            <div class="attachment-list">
              <div
                v-for="attachment in ticket.attachments || []"
                :key="attachment.id"
                class="attachment-row"
              >
                <span class="attachment-name" :title="attachment.original_name">
                  {{ attachment.original_name }}
                </span>
                <span class="muted">{{ formatSize(attachment.size) }}</span>
                <n-button
                  size="tiny"
                  quaternary
                  type="primary"
                  @click="downloadAttachment(attachment.id, attachment.original_name)"
                >
                  下载
                </n-button>
              </div>
              <div v-if="!(ticket.attachments || []).length" class="muted">暂无附件</div>
            </div>
            <input
              ref="fileInput"
              type="file"
              style="display: none"
              @change="onFileChange"
            />
            <n-button
              size="small"
              secondary
              :loading="uploading"
              style="margin-top: 8px"
              @click="pickFile"
            >
              <template #icon><n-icon><IconPlus /></n-icon></template>
              上传附件
            </n-button>
          </div>

          <div class="panel">
            <div class="side-title">关联工单</div>
            <div v-for="link in ticket.links || []" :key="link.id" class="relation-row">
              <a class="link" @click="router.push(`/ticket/detail/${link.to_ticket}`)">
                {{ link.to_ticket_no }}
              </a>
              <span class="relation-title">{{ link.to_ticket_title }}</span>
              <n-tag size="tiny">{{ link.link_type }}</n-tag>
            </div>
            <div v-if="!(ticket.links || []).length" class="muted">暂无关联工单</div>
            <div class="inline-add">
              <n-input
                :value="newLink.to_ticket ? String(newLink.to_ticket) : ''"
                size="tiny"
                placeholder="目标工单 ID"
                style="flex: 1"
                @update:value="value => (newLink.to_ticket = value ? Number(value) : null)"
              />
              <n-select
                v-model:value="newLink.link_type"
                size="tiny"
                style="width: 92px"
                :options="[
                  { label: '相关', value: 'related' },
                  { label: '重复', value: 'duplicate' },
                  { label: '阻塞', value: 'blocks' },
                  { label: '被阻塞', value: 'blocked_by' }
                ]"
              />
              <n-button size="tiny" @click="addLink">添加</n-button>
            </div>
          </div>

          <div class="panel">
            <div class="side-title">关联资产</div>
            <div
              v-for="item in ticket.ticket_assets || []"
              :key="item.id"
              class="relation-row"
            >
              <span class="relation-title">{{ item.asset_name || item.asset }}</span>
              <n-tag size="tiny">{{ item.relation }}</n-tag>
              <n-button
                size="tiny"
                quaternary
                type="error"
                @click="removeAsset(item.asset, item.relation)"
              >
                移除
              </n-button>
            </div>
            <div v-if="!(ticket.ticket_assets || []).length" class="muted">暂无关联资产</div>
            <div class="inline-add">
              <n-input
                :value="newAsset.asset_id ? String(newAsset.asset_id) : ''"
                size="tiny"
                placeholder="资产 ID"
                style="flex: 1"
                @update:value="value => (newAsset.asset_id = value ? Number(value) : null)"
              />
              <n-select
                v-model:value="newAsset.relation"
                size="tiny"
                style="width: 92px"
                :options="[
                  { label: '影响资产', value: 'affected' },
                  { label: '变更目标', value: 'change_target' },
                  { label: '关联资产', value: 'linked' }
                ]"
              />
              <n-button size="tiny" @click="addAsset">添加</n-button>
            </div>
          </div>

          <div class="panel">
            <div class="side-title">操作记录</div>
            <div class="timeline-list">
              <div v-for="item in ticket.timeline || []" :key="item.id" class="timeline-row">
                <div class="timeline-dot" />
                <div class="timeline-content">
                  <div class="timeline-summary">{{ item.summary }}</div>
                  <div class="muted">
                    {{ item.actor_name || "系统" }} · {{ formatTime(item.created_at) }}
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- 操作弹窗 -->
    <n-modal
      v-model:show="modalVisible"
      preset="card"
      :title="actionModal ? ACTION_TITLES[actionModal] || actionModal : ''"
      style="width: 500px; max-width: 95vw"
    >
      <template v-if="actionModal === 'assign'">
        <n-form size="small" label-placement="top">
          <n-form-item label="处理人">
            <n-select
              v-model:value="actionForm.assignee_id"
              filterable
              clearable
              :options="userOptions"
              placeholder="选择处理人"
            />
          </n-form-item>
          <n-form-item label="处理组">
            <n-select
              v-model:value="actionForm.group_id"
              filterable
              clearable
              :options="groupOptions"
              placeholder="选择处理组"
            />
          </n-form-item>
          <n-form-item label="备注">
            <n-input
              v-model:value="actionForm.comment"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 4 }"
              placeholder="可选"
            />
          </n-form-item>
        </n-form>
      </template>
      <template v-else-if="actionModal === 'pending'">
        <n-form size="small" label-placement="top">
          <n-form-item label="挂起原因">
            <n-select
              v-model:value="actionForm.reason"
              :options="[
                { label: '等待第三方处理', value: '等待第三方处理' },
                { label: '等待用户反馈', value: '等待用户反馈' },
                { label: '等待变更窗口', value: '等待变更窗口' },
                { label: '其他', value: '其他' }
              ]"
              placeholder="选择原因"
            />
          </n-form-item>
          <n-form-item label="补充说明">
            <n-input
              v-model:value="actionForm.note"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 4 }"
              placeholder="可选"
            />
          </n-form-item>
        </n-form>
      </template>
      <template v-else-if="actionModal === 'resolve'">
        <n-form size="small" label-placement="top">
          <n-form-item label="解决方案说明">
            <n-input
              v-model:value="actionForm.note"
              type="textarea"
              :autosize="{ minRows: 3, maxRows: 6 }"
              placeholder="说明处理结果"
            />
          </n-form-item>
        </n-form>
      </template>
      <template v-else-if="actionModal === 'close'">
        <n-form size="small" label-placement="top">
          <n-form-item label="关闭说明">
            <n-input
              v-model:value="actionForm.comment"
              type="textarea"
              :autosize="{ minRows: 3, maxRows: 6 }"
              placeholder="可选"
            />
          </n-form-item>
        </n-form>
      </template>
      <template v-else-if="actionModal === 'reopen' || actionModal === 'cancel'">
        <n-form size="small" label-placement="top">
          <n-form-item :label="actionModal === 'reopen' ? '重开原因' : '取消原因'">
            <n-input
              v-model:value="actionForm.reason"
              type="textarea"
              :autosize="{ minRows: 3, maxRows: 6 }"
              placeholder="请填写原因"
            />
          </n-form-item>
        </n-form>
      </template>
      <template #footer>
        <n-space justify="end">
          <n-button size="small" @click="actionModal = null">取消</n-button>
          <n-button size="small" type="primary" :loading="actionLoading" @click="submitAction">
            确定
          </n-button>
        </n-space>
      </template>
    </n-modal>

    <!-- 编辑弹窗 -->
    <n-modal
      v-model:show="editVisible"
      preset="card"
      title="编辑工单"
      style="width: 680px; max-width: 95vw"
    >
      <n-form size="small" label-placement="top">
        <n-form-item label="标题" required>
          <n-input v-model:value="editForm.title" />
        </n-form-item>
        <n-form-item label="详细描述">
          <n-input
            v-model:value="editForm.description"
            type="textarea"
            :autosize="{ minRows: 3, maxRows: 6 }"
          />
        </n-form-item>
        <template v-if="!workflowRunning && schemaFields.length">
          <div class="section-label">表单信息</div>
          <DynamicForm
            v-model="editForm.form_data"
            :schema="ticket?.form_schema_snapshot"
          />
        </template>
        <div v-else-if="workflowRunning" class="muted">
          审批中的工单请在审批任务中修改表单字段。
        </div>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button size="small" @click="editVisible = false">取消</n-button>
          <n-button size="small" type="primary" :loading="editSaving" @click="saveEdit">
            保存
          </n-button>
        </n-space>
      </template>
    </n-modal>

    <TaskDetailDrawer
      v-model:show="taskDrawerVisible"
      :task-id="activeTaskId"
      @updated="onTaskUpdated"
    />
  </div>
</template>

<style scoped>
.detail-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-width: 1240px;
  margin: 0 auto;
}
.top-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.loading-box {
  display: flex;
  justify-content: center;
  padding: 80px 0;
}
.panel {
  padding: 14px 16px;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.14);
  border-radius: 10px;
}
.head-row {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  justify-content: space-between;
  flex-wrap: wrap;
}
.head-main {
  min-width: 240px;
  flex: 1;
}
.ticket-no {
  font-size: 12px;
  color: #64748b;
}
.ticket-title {
  margin-top: 2px;
  font-size: 18px;
  font-weight: 600;
  line-height: 1.4;
}
.action-row {
  justify-content: flex-end;
}
.meta-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 10px 16px;
  padding-top: 12px;
  margin-top: 12px;
  font-size: 13px;
  border-top: 1px solid rgba(128, 128, 128, 0.14);
}
.meta-grid > div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.meta-grid span {
  font-size: 11px;
  color: #94a3b8;
}
.pending-tip {
  padding: 8px 10px;
  margin-top: 10px;
  font-size: 12px;
  color: #b45309;
  background: rgba(245, 158, 11, 0.1);
  border-radius: 6px;
}
.todo-panel {
  background: rgba(245, 158, 11, 0.08);
  border-color: #fcd34d;
}
.todo-title {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #b45309;
}
.todo-row {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  background: var(--n-color, #fff);
  border-radius: 6px;
}
.todo-row + .todo-row {
  margin-top: 8px;
}
.todo-node {
  font-size: 13px;
  font-weight: 600;
}
.todo-sub {
  margin-top: 2px;
  font-size: 12px;
  color: #64748b;
}
.waiting-panel {
  font-size: 13px;
  color: #1d4ed8;
  background: rgba(59, 130, 246, 0.08);
  border-color: #bfdbfe;
}
.content-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 320px;
  gap: 12px;
  align-items: start;
}
@media (max-width: 960px) {
  .content-grid {
    grid-template-columns: 1fr;
  }
}
.main-col,
.side-col {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}
.side-title {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
}
.section-label {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
}
.description {
  font-size: 13px;
  line-height: 1.7;
  color: #475569;
  white-space: pre-wrap;
}
.flow-head {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
  font-size: 13px;
}
.task-flow {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.task-node {
  padding: 10px 12px;
  background: #f8fafc;
  border-left: 3px solid #93c5fd;
  border-radius: 6px;
}
.task-node-head {
  display: flex;
  gap: 8px;
  align-items: center;
}
.task-node-name {
  font-size: 13px;
  font-weight: 600;
}
.task-node-mode {
  margin-left: auto;
  font-size: 11px;
  color: #94a3b8;
}
.task-assignee-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: baseline;
  margin-top: 6px;
  font-size: 12px;
}
.assignee-name {
  font-weight: 500;
}
.assignee-state {
  color: #64748b;
}
.assignee-comment {
  padding: 1px 6px;
  color: #334155;
  background: #e2e8f0;
  border-radius: 4px;
}
.assignee-time {
  margin-left: auto;
  font-size: 11px;
  color: #94a3b8;
}
.log-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.log-row {
  padding: 6px 0;
  border-bottom: 1px dashed rgba(128, 128, 128, 0.16);
}
.log-row:last-child {
  border-bottom: 0;
}
.log-line {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  font-size: 12px;
}
.log-time {
  margin-left: auto;
}
.log-comment {
  margin-top: 4px;
  font-size: 12px;
  color: #475569;
}
.muted {
  font-size: 12px;
  color: #94a3b8;
}
.comment-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 12px;
}
.comment-item {
  padding: 10px 12px;
  background: #f8fafc;
  border-radius: 8px;
}
.comment-head {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 4px;
  font-size: 12px;
}
.comment-body {
  font-size: 13px;
  line-height: 1.6;
  color: #334155;
  white-space: pre-wrap;
}
.comment-editor {
  padding-top: 10px;
  border-top: 1px solid rgba(128, 128, 128, 0.14);
}
.editor-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
}
.attachment-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.attachment-row {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 12px;
}
.attachment-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.relation-row {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-bottom: 6px;
  font-size: 12px;
}
.relation-title {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.link {
  color: #2563eb;
  cursor: pointer;
}
.inline-add {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-top: 8px;
}
.timeline-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.timeline-row {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}
.timeline-dot {
  width: 7px;
  height: 7px;
  margin-top: 5px;
  background: #93c5fd;
  border-radius: 50%;
  flex-shrink: 0;
}
.timeline-summary {
  font-size: 12px;
  color: #334155;
}
</style>
