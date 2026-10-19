<script setup lang="ts">
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import {
  TARGET_TYPE_LABELS,
  TASK_STATUS_LABELS,
  TASK_STATUS_TAG_TYPE,
  TASK_TYPE_LABELS,
  type TaskDetail
} from "@/api/task";
import TaskResultView from "../../cicd/app-config/detail/TaskResultView.vue";

defineOptions({ name: "TaskDetailDrawer" });

const props = defineProps<{
  show: boolean;
  taskId: number | null;
  /** CMDB 区域标识值 → 中文名 */
  regionLabels: Record<string, string>;
}>();

const emit = defineEmits<{
  (e: "update:show", v: boolean): void;
  /** 任务到达终态，父组件可刷新列表 */
  (e: "finished"): void;
}>();

const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

/** 任务详情由 TaskResultView 轮询拉取后通过 change 事件回填 */
const task = ref<TaskDetail | null>(null);

watch(
  () => props.taskId,
  () => {
    task.value = null;
  }
);

function onChange(t: TaskDetail) {
  task.value = t;
}

function onFinished() {
  emit("finished");
}

const summaryText = computed(() => {
  const s = task.value?.summary;
  if (!s) return "-";
  return (
    `共 ${s.total} · 成功 ${s.success} · 失败 ${s.failed}` +
    (s.changed ? ` · 变更 ${s.changed}` : "")
  );
});

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

/** 耗时：开始→完成；执行中按当前时间实时计算 */
const durationText = computed(() => {
  if (!task.value?.started_at) return "-";
  const start = dayjs(task.value.started_at).valueOf();
  const end = task.value.finished_at
    ? dayjs(task.value.finished_at).valueOf()
    : Date.now();
  const sec = Math.max(0, Math.round((end - start) / 1000));
  if (sec < 60) return `${sec} 秒`;
  if (sec < 3600)
    return `${Math.floor(sec / 60)} 分 ${String(sec % 60).padStart(2, "0")} 秒`;
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return m ? `${h} 小时 ${m} 分` : `${h} 小时`;
});
</script>

<template>
  <n-drawer
    :show="show"
    :width="1080"
    @update:show="emit('update:show', $event)"
  >
    <n-drawer-content :title="`任务详情${taskId ? ` #${taskId}` : ''}`" closable>
      <n-spin :show="!task" size="small">
        <template v-if="task">
          <div class="section-title">任务信息</div>
          <n-descriptions
            bordered
            size="small"
            :column="3"
            label-placement="left"
            :label-style="{ width: '90px' }"
          >
            <n-descriptions-item label="类型">
              {{ TASK_TYPE_LABELS[task.task_type] || task.task_type }}
            </n-descriptions-item>
            <n-descriptions-item label="应用">
              {{ task.app_name || "-" }}
            </n-descriptions-item>
            <n-descriptions-item label="目标类型">
              {{ TARGET_TYPE_LABELS[task.target_type] || task.target_type }}
            </n-descriptions-item>
            <n-descriptions-item label="部署区域">
              {{ regionLabels[task.origin] || task.origin || "-" }}
            </n-descriptions-item>
            <n-descriptions-item label="环境">
              {{ ENV_LABELS[task.env] || task.env || "-" }}
            </n-descriptions-item>
            <n-descriptions-item label="状态">
              <n-tag
                size="small"
                :type="TASK_STATUS_TAG_TYPE[task.status]"
                :bordered="false"
              >
                {{ TASK_STATUS_LABELS[task.status] }}
              </n-tag>
            </n-descriptions-item>
            <n-descriptions-item label="摘要">
              {{ summaryText }}
            </n-descriptions-item>
            <n-descriptions-item label="创建人">
              {{ task.created_by_name || "-" }}
            </n-descriptions-item>
            <n-descriptions-item label="耗时">
              {{ durationText }}
            </n-descriptions-item>
            <n-descriptions-item label="创建时间">
              {{ formatTime(task.created_at) }}
            </n-descriptions-item>
            <n-descriptions-item label="开始时间">
              {{ formatTime(task.started_at) }}
            </n-descriptions-item>
            <n-descriptions-item label="完成时间">
              {{ formatTime(task.finished_at) }}
            </n-descriptions-item>
          </n-descriptions>

          <n-alert
            v-if="task.message"
            type="error"
            :bordered="false"
            style="margin-top: 12px"
          >
            {{ task.message }}
          </n-alert>
        </template>

        <div class="section-title">执行明细</div>
        <TaskResultView
          :task-id="taskId"
          :show-header="false"
          @change="onChange"
          @finished="onFinished"
        />
      </n-spin>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.section-title {
  position: relative;
  padding-left: 10px;
  margin: 16px 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.section-title:first-child {
  margin-top: 0;
}

.section-title::before {
  position: absolute;
  top: 50%;
  left: 0;
  width: 3px;
  height: 14px;
  content: "";
  background: var(--primary);
  border-radius: 2px;
  transform: translateY(-50%);
}
</style>
