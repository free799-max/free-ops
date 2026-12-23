<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  NButton,
  NPopconfirm,
  NTag,
  type DataTableColumns,
  type TagProps
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import { useUserStoreHook } from "@/store/modules/user";
import {
  getHookExecutions,
  retryHookExecution,
  type AssetModel,
  type HookExecution,
  type HookExecutionStatus
} from "@/api/cmdb";
import { RUN_STATUS_LABELS } from "@/api/task";
import RunDetailDrawer from "@/views/task/components/RunDetailDrawer.vue";
import {
  EXEC_SOURCE_LABELS,
  EXEC_STATUS_OPTIONS,
  HOOK_EVENT_LABELS,
  HOOK_EVENT_OPTIONS,
  HOOK_EVENT_TAG_TYPE
} from "../hookMeta";

defineOptions({ name: "CmdbHookLogsTable" });

const props = defineProps<{
  /** 实例维度：传实例 id（实例详情「触发记录」页签） */
  instanceId?: number | null;
  /** 模型维度（管理员）：模型 id */
  modelId?: number;
  /** 可选按触发器过滤（模型维度） */
  hookId?: number | null;
  /** 当前模型，用于判断重试按钮权限 */
  model: AssetModel | null;
}>();

const STATUS_META: Record<
  HookExecutionStatus,
  { label: string; type: TagProps["type"] }
> = {
  queued: { label: "排队中", type: "warning" },
  running: { label: "执行中", type: "info" },
  success: { label: "成功", type: "success" },
  failed: { label: "失败", type: "error" },
  canceled: { label: "已取消", type: "default" },
  timeout: { label: "超时", type: "error" }
};

const loading = ref(false);
const rows = ref<HookExecution[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = 20;
const statusFilter = ref<HookExecutionStatus | null>(null);
const eventFilter = ref<"create" | "update" | "delete" | null>(null);

let pollTimer: number | null = null;

function clearPoll() {
  if (pollTimer !== null) {
    window.clearTimeout(pollTimer);
    pollTimer = null;
  }
}

const canRetry = computed(() =>
  props.model ? hasPerms([`*:*:*`, `cmdb:${props.model.code}:change`]) : false
);

const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

async function load(silent = false) {
  clearPoll();
  const hasScope = props.instanceId || props.modelId;
  if (!hasScope) {
    rows.value = [];
    total.value = 0;
    return;
  }
  if (!silent) loading.value = true;
  try {
    const params: Parameters<typeof getHookExecutions>[0] = {
      page: page.value,
      page_size: pageSize,
      status: statusFilter.value || undefined,
      event: eventFilter.value || undefined
    };
    if (props.instanceId) {
      params.instance_id = props.instanceId;
    } else {
      params.model = props.modelId;
      if (props.hookId) params.hook = props.hookId;
    }
    const res = await getHookExecutions(params);
    rows.value = res.data.list || [];
    total.value = res.data.total || 0;
    if (detailRow.value) {
      const fresh = rows.value.find(r => r.id === detailRow.value!.id);
      if (fresh) detailRow.value = fresh;
    }
  } catch (e: any) {
    if (!silent) {
      rows.value = [];
      total.value = 0;
      message(e?.message || "加载触发记录失败", { type: "error" });
    }
  } finally {
    if (!silent) loading.value = false;
  }
  if (rows.value.some(r => r.status === "queued" || r.status === "running")) {
    pollTimer = window.setTimeout(() => load(true), 4000);
  }
}

watch(
  () => [props.instanceId, props.modelId, props.hookId],
  () => {
    page.value = 1;
    load();
  }
);

watch([statusFilter, eventFilter], () => {
  page.value = 1;
  load();
});

onMounted(() => load());
onBeforeUnmount(clearPoll);

// ---------------- 详情弹窗 ----------------

const detailShow = ref(false);
const detailRow = ref<HookExecution | null>(null);
const detailReq = computed(() => detailRow.value?.request_data || {});

function openDetail(row: HookExecution) {
  detailRow.value = row;
  detailShow.value = true;
}

function prettyJson(val: any) {
  if (val === null || val === undefined) return "";
  if (typeof val === "string") return prettyText(val);
  try {
    return JSON.stringify(val, null, 2);
  } catch {
    return String(val);
  }
}

function prettyText(text: string) {
  if (!text) return "";
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}

// ---------------- 重试与任务详情 ----------------

const retryingIds = ref<number[]>([]);

async function onRetry(row: HookExecution) {
  retryingIds.value = [...retryingIds.value, row.id];
  try {
    await retryHookExecution(row.id);
    message("已按原参数重新入队", { type: "success" });
    page.value = 1;
    await load();
  } catch (e: any) {
    message(e?.message || "重试失败", { type: "error" });
  } finally {
    retryingIds.value = retryingIds.value.filter(id => id !== row.id);
  }
}

const taskDrawerShow = ref(false);
const activeTaskRunId = ref<number | null>(null);

function openTaskRun(row: HookExecution) {
  if (!row.task_run) return;
  activeTaskRunId.value = row.task_run;
  taskDrawerShow.value = true;
}

function renderSummary(row: HookExecution) {
  if (row.error) {
    return h("span", { class: "hook-err-text", title: row.error }, row.error);
  }
  if (row.status === "queued" || row.status === "running") {
    return h(
      "span",
      { class: "hook-muted" },
      STATUS_META[row.status].label + "…"
    );
  }
  if (row.action_type === "http") {
    const parts = [`HTTP ${row.response_status ?? "-"}`];
    if (row.duration_ms !== null && row.duration_ms !== undefined) {
      parts.push(`${row.duration_ms} ms`);
    }
    return h("span", null, parts.join(" · "));
  }
  const taskStatus = row.task_run_status
    ? RUN_STATUS_LABELS[
        row.task_run_status as keyof typeof RUN_STATUS_LABELS
      ] || row.task_run_status
    : "";
  return h(
    "span",
    null,
    row.task_run
      ? `任务 #${row.task_run}${taskStatus ? " · " + taskStatus : ""}`
      : "—"
  );
}

const columns = computed<DataTableColumns<HookExecution>>(() => {
  const cols: DataTableColumns<HookExecution> = [
    {
      title: "时间",
      key: "created_at",
      width: 165,
      render: row => dayjs(row.created_at).format("YYYY-MM-DD HH:mm:ss")
    },
    {
      title: "触发器名称",
      key: "hook_name",
      minWidth: 130,
      ellipsis: { tooltip: true },
      render: row => row.hook_name
    }
  ];
  if (!props.instanceId) {
    cols.push({
      title: "实例",
      key: "instance",
      minWidth: 130,
      ellipsis: { tooltip: true },
      render: row => `${row.instance_label || "实例"} (#${row.instance_id})`
    });
  }
  cols.push(
    {
      title: "事件",
      key: "event",
      width: 105,
      render: row => {
        const tags = [
          h(
            NTag,
            {
              size: "small",
              type: HOOK_EVENT_TAG_TYPE[row.event] || "default",
              bordered: false
            },
            { default: () => HOOK_EVENT_LABELS[row.event] || row.event }
          )
        ];
        if (row.source === "test" || row.source === "retry") {
          tags.push(
            h(
              NTag,
              { size: "tiny", type: "default", bordered: false },
              { default: () => EXEC_SOURCE_LABELS[row.source] }
            )
          );
        }
        return h("div", { class: "hook-tag-cell" }, tags);
      }
    },
    {
      title: "动作",
      key: "action_type",
      width: 90,
      render: row =>
        h(
          NTag,
          {
            size: "small",
            type: row.action_type === "http" ? "info" : "warning",
            bordered: false
          },
          {
            default: () =>
              row.action_type === "http" ? "请求接口" : "执行任务"
          }
        )
    },
    {
      title: "状态",
      key: "status",
      width: 90,
      render: row => {
        const meta = STATUS_META[row.status] || {
          label: row.status,
          type: "default" as TagProps["type"]
        };
        return h(
          NTag,
          { size: "small", type: meta.type, bordered: false },
          { default: () => meta.label }
        );
      }
    },
    {
      title: "结果摘要",
      key: "summary",
      minWidth: 180,
      render: renderSummary
    },
    {
      title: "操作",
      key: "ops",
      width: canRetry.value ? 195 : 135,
      align: "center",
      fixed: "right",
      render: row => {
        const actions = [
          h(
            NButton,
            {
              size: "tiny",
              text: true,
              type: "primary",
              onClick: () => openDetail(row)
            },
            { default: () => "详情" }
          )
        ];
        if (
          canRetry.value &&
          ["success", "failed", "canceled", "timeout"].includes(row.status)
        ) {
          actions.push(
            h(
              NPopconfirm,
              { onPositiveClick: () => onRetry(row) },
              {
                trigger: () =>
                  h(
                    NButton,
                    {
                      size: "tiny",
                      text: true,
                      type: "warning",
                      loading: retryingIds.value.includes(row.id)
                    },
                    { default: () => "重试" }
                  ),
                default: () => "按原参数重新执行该触发器？"
              }
            )
          );
        }
        if (row.task_run && (row.action_type === "task" || isAdmin.value)) {
          actions.push(
            h(
              NButton,
              {
                size: "tiny",
                text: true,
                type: "info",
                onClick: () => openTaskRun(row)
              },
              { default: () => "任务详情" }
            )
          );
        }
        return h("div", { class: "hook-ops-cell" }, actions);
      }
    }
  );
  return cols;
});
</script>

<template>
  <div class="hook-logs-table">
    <div class="toolbar">
      <div class="filters">
        <n-select
          v-model:value="statusFilter"
          size="small"
          clearable
          placeholder="状态筛选"
          :options="EXEC_STATUS_OPTIONS"
          style="width: 130px"
        />
        <n-select
          v-model:value="eventFilter"
          size="small"
          clearable
          placeholder="事件筛选"
          :options="HOOK_EVENT_OPTIONS"
          style="width: 130px"
        />
        <n-button size="small" :loading="loading" @click="load()">
          刷新
        </n-button>
      </div>
      <span class="tip">进行中的记录每 4 秒自动刷新</span>
    </div>

    <n-data-table
      size="small"
      remote
      striped
      :columns="columns"
      :data="rows"
      :loading="loading"
      :row-key="row => row.id"
      :scroll-x="980"
      :pagination="{
        page,
        pageSize,
        itemCount: total
      }"
      @update:page="
        p => {
          page = p;
          load();
        }
      "
    />

    <n-modal
      v-model:show="detailShow"
      preset="card"
      style="width: 820px"
      :title="`触发记录详情 #${detailRow?.id ?? ''}`"
      :bordered="false"
    >
      <template v-if="detailRow">
        <n-descriptions
          :column="3"
          size="small"
          bordered
          label-placement="left"
        >
          <n-descriptions-item label="触发器名称">
            {{ detailRow.hook_name }}
          </n-descriptions-item>
          <n-descriptions-item label="触发事件">
            {{ HOOK_EVENT_LABELS[detailRow.event] || detailRow.event }}
          </n-descriptions-item>
          <n-descriptions-item label="来源">
            {{ EXEC_SOURCE_LABELS[detailRow.source] || detailRow.source }}
          </n-descriptions-item>
          <n-descriptions-item label="状态">
            <n-tag
              size="small"
              :type="STATUS_META[detailRow.status]?.type || 'default'"
              :bordered="false"
            >
              {{ STATUS_META[detailRow.status]?.label || detailRow.status }}
            </n-tag>
          </n-descriptions-item>
          <n-descriptions-item label="实例">
            {{ detailRow.instance_label || "—" }}（#{{
              detailRow.instance_id
            }}）
          </n-descriptions-item>
          <n-descriptions-item label="操作人">
            {{ detailRow.operator_name || "系统" }}
          </n-descriptions-item>
          <n-descriptions-item label="触发时间">
            {{ dayjs(detailRow.created_at).format("YYYY-MM-DD HH:mm:ss") }}
          </n-descriptions-item>
          <n-descriptions-item label="完成时间">
            {{
              detailRow.finished_at
                ? dayjs(detailRow.finished_at).format("YYYY-MM-DD HH:mm:ss")
                : "—"
            }}
          </n-descriptions-item>
          <n-descriptions-item label="耗时">
            {{
              detailRow.duration_ms !== null
                ? `${detailRow.duration_ms} ms`
                : "—"
            }}
          </n-descriptions-item>
        </n-descriptions>

        <div class="detail-section">
          <div class="section-title">请求参数快照</div>
          <template v-if="detailRow.action_type === 'http'">
            <div class="kv-line">
              <n-tag size="small" type="info" :bordered="false">
                {{ detailReq.method }}
              </n-tag>
              <code class="url-text">{{ detailReq.url }}</code>
            </div>
            <div class="sub-label">请求头（敏感值已遮盖）</div>
            <pre class="code-box">{{
              prettyJson(detailReq.headers || {})
            }}</pre>
            <template
              v-if="
                detailReq.body !== null &&
                detailReq.body !== undefined &&
                detailReq.body !== ''
              "
            >
              <div class="sub-label">
                请求体（{{
                  detailReq.body_type === "raw" ? "原始文本" : "JSON"
                }}）
              </div>
              <pre class="code-box">{{ prettyJson(detailReq.body) }}</pre>
            </template>
          </template>
          <template v-else>
            <div class="kv-line">
              <span
                >任务模板：{{
                  detailReq.template_name || detailReq.template_id || "—"
                }}</span
              >
              <n-tag size="small" :bordered="false">
                {{ detailReq.mode === "plan" ? "预检/计划" : "真实执行" }}
              </n-tag>
            </div>
            <div class="sub-label">任务参数（inputs）</div>
            <pre class="code-box">{{ prettyJson(detailReq.inputs || {}) }}</pre>
            <div class="sub-label">执行目标（target_hosts）</div>
            <pre class="code-box">{{
              prettyJson(detailReq.target_hosts || [])
            }}</pre>
          </template>
        </div>

        <div v-if="detailRow.error" class="detail-section">
          <div class="section-title err-title">错误信息</div>
          <pre class="code-box error-box">{{ detailRow.error }}</pre>
        </div>

        <div
          v-if="
            detailRow.action_type === 'http' &&
            (detailRow.response_body || detailRow.response_status !== null)
          "
          class="detail-section"
        >
          <div class="section-title">
            响应内容（HTTP {{ detailRow.response_status ?? "—" }}）
          </div>
          <pre class="code-box response-box">{{
            prettyText(detailRow.response_body)
          }}</pre>
        </div>

        <div class="detail-footer">
          <n-button
            v-if="
              detailRow.task_run &&
              (detailRow.action_type === 'task' || isAdmin)
            "
            size="small"
            type="info"
            secondary
            @click="openTaskRun(detailRow)"
          >
            打开任务平台详情 #{{ detailRow.task_run }}
          </n-button>
        </div>
      </template>
    </n-modal>

    <RunDetailDrawer v-model:show="taskDrawerShow" :run-id="activeTaskRunId" />
  </div>
</template>

<style scoped>
.hook-logs-table {
  font-size: 12px;
}

.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.filters {
  display: flex;
  gap: 8px;
  align-items: center;
}

.tip {
  font-size: 12px;
  color: var(--n-text-color-3, #999);
}

.hook-logs-table :deep(.n-data-table-table) {
  table-layout: fixed;
}

.hook-tag-cell {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.hook-ops-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.hook-logs-table :deep(.hook-err-text) {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  color: #d03050;
  white-space: nowrap;
}

.hook-logs-table :deep(.hook-muted) {
  color: #94a3b8;
}

.detail-section {
  margin-top: 14px;
}

.section-title {
  padding-left: 8px;
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  border-left: 3px solid var(--primary-color);
}

.section-title.err-title {
  color: #d03050;
  border-left-color: #d03050;
}

.sub-label {
  margin: 8px 0 4px;
  color: #64748b;
}

.kv-line {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
  word-break: break-all;
}

.url-text {
  font-family: monospace;
  font-size: 12px;
}

.code-box {
  max-height: 220px;
  padding: 8px 10px;
  margin: 0;
  overflow: auto;
  font-family: monospace;
  font-size: 12px;
  line-height: 1.5;
  word-break: break-all;
  white-space: pre-wrap;
  background: rgba(148, 163, 184, 0.12);
  border-radius: 4px;
}

.code-box.error-box {
  color: #d03050;
  background: rgba(208, 48, 80, 0.08);
}

.code-box.response-box {
  max-height: 280px;
}

.detail-footer {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}
</style>
