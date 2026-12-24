<script setup lang="ts">
import { ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import FlowDefinitionPanel from "./components/FlowDefinitionPanel.vue";
import FlowRunPanel from "./components/FlowRunPanel.vue";

defineOptions({ name: "TaskFlows" });

const route = useRoute();
const router = useRouter();
const tab = ref(route.query.tab === "runs" ? "runs" : "defs");

function onTabChange(value: string) {
  tab.value = value;
  const query: Record<string, any> = { ...route.query };
  if (value === "runs") query.tab = "runs";
  else delete query.tab;
  router.replace({ query });
}

function switchRuns(flowId?: number) {
  const query: Record<string, any> = { ...route.query, tab: "runs" };
  delete query.create;
  if (flowId) query.flow = String(flowId);
  else delete query.flow;
  router.push({ path: "/task/flows", query }).then(() => {
    tab.value = "runs";
  });
}

watch(
  () => route.query.tab,
  value => {
    tab.value = value === "runs" ? "runs" : "defs";
  }
);
</script>

<template>
  <div class="page">
    <n-tabs type="line" size="small" :value="tab" class="flow-tabs" @update:value="onTabChange">
      <n-tab-pane name="defs" tab="任务流定义">
        <flow-definition-panel
          v-if="tab === 'defs'"
          @switch-runs="switchRuns"
        />
      </n-tab-pane>
      <n-tab-pane name="runs" tab="执行记录">
        <flow-run-panel v-if="tab === 'runs'" />
      </n-tab-pane>
    </n-tabs>
  </div>
</template>

<style scoped>
.page {
  min-width: 0;
}

.flow-tabs {
  margin-top: -4px;
}

.flow-tabs :deep(.n-tabs-pane-wrapper) {
  padding-top: 4px;
}
</style>
