<script setup lang="ts">
import { ref } from "vue";
import RuntimePanel from "./components/RuntimePanel.vue";
import RegionPanel from "./components/RegionPanel.vue";
import BaseImagePanel from "./components/BaseImagePanel.vue";
import StoragePanel from "./components/StoragePanel.vue";

defineOptions({ name: "CicdBuildEnv" });

const tab = ref("region");
const activated = ref<Record<string, boolean>>({ region: true });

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
      class="build-env-tabs"
      @update:value="onTabChange"
    >
      <n-tab-pane name="region" tab="构建区域">
        <RegionPanel v-show="tab === 'region'" />
      </n-tab-pane>
      <n-tab-pane name="runtime" tab="构建环境">
        <RuntimePanel v-if="activated.runtime" v-show="tab === 'runtime'" />
      </n-tab-pane>
      <n-tab-pane name="base-image" tab="基础镜像">
        <BaseImagePanel
          v-if="activated['base-image']"
          v-show="tab === 'base-image'"
        />
      </n-tab-pane>
      <n-tab-pane name="storage" tab="对象存储">
        <StoragePanel v-if="activated.storage" v-show="tab === 'storage'" />
      </n-tab-pane>
    </n-tabs>
  </div>
</template>

<style scoped>
/* 撑满视口剩余高度，让内容区域紧贴底部（60px 顶栏 + 12/16px 内容 padding） */
.page {
  height: calc(100vh - 60px - 28px);
}

.build-env-tabs {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

/* 分段控件式页签：浅色胶囊底 + 白色高亮当前页签 */
.build-env-tabs :deep(.n-tabs-nav) {
  flex-shrink: 0;
  margin-bottom: 16px;
}

.build-env-tabs :deep(.n-tabs-wrapper) {
  display: inline-flex;
  gap: 4px;
  padding: 4px;
  background: var(--primary-light);
  border-radius: 12px;
}

/* 用胶囊高亮代替底部指示条 */
.build-env-tabs :deep(.n-tabs-bar) {
  display: none;
}

.build-env-tabs :deep(.n-tabs-tab) {
  padding: 7px 18px;
  font-size: 13px;
  color: var(--text-secondary);
  border-radius: 9px;
  transition:
    background 0.15s,
    color 0.15s,
    box-shadow 0.15s;
}

.build-env-tabs :deep(.n-tabs-tab:hover) {
  color: var(--primary);
  background: rgb(255 255 255 / 60%);
}

.build-env-tabs :deep(.n-tabs-tab--active) {
  font-weight: 600;
  color: var(--primary) !important;
  background: #fff;
  box-shadow: 0 1px 4px rgb(15 23 42 / 10%);
}

.build-env-tabs :deep(.n-tabs-pane-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>
