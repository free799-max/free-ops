<script setup lang="ts">
import { nextTick, ref, watch, computed } from "vue";
import { NAlert, NButton, NIcon, NSpin, NSwitch, NTag } from "naive-ui";
import { message } from "@/utils/message";
import {
  getReleaseRecordLog,
  type ReleaseRecord,
  type ReleaseRecordStatus
} from "@/api/cicd";
import LogView from "@/views/cicd/components/LogView.vue";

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
const warning = ref("");
/** 下次拉取的起始偏移（服务端 size 回传） */
const offset = ref(0);
const status = ref<ReleaseRecordStatus>("pending");
const pulling = ref(false);
const follow = ref(true);
const logContent = ref<HTMLElement | null>(null);
let timer: ReturnType<typeof setInterval> | null = null;
let notifiedFinished = false;

const statusMeta = computed(
  () => RECORD_STATUS_MAP[status.value] || RECORD_STATUS_MAP.unknown
);

/** 构建未到终态时日志在持续轮询，刷新图标保持匀速旋转 */
const live = computed(
  () => props.show && !TERMINAL_STATUS.includes(status.value)
);

async function pull() {
  if (!props.record || pulling.value) return;
  pulling.value = true;
  try {
    const r = await getReleaseRecordLog(props.record.id, offset.value);
    const data = r.data;
    if (!data) return;
    warning.value = data.warning || "";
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
      warning.value = "";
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
    style="width: 1200px; max-width: 94vw"
    @update:show="emit('update:show', $event)"
  >
    <template #header>
      <div class="log-header">
        <span class="log-title">
          发布日志{{
            record?.jenkins_build_number
              ? ` #${record.jenkins_build_number}`
              : ""
          }}
        </span>
        <n-tag size="small" :type="statusMeta.type">
          {{ statusMeta.label }}
        </n-tag>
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
      </div>
    </template>
    <template #header-extra>
      <div class="log-header-extra">
        <span class="follow-label">跟随滚动</span>
        <n-switch v-model:value="follow" size="small" />
        <n-button size="tiny" @click="pull">
          <template #icon>
            <n-icon size="14" :class="{ 'is-spinning': live }">
              <IconifyIconOnline icon="ri:refresh-line" />
            </n-icon>
          </template>
          刷新
        </n-button>
      </div>
    </template>
    <n-alert v-if="warning" type="warning">{{ warning }}</n-alert>
    <n-spin :show="!text && status === 'pending'">
      <div ref="logContent" class="log-viewer">
        <LogView
          :text="text"
          :empty-text="status === 'pending' ? '排队中，暂无日志…' : '暂无日志'"
        />
      </div>
    </n-spin>
  </n-modal>
</template>

<style scoped>
.log-header {
  display: flex;
  gap: 10px;
  align-items: center;
  font-size: 15px;
}

.log-title {
  font-weight: 600;
}

.log-branch {
  font-size: 13px;
  font-weight: 500;
}

.log-header-extra {
  display: flex;
  gap: 8px;
  align-items: center;
}

.follow-label {
  font-size: 12px;
  color: var(--text-secondary);
}

/* 刷新图标常驻占位、宽度固定，轮询期间持续匀速旋转（类名不随单次
   拉取开关，动画不会反复重启）；不用 naive-ui 的 loading 态（会在
   文字左侧临时插入图标位，按钮宽度来回跳） */
.is-spinning {
  animation: log-spin 1.2s linear infinite;
}

@keyframes log-spin {
  to {
    transform: rotate(360deg);
  }
}

.log-viewer {
  height: 65vh;
  padding: 8px 0;
  overflow: auto;
  font-family: Consolas, "JetBrains Mono", "Courier New", Courier, monospace;
  font-size: 12.5px;
  line-height: 1.65;
  color: #e8e8e8;
  background-color: #1e1e1e;
  border-top: 1px solid #333;
  border-radius: 0 0 6px 6px;
}
</style>

<style>
/* 日志区撑满卡片：内容区 padding 清零。naive-ui 2.45 内容区类名是
   .n-card-content（不是旧版的 .n-card__content），其样式运行时注入
   且优先级相同，需要 !important 覆盖；留白由日志区自己控制 */
.release-log-modal .n-card-content {
  padding: 0 !important;
}
</style>
