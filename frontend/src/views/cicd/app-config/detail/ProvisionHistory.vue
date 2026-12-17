<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import dayjs from "dayjs";
import {
  getProvisionHistory,
  getProvisionRecord,
  type ProvisionAction,
  type ProvisionRecord,
  type ProvisionRecordDetail
} from "@/api/cicd";
import { IconifyIconOffline } from "@/components/ReIcon";
import RiHistoryLine from "~icons/ri/history-line";

const props = defineProps<{
  configId: number;
  action: ProvisionAction;
  currentId?: number;
}>();
const emit = defineEmits<{
  (e: "select", record: ProvisionRecordDetail): void;
}>();

const pageSize = 8;
const page = ref(1);
const total = ref(0);
const records = ref<ProvisionRecord[]>([]);
const selected = ref<ProvisionRecord>();
const visible = ref(false);
const loading = ref(false);
const error = ref("");
let disposed = false;
let refreshTimer: ReturnType<typeof setTimeout> | undefined;

function tagType(status: ProvisionRecord["status"]) {
  if (status === "failed") return "error";
  if (status === "partial") return "warning";
  if (status === "success") return "success";
  return "info";
}

function timestamp(row: ProvisionRecord) {
  return dayjs(row.started_at).format("YYYY-MM-DD HH:mm:ss");
}

async function selectRecord(id: number, refresh = false) {
  if (loading.value) return;
  clearTimeout(refreshTimer);
  loading.value = true;
  error.value = "";
  try {
    const { data } = await getProvisionRecord(props.configId, id);
    if (disposed || data.action !== props.action) return;
    selected.value = data;
    if (
      data.status === "running" &&
      dayjs().diff(data.started_at, "minute") < 5
    ) {
      refreshTimer = setTimeout(() => selectRecord(id, true), 5000);
    }
    if (!refresh) visible.value = false;
    emit("select", data);
  } catch {
    error.value = "加载执行详情失败";
  } finally {
    loading.value = false;
  }
}

async function loadPage(number: number, initial = false) {
  if (loading.value) return;
  loading.value = true;
  error.value = "";
  try {
    const { data } = await getProvisionHistory(
      props.configId,
      props.action,
      number,
      pageSize
    );
    if (disposed) return;
    records.value = data.list;
    total.value = data.total;
    page.value = number;
  } catch {
    error.value = "加载执行历史失败";
    return;
  } finally {
    loading.value = false;
  }
  if (!initial || !records.value.length) return;
  // 刚执行完成时保留当前的完整结果，重新进入才使用历史快照。
  const current = records.value.find(row => row.id === props.currentId);
  if (current) selected.value = current;
  else await selectRecord(records.value[0].id);
}

onMounted(() => loadPage(1, true));
onBeforeUnmount(() => {
  disposed = true;
  clearTimeout(refreshTimer);
});
</script>

<template>
  <div class="history-bar">
    <n-popover
      v-model:show="visible"
      trigger="click"
      placement="bottom-start"
      :show-arrow="false"
    >
      <template #trigger>
        <n-button size="small" :loading="loading" @click="loadPage(1)">
          <template #icon>
            <n-icon><IconifyIconOffline :icon="RiHistoryLine" /></n-icon>
          </template>
          执行历史{{ total ? " (" + total + ")" : "" }}
        </n-button>
      </template>
      <div class="history-list">
        <n-empty
          v-if="!records.length && !loading"
          size="small"
          :description="error || '暂无执行记录'"
        />
        <button
          v-for="row in records"
          :key="row.id"
          type="button"
          :class="{ selected: row.id === selected?.id }"
          :disabled="loading"
          @click="selectRecord(row.id)"
        >
          <span class="history-line">
            <n-tag size="small" :type="tagType(row.status)" :bordered="false">{{
              row.status_label
            }}</n-tag>
            <span>{{ timestamp(row) }}</span>
            <span class="clip">{{ row.operator }}</span>
          </span>
          <span class="clip" :title="row.message">{{
            [row.version, row.message || "执行中"].filter(Boolean).join(" · ")
          }}</span>
        </button>
      </div>
      <n-pagination
        v-if="total > pageSize"
        :page="page"
        :page-size="pageSize"
        :item-count="total"
        size="small"
        :disabled="loading"
        @update:page="loadPage"
      />
    </n-popover>
    <span v-if="error">{{ error }}</span>
    <template v-else-if="selected">
      <n-tag size="small" :type="tagType(selected.status)" :bordered="false">{{
        selected.status_label
      }}</n-tag>
      <span>{{ timestamp(selected) }}</span>
      <span class="clip" :title="selected.operator">{{
        selected.operator
      }}</span>
      <span v-if="selected.version" class="clip" :title="selected.version">{{
        selected.version
      }}</span>
      <span v-if="selected.finished_at"
        >{{
          Math.max(
            0,
            dayjs(selected.finished_at).diff(selected.started_at, "second")
          )
        }}
        秒</span
      >
    </template>
  </div>
</template>

<style scoped>
.history-bar,
.history-line {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
  font-size: 13px;
  white-space: nowrap;
}

.history-bar {
  flex-shrink: 0;
  color: var(--text-secondary, #606266);
}

.history-list {
  width: min(440px, 75vw);
  max-height: 42vh;
  overflow-y: auto;
}

.history-list button {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 5px;
  width: 100%;
  padding: 9px;
  font-size: 12px;
  color: inherit;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 4px;
}

.history-list button:hover,
.history-list .selected {
  background: var(--n-color-hover, rgb(99 102 241 / 10%));
}

.clip {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.history-list + .n-pagination {
  justify-content: flex-end;
  margin-top: 10px;
}
</style>
