<script setup lang="ts">
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import {
  getReleaseRecordHistory,
  type ReleaseRecord,
  type ReleaseRecordStatus
} from "@/api/cicd";

defineOptions({ name: "HistoryTimelineModal" });

const props = defineProps<{
  show: boolean;
  record: ReleaseRecord | null;
}>();

const emit = defineEmits<{
  (e: "update:show", v: boolean): void;
}>();

const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

const STATUS_META: Record<
  ReleaseRecordStatus,
  { label: string; color: string }
> = {
  pending: { label: "排队中", color: "#d48806" },
  running: { label: "执行中", color: "#1677ff" },
  success: { label: "成功", color: "#18a058" },
  failed: { label: "失败", color: "#d03050" },
  unknown: { label: "未知", color: "#909399" }
};

const loading = ref(false);
const currentId = ref<number | null>(null);
const before = ref<ReleaseRecord[]>([]);
const after = ref<ReleaseRecord[]>([]);

/** 时间线节点：新的在上 —— after 倒序 → 当前 → before（接口已按时间排好） */
const items = computed<ReleaseRecord[]>(() => [
  ...[...after.value].reverse(),
  ...(props.record ? [props.record] : []),
  ...before.value
]);

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

function formatDuration(sec: number | null) {
  if (sec === null || sec === undefined) return "-";
  if (sec < 60) return `${sec} 秒`;
  if (sec < 3600)
    return `${Math.floor(sec / 60)} 分 ${String(sec % 60).padStart(2, "0")} 秒`;
  const hours = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return m ? `${hours} 小时 ${m} 分` : `${hours} 小时`;
}

async function load() {
  if (!props.record) return;
  loading.value = true;
  try {
    const r = await getReleaseRecordHistory(props.record.id);
    currentId.value = r.data?.current_id ?? props.record.id;
    before.value = r.data?.before || [];
    after.value = r.data?.after || [];
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.show,
  v => {
    if (v) load();
  }
);
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    title="历史版本"
    style="width: 620px"
    @update:show="emit('update:show', $event)"
  >
    <div v-if="record" class="scope">
      {{ record.project }} / {{ record.system }} ·
      {{ record.origin || "-" }} ·
      {{ ENV_LABELS[record.env] || record.env || "-" }} 环境
    </div>

    <n-spin :show="loading">
      <div v-if="!loading && items.length" class="timeline">
        <div
          v-for="rec in items"
          :key="rec.id"
          class="tl-item"
          :class="{ 'is-current': rec.id === currentId }"
        >
          <span
            class="tl-dot"
            :style="{ background: STATUS_META[rec.status]?.color || '#909399' }"
          />
          <div class="tl-card">
            <div class="tl-head">
              <span class="version">{{ rec.tag_branch || "-" }}</span>
              <span class="action">{{ rec.action_label }}</span>
              <span
                class="status"
                :style="{
                  color: STATUS_META[rec.status]?.color || '#909399'
                }"
              >
                {{ STATUS_META[rec.status]?.label || rec.status }}
              </span>
              <span v-if="rec.id === currentId" class="current-badge">
                当前
              </span>
            </div>
            <div class="tl-meta">
              <span>{{ formatTime(rec.triggered_at) }}</span>
              <span>操作人 {{ rec.triggered_by_name || "-" }}</span>
              <span>耗时 {{ formatDuration(rec.duration) }}</span>
            </div>
          </div>
        </div>
      </div>
      <n-empty v-else-if="!loading" description="暂无历史部署记录" />
    </n-spin>
  </n-modal>
</template>

<style scoped>
.scope {
  margin-bottom: 14px;
  font-size: 12px;
  color: var(--text-muted);
}

.timeline {
  position: relative;
  max-height: 60vh;
  padding-left: 4px;
  overflow-y: auto;
}

.tl-item {
  position: relative;
  display: flex;
  padding: 0 0 14px 18px;
}

/* 节点间的竖线 */
.tl-item::before {
  position: absolute;
  top: 16px;
  bottom: -2px;
  left: 9px;
  width: 2px;
  content: "";
  background: var(--border);
}

.tl-item:last-child::before {
  display: none;
}

.tl-dot {
  position: absolute;
  top: 8px;
  left: 5px;
  z-index: 1;
  width: 10px;
  height: 10px;
  border: 2px solid var(--n-color, #fff);
  border-radius: 50%;
  box-shadow: 0 0 0 2px var(--border);
}

.tl-item.is-current .tl-dot {
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--primary) 30%, transparent);
}

.tl-card {
  flex: 1;
  min-width: 0;
  padding: 10px 12px;
  background: var(--bg-page);
  border: 1px solid var(--border);
  border-radius: 8px;
}

.tl-item.is-current .tl-card {
  background: color-mix(in srgb, var(--primary) 5%, transparent);
  border-color: var(--primary);
}

.tl-head {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
}

.version {
  overflow: hidden;
  font-family:
    "JetBrains Mono", "Fira Code", Consolas, Monaco, monospace;
  font-size: 13px;
  font-weight: 600;
  color: var(--primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.action {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-primary);
}

.status {
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 600;
}

.current-badge {
  flex-shrink: 0;
  padding: 1px 8px;
  margin-left: auto;
  font-size: 11px;
  color: #fff;
  background: var(--primary);
  border-radius: 999px;
}

.tl-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
  margin-top: 6px;
  font-size: 12px;
  color: var(--text-muted);
}
</style>
