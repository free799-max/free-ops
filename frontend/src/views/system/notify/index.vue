<script setup lang="ts">
import { ref } from "vue";
import ChannelPanel from "./components/ChannelPanel.vue";
import RecordPanel from "./components/RecordPanel.vue";

defineOptions({ name: "SystemNotify" });

const tab = ref("channels");
const activated = ref<Record<string, boolean>>({ channels: true });

function onTabChange(name: string) {
  tab.value = name;
  if (!activated.value[name]) {
    activated.value[name] = true;
  }
}
</script>

<template>
  <div class="page">
    <n-tabs
      type="line"
      :value="tab"
      class="notify-tabs"
      @update:value="onTabChange"
    >
      <n-tab-pane name="channels" tab="通知渠道">
        <ChannelPanel v-show="tab === 'channels'" />
      </n-tab-pane>
      <n-tab-pane name="records" tab="发送记录">
        <RecordPanel v-if="activated.records" v-show="tab === 'records'" />
      </n-tab-pane>
    </n-tabs>
  </div>
</template>

<style scoped>
/* 撑满视口剩余高度，让内容区域紧贴底部（60px 顶栏 + 12/16px 内容 padding） */
.page {
  height: calc(100vh - 60px - 28px);
}

.notify-tabs {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

/* 分段控件式页签：浅色胶囊底 + 白色高亮当前页签 */
.notify-tabs :deep(.n-tabs-nav) {
  flex-shrink: 0;
  margin-bottom: 16px;
}

.notify-tabs > :deep(.n-tabs-nav .n-tabs-wrapper) {
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  background: var(--primary-light);
  border-radius: 12px;
}

/* 用胶囊高亮代替底部指示条 */
.notify-tabs > :deep(.n-tabs-nav .n-tabs-bar) {
  display: none;
}

.notify-tabs > :deep(.n-tabs-nav .n-tabs-tab) {
  padding: 7px 18px;
  font-size: 13px;
  color: var(--text-secondary);
  border-radius: 9px;
  transition:
    background 0.15s,
    color 0.15s,
    box-shadow 0.15s;
}

.notify-tabs > :deep(.n-tabs-nav .n-tabs-tab:hover) {
  color: var(--primary);
  background: rgb(255 255 255 / 60%);
}

.notify-tabs > :deep(.n-tabs-nav .n-tabs-tab--active) {
  font-weight: 600;
  color: var(--primary) !important;
  background: #fff;
  box-shadow: 0 1px 4px rgb(15 23 42 / 10%);
}

.notify-tabs :deep(.n-tabs-pane-wrapper) {
  flex: 1;
  min-height: 0;
}

.notify-tabs :deep(.n-tab-pane) {
  height: 100%;
  min-height: 0;
}
</style>
