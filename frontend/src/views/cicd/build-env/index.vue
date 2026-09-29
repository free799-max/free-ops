<script setup lang="ts">
import { ref } from "vue";
import JenkinsPanel from "./components/JenkinsPanel.vue";
import NodePanel from "./components/NodePanel.vue";
import RuntimePanel from "./components/RuntimePanel.vue";
import RegionPanel from "./components/RegionPanel.vue";

defineOptions({ name: "CicdBuildEnv" });

const tab = ref("jenkins");
const activated = ref<Record<string, boolean>>({ jenkins: true });

function onTabChange(name: string) {
  tab.value = name;
  if (!activated.value[name]) {
    activated.value[name] = true;
  }
}
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>构建环境</h2>
    </div>

    <n-tabs
      type="card"
      :value="tab"
      class="build-env-tabs"
      @update:value="onTabChange"
    >
      <n-tab-pane name="jenkins" tab="Jenkins">
        <JenkinsPanel v-show="tab === 'jenkins'" />
      </n-tab-pane>
      <n-tab-pane name="node" tab="构建节点">
        <NodePanel v-if="activated.node" v-show="tab === 'node'" />
      </n-tab-pane>
      <n-tab-pane name="runtime" tab="构建环境">
        <RuntimePanel v-if="activated.runtime" v-show="tab === 'runtime'" />
      </n-tab-pane>
      <n-tab-pane name="region" tab="构建区域">
        <RegionPanel v-if="activated.region" v-show="tab === 'region'" />
      </n-tab-pane>
    </n-tabs>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}

.page-header h2 {
  margin-bottom: 0;
}

.build-env-tabs {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}
</style>
