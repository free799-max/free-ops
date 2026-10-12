<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { NButton, NSpin, NSwitch, NTag } from "naive-ui";
import { message } from "@/utils/message";
import {
  getReleaseRecordLog,
  type ReleaseRecord,
  type ReleaseRecordStatus
} from "@/api/cicd";

defineOptions({ name: "ReleaseLogModal" });

const props = defineProps<{
  show: boolean;
  record: ReleaseRecord | null;
}>();

const emit = defineEmits<{
  (e: "update:show", v: boolean): void;
  /** 构建到达终态（成功/失败/未知），父组件可刷新记录列表 */
  (e: "finished", status: ReleaseRecordStatus): void;
}>();

const RECORD_STATUS_MAP: Record<
  ReleaseRecordStatus,
  { label: string; type: any }
> = {
  pending: { label: "排队中", type: "info" },
  running: { label: "执行中", type: "warning" },
  success: { label: "成功", type: "success" },
  failed: { label: "失败", type: "error" },
  unknown: { label: "未知", type: "default" }
};

const TERMINAL_STATUS: ReleaseRecordStatus[] = ["success", "failed", "unknown"];

const text = ref("");
/** 下次拉取的起始偏移（服务端 size 回传） */
const offset = ref(0);
const status = ref<ReleaseRecordStatus>("pending");
const pulling = ref(false);
const follow = ref(true);
const logContent = ref<HTMLElement | null>(null);
let timer: ReturnType<typeof setInterval> | null = null;
let notifiedFinished = false;

const lines = computed(() =>
  text.value.split("\n").map(line => ({ text: line, type: detect(line) }))
);

const statusMeta = computed(
  () => RECORD_STATUS_MAP[status.value] || RECORD_STATUS_MAP.unknown
);

/** 参考 veops 日志着色：流水线步骤灰、命令蓝、INFO 绿、WARN 黄、ERROR 红 */
function detect(line: string) {
  if (line.includes("[Pipeline]")) return "pipe";
  if (line.includes("ERROR") || line.startsWith("ERROR")) return "error";
  if (line.includes("WARN") || line.includes("Warning")) return "warning";
  if (line.startsWith("+") || line.includes("> git") || line.includes("+ git"))
    return "info";
  if (line.includes("INFO") || line.includes("started")) return "success";
  return "normal";
}

async function pull() {
  if (!props.record || pulling.value) return;
  pulling.value = true;
  try {
    const r = await getReleaseRecordLog(props.record.id, offset.value);
    const data = r.data;
    if (!data) return;
    if (data.text) {
      text.value += data.text;
      if (follow.value) {
        nextTick(() => {
          const el = logContent.value;
          if (el) el.scrollTop = el.scrollHeight;
        });
      }
    }
    offset.value = data.size;
    const prev = status.value;
    status.value = data.status;
    if (
      TERMINAL_STATUS.includes(data.status) &&
      !data.more &&
      !TERMINAL_STATUS.includes(prev)
    ) {
      notifiedFinished = true;
      emit("finished", data.status);
    }
    if (TERMINAL_STATUS.includes(data.status) && !data.more) stopTimer();
  } catch (e: any) {
    message(e?.message || "拉取日志失败", { type: "error" });
    stopTimer();
  } finally {
    pulling.value = false;
  }
}

function startTimer() {
  stopTimer();
  timer = setInterval(pull, 3000);
}

function stopTimer() {
  if (timer) {
    clearInterval(timer);
    timer = null;
  }
}

watch(
  () => props.show,
  v => {
    if (v) {
      text.value = "";
      offset.value = 0;
      notifiedFinished = false;
      status.value = props.record?.status || "pending";
      follow.value = true;
      pull();
      startTimer();
    } else {
      stopTimer();
      // 关闭时若已到达终态但未上报（如手动停止轮询前），补一次刷新
      if (!notifiedFinished && TERMINAL_STATUS.includes(status.value)) {
        emit("finished", status.value);
      }
    }
  }
);
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    class="release-log-modal"
    :title="`发布日志${record?.jenkins_build_number ? ` #${record.jenkins_build_number}` : ''}`"
    style="width: 960px; max-width: 92vw"
    @update:show="emit('update:show', $event)"
  >
    <div class="log-toolbar">
      <n-tag size="small" :type="statusMeta.type">{{ statusMeta.label }}</n-tag>
      <span v-if="record?.tag_branch" class="log-branch">
        {{ record.tag_branch }}
      </span>
      <n-a
        v-if="record?.jenkins_build_url"
        :href="record.jenkins_build_url"
        target="_blank"
      >
        Jenkins 构建
      </n-a>
      <div class="log-toolbar-right">
        <span class="follow-label">跟随滚动</span>
        <n-switch v-model:value="follow" size="small" />
        <n-button size="tiny" :loading="pulling" @click="pull">刷新</n-button>
      </div>
    </div>
    <n-spin :show="!text && status === 'pending'">
      <div ref="logContent" class="log-viewer">
        <table v-if="lines.length > 1 || lines[0]?.text" class="log-table">
          <tbody>
            <tr
              v-for="(line, i) in lines"
              :key="i"
              :class="`log-line log-line-${line.type}`"
            >
              <td class="line-number">{{ i + 1 }}</td>
              <td class="line-content">{{ line.text }}</td>
            </tr>
          </tbody>
        </table>
        <div v-else class="log-empty">
          {{ status === "pending" ? "排队中，暂无日志…" : "暂无日志" }}
        </div>
      </div>
    </n-spin>
  </n-modal>
</template>

<style scoped>
.log-toolbar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}

.log-branch {
  font-size: 13px;
  font-weight: 500;
}

.log-toolbar-right {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.follow-label {
  font-size: 12px;
  color: var(--text-secondary);
}

.log-viewer {
  height: 60vh;
  padding: 6px 0;
  overflow: auto;
  font-family: "Courier New", Courier, monospace;
  font-size: 12px;
  line-height: 1.6;
  color: #d4d4d4;
  background-color: #1e1e1e;
  border: 1px solid #333;
  border-radius: 4px;
}

.log-table {
  width: 100%;
  border-collapse: collapse;
}

.log-line {
  word-break: break-all;
  white-space: pre-wrap;
}

.line-number {
  width: 48px;
  padding: 0 8px 0 10px;
  color: #6a9955;
  text-align: right;
  user-select: none;
  border-right: 1px solid #444;
}

.line-content {
  padding-left: 10px;
}

.log-line-pipe {
  color: #727272;
}

.log-line-info {
  color: #569cd6;
}

.log-line-success {
  color: #75c451;
}

.log-line-warning {
  color: #cca700;
}

.log-line-error {
  color: #f48771;
  background-color: rgba(244, 135, 113, 0.1);
}

.log-empty {
  padding: 40px 0;
  color: #888;
  text-align: center;
}
</style>

<style>
.release-log-modal .n-card-header__main {
  font-size: 15px;
}
</style>
