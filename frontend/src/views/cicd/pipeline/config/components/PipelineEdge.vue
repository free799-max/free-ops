<script setup lang="ts">
import { computed } from "vue";
import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  useVueFlow
} from "@vue-flow/core";
import type { EdgeProps } from "@vue-flow/core";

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
</script>

<template>
  <BaseEdge
    :id="id"
    :path="path[0]"
    :marker-end="markerEnd"
    class="pipeline-edge"
  />
  <EdgeLabelRenderer>
    <div
      class="edge-label nodrag nopan"
      :style="{
        transform: `translate(-50%, -50%) translate(${path[1]}px, ${path[2]}px)`
      }"
    >
      <button class="edge-del" title="断开连接" @click.stop="removeEdges([id])">
        ×
      </button>
    </div>
  </EdgeLabelRenderer>
</template>

<style scoped>
.pipeline-edge {
  stroke: #b1b8c3;
  stroke-width: 2;
}

.edge-label {
  position: absolute;
  pointer-events: all;
}

.edge-del {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  padding: 0;
  font-size: 13px;
  line-height: 1;
  color: #909399;
  cursor: pointer;
  background: #fff;
  border: 1px solid #dcdfe6;
  border-radius: 50%;
  box-shadow: 0 1px 3px rgb(0 0 0 / 10%);
  transition: all 0.15s;
}

.edge-del:hover {
  color: #fff;
  background: #d03050;
  border-color: #d03050;
}
</style>
