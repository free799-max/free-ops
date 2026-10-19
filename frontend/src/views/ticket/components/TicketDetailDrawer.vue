<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import {
  approveTicket,
  cancelTicket,
  commentTicket,
  getTicket,
  rejectTicket,
  transferTicket,
  urgeTicket,
  PRIORITY_TAG_TYPE,
  STATUS_TAG_TYPE,
  type FlowNode,
  type TicketDetail
} from "@/api/ticket";
import { getUsers } from "@/api/system";

defineOptions({ name: "TicketDetailDrawer" });

const props = defineProps<{
  show: boolean;
  ticketId: number | null;
}>();

const emit = defineEmits<{
  (e: "update:show", v: boolean): void;
  /** 工单发生动作（审批/转交/撤销等）后通知父级刷新列表 */
  (e: "refresh"): void;
}>();

const drawerShow = computed({
  get: () => props.show,
  set: v => emit("update:show", v)
});

const loading = ref(false);
const detail = ref<TicketDetail | null>(null);

const fmtTime = (t: string | null | undefined) =>
  t ? dayjs(t).format("YYYY-MM-DD HH:mm") : "-";

async function load() {
  if (!props.ticketId) return;
  loading.value = true;
  try {
    const res = await getTicket(props.ticketId);
    detail.value = res.data;
  } catch {
    message("加载工单详情失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

watch(
  () => [props.show, props.ticketId] as const,
  ([show, id]) => {
    if (!show || !id) return;
    detail.value = null;
    load();
  },
  { immediate: true }
);

// ---------------- 流程进度 ----------------

interface StepItem {
  key: string;
  title: string;
  status: "process" | "finish" | "error" | "wait";
}

/** 按 flow_snapshot 的 start→…→end 连线顺序生成步骤 */
const steps = computed<StepItem[]>(() => {
  const d = detail.value;
  const nodes = d?.flow_snapshot?.nodes ?? [];
  const edges = d?.flow_snapshot?.edges ?? [];
  if (!nodes.length) return [];

  const labelOf = (n: FlowNode) =>
    (n.data?.label as string) ||
    { start: "发起", approval: "审批", cc: "抄送", end: "结束" }[
      n.data?.nodeType as string
    ] ||
    n.id;

  // 沿边排序，找不到起点时按原数组顺序
  const ordered: FlowNode[] = [];
  const byId = new Map(nodes.map(n => [n.id, n]));
  const nextOf = new Map(edges.map(e => [e.source, e.target]));
  let cur = nodes.find(n => n.data?.nodeType === "start") ?? nodes[0];
  const guard = nodes.length + 1;
  while (cur && ordered.length < guard) {
    ordered.push(cur);
    const next = nextOf.get(cur.id);
    cur = next ? byId.get(next)! : null;
  }
  for (const n of nodes) if (!ordered.includes(n)) ordered.push(n);

  const done = d!.status === "completed";
  const failed = d!.status === "rejected" || d!.status === "canceled";
  const currentIdx = ordered.findIndex(
    n => labelOf(n) === d!.current_node_name
  );

  return ordered.map((n, i) => {
    let status: StepItem["status"] = "wait";
    if (done) status = "finish";
    else if (failed) {
      if (currentIdx >= 0 && i < currentIdx) status = "finish";
      else if (i === currentIdx || currentIdx < 0) status = "error";
    } else if (currentIdx >= 0) {
      if (i < currentIdx) status = "finish";
      else if (i === currentIdx) status = "process";
    }
    return { key: n.id, title: labelOf(n), status };
  });
});

// ---------------- 表单数据展示 ----------------

function displayValue(field: { type: string; options?: string[] }, value: any) {
  if (value === null || value === undefined || value === "") return "-";
  if (field.type === "date") return dayjs(value).format("YYYY-MM-DD");
  return String(value);
}

// ---------------- 动作 ----------------

const acting = ref(false);

async function afterAction(msg: string) {
  message(msg, { type: "success" });
  emit("refresh");
  await load();
}

/** 通过 / 拒绝：弹窗填意见，拒绝必填 */
const approveModal = ref(false);
const approveAction = ref<"approve" | "reject">("approve");
const approveComment = ref("");

function openApprove(action: "approve" | "reject") {
  approveAction.value = action;
  approveComment.value = "";
  approveModal.value = true;
}

async function submitApprove() {
  if (!detail.value) return;
  if (approveAction.value === "reject" && !approveComment.value.trim()) {
    message("拒绝时请填写意见", { type: "warning" });
    return;
  }
  acting.value = true;
  try {
    if (approveAction.value === "approve") {
      await approveTicket(detail.value.id, approveComment.value.trim());
    } else {
      await rejectTicket(detail.value.id, approveComment.value.trim());
    }
    approveModal.value = false;
    await afterAction(approveAction.value === "approve" ? "已通过" : "已拒绝");
  } finally {
    acting.value = false;
  }
}

/** 转交：选用户 + 意见 */
const transferModal = ref(false);
const transferTarget = ref<number | null>(null);
const transferComment = ref("");
const userOptions = ref<{ label: string; value: number }[]>([]);

async function loadUserOptions() {
  try {
    const r = await getUsers({ page: 1, page_size: 500, is_active: "true" });
    userOptions.value = (r.data?.list || []).map(u => ({
      label: u.nickname ? `${u.nickname}（${u.username}）` : u.username,
      value: u.id
    }));
  } catch {
    // 用户列表加载失败不阻断
  }
}

onMounted(loadUserOptions);

function openTransfer() {
  transferTarget.value = null;
  transferComment.value = "";
  transferModal.value = true;
}

async function submitTransfer() {
  if (!detail.value) return;
  if (!transferTarget.value) {
    message("请选择转交人", { type: "warning" });
    return;
  }
  acting.value = true;
  try {
    await transferTicket(
      detail.value.id,
      transferTarget.value,
      transferComment.value.trim()
    );
    transferModal.value = false;
    await afterAction("已转交");
  } finally {
    acting.value = false;
  }
}

async function doCancel() {
  if (!detail.value) return;
  acting.value = true;
  try {
    await cancelTicket(detail.value.id);
    await afterAction("已撤销");
  } finally {
    acting.value = false;
  }
}

async function doUrge() {
  if (!detail.value) return;
  acting.value = true;
  try {
    await urgeTicket(detail.value.id);
    message("已催办", { type: "success" });
  } finally {
    acting.value = false;
  }
}

/** 备注 */
const commentText = ref("");

async function submitComment() {
  if (!detail.value) return;
  if (!commentText.value.trim()) {
    message("请输入备注内容", { type: "warning" });
    return;
  }
  acting.value = true;
  try {
    await commentTicket(detail.value.id, commentText.value.trim());
    commentText.value = "";
    await afterAction("备注已提交");
  } finally {
    acting.value = false;
  }
}

const can = (action: string) => detail.value?.my_actions?.includes(action);
</script>

<template>
  <n-drawer v-model:show="drawerShow" :width="720" placement="right">
    <n-drawer-content body-content-style="padding: 16px 24px">
      <template #header>
        <div class="drawer-header">
          <span v-if="detail" class="sn">{{ detail.sn }}</span>
          <span class="header-title">{{ detail?.title || "工单详情" }}</span>
          <template v-if="detail">
            <n-tag
              size="small"
              :type="STATUS_TAG_TYPE[detail.status] || 'default'"
              :bordered="false"
            >
              {{ detail.status_label }}
            </n-tag>
            <n-tag
              size="small"
              :type="PRIORITY_TAG_TYPE[detail.priority] || 'default'"
              :bordered="false"
            >
              {{ detail.priority_label }}
            </n-tag>
          </template>
        </div>
      </template>

      <n-spin :show="loading">
        <template v-if="detail">
          <div class="meta-row">
            <span>创建人：{{ detail.creator_name }}</span>
            <span>创建时间：{{ fmtTime(detail.created_at) }}</span>
            <span v-if="detail.finished_at">
              完成时间：{{ fmtTime(detail.finished_at) }}
            </span>
            <span
              >流程：{{ detail.process_name }} v{{
                detail.process_version
              }}</span
            >
          </div>

          <!-- 流程进度 -->
          <div v-if="steps.length" class="section">
            <div class="section-title">流程进度</div>
            <n-steps :current="undefined" size="small" class="flow-steps">
              <n-step
                v-for="s in steps"
                :key="s.key"
                :title="s.title"
                :status="s.status"
              />
            </n-steps>
          </div>

          <!-- 表单数据 -->
          <div class="section">
            <div class="section-title">表单数据</div>
            <n-descriptions
              :column="2"
              size="small"
              bordered
              label-placement="left"
            >
              <n-descriptions-item
                v-for="f in detail.form_schema || []"
                :key="f.key"
                :label="f.label"
                :span="f.type === 'textarea' ? 2 : 1"
              >
                {{ displayValue(f, detail.form_data?.[f.key]) }}
              </n-descriptions-item>
            </n-descriptions>
            <n-empty
              v-if="!(detail.form_schema || []).length"
              description="该流程无表单字段"
              size="small"
              class="block-empty"
            />
          </div>

          <!-- 流转记录 -->
          <div class="section">
            <div class="section-title">流转记录</div>
            <n-timeline v-if="detail.records?.length">
              <n-timeline-item
                v-for="r in detail.records"
                :key="r.id"
                :type="
                  r.action === 'approve'
                    ? 'success'
                    : r.action === 'reject'
                      ? 'error'
                      : r.action === 'submit'
                        ? 'info'
                        : 'default'
                "
                :title="`${r.action_label}${r.node_name ? ` · ${r.node_name}` : ''}`"
                :content="r.comment || undefined"
                :time="`${r.operator_name} · ${fmtTime(r.created_at)}`"
              />
            </n-timeline>
            <n-empty
              v-else
              description="暂无流转记录"
              size="small"
              class="block-empty"
            />
          </div>

          <!-- 操作区 -->
          <div v-if="detail.my_actions?.length" class="section">
            <div class="section-title">操作</div>
            <div class="action-bar">
              <n-button
                v-if="can('approve')"
                type="primary"
                size="small"
                :loading="acting"
                @click="openApprove('approve')"
              >
                通过
              </n-button>
              <n-button
                v-if="can('reject')"
                type="error"
                size="small"
                :loading="acting"
                @click="openApprove('reject')"
              >
                拒绝
              </n-button>
              <n-button
                v-if="can('transfer')"
                size="small"
                :loading="acting"
                @click="openTransfer"
              >
                转交
              </n-button>
              <n-popconfirm v-if="can('cancel')" @positive-click="doCancel">
                <template #trigger>
                  <n-button size="small" type="warning" :loading="acting">
                    撤销
                  </n-button>
                </template>
                确认撤销该工单？
              </n-popconfirm>
              <n-popconfirm v-if="can('urge')" @positive-click="doUrge">
                <template #trigger>
                  <n-button size="small" :loading="acting">催办</n-button>
                </template>
                催办当前处理人？
              </n-popconfirm>
            </div>
            <div v-if="can('comment')" class="comment-bar">
              <n-input
                v-model:value="commentText"
                type="textarea"
                :autosize="{ minRows: 2, maxRows: 4 }"
                placeholder="填写备注…"
              />
              <n-button
                size="small"
                type="primary"
                :loading="acting"
                class="comment-btn"
                @click="submitComment"
              >
                提交备注
              </n-button>
            </div>
          </div>
        </template>
      </n-spin>
    </n-drawer-content>
  </n-drawer>

  <!-- 通过 / 拒绝意见弹窗 -->
  <n-modal
    v-model:show="approveModal"
    preset="card"
    :title="approveAction === 'approve' ? '审批通过' : '审批拒绝'"
    style="width: 440px"
  >
    <n-input
      v-model:value="approveComment"
      type="textarea"
      :autosize="{ minRows: 3 }"
      :placeholder="
        approveAction === 'approve' ? '审批意见（选填）' : '拒绝原因（必填）'
      "
    />
    <template #footer>
      <div class="modal-footer">
        <n-button @click="approveModal = false">取消</n-button>
        <n-button
          :type="approveAction === 'approve' ? 'primary' : 'error'"
          :loading="acting"
          @click="submitApprove"
        >
          确定
        </n-button>
      </div>
    </template>
  </n-modal>

  <!-- 转交弹窗 -->
  <n-modal
    v-model:show="transferModal"
    preset="card"
    title="转交工单"
    style="width: 440px"
  >
    <n-form label-placement="top" :show-feedback="false">
      <n-form-item label="转交给">
        <n-select
          v-model:value="transferTarget"
          :options="userOptions"
          filterable
          clearable
          placeholder="选择用户"
        />
      </n-form-item>
      <n-form-item label="转交说明">
        <n-input
          v-model:value="transferComment"
          type="textarea"
          :autosize="{ minRows: 2 }"
          placeholder="选填"
        />
      </n-form-item>
    </n-form>
    <template #footer>
      <div class="modal-footer">
        <n-button @click="transferModal = false">取消</n-button>
        <n-button type="primary" :loading="acting" @click="submitTransfer">
          确定
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.drawer-header {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.sn {
  font-family: "JetBrains Mono", Consolas, monospace;
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.header-title {
  overflow: hidden;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 20px;
  margin-bottom: 16px;
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.section {
  margin-bottom: 20px;
}

.section-title {
  padding-left: 8px;
  margin-bottom: 10px;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  border-left: 3px solid var(--primary-color);
}

.flow-steps {
  margin: 4px 0 8px;
}

.block-empty {
  padding: 12px 0;
}

.action-bar {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
}

.comment-bar {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.comment-btn {
  align-self: flex-end;
}

.modal-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
