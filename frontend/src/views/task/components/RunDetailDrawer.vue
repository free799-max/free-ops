<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import {
  NButton,
  NDrawer,
  NDrawerContent,
  NPopconfirm,
  NSwitch,
  NTag
} from "naive-ui";
import { useUserStoreHook } from "@/store/modules/user";
import { kinds } from "@/api/cmdbSync";
import { message } from "@/utils/message";
import LogView from "@/views/cicd/components/LogView.vue";
import {
  cancelTaskRun,
  getTaskRunDetail,
  getTaskRunLogs,
  RUN_ENGINES,
  POOL_LABELS,
  RUN_MODE_LABELS,
  RUN_STATUS_LABELS,
  RUN_STATUS_TAG_TYPE,
  TRIGGER_LABELS,
  type TaskRunDetail
} from "@/api/task";
import {
  formatDuration,
  formatSize,
  formatTime,
  isRunActive
} from "../helpers";

defineOptions({ name: "TaskRunDetailDrawer" });

const props = withDefaults(
  defineProps<{ show: boolean; runId?: number | null }>(),
  { runId: null }
);

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "updated"): void;
  (e: "retry", run: TaskRunDetail): void;
  (e: "adjust", run: TaskRunDetail): void;
}>();

const visible = computed({
  get: () => props.show,
  set: value => emit("update:show", value)
});

const PHASE_LABELS: Record<string, string> = {
  prepare: "准备代码",
  plan: "计划 / 预检",
  apply: "执行",
  cleanup: "清理"
};

const STEP_TONE: Record<string, string> = {
  running: "info",
  success: "success",
  failed: "error",
  skipped: "neutral"
};

const detail = ref<TaskRunDetail | null>(null);
const admin = computed(() => useUserStoreHook().roles.includes("admin"));
const sync = computed(() => detail.value?.engine === "cmdb_sync");
const periodic = computed(
  () =>
    detail.value?.engine === "monitor_check" ||
    detail.value?.engine === "jenkins_logs"
);
const parameterLabels: Record<string, string> = {
  interval_seconds: "调度间隔（秒）",
  history_limit: "每轮历史补录上限",
  source_id: "数据源 ID",
  provider: "接入平台",
  account: "账号 / 项目",
  region: "地域 / 网络域",
  kinds: "同步范围",
  auto_update: "自动更新",
  cron: "采集周期",
  row_count: "导入行数"
};
const params = computed(() =>
  Object.entries(detail.value?.input_snapshot || {}).filter(
    ([key]) =>
      !sync.value ||
      key !== "row_count" ||
      detail.value?.input_snapshot.provider === "inventory"
  )
);
function display(name: string, value: unknown) {
  if (sync.value && name === "kinds" && Array.isArray(value))
    return value.map(k => kinds[k] || k).join("、");
  if (sync.value && name === "cron" && !value) return "手动执行";
  if (value === "" || value == null) return "—";
  if (typeof value === "boolean") return value ? "是" : "否";
  return typeof value === "object"
    ? JSON.stringify(value, null, 2)
    : String(value);
}
const logs = ref<string[]>([]);
const nextSeq = ref(0);
const loading = ref(false);
const autoScroll = ref(true);
const logBox = ref<HTMLDivElement | null>(null);
const logSection = ref<HTMLElement | null>(null);
let timer: ReturnType<typeof setTimeout> | null = null;
let stopped = false;

const active = computed(() =>
  detail.value ? isRunActive(detail.value.status) : false
);

const stepSuccess = computed(
  () =>
    detail.value?.steps?.filter(step => step.status === "success").length ?? 0
);

const commitShort = computed(() =>
  detail.value?.commit_sha ? detail.value.commit_sha.slice(0, 8) : "-"
);

const logText = computed(() => logs.value.join(""));

const logLineCount = computed(() =>
  logText.value ? logText.value.replace(/\n$/, "").split("\n").length : 0
);

function clock(value: string | null | undefined) {
  return value ? formatTime(value).slice(11, 19) : "-";
}

async function loadDetail() {
  if (!props.runId) return;
  const res = await getTaskRunDetail(props.runId);
  detail.value = res.data;
}

async function pullLogs() {
  if (!props.runId) return;
  const res = await getTaskRunLogs(props.runId, nextSeq.value);
  const page = res.data;
  if (page?.items?.length) {
    logs.value.push(...page.items.map(item => item.content));
    nextSeq.value = page.next;
    await nextTick();
    if (autoScroll.value && logBox.value) {
      logBox.value.scrollTop = logBox.value.scrollHeight;
    }
  }
  if (page?.finished) {
    stopped = true;
    await loadDetail().catch(() => null);
    emit("updated");
  }
}

function schedule() {
  if (stopped) return;
  timer = setTimeout(async () => {
    try {
      await pullLogs();
      if (!stopped && active.value) await loadDetail();
    } catch {
      // 网络抖动时继续下一轮
    }
    schedule();
  }, 2000);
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
  detail.value = null;
  logs.value = [];
  nextSeq.value = 0;
  loading.value = true;
  try {
    await loadDetail();
    await pullLogs();
  } catch (e: any) {
    message(e?.message || "加载执行详情失败", { type: "error" });
  } finally {
    loading.value = false;
  }
  if (detail.value && isRunActive(detail.value.status)) {
    stopped = false;
    schedule();
  }
}

watch(
  () => [props.show, props.runId] as const,
  ([show, runId], [prevShow, prevRunId]) => {
    if (!show) {
      if (prevShow) stop();
      return;
    }
    if (!prevShow || runId !== prevRunId) start();
  }
);

onBeforeUnmount(stop);

async function cancel() {
  if (!detail.value) return;
  try {
    await cancelTaskRun(detail.value.id);
    message("已请求取消", { type: "success" });
    await loadDetail();
    emit("updated");
  } catch (e: any) {
    message(e?.message || "取消失败", { type: "error" });
  }
}

function retry() {
  if (!detail.value) return;
  emit("retry", detail.value);
}

function scrollToLogs() {
  logSection.value?.scrollIntoView({ behavior: "smooth", block: "start" });
}

async function copyLog() {
  if (!logText.value) {
    message("暂无日志", { type: "warning" });
    return;
  }
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(logText.value);
    } else {
      const area = document.createElement("textarea");
      area.value = logText.value;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      document.body.removeChild(area);
    }
    message("日志已复制", { type: "success" });
  } catch {
    message("复制失败，请手动选择日志", { type: "error" });
  }
}

function downloadLog() {
  if (!logText.value) {
    message("暂无日志", { type: "warning" });
    return;
  }
  const blob = new Blob([logText.value], {
    type: "text/plain;charset=utf-8"
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `task-run-${detail.value?.id ?? "log"}.log`;
  link.click();
  URL.revokeObjectURL(url);
}
</script>

<template>
  <n-drawer v-model:show="visible" width="min(960px, 100vw)" placement="right">
    <n-drawer-content
      closable
      header-style="padding: 16px 22px 14px;"
      body-style="background: var(--bg-page);"
      body-content-style="padding: 18px 22px 24px;"
    >
      <template #header>
        <div class="drawer-head">
          <div class="drawer-title-row">
            <span class="drawer-title">
              {{
                detail
                  ? `执行 #${detail.id} · ${detail.template_name}`
                  : "执行详情"
              }}
            </span>
            <n-tag
              v-if="detail"
              size="small"
              :type="RUN_STATUS_TAG_TYPE[detail.status]"
              :bordered="false"
            >
              {{ RUN_STATUS_LABELS[detail.status] }}
            </n-tag>
            <span v-if="active && detail?.cancel_requested" class="cancel-hint"
              >取消中…</span
            >
          </div>
          <div class="drawer-crumb">任务列表 / 执行记录</div>
        </div>
      </template>

      <template v-if="detail">
        <div class="run-toolbar">
          <span class="run-meta">
            {{ detail.engine ? RUN_ENGINES[detail.engine] : "—" }} ·
            {{
              sync
                ? detail.mode === "plan"
                  ? "差异预览"
                  : "自动更新"
                : RUN_MODE_LABELS[detail.mode]
            }}
            · {{ TRIGGER_LABELS[detail.trigger_type] }} ·
            {{ formatDuration(detail.started_at, detail.finished_at) }}
          </span>
          <div class="run-toolbar-actions">
            <n-button size="small" @click="scrollToLogs">查看日志</n-button>
            <n-button
              v-if="admin && !active && detail.template"
              size="small"
              @click="emit('adjust', detail)"
              >调整参数执行</n-button
            >
            <n-popconfirm v-if="active && admin" @positive-click="cancel">
              <template #trigger>
                <n-button size="small" type="warning">取消任务</n-button>
              </template>
              确认取消该任务？
            </n-popconfirm>
            <n-button
              v-else-if="admin"
              size="small"
              type="primary"
              @click="retry"
            >
              {{
                sync && detail.input_snapshot.provider === "inventory"
                  ? "重新导入"
                  : "重试"
              }}
            </n-button>
          </div>
        </div>

        <div v-if="detail.error" class="error-box">{{ detail.error }}</div>

        <div class="kpis">
          <div class="kpi">
            <span class="kpi-label">总耗时</span>
            <span class="kpi-value">
              {{ formatDuration(detail.started_at, detail.finished_at) }}
            </span>
          </div>
          <template v-if="periodic">
            <div class="kpi">
              <span class="kpi-label">{{
                detail.engine === "jenkins_logs" ? "处理记录" : "刷新对象"
              }}</span
              ><span class="kpi-value">{{
                detail.summary.processed ?? detail.summary.refreshed ?? "—"
              }}</span>
            </div>
            <div class="kpi">
              <span class="kpi-label">{{
                detail.engine === "jenkins_logs" ? "停止归档" : "检查规则"
              }}</span
              ><span class="kpi-value">{{
                detail.summary.unavailable ?? detail.summary.rules ?? "—"
              }}</span>
            </div>
            <div class="kpi">
              <span class="kpi-label">处理异常</span
              ><span class="kpi-value">{{ detail.summary.errors ?? "—" }}</span>
            </div>
          </template>
          <template v-else>
            <div class="kpi">
              <span class="kpi-label">退出码</span>
              <span
                class="kpi-value"
                :class="{ 'is-ok': detail.exit_code === 0 }"
              >
                {{ detail.exit_code ?? "-" }}
              </span>
            </div>
            <div class="kpi">
              <span class="kpi-label">执行阶段</span>
              <span class="kpi-value">
                {{ stepSuccess }}<small>/ {{ detail.steps.length }} 成功</small>
              </span>
            </div>
            <div class="kpi">
              <span v-if="sync" class="kpi-label">采集资源</span>
              <span v-if="sync" class="kpi-value"
                >{{ detail.summary?.total ?? "—" }}<small>条</small></span
              >
              <template v-else>
                <span class="kpi-label">目标主机</span>
                <span class="kpi-value">
                  {{ detail.target_hosts?.length || 0 }}<small>台</small>
                </span></template
              >
            </div>
          </template>
        </div>

        <div class="info-grid">
          <section class="panel">
            <h3 class="panel-title">运行信息</h3>
            <dl class="dl">
              <div>
                <dt>工作池</dt>
                <dd>{{ POOL_LABELS[detail.pool] || detail.pool }}</dd>
              </div>
              <div v-if="detail.retry_of">
                <dt>重试来源</dt>
                <dd>
                  <router-link
                    :to="{
                      path: '/task/list',
                      query: { run: detail.retry_of }
                    }"
                    >#{{ detail.retry_of }}</router-link
                  >
                </dd>
              </div>
              <div v-if="!sync && !periodic">
                <dt>执行版本</dt>
                <dd class="mono">{{ detail.ref || "-" }}</dd>
              </div>
              <div v-if="!sync && !periodic">
                <dt>Commit</dt>
                <dd class="mono" :title="detail.commit_sha || ''">
                  {{ commitShort }}
                </dd>
              </div>
              <div>
                <dt>Worker</dt>
                <dd class="mono">{{ detail.worker_id || "-" }}</dd>
              </div>
              <div>
                <dt>触发方式</dt>
                <dd>{{ TRIGGER_LABELS[detail.trigger_type] }}</dd>
              </div>
            </dl>
            <div class="time-line">
              <span>入队 {{ clock(detail.queued_at) }}</span>
              <span>开始 {{ clock(detail.started_at) }}</span>
              <span>结束 {{ clock(detail.finished_at) }}</span>
            </div>
          </section>

          <section v-if="sync" class="panel">
            <h3 class="panel-title">资产同步</h3>
            <router-link
              v-if="detail.sync_run_id"
              :to="{
                path: '/cmdb/sync/runs',
                query: { run: detail.sync_run_id }
              }"
              >查看 CMDB 批次 #{{ detail.sync_run_id }} →</router-link
            >
            <p class="sync-note">
              采集成功后可在 CMDB 复核差异。新增与首次关联仍需确认。
            </p>
          </section>
          <section v-else-if="periodic" class="panel">
            <h3 class="panel-title">执行范围</h3>
            <p class="sync-note">
              {{
                detail.engine === "jenkins_logs"
                  ? "同步进行中的 Jenkins 构建并分批补录历史日志，已归档或无法匹配的记录会自动跳过。"
                  : "刷新已启用的监控对象，检查告警规则并发送通知。"
              }}
            </p>
          </section>
          <section v-else class="panel">
            <h3 class="panel-title">
              目标主机
              <span class="pill"
                >{{ detail.target_hosts?.length || 0 }} 台</span
              >
            </h3>
            <div v-if="detail.target_hosts?.length" class="host-list">
              <div
                v-for="(host, index) in detail.target_hosts"
                :key="`${host.resource}:${host.value}:${index}`"
                class="host-item"
              >
                <n-tag size="small" :bordered="false">h{{ index }}</n-tag>
                <span class="host-label">{{ host.label || "-" }}</span>
                <span class="mono host-value">{{ host.value || "-" }}</span>
              </div>
            </div>
            <div v-else class="empty-hint">无目标主机</div>
          </section>
        </div>

        <details class="panel block parameters" :open="sync || periodic">
          <summary>
            执行参数 <span class="pill">{{ params.length }}</span>
          </summary>
          <div v-for="[name, value] in params" :key="name" class="param">
            <span>{{
              sync || periodic ? parameterLabels[name] || name : name
            }}</span
            ><code>{{ display(name, value) }}</code>
          </div>
          <div v-if="!params.length" class="empty-hint">暂无执行参数</div>
        </details>
        <section v-if="detail.artifacts.length" class="panel block">
          <h3 class="panel-title">
            产物 <span class="pill">{{ detail.artifacts.length }}</span>
          </h3>
          <div class="artifact-list">
            <div
              v-for="item in detail.artifacts"
              :key="item.id"
              class="artifact-item"
            >
              <span class="artifact-kind">{{ item.kind }}</span>
              <span class="mono artifact-path" :title="item.path">{{
                item.path
              }}</span>
              <span class="artifact-size">{{ formatSize(item.size) }}</span>
            </div>
          </div>
        </section>

        <section ref="logSection" class="panel block">
          <div class="panel-head">
            <h3 class="panel-title">
              执行日志 <span class="hint">{{ logLineCount }} 行</span>
            </h3>
            <div class="log-actions">
              <span class="auto-scroll">
                <n-switch v-model:value="autoScroll" size="small" />
                自动滚动
              </span>
              <n-button size="small" @click="copyLog">复制</n-button>
              <n-button size="small" @click="downloadLog">下载</n-button>
            </div>
          </div>
          <div ref="logBox" class="log-console">
            <LogView :text="logText" empty-text="等待日志输出…" />
          </div>
        </section>

        <section v-if="detail.steps.length" class="panel block steps-card">
          <h3 class="panel-title">
            执行阶段
            <span class="pill pill--success">
              {{ stepSuccess }} / {{ detail.steps.length }} 成功
            </span>
          </h3>
          <div class="timeline">
            <div
              v-for="step in detail.steps"
              :key="step.id"
              class="timeline-item"
              :class="`timeline-item--${STEP_TONE[step.status] || 'neutral'}`"
            >
              <div class="timeline-name">
                {{
                  sync && step.phase === "plan"
                    ? "采集与比对"
                    : PHASE_LABELS[step.phase] || step.phase
                }}
              </div>
              <div class="timeline-meta">
                退出码 {{ step.exit_code ?? "-" }} · 耗时
                {{ formatDuration(step.started_at, step.finished_at) }} ·
                {{ clock(step.started_at) }}
                <template v-if="step.finished_at">
                  → {{ clock(step.finished_at) }}
                </template>
              </div>
              <div v-if="step.error" class="timeline-error">
                {{ step.error }}
              </div>
            </div>
          </div>
        </section>
      </template>

      <div v-else class="loading-hint">
        {{ loading ? "加载中…" : "暂无数据" }}
      </div>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.parameters summary {
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

.param {
  display: grid;
  grid-template-columns: minmax(80px, 32%) minmax(0, 1fr);
  gap: 12px;
  padding-block: 8px;
  font-size: 12px;
  overflow-wrap: anywhere;
  border-bottom: 1px solid var(--db-border-light);
}

.param span,
.sync-note {
  color: var(--db-text-secondary);
}

.sync-note {
  margin-top: 12px;
  font-size: 12px;
}

.param code {
  white-space: pre-wrap;
}

.drawer-head {
  min-width: 0;
}

.drawer-title {
  font-size: 16px;
  font-weight: 700;
  line-height: 1.35;
}

.drawer-crumb {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
}

.drawer-title-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.cancel-hint {
  font-size: 12px;
  color: var(--db-warning);
}

.run-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 16px;
  align-items: center;
  margin-bottom: 14px;
}

.run-meta {
  font-size: 12px;
  color: var(--text-secondary);
}

.run-toolbar-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.error-box {
  padding: 12px 14px;
  margin-bottom: 14px;
  font-size: 13px;
  color: var(--db-error);
  white-space: pre-wrap;
  background: var(--db-error-soft);
  border: 1px solid rgba(239, 68, 68, 0.18);
  border-radius: 10px;
}

.kpis {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 14px;
}

.kpi {
  display: flex;
  flex-direction: column;
  gap: 3px;
  padding: 11px 14px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 12px;
}

.kpi-label {
  font-size: 11px;
  color: var(--text-secondary);
}

.kpi-value {
  font-size: 19px;
  font-weight: 700;
  line-height: 1.25;
  letter-spacing: -0.2px;
}

.kpi-value small {
  margin-left: 4px;
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}

.kpi-value.is-ok {
  color: var(--db-success);
}

.info-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
  gap: 12px;
  margin-bottom: 14px;
}

.panel {
  padding: 14px 16px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 12px;
}

.block {
  margin-bottom: 14px;
}

.panel-title {
  display: flex;
  gap: 8px;
  align-items: center;
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 700;
}

.panel-head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}

.panel-head .panel-title {
  margin: 0;
}

.panel-title .hint {
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}

.pill {
  display: inline-flex;
  align-items: center;
  height: 20px;
  padding: 0 8px;
  font-size: 11px;
  font-weight: 600;
  color: var(--text-secondary);
  background: var(--db-bg-inset);
  border-radius: 999px;
}

.pill--success {
  color: #047857;
  background: var(--db-success-soft);
}

.dl {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 9px 18px;
  margin: 0;
}

.dl div {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.dl dt {
  font-size: 11px;
  color: var(--text-muted);
}

.dl dd {
  margin: 0;
  font-size: 12.5px;
  color: var(--text-body, var(--text-primary));
  overflow-wrap: anywhere;
}

.time-line {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  padding-top: 10px;
  margin-top: 12px;
  font-size: 11px;
  color: var(--text-muted);
  border-top: 1px dashed var(--db-border-light);
}

.mono {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, monospace);
}

.host-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.host-item {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  padding: 9px 11px;
  background: var(--db-bg-inset);
  border-radius: 9px;
}

.host-label {
  font-size: 12.5px;
}

.host-value {
  margin-left: auto;
  font-size: 11.5px;
  color: var(--text-secondary);
  overflow-wrap: anywhere;
}

.empty-hint {
  padding: 8px 0;
  font-size: 12px;
  color: var(--text-muted);
}

.timeline {
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding-left: 2px;
}

.timeline-item {
  position: relative;
  padding-left: 24px;
}

.timeline-item::before {
  position: absolute;
  top: 5px;
  left: 0;
  width: 11px;
  height: 11px;
  content: "";
  background: var(--text-muted);
  border-radius: 50%;
  box-shadow: 0 0 0 3px var(--db-bg-inset);
}

.timeline-item + .timeline-item::after {
  position: absolute;
  top: -14px;
  left: 5px;
  width: 2px;
  height: 14px;
  content: "";
  background: var(--db-border-light);
}

.timeline-item--success::before {
  background: var(--db-success);
  box-shadow: 0 0 0 3px #d1fae5;
}

.timeline-item--error::before {
  background: var(--db-error);
  box-shadow: 0 0 0 3px #fee2e2;
}

.timeline-item--info::before {
  background: var(--db-info);
  box-shadow: 0 0 0 3px #e0f2fe;
}

.timeline-name {
  font-size: 12.5px;
  font-weight: 600;
}

.timeline-meta {
  font-size: 11.5px;
  color: var(--text-secondary);
}

.timeline-error {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--db-error);
}

.artifact-list {
  display: flex;
  flex-direction: column;
}

.artifact-item {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 7px 0;
  font-size: 12.5px;
}

.artifact-item + .artifact-item {
  border-top: 1px solid var(--db-border-light);
}

.artifact-kind {
  flex: 0 0 100px;
  color: var(--text-secondary);
}

.artifact-path {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.artifact-size {
  color: var(--text-secondary);
}

.steps-card {
  margin-bottom: 0;
}

.log-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.auto-scroll {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: var(--text-secondary);
}

.log-console {
  height: min(62vh, 640px);
  padding: 10px 8px;
  overflow: auto;
  font-family: Consolas, "JetBrains Mono", "Courier New", Courier, monospace;
  font-size: 12.5px;
  line-height: 1.65;
  color: #e8e8e8;
  background: #1e1e1e;
  border-radius: 10px;
}

.log-console :deep(.line-number) {
  color: #7c7c7c;
}

.log-console :deep(.line-ts) {
  color: #9a9a9a;
}

.loading-hint {
  padding: 40px 0;
  color: var(--text-secondary);
  text-align: center;
}

@media (max-width: 760px) {
  .kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .info-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
