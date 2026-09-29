<script setup lang="ts">
import { computed } from "vue";
import { Handle, Position } from "@vue-flow/core";
import type { NodeProps } from "@vue-flow/core";
import { nodeTypeMap } from "../nodeTypes";

defineOptions({ name: "PipelineNode" });

const props = defineProps<NodeProps>();

const meta = computed(
  () => nodeTypeMap[props.data?.nodeType as string] ?? nodeTypeMap.custom
);
</script>

<template>
  <div
    class="pipeline-node"
    :class="{ selected: props.selected }"
    :style="{ '--node-color': meta.color }"
  >
    <Handle type="target" :position="Position.Left" />
    <span class="node-icon">
      <IconifyIconOnline :icon="meta.icon" />
    </span>
    <div class="node-text">
      <div class="node-label">{{ props.data?.label || meta.name }}</div>
      <div class="node-type">{{ meta.name }}</div>
    </div>
    <Handle type="source" :position="Position.Right" />
  </div>
</template>

<style scoped>
.pipeline-node {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 150px;
  padding: 8px 14px 8px 10px;
  background: var(--el-bg-color, #fff);
  border: 1px solid var(--node-color);
  border-left: 4px solid var(--node-color);
  border-radius: 8px;
  box-shadow: 0 1px 4px rgb(0 0 0 / 8%);
  transition: box-shadow 0.2s;
}

.pipeline-node.selected {
  box-shadow: 0 0 0 2px var(--node-color);
}

.node-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  font-size: 16px;
  color: #fff;
  background: var(--node-color);
  border-radius: 6px;
}

.node-text {
  line-height: 1.3;
  text-align: left;
}

.node-label {
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary, #303133);
  white-space: nowrap;
}

.node-type {
  font-size: 11px;
  color: var(--el-text-color-secondary, #909399);
}
</style>
