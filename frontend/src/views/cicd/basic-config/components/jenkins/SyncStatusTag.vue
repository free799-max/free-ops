<script setup lang="ts">
import { computed } from "vue";
import type { JenkinsSyncStatus } from "@/api/cicd";

const props = defineProps<{
  status: JenkinsSyncStatus;
  message?: string;
  syncedAt?: string | null;
}>();

const tagType = computed(() =>
  props.status === "success"
    ? "success"
    : props.status === "failed"
      ? "error"
      : "default"
);

const label = computed(
  () =>
    ({ never: "未同步", success: "已同步", failed: "同步失败" })[
      props.status
    ] ?? props.status
);

const time = computed(() => {
  if (props.status !== "success" || !props.syncedAt) return "";
  const d = new Date(props.syncedAt);
  if (Number.isNaN(d.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  return sameDay ? hm : `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${hm}`;
});
</script>

<template>
  <span class="sync-status">
    <n-popover v-if="status === 'failed' && message" trigger="hover">
      <template #trigger>
        <n-tag size="small" type="error" :bordered="false" class="fail-tag">
          {{ label }}
        </n-tag>
      </template>
      <div class="fail-msg">{{ message }}</div>
    </n-popover>
    <n-tag v-else size="small" :type="tagType" :bordered="false">
      {{ label }}
    </n-tag>
    <span v-if="time" class="sync-time">{{ time }}</span>
  </span>
</template>

<style scoped>
.sync-status {
  display: inline-flex;
  flex-shrink: 0;
  gap: 6px;
  align-items: center;
}

.fail-tag {
  cursor: help;
}

.fail-msg {
  max-width: 320px;
  font-size: 12px;
  word-break: break-all;
}

.sync-time {
  font-size: 12px;
  color: var(--text-muted);
}
</style>
