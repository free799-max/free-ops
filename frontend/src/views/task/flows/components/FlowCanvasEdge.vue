<script setup lang="ts">
import { computed } from "vue";
import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  useVueFlow,
  type EdgeProps
} from "@vue-flow/core";

defineOptions({ name: "TaskFlowCanvasEdge" });

const props = defineProps<EdgeProps>();
const { removeEdges } = useVueFlow();

const path = computed(() =>
  getBezierPath({
    sourceX: props.sourceX,
    sourceY: props.sourceY,
    sourcePosition: props.sourcePosition,
    targetX: props.targetX,
    targetY: props.targetY,
    targetPosition: props.targetPosition
  })
);

const label = computed(() => {
  const text = props.data?.label;
  return text === undefined || text === null || text === "" ? "" : String(text);
});
const readonly = computed(() => !!props.data?.readonly);
</script>

<template>
  <BaseEdge :id="id" :path="path[0]" :marker-end="markerEnd" />
  <EdgeLabelRenderer>
    <div
      v-if="label || !readonly"
      class="flow-edge-label nodrag nopan"
      :style="{
        transform: `translate(-50%, -50%) translate(${path[1]}px, ${path[2]}px)`
      }"
    >
      <span v-if="label" class="flow-edge-label__text">{{ label }}</span>
      <button
        v-if="!readonly"
        type="button"
        class="flow-edge-label__del"
        title="断开连接"
        @click.stop="removeEdges([id])"
      >
        ×
      </button>
    </div>
  </EdgeLabelRenderer>
</template>

<style scoped>
.flow-edge-label {
  position: absolute;
  display: flex;
  gap: 4px;
  align-items: center;
  pointer-events: all;
}

.flow-edge-label__text {
  padding: 1px 6px;
  font-size: 10px;
  color: #475569;
  background: var(--bg-card, #fff);
  border: 1px solid #e2e8f0;
  border-radius: 4px;
}

.flow-edge-label__del {
  width: 17px;
  height: 17px;
  padding: 0;
  font-size: 13px;
  line-height: 15px;
  color: #64748b;
  cursor: pointer;
  background: #fff;
  border: 1px solid #dcdfe6;
  border-radius: 50%;
}

.flow-edge-label__del:hover {
  color: #d03050;
  border-color: #d03050;
}
</style>
