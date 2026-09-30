<script setup lang="ts">
import { ref } from "vue";
import PlatformAccess from "./components/PlatformAccess.vue";
import GitPanel from "./components/GitPanel.vue";

defineOptions({ name: "CicdBasicConfig" });

const tab = ref("platform");
const activated = ref<Record<string, boolean>>({ platform: true });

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
      class="basic-config-tabs"
      @update:value="onTabChange"
    >
      <n-tab-pane name="platform" tab="平台接入">
        <PlatformAccess v-show="tab === 'platform'" />
      </n-tab-pane>
      <n-tab-pane name="git" tab="Git 配置">
        <GitPanel v-if="activated.git" v-show="tab === 'git'" />
      </n-tab-pane>
    </n-tabs>
  </div>
</template>

<style scoped>
/* 撑满视口剩余高度，让内容区域紧贴底部（60px 顶栏 + 12/16px 内容 padding） */
.page {
  height: calc(100vh - 60px - 28px);
}

.basic-config-tabs {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

/* 分段控件式页签：浅色胶囊底 + 白色高亮当前页签 */
.basic-config-tabs :deep(.n-tabs-nav) {
  flex-shrink: 0;
  margin-bottom: 16px;
}

.basic-config-tabs > :deep(.n-tabs-nav .n-tabs-wrapper) {
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  background: var(--primary-light);
  border-radius: 12px;
}

/* 用胶囊高亮代替底部指示条（仅外层页签，不影响内层 card 页签） */
.basic-config-tabs > :deep(.n-tabs-nav .n-tabs-bar) {
  display: none;
}

.basic-config-tabs > :deep(.n-tabs-nav .n-tabs-tab) {
  padding: 7px 18px;
  font-size: 13px;
  color: var(--text-secondary);
  border-radius: 9px;
  transition:
    background 0.15s,
    color 0.15s,
    box-shadow 0.15s;
}

.basic-config-tabs > :deep(.n-tabs-nav .n-tabs-tab:hover) {
  color: var(--primary);
  background: rgb(255 255 255 / 60%);
}

.basic-config-tabs > :deep(.n-tabs-nav .n-tabs-tab--active) {
  font-weight: 600;
  color: var(--primary) !important;
  background: #fff;
  box-shadow: 0 1px 4px rgb(15 23 42 / 10%);
}

.basic-config-tabs :deep(.n-tabs-pane-wrapper) {
  flex: 1;
  min-height: 0;
}

.basic-config-tabs :deep(.n-tab-pane) {
  height: 100%;
  min-height: 0;
}
</style>
