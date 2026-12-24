<script setup lang="ts">
import { computed, nextTick, onMounted, watch } from "vue";
import { VueFlow, useVueFlow } from "@vue-flow/core";
import type { Edge, Node } from "@vue-flow/core";
import { Background } from "@vue-flow/background";
import { Controls } from "@vue-flow/controls";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import "@vue-flow/controls/dist/style.css";

import {
  FLOW_NODE_STATUS_LABELS,
  type FlowGraph,
  type FlowGraphEdge,
  type TaskFlowNodeRun
} from "@/api/task";
import FlowCanvasNode from "./FlowCanvasNode.vue";
import FlowCanvasEdge from "./FlowCanvasEdge.vue";

defineOptions({ name: "TaskFlowGraphCanvas" });

const props = withDefaults(
  defineProps<{
    graph: FlowGraph;
    nodeRuns?: TaskFlowNodeRun[];
    height?: string;
  }>(),
  { nodeRuns: () => [], height: "420px" }
);

const emit = defineEmits<{
  (e: "select-node", nodeId: string): void;
}>();

const { fitView } = useVueFlow();

const nodeRunMap = computed(() => {
  const map = new Map<string, TaskFlowNodeRun>();
  for (const item of props.nodeRuns || []) map.set(item.node_id, item);
  return map;
});

function edgeLabel(edge: FlowGraphEdge, graphNodes: Map<string, any>) {
  const source = graphNodes.get(edge.source);
  if (source?.type === "condition") {
    const branch = (source.data?.branches || []).find(
      (item: any) => item.target === edge.target
    );
    if (branch) {
      if (branch.default) return "默认";
      return branch.label || "条件";
    }
  }
  if (edge.data?.condition) return "条件";
  return String(edge.data?.label || "");
}

const vfNodes = computed<Node[]>(() =>
  (props.graph?.nodes || []).map((raw, index) => {
    const run = nodeRunMap.value.get(raw.id);
    const status = run?.status;
    return {
      id: raw.id,
      type: raw.type,
      position: raw.position || { x: index * 220, y: 100 },
      data: {
        ...raw.data,
        flowType: raw.type,
        status,
        statusLabel: status ? FLOW_NODE_STATUS_LABELS[status] : ""
      }
    };
  })
);

const vfEdges = computed<Edge[]>(() => {
  const map = new Map((props.graph?.nodes || []).map(item => [item.id, item]));
  return (props.graph?.edges || []).map(raw => {
    const sourceStatus = nodeRunMap.value.get(raw.source)?.status;
    const targetStatus = nodeRunMap.value.get(raw.target)?.status;
    return {
      id: raw.id,
      type: "custom",
      source: raw.source,
      target: raw.target,
      sourceHandle: raw.sourceHandle,
      targetHandle: raw.targetHandle,
      animated:
        (sourceStatus === "running" || sourceStatus === "queued") &&
        (targetStatus === "running" || targetStatus === "queued"),
      data: {
        ...raw.data,
        label: edgeLabel(raw, map),
        readonly: true
      }
    };
  });
});

function onNodeClick({ node }: { node: { id: string } }) {
  emit("select-node", node.id);
}

watch(
  () => props.graph,
  () => {
    nextTick(() => setTimeout(() => fitView({ padding: 0.2 }), 30));
  }
);

onMounted(() => {
  setTimeout(() => fitView({ padding: 0.2 }), 60);
});
</script>

<template>
  <div class="flow-graph-canvas-wrap" :style="{ height }">
    <vue-flow
      :nodes="vfNodes"
      :edges="vfEdges"
      :nodes-draggable="false"
      :nodes-connectable="false"
      :elements-selectable="true"
      @node-click="onNodeClick"
    >
      <background pattern-color="#cbd5e1" :gap="16" />
      <controls position="bottom-right" />

      <template #node-start="slotProps">
        <flow-canvas-node v-bind="slotProps" />
      </template>
      <template #node-task="slotProps">
        <flow-canvas-node v-bind="slotProps" />
      </template>
      <template #node-condition="slotProps">
        <flow-canvas-node v-bind="slotProps" />
      </template>
      <template #node-delay="slotProps">
        <flow-canvas-node v-bind="slotProps" />
      </template>
      <template #node-end="slotProps">
        <flow-canvas-node v-bind="slotProps" />
      </template>
      <template #edge-custom="slotProps">
        <flow-canvas-edge v-bind="slotProps" />
      </template>
    </vue-flow>
  </div>
</template>

<style scoped>
.flow-graph-canvas-wrap {
  width: 100%;
  overflow: hidden;
  background: var(--bg-inset, #f8fafc);
  border: 1px solid var(--db-border-light, #e2e8f0);
  border-radius: 10px;
}
</style>
