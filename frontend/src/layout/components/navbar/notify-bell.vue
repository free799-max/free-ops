<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import dayjs from "dayjs";
import {
  getNotifications,
  getUnreadCount,
  readAllNotifications,
  readNotification,
  type TicketNotification
} from "@/api/ticket";
import { getToken } from "@/utils/auth";

defineOptions({ name: "TicketNotifyBell" });

const router = useRouter();

const unread = ref(0);
const list = ref<TicketNotification[]>([]);
const listLoading = ref(false);
const popoverShow = ref(false);

const loggedIn = () => !!getToken()?.accessToken;

async function refreshUnread() {
  if (!loggedIn()) return;
  try {
    const r = await getUnreadCount();
    unread.value = r.data?.count || 0;
  } catch {
    // 未登录 / 接口失败时静默
  }
}

async function loadList() {
  if (!loggedIn()) return;
  listLoading.value = true;
  try {
    const r = await getNotifications({ page: 1, page_size: 10 });
    list.value = r.data?.list || [];
  } catch {
    // 加载失败保留旧数据
  } finally {
    listLoading.value = false;
  }
}

function onToggle(show: boolean) {
  popoverShow.value = show;
  if (show) loadList();
}

function fmtTime(t: string) {
  const d = dayjs(t);
  const diffMin = dayjs().diff(d, "minute");
  if (diffMin < 1) return "刚刚";
  if (diffMin < 60) return `${diffMin} 分钟前`;
  const diffHour = dayjs().diff(d, "hour");
  if (diffHour < 24) return `${diffHour} 小时前`;
  return d.format("MM-dd HH:mm");
}

async function onItemClick(item: TicketNotification) {
  if (!item.is_read) {
    try {
      await readNotification(item.id);
      item.is_read = true;
      unread.value = Math.max(0, unread.value - 1);
    } catch {
      // 已读标记失败不阻断跳转
    }
  }
  popoverShow.value = false;
  if (item.ticket) {
    router.push(`/ticket/detail/${item.ticket}`);
  } else if (item.type === "todo" || item.type === "urge") {
    router.push("/workflow/tasks");
  } else {
    router.push("/ticket/list");
  }
}

async function onReadAll() {
  try {
    await readAllNotifications();
    unread.value = 0;
    list.value.forEach(n => (n.is_read = true));
  } catch {
    // 失败静默
  }
}

let timer: ReturnType<typeof setInterval> | null = null;

onMounted(() => {
  refreshUnread();
  timer = setInterval(refreshUnread, 60_000);
});

onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
});
</script>

<template>
  <n-popover
    :show="popoverShow"
    trigger="click"
    placement="bottom-end"
    :width="360"
    class="notify-popover"
    @update:show="onToggle"
  >
    <template #trigger>
      <span class="header-btn notify-btn">
        <n-badge :value="unread" :max="99" :show="unread > 0" :offset="[-2, 2]">
          <IconifyIconOnline icon="ri:notification-3-line" width="18" />
        </n-badge>
      </span>
    </template>

    <div class="notify-panel">
      <div class="notify-header">
        <span class="notify-title">工单通知</span>
        <n-button
          text
          size="tiny"
          type="primary"
          :disabled="!unread"
          @click="onReadAll"
        >
          全部已读
        </n-button>
      </div>

      <n-spin :show="listLoading">
        <div v-if="list.length" class="notify-list">
          <div
            v-for="n in list"
            :key="n.id"
            class="notify-item"
            :class="{ unread: !n.is_read }"
            @click="onItemClick(n)"
          >
            <span class="notify-dot" />
            <div class="notify-body">
              <div class="notify-item-title">{{ n.title }}</div>
              <div class="notify-content">{{ n.content }}</div>
              <div class="notify-time">{{ fmtTime(n.created_at) }}</div>
            </div>
          </div>
        </div>
        <n-empty
          v-else-if="!listLoading"
          description="暂无通知"
          size="small"
          class="notify-empty"
        />
      </n-spin>
    </div>
  </n-popover>
</template>

<style scoped>
.notify-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  margin-right: 8px;
  font-size: 18px;
  color: var(--text-secondary);
  cursor: pointer;
  border-radius: 8px;
  transition:
    background 0.15s,
    color 0.15s;
}

.notify-btn:hover {
  color: var(--primary);
  background: var(--primary-light);
}

.notify-panel {
  display: flex;
  flex-direction: column;
  max-height: 420px;
}

.notify-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--el-border-color-lighter, #ebeef5);
}

.notify-title {
  font-size: 13px;
  font-weight: 600;
}

.notify-list {
  overflow-y: auto;
}

.notify-item {
  display: flex;
  gap: 8px;
  padding: 10px 4px;
  cursor: pointer;
  border-bottom: 1px dashed var(--el-border-color-lighter, #f0f0f0);
  border-radius: 4px;
}

.notify-item:hover {
  background: var(--el-fill-color-light, #f5f7fa);
}

.notify-item:last-child {
  border-bottom: none;
}

.notify-dot {
  flex-shrink: 0;
  width: 7px;
  height: 7px;
  margin-top: 6px;
  background: transparent;
  border-radius: 50%;
}

.notify-item.unread .notify-dot {
  background: #d03050;
}

.notify-body {
  flex: 1;
  min-width: 0;
}

.notify-item-title {
  overflow: hidden;
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.notify-item.unread .notify-item-title {
  font-weight: 600;
}

.notify-content {
  display: -webkit-box;
  margin-top: 2px;
  overflow: hidden;
  font-size: 12px;
  color: var(--text-muted, #909399);
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}

.notify-time {
  margin-top: 4px;
  font-size: 11px;
  color: var(--text-muted, #909399);
}

.notify-empty {
  padding: 24px 0;
}
</style>
