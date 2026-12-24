<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { useUserStoreHook } from "@/store/modules/user";
import { message } from "@/utils/message";
import {
  FLOW_NODE_STATUS_LABELS,
  FLOW_STATUS_LABELS,
  FLOW_STATUS_TAG_TYPE,
  OVERLAP_POLICY_LABELS,
  cancelTaskFlowRun,
  getTaskFlowRunDetail,
  resumeTaskFlowRun,
  type TaskFlowNodeRun,
  type TaskFlowRunDetail,
  type TaskFlowStatus
} from "@/api/task";
import { formatDuration, formatTime } from "../../helpers";
import FlowGraphCanvas from "./FlowGraphCanvas.vue";
import RunFlowDialog from "./RunFlowDialog.vue";
import RunDetailDrawer from "../../components/RunDetailDrawer.vue";

defineOptions({ name: "FlowRunDetailDrawer" });

const props = withDefaults(
  defineProps<{ show: boolean; runId?: number | null }>(),
  { runId: null }
);
const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "open-run", id: number): void;
  (e: "updated"): void;
}>();

const router = useRouter();
const visible = computed({
  get: () => props.show,
  set: value => emit("update:show", value)
});
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const detail = ref<TaskFlowRunDetail | null>(null);
const loading = ref(false);
const selectedNodeId = ref<string | null>(null);
const taskRunShow = ref(false);
const taskRunId = ref<number | null>(null);
const resumeVisible = ref(false);
const resumeNodeId = ref<string | null>(null);
const resumeLoading = ref(false);
const retryVisible = ref(false);
let timer: ReturnType<typeof setTimeout> | null = null;
let stopped = false;

const active = computed(
  () => detail.value?.status === "running" || detail.value?.status === "queued"
);

const selectedNode = computed<TaskFlowNodeRun | null>(() => {
  if (!detail.value) return null;
  return (
    detail.value.nodes.find(item => item.node_id === selectedNodeId.value) ||
    null
  );
});

const NODE_STATUS_TAG: Record<
  string,
  "default" | "info" | "success" | "warning" | "error"
> = {
  pending: "default",
  waiting: "info",
  retry_wait: "warning",
  queued: "warning",
  running: "info",
  success: "success",
  failed: "error",
  timeout: "error",
  canceled: "default",
  skipped: "default"
};

const resumableNodes = computed(() =>
  (detail.value?.nodes || []).filter(item =>
    ["failed", "timeout", "canceled"].includes(item.status)
  )
);

const resumeOptions = computed(() =>
  resumableNodes.value.map(item => ({
    label: `${item.node_name}（${FLOW_NODE_STATUS_LABELS[item.status]}）`,
    value: item.node_id
  }))
);

function stopReasonText(value: string) {
  return (
    { failed: "失败停止收尾中", timeout: "超时收尾中", cancel: "取消中" }[value] ||
    ""
  );
}

function nodeStatusTag(
  value: string
): "default" | "info" | "success" | "warning" | "error" {
  return NODE_STATUS_TAG[value] || "default";
}

function pretty(value: any) {
  return JSON.stringify(value || {}, null, 2);
}

function chooseDefaultNode(data: TaskFlowRunDetail) {
  if (
    selectedNodeId.value &&
    data.nodes.some(item => item.node_id === selectedNodeId.value)
  )
    return;
  const preferred =
    data.nodes.find(item => ["failed", "timeout"].includes(item.status)) ||
    data.nodes.find(item => ["running", "queued"].includes(item.status)) ||
    data.nodes.find(item => item.node_type === "task");
  selectedNodeId.value = preferred?.node_id || data.nodes[0]?.node_id || null;
}

async function load(silent = false) {
  if (!props.runId) return;
  if (!silent) loading.value = true;
  try {
    const res = await getTaskFlowRunDetail(props.runId);
    detail.value = res.data;
    chooseDefaultNode(res.data);
  } catch (e: any) {
    if (!silent) message(e?.message || "加载任务流详情失败", { type: "error" });
  } finally {
    if (!silent) loading.value = false;
  }
}

function schedule() {
  if (stopped) return;
  timer = setTimeout(async () => {
    if (!document.hidden) await load(true);
    if (!stopped && active.value) schedule();
  }, 3000);
}

function stop() {
  stopped = true;
  if (timer) {
    clearTimeout(timer);
    timer = null;
  }
}

async function start() {
  stop();
  stopped = false;
  selectedNodeId.value = null;
  detail.value = null;
  await load();
  if (active.value) schedule();
}

watch(
  () => [props.show, props.runId] as const,
  ([show], [prevShow]) => {
    if (!show) {
      stop();
      return;
    }
    if (!prevShow || show) start();
  }
);

onBeforeUnmount(stop);

async function cancelFlow() {
  if (!detail.value) return;
  try {
    const res = await cancelTaskFlowRun(detail.value.id);
    detail.value = res.data;
    message("已请求取消任务流", { type: "success" });
    emit("updated");
    schedule();
  } catch (e: any) {
    message(e?.message || "取消失败", { type: "error" });
  }
}

function openTaskRun(id?: number | null) {
  if (!id) return;
  taskRunId.value = id;
  taskRunShow.value = true;
}

async function submitResume() {
  if (!detail.value) return;
  resumeLoading.value = true;
  try {
    const res = await resumeTaskFlowRun(
      detail.value.id,
      resumeNodeId.value || undefined
    );
    resumeVisible.value = false;
    message("已创建续跑实例（复用已成功上游）", { type: "success" });
    emit("updated");
    if (res.data?.id) emit("open-run", res.data.id);
  } catch (e: any) {
    message(e?.message || "续跑失败", { type: "error" });
  } finally {
    resumeLoading.value = false;
  }
}

function openSchedules() {
  if (!detail.value) return;
  visible.value = false;
  router.push({ path: "/task/schedules", query: { flow: detail.value.flow } });
}

const flowStatusLabel = (value: TaskFlowStatus) => FLOW_STATUS_LABELS[value] || value;
</script>

<template>
  <n-drawer v-model:show="visible" width="min(1120px, 96vw)" placement="right">
    <n-drawer-content closable body-content-style="padding: 16px 20px 24px;">
      <template #header>
        <div class="flow-run-head">
          <span class="flow-run-title">
            {{
              detail
                ? `${detail.flow_name} · v${detail.version} · 实例 #${detail.id}`
                : "任务流执行详情"
            }}
          </span>
          <n-tag
            v-if="detail"
            size="small"
            :bordered="false"
            :type="FLOW_STATUS_TAG_TYPE[detail.status]"
          >
            {{ flowStatusLabel(detail.status) }}
          </n-tag>
          <span v-if="detail?.status === 'running' && detail.stop_reason" class="stop-hint">
            {{ stopReasonText(detail.stop_reason) }}
          </span>
        </div>
      </template>

      <n-spin :show="loading">
        <template v-if="detail">
          <div class="detail-toolbar">
            <span class="meta-text">
              触发：{{ detail.trigger_type }} · 重叠：{{
                OVERLAP_POLICY_LABELS[detail.overlap_policy as keyof typeof OVERLAP_POLICY_LABELS] || detail.overlap_policy
              }} · 开始：{{ formatTime(detail.started_at || detail.created_at) }} · 耗时：{{
                formatDuration(detail.started_at || detail.created_at, detail.finished_at)
              }}
            </span>
            <div class="detail-actions">
              <n-button size="small" @click="load()">刷新</n-button>
              <n-button v-if="isAdmin" size="small" @click="openSchedules">
                定时计划
              </n-button>
              <n-button
                v-if="isAdmin && active"
                size="small"
                type="warning"
                @click="cancelFlow"
              >
                取消任务流
              </n-button>
              <n-button
                v-if="isAdmin && !active && resumableNodes.length"
                size="small"
                type="primary"
                @click="resumeVisible = true"
              >
                从失败节点续跑
              </n-button>
              <n-button
                v-if="isAdmin && !active"
                size="small"
                @click="retryVisible = true"
              >
                重跑 / 调整参数
              </n-button>
            </div>
          </div>

          <n-alert
            v-if="detail.error"
            type="error"
            :bordered="false"
            class="mb-3"
            :title="detail.error"
          />

          <flow-graph-canvas
            :graph="detail.graph"
            :node-runs="detail.nodes"
            height="410px"
            @select-node="id => (selectedNodeId = id)"
          />

          <div class="node-workspace">
            <aside class="node-list">
              <div class="section-title">节点列表（{{ detail.nodes.length }}）</div>
              <button
                v-for="item in detail.nodes"
                :key="item.node_id"
                type="button"
                class="node-list-item"
                :class="{ active: item.node_id === selectedNodeId }"
                @click="selectedNodeId = item.node_id"
              >
                <span class="node-list-name">{{ item.node_name }}</span>
                <n-tag size="tiny" :bordered="false" :type="nodeStatusTag(item.status)">
                  {{ FLOW_NODE_STATUS_LABELS[item.status] }}
                </n-tag>
              </button>
            </aside>

            <section class="node-detail">
              <template v-if="selectedNode">
                <div class="node-detail-head">
                  <div>
                    <strong>{{ selectedNode.node_name }}</strong>
                    <span class="mono-muted"> · {{ selectedNode.node_id }}</span>
                  </div>
                  <div class="node-detail-tags">
                    <n-tag
                      size="small"
                      :bordered="false"
                      :type="nodeStatusTag(selectedNode.status)"
                    >
                      {{ FLOW_NODE_STATUS_LABELS[selectedNode.status] }}
                    </n-tag>
                    <n-tag v-if="selectedNode.reused_from" size="small" type="info" :bordered="false">
                      复用上游
                    </n-tag>
                    <n-button
                      v-if="selectedNode.task_run"
                      size="tiny"
                      type="primary"
                      secondary
                      @click="openTaskRun(selectedNode.task_run.id)"
                    >
                      查看当前子任务 #{{ selectedNode.task_run.id }}
                    </n-button>
                  </div>
                </div>

                <div class="node-kv">
                  <span>尝试次数：{{ selectedNode.attempt }}</span>
                  <span v-if="selectedNode.wake_at">唤醒时间：{{ formatTime(selectedNode.wake_at) }}</span>
                  <span>开始：{{ formatTime(selectedNode.started_at) }}</span>
                  <span>结束：{{ formatTime(selectedNode.finished_at) }}</span>
                </div>

                <n-alert
                  v-if="selectedNode.error"
                  type="error"
                  :bordered="false"
                  class="mt-3"
                >
                  {{ selectedNode.error }}
                </n-alert>

                <details class="node-block" open>
                  <summary>节点输出（{{ Object.keys(selectedNode.outputs || {}).length }}）</summary>
                  <pre class="json-pre">{{ pretty(selectedNode.outputs) }}</pre>
                </details>
                <details class="node-block">
                  <summary>解析后的输入参数 / 目标主机</summary>
                  <pre class="json-pre">{{ pretty({ inputs: selectedNode.resolved_inputs, target_hosts: selectedNode.resolved_targets }) }}</pre>
                </details>

                <div v-if="selectedNode.attempts?.length" class="attempts-box">
                  <div class="section-title">尝试记录</div>
                  <div
                    v-for="item in selectedNode.attempts"
                    :key="item.id"
                    class="attempt-row"
                  >
                    <span>第 {{ item.flow_attempt }} 次 · #{{ item.id }}</span>
                    <n-tag size="tiny" :bordered="false" :type="nodeStatusTag(item.status)">
                      {{ item.status }}
                    </n-tag>
                    <span class="attempt-time">{{ formatTime(item.started_at) }}</span>
                    <n-button size="tiny" text type="primary" @click="openTaskRun(item.id)">
                      日志/详情
                    </n-button>
                  </div>
                </div>
              </template>
              <div v-else class="empty-tip">点击上方节点或左侧列表查看详情</div>
            </section>
          </div>
        </template>
      </n-spin>
    </n-drawer-content>
  </n-drawer>

  <n-modal
    v-model:show="resumeVisible"
    preset="card"
    title="从失败节点续跑"
    style="width: 520px; max-width: 92vw"
  >
    <p class="resume-tip">
      将新建一个续跑实例并关联 retry_of。未受失败节点影响的已成功上游会复用原输出（标记“复用上游”），只重新执行所选节点及其下游。请确认外部资源状态仍然有效。
    </p>
    <n-select
      v-model:value="resumeNodeId"
      clearable
      :options="resumeOptions"
      placeholder="留空自动选择所有失败/取消节点"
    />
    <template #footer>
      <div class="footer-actions">
        <n-button @click="resumeVisible = false">取消</n-button>
        <n-button type="primary" :loading="resumeLoading" @click="submitResume">
          确认续跑
        </n-button>
      </div>
    </template>
  </n-modal>

  <run-flow-dialog
    v-model:show="retryVisible"
    :retry-source="detail"
    @created="run => emit('open-run', run.id)"
  />
  <run-detail-drawer
    v-model:show="taskRunShow"
    :run-id="taskRunId"
    :hide-retry="true"
    :hide-sync-link="true"
    @updated="load(true)"
  />
</template>

<style scoped>
.flow-run-head {
  display: flex;
  gap: 10px;
  align-items: center;
}

.flow-run-title {
  font-size: 15px;
  font-weight: 600;
}

.stop-hint {
  font-size: 12px;
  color: #d97706;
}

.detail-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.meta-text {
  font-size: 12px;
  color: var(--text-secondary);
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.node-workspace {
  display: grid;
  grid-template-columns: 250px minmax(0, 1fr);
  gap: 14px;
  margin-top: 14px;
}

.node-list {
  max-height: 430px;
  padding: 10px;
  overflow-y: auto;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
}

.section-title {
  margin-bottom: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary);
}

.node-list-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 7px 8px;
  margin-bottom: 4px;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 6px;
}

.node-list-item:hover,
.node-list-item.active {
  background: var(--primary-light);
}

.node-list-name {
  overflow: hidden;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-detail {
  min-width: 0;
  padding: 14px 16px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
}

.node-detail-head {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
}

.node-detail-tags {
  display: flex;
  gap: 6px;
  align-items: center;
}

.mono-muted {
  font-family: ui-monospace, monospace;
  font-size: 12px;
  color: var(--text-secondary);
}

.node-kv {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 20px;
  margin-top: 10px;
  font-size: 12px;
  color: var(--text-secondary);
}

.node-block {
  margin-top: 12px;
}

.node-block summary {
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.json-pre {
  max-height: 220px;
  padding: 10px;
  margin-top: 8px;
  overflow: auto;
  font-family: ui-monospace, monospace;
  font-size: 12px;
  background: var(--db-bg-inset);
  border-radius: 6px;
}

.attempts-box {
  margin-top: 14px;
}

.attempt-row {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 5px 0;
  font-size: 12px;
}

.attempt-time {
  flex: 1;
  color: var(--text-secondary);
}

.resume-tip {
  margin-top: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
}

.footer-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

.empty-tip {
  padding: 40px 0;
  text-align: center;
  color: var(--text-secondary);
}

.mb-3 {
  margin-bottom: 12px;
}

.mt-3 {
  margin-top: 12px;
}
</style>
