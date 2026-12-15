<script setup lang="ts">
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import type { TagProps } from "naive-ui";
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
  { label: string; color: string; type: TagProps["type"] }
> = {
  pending: { label: "排队中", color: "#f0a020", type: "warning" },
  running: { label: "执行中", color: "#2080f0", type: "info" },
  success: { label: "成功", color: "#18a058", type: "success" },
  failed: { label: "失败", color: "#d03050", type: "error" },
  unknown: { label: "未知", color: "#909399", type: "default" }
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
      <span class="scope-item">
        <span class="scope-label">项目</span>
        <span class="scope-value" :title="record.project || '-'">
          {{ record.project || "-" }}
        </span>
      </span>
      <span class="scope-item">
        <span class="scope-label">系统</span>
        <span class="scope-value" :title="record.system || '-'">
          {{ record.system || "-" }}
        </span>
      </span>
      <span class="scope-item">
        <span class="scope-label">区域</span>
        <span class="scope-value" :title="record.origin || '-'">
          {{ record.origin || "-" }}
        </span>
      </span>
      <span class="scope-item">
        <span class="scope-label">环境</span>
        <span class="scope-value">
          {{ ENV_LABELS[record.env] || record.env || "-" }}
        </span>
      </span>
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
            :style="{
              background: STATUS_META[rec.status]?.color || '#909399',
              '--status-color': STATUS_META[rec.status]?.color || '#909399'
            }"
          />
          <div class="tl-card">
            <div class="tl-head">
              <span class="version">{{ rec.tag_branch || "-" }}</span>
              <span class="action">{{ rec.action_label }}</span>
              <n-tag
                class="status"
                size="small"
                :bordered="false"
                :type="STATUS_META[rec.status]?.type || 'default'"
              >
                {{ STATUS_META[rec.status]?.label || rec.status }}
              </n-tag>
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
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  align-items: center;
  padding: 7px 10px;
  margin-bottom: 14px;
  font-size: 12px;
  line-height: 18px;
  background: var(--bg-page);
  border: 1px solid var(--border);
  border-radius: 6px;
}

.scope-item {
  display: inline-flex;
  min-width: 0;
  gap: 4px;
  align-items: baseline;
}

.scope-label {
  flex-shrink: 0;
  color: var(--text-muted);
}

.scope-value {
  min-width: 0;
  overflow: hidden;
  font-weight: 500;
  color: var(--text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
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
  padding: 0 0 14px 26px;
}

/* 节点间的竖线：贯穿卡片间距，与下一个节点衔接 */
.tl-item::before {
  position: absolute;
  top: 22px;
  bottom: -22px;
  left: 9.5px;
  width: 1px;
  content: "";
  background: color-mix(in srgb, var(--border) 75%, transparent);
}

.tl-item:last-child::before {
  display: none;
}

.tl-dot {
  position: absolute;
  top: 17px;
  left: 5px;
  z-index: 1;
  width: 10px;
  height: 10px;
  border: 2px solid #fff;
  border-radius: 50%;
  box-shadow: 0 0 0 2px
    color-mix(in srgb, var(--status-color, #909399) 18%, transparent);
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
