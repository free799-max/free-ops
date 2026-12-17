<script setup lang="ts">
import { ref } from "vue";
import { NIcon, NPopover } from "naive-ui";
import IconUserAdd from "~icons/ri/user-add-line";
import IconSend from "~icons/ri/send-plane-line";
import IconBranch from "~icons/ri/git-branch-line";
import IconTimer from "~icons/ri/timer-line";
import IconAdd from "~icons/ri/add-line";
import { createEmptyNode, type FlowNode, type FlowNodeType } from "../flowModel";

const props = defineProps<{
  node: FlowNode;
}>();

const emit = defineEmits<{
  (e: "added", node: FlowNode): void;
}>();

const show = ref(false);

const items: Array<{ type: FlowNodeType; label: string; icon: any; color: string }> = [
  { type: "approval", label: "审批人", icon: IconUserAdd, color: "#f59e0b" },
  { type: "cc", label: "抄送人", icon: IconSend, color: "#3b82f6" },
  { type: "condition_branch", label: "条件分支", icon: IconBranch, color: "#22c55e" },
  { type: "delay", label: "延迟器", icon: IconTimer, color: "#ef4444" }
];

function addNode(type: FlowNodeType) {
  const next = createEmptyNode(type, props.node.childNode);
  props.node.childNode = next;
  show.value = false;
  emit("added", next);
}
</script>

<template>
  <div class="node-handler-wrapper">
    <div class="connector" />
    <n-popover v-model:show="show" trigger="click" placement="right-start" :width="220">
      <template #trigger>
        <button type="button" class="add-btn" title="添加节点">
          <n-icon :size="16"><IconAdd /></n-icon>
        </button>
      </template>
      <div class="handler-menu">
        <button
          v-for="item in items"
          :key="item.type"
          type="button"
          class="handler-item"
          @click="addNode(item.type)"
        >
          <span class="handler-icon" :style="{ color: item.color, borderColor: item.color }">
            <n-icon :size="20"><component :is="item.icon" /></n-icon>
          </span>
          <span>{{ item.label }}</span>
        </button>
      </div>
    </n-popover>
  </div>
</template>

<style scoped>
.node-handler-wrapper {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  height: 44px;
}
.connector {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 50%;
  width: 2px;
  background: #cbd5e1;
  transform: translateX(-50%);
}
.add-btn {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  color: #2563eb;
  cursor: pointer;
  background: #fff;
  border: 1px solid #93c5fd;
  border-radius: 50%;
  transition: all 0.15s;
}
.add-btn:hover {
  color: #fff;
  background: #2563eb;
  border-color: #2563eb;
  transform: scale(1.08);
}
.handler-menu {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.handler-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
  align-items: center;
  padding: 8px 4px;
  font-size: 12px;
  color: var(--n-text-color, #333);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 6px;
}
.handler-item:hover {
  background: rgba(37, 99, 235, 0.08);
  color: #2563eb;
}
.handler-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  background: #fff;
  border: 1px solid;
  border-radius: 50%;
}
</style>
