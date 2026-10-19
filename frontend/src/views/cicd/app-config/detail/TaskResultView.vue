<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import {
  getTaskDetail,
  TASK_ITEM_STATUS_LABELS,
  TASK_ITEM_STATUS_TAG_TYPE,
  TASK_STATUS_LABELS,
  TASK_STATUS_TAG_TYPE,
  TERMINAL_TASK_STATUS,
  type TaskDetail
} from "@/api/task";
import ShellEditor from "@/components/ShellEditor/index.vue";
import { IconifyIconOnline } from "@/components/ReIcon";

defineOptions({ name: "TaskResultView" });

const props = withDefaults(
  defineProps<{
    taskId: number | null;
    /** 是否展示顶部任务状态栏（详情抽屉已由描述列表展示时关闭） */
    showHeader?: boolean;
  }>(),
  { showHeader: true }
);

const emit = defineEmits<{
  /** 每次成功拉取到任务详情（轮询中持续触发） */
  (e: "change", task: TaskDetail): void;
  /** 任务到达终态（成功/失败/部分成功） */
  (e: "finished", task: TaskDetail): void;
}>();

const task = ref<TaskDetail | null>(null);
const loading = ref(false);
/** 展开的 TaskItem id 集合 */
const expanded = ref<Set<number>>(new Set());
let timer: ReturnType<typeof setInterval> | null = null;

const polling = computed(
  () => !!task.value && !TERMINAL_TASK_STATUS.includes(task.value.status)
);

/** expected/actual 编辑器语法模式：容器=YAML，服务器=INI（systemd/supervisor） */
const editorLang = computed<"yaml" | "ini">(() =>
  task.value?.target_type === "kube" ? "yaml" : "ini"
);

const summaryText = computed(() => {
  const s = task.value?.summary;
  if (!s) return "";
  return (
    `共 ${s.total} 个目标 · 成功 ${s.success} · 失败 ${s.failed}` +
    (s.changed ? ` · ${task.value?.task_type === "config_compare" ? "有差异" : "变更"} ${s.changed}` : "")
  );
});

function toggle(id: number) {
  const next = new Set(expanded.value);
  if (next.has(id)) {
    next.delete(id);
  } else {
    next.add(id);
  }
  expanded.value = next;
}

/** diff 行级着色：+ 绿、- 红、@@ 青、---/+++ 头行弱化 */
function diffLines(diff: string) {
  return diff.split("\n").map(text => {
    let cls = "diff-ctx";
    if (text.startsWith("+++") || text.startsWith("---")) cls = "diff-head";
    else if (text.startsWith("+")) cls = "diff-add";
    else if (text.startsWith("-")) cls = "diff-del";
    else if (text.startsWith("@@")) cls = "diff-hunk";
    return { text: text || " ", cls };
  });
}

function changedLabel() {
  return task.value?.task_type === "config_compare" ? "有差异" : "已变更";
}

async function pull() {
  if (!props.taskId) return;
  if (!task.value) loading.value = true;
  try {
    const r = await getTaskDetail(props.taskId);
    if (!r.data) return;
    task.value = r.data;
    emit("change", r.data);
    if (TERMINAL_TASK_STATUS.includes(r.data.status)) {
      stopTimer();
      emit("finished", r.data);
    }
  } catch {
    // 轮询失败静默，等待下一轮重试
  } finally {
    loading.value = false;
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
  () => props.taskId,
  id => {
    stopTimer();
    task.value = null;
    expanded.value = new Set();
    if (id) {
      pull();
      startTimer();
    }
  },
  { immediate: true }
);

onBeforeUnmount(stopTimer);
</script>

<template>
  <div class="task-result">
    <n-spin :show="loading" size="small">
      <template v-if="task">
        <div v-if="showHeader" class="result-header">
          <n-tag
            size="small"
            :type="TASK_STATUS_TAG_TYPE[task.status]"
            :bordered="false"
          >
            {{ TASK_STATUS_LABELS[task.status] }}
          </n-tag>
          <span v-if="summaryText" class="result-summary">{{ summaryText }}</span>
          <span v-if="polling" class="result-polling">
            <IconifyIconOnline icon="ri:loader-4-line" class="spin-icon" />
            执行中，每 3 秒自动刷新
          </span>
        </div>
        <n-alert
          v-if="task.message"
          type="error"
          :bordered="false"
          class="result-message"
        >
          {{ task.message }}
        </n-alert>

        <n-empty
          v-if="!task.items?.length"
          description="暂无任务明细"
          size="small"
          style="padding: 24px 0"
        />
        <div v-else class="items">
          <div v-for="item in task.items" :key="item.id" class="item-card">
            <div class="item-head" @click="toggle(item.id)">
              <IconifyIconOnline
                class="item-arrow"
                :class="{ open: expanded.has(item.id) }"
                icon="ri:arrow-right-s-line"
              />
              <span class="item-target">
                {{ item.target_label || item.target }}
              </span>
              <n-tag
                size="small"
                :type="TASK_ITEM_STATUS_TAG_TYPE[item.status]"
                :bordered="false"
              >
                {{ TASK_ITEM_STATUS_LABELS[item.status] }}
              </n-tag>
              <n-tag
                v-if="item.status === 'success' && item.changed"
                size="small"
                type="warning"
                :bordered="false"
              >
                {{ changedLabel() }}
              </n-tag>
              <span v-if="item.message" class="item-msg" :title="item.message">
                {{ item.message }}
              </span>
            </div>
            <div v-if="expanded.has(item.id)" class="item-body">
              <template v-if="item.diff">
                <div class="sub-title">差异对比（平台配置 vs 线上配置）</div>
                <pre class="diff-view"><div
                  v-for="(line, i) in diffLines(item.diff)"
                  :key="i"
                  :class="line.cls"
                >{{ line.text }}</div></pre>
              </template>
              <template v-else-if="item.expected || item.actual">
                <div class="compare-grid">
                  <div>
                    <div class="sub-title">平台配置（期望）</div>
                    <ShellEditor
                      :model-value="item.expected"
                      readonly
                      :lang="editorLang"
                      label="期望值"
                      height="260px"
                    />
                  </div>
                  <div>
                    <div class="sub-title">线上配置（实际）</div>
                    <ShellEditor
                      :model-value="item.actual"
                      readonly
                      :lang="editorLang"
                      label="实际值"
                      height="260px"
                    />
                  </div>
                </div>
              </template>
              <template v-if="item.log">
                <div class="sub-title">执行日志</div>
                <pre class="log-view">{{ item.log }}</pre>
              </template>
              <n-empty
                v-if="!item.diff && !item.expected && !item.actual && !item.log"
                description="暂无明细"
                size="small"
                style="padding: 16px 0"
              />
            </div>
          </div>
        </div>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.result-header {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}

.result-summary {
  font-size: 12px;
  color: var(--text-secondary, #606266);
}

.result-polling {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  margin-left: auto;
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.spin-icon {
  animation: task-result-spin 1s linear infinite;
}

@keyframes task-result-spin {
  to {
    transform: rotate(360deg);
  }
}

.result-message {
  margin-bottom: 10px;
}

.items {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.item-card {
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.item-head {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 7px 12px;
  cursor: pointer;
  background: rgba(250, 250, 252, 0.8);
  transition: background 0.15s;
}

.item-head:hover {
  background: rgba(243, 243, 247, 0.9);
}

.item-arrow {
  flex-shrink: 0;
  font-size: 14px;
  color: #999;
  transition: transform 0.2s;
}

.item-arrow.open {
  transform: rotate(90deg);
}

.item-target {
  flex-shrink: 0;
  max-width: 40%;
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-msg {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  color: var(--text-muted, #909399);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-body {
  padding: 12px;
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.sub-title {
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary, #606266);
}

.compare-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.diff-view,
.log-view {
  max-height: 320px;
  padding: 10px 12px;
  margin: 0 0 4px;
  overflow: auto;
  font-family:
    "JetBrains Mono", "Fira Code", Consolas, Monaco, monospace;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre;
  background: var(--bg-page, #f6f8fa);
  border-radius: 6px;
}

.diff-head {
  color: var(--text-muted, #909399);
}

.diff-add {
  color: #1a7f37;
  background: rgba(46, 160, 67, 0.12);
}

.diff-del {
  color: #cf222e;
  background: rgba(248, 81, 73, 0.12);
}

.diff-hunk {
  color: #0969da;
}
</style>
