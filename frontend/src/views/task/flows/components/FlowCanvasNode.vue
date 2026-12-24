<script setup lang="ts">
import { computed } from "vue";
import { Handle, Position, type NodeProps } from "@vue-flow/core";

defineOptions({ name: "TaskFlowCanvasNode" });

const props = defineProps<NodeProps>();

const META: Record<string, { color: string; label: string }> = {
  start: { color: "#18a058", label: "开始" },
  task: { color: "#2080f0", label: "任务模板" },
  condition: { color: "#f0a020", label: "条件分支" },
  delay: { color: "#8b5cf6", label: "延迟" },
  end: { color: "#64748b", label: "结束" }
};

const STATUS_COLORS: Record<string, string> = {
  pending: "#cbd5e1",
  waiting: "#8b5cf6",
  retry_wait: "#d97706",
  queued: "#f0a020",
  running: "#2080f0",
  success: "#18a058",
  failed: "#d03050",
  timeout: "#d03050",
  canceled: "#94a3b8",
  skipped: "#cbd5e1"
};

const kind = computed(() =>
  String(props.data?.flowType || props.type || "task")
);
const meta = computed(
  () => META[kind.value] || { color: "#64748b", label: kind.value }
);
const statusColor = computed(() =>
  props.data?.status ? STATUS_COLORS[String(props.data.status)] || meta.value.color : ""
);
const label = computed(() => String(props.data?.label || meta.value.label));
const subtitle = computed(() => {
  if (kind.value === "task") {
    if (props.data?.template_name) return String(props.data.template_name);
    return props.data?.template_id
      ? `模板 #${props.data.template_id}`
      : "未选择任务模板";
  }
  if (kind.value === "condition") {
    const count = Array.isArray(props.data?.branches)
      ? props.data.branches.length
      : 0;
    return `${count || 0} 个分支`;
  }
  if (kind.value === "delay") return `延迟 ${props.data?.seconds || "?"} 秒`;
  if (kind.value === "start") return "流程入口";
  return "流程出口";
});
</script>

<template>
  <div
    class="flow-canvas-node"
    :class="{ selected: props.selected, has_status: !!statusColor }"
    :style="{
      '--node-color': meta.color,
      '--status-color': statusColor || meta.color
    }"
  >
    <Handle
      v-if="kind !== 'start'"
      type="target"
      :position="Position.Left"
    />
    <div class="flow-canvas-node__bar" />
    <div class="flow-canvas-node__body">
      <div class="flow-canvas-node__top">
        <span class="flow-canvas-node__kind">{{ meta.label }}</span>
        <span
          v-if="props.data?.statusLabel"
          class="flow-canvas-node__status"
          :style="{ color: statusColor }"
        >
          {{ props.data.statusLabel }}
        </span>
      </div>
      <div class="flow-canvas-node__label">{{ label }}</div>
      <div class="flow-canvas-node__subtitle">{{ subtitle }}</div>
    </div>
    <Handle
      v-if="kind !== 'end'"
      type="source"
      :position="Position.Right"
    />
  </div>
</template>

<style scoped>
.flow-canvas-node {
  position: relative;
  display: flex;
  align-items: stretch;
  width: 200px;
  min-height: 66px;
  overflow: hidden;
  background: var(--bg-card, #fff);
  border: 1.5px solid var(--node-color);
  border-radius: 9px;
  box-shadow: 0 2px 8px rgb(15 23 42 / 8%);
}

.flow-canvas-node.selected {
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--node-color) 22%, transparent);
}

.flow-canvas-node.has_status {
  border-color: var(--status-color);
}

.flow-canvas-node__bar {
  width: 5px;
  background: var(--node-color);
  flex-shrink: 0;
}

.flow-canvas-node.has_status .flow-canvas-node__bar {
  background: var(--status-color);
}

.flow-canvas-node__body {
  flex: 1;
  min-width: 0;
  padding: 7px 10px;
}

.flow-canvas-node__top {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 2px;
}

.flow-canvas-node__kind {
  font-size: 10px;
  color: var(--text-secondary, #64748b);
}

.flow-canvas-node__status {
  font-size: 10px;
  font-weight: 600;
}

.flow-canvas-node__label {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary, #1e293b);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.flow-canvas-node__subtitle {
  margin-top: 3px;
  overflow: hidden;
  font-size: 11px;
  color: var(--text-secondary, #64748b);
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
