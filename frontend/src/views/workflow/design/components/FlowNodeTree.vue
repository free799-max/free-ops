<script setup lang="ts">
import { computed, inject, unref } from "vue";
import { NButton, NIcon } from "naive-ui";
import IconClose from "~icons/ri/close-line";
import IconArrowRight from "~icons/ri/arrow-right-s-line";
import NodeHandlerPopover from "./NodeHandlerPopover.vue";
import {
  NODE_TYPE_LABEL,
  nodeDisplayText,
  type FlowNode
} from "../flowModel";

defineOptions({ name: "FlowNodeTree" });

const props = defineProps<{
  node: FlowNode;
}>();

const emit = defineEmits<{
  (e: "delete"): void;
  (e: "edit", node: FlowNode): void;
}>();

interface DesignerContext {
  readonly: any;
  users: any;
  roles: any;
  groups: any;
  fields: any;
  openConfig: (node: FlowNode) => void;
}

const ctx = inject<DesignerContext>("flowDesigner");

const readonly = computed(() => !!unref(ctx?.readonly));

function ctxOptions() {
  return {
    users: unref(ctx?.users) || [],
    roles: unref(ctx?.roles) || [],
    groups: unref(ctx?.groups) || [],
    fields: unref(ctx?.fields) || []
  };
}

const display = computed(() => nodeDisplayText(props.node, ctxOptions()));

function open(node: FlowNode) {
  ctx?.openConfig(node);
}

function itemDisplay(node: FlowNode) {
  return nodeDisplayText(node, ctxOptions());
}

function removeChild() {
  props.node.childNode = props.node.childNode?.childNode;
}

function addCondition() {
  if (!props.node.conditionNodes) props.node.conditionNodes = [];
  const list = props.node.conditionNodes;
  const insertIndex = Math.max(list.length - 1, 0);
  list.splice(insertIndex, 0, {
    id: `Flow_${Math.random().toString(36).slice(2, 10)}`,
    type: "condition",
    name: `条件${list.length}`,
    defaultFlow: false,
    condition: { logic: "and", rules: [{ field: "", op: "eq", value: "" }] }
  });
}

function removeCondition(index: number) {
  const list = props.node.conditionNodes;
  if (!list || list.length <= 2) return;
  list.splice(index, 1);
}
</script>

<template>
  <div class="flow-node-tree">
    <template v-if="node.type === 'condition_branch'">
      <div class="branch-wrapper">
        <div class="branch-header">
          <span class="branch-header-label">条件分支</span>
          <n-button
            v-if="!readonly"
            size="tiny"
            type="primary"
            secondary
            @click="addCondition"
          >
            + 添加条件
          </n-button>
          <n-button
            v-if="!readonly"
            size="tiny"
            quaternary
            type="error"
            @click="emit('delete')"
          >
            删除分支
          </n-button>
        </div>
        <div class="branch-columns">
          <div
            v-for="(item, index) in node.conditionNodes || []"
            :key="item.id"
            class="branch-column"
          >
            <div
              class="node-box branch-box"
              :class="{ 'is-default': item.defaultFlow }"
              @click="open(item)"
            >
              <div class="branch-top">
                <span class="branch-order">优先级 {{ index + 1 }}</span>
                <span class="branch-tag">{{ item.defaultFlow ? "默认条件" : "条件" }}</span>
              </div>
              <div class="branch-name">{{ item.name || (item.defaultFlow ? "其他情况" : "条件") }}</div>
              <div class="node-content">
                <span class="node-text">{{ itemDisplay(item) || "点击设置条件" }}</span>
                <n-icon v-if="!readonly" class="edit-hint"><IconArrowRight /></n-icon>
              </div>
              <n-button
                v-if="!readonly && !item.defaultFlow && (node.conditionNodes || []).length > 2"
                class="node-delete"
                size="tiny"
                quaternary
                circle
                type="error"
                @click.stop="removeCondition(index)"
              >
                <template #icon>
                  <n-icon><IconClose /></n-icon>
                </template>
              </n-button>
            </div>
            <NodeHandlerPopover
              v-if="!readonly"
              :node="item"
              @added="nodeItem => emit('edit', nodeItem)"
            />
            <FlowNodeTree
              v-if="item.childNode"
              :node="item.childNode"
              @delete="item.childNode = item.childNode?.childNode"
              @edit="emit('edit', $event)"
            />
          </div>
        </div>
        <NodeHandlerPopover
          v-if="!readonly"
          :node="node"
          @added="nodeItem => emit('edit', nodeItem)"
        />
      </div>
    </template>

    <template v-else>
      <div class="node-wrapper">
        <div class="node-container">
          <div
            class="node-box"
            :class="[`node-${node.type}`]"
            @click="open(node)"
          >
            <div class="node-title-row">
              <span class="node-type-dot" :class="`dot-${node.type}`" />
              <span class="node-title">{{ node.name }}</span>
              <span class="node-type-tag">{{ NODE_TYPE_LABEL[node.type] || node.type }}</span>
              <n-button
                v-if="!readonly && node.type !== 'start' && node.type !== 'end'"
                class="node-delete"
                size="tiny"
                quaternary
                circle
                type="error"
                @click.stop="emit('delete')"
              >
                <template #icon>
                  <n-icon><IconClose /></n-icon>
                </template>
              </n-button>
            </div>
            <div class="node-content">
              <span class="node-text">{{ display || "点击设置" }}</span>
              <n-icon v-if="!readonly && node.type !== 'end'" class="edit-hint">
                <IconArrowRight />
              </n-icon>
            </div>
          </div>
          <NodeHandlerPopover
            v-if="!readonly && node.type !== 'end'"
            :node="node"
            @added="nodeItem => emit('edit', nodeItem)"
          />
        </div>
        <FlowNodeTree
          v-if="node.childNode"
          :node="node.childNode"
          @delete="removeChild"
          @edit="emit('edit', $event)"
        />
      </div>
    </template>
  </div>
</template>

<style scoped>
.flow-node-tree {
  display: flex;
  flex-direction: column;
  align-items: center;
}
.node-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
}
.node-container {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 240px;
}
.node-box {
  position: relative;
  box-sizing: border-box;
  width: 100%;
  padding: 10px 12px;
  cursor: pointer;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.22);
  border-radius: 10px;
  box-shadow: 0 1px 4px rgb(10 30 65 / 10%);
  transition: all 0.15s;
}
.node-box:hover {
  border-color: #2563eb;
  box-shadow: 0 4px 14px rgb(37 99 235 / 16%);
}
.node-start {
  border-left: 4px solid #64748b;
}
.node-approval {
  border-left: 4px solid #f59e0b;
}
.node-cc {
  border-left: 4px solid #3b82f6;
}
.node-delay {
  border-left: 4px solid #ef4444;
}
.node-end {
  border-left: 4px solid #22c55e;
}
.node-title-row {
  display: flex;
  gap: 6px;
  align-items: center;
}
.node-type-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  flex-shrink: 0;
}
.dot-start {
  background: #64748b;
}
.dot-approval {
  background: #f59e0b;
}
.dot-cc {
  background: #3b82f6;
}
.dot-delay {
  background: #ef4444;
}
.dot-end {
  background: #22c55e;
}
.node-title {
  flex: 1;
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.node-type-tag {
  flex-shrink: 0;
  padding: 0 6px;
  font-size: 11px;
  line-height: 18px;
  color: #64748b;
  background: rgba(100, 116, 139, 0.1);
  border-radius: 4px;
}
.node-delete {
  position: absolute;
  top: -10px;
  right: -10px;
  opacity: 0;
  transition: opacity 0.15s;
}
.node-box:hover .node-delete {
  opacity: 1;
}
.node-content {
  display: flex;
  gap: 4px;
  align-items: center;
  justify-content: space-between;
  margin-top: 6px;
  font-size: 12px;
  color: #64748b;
}
.node-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.edit-hint {
  flex-shrink: 0;
  color: #94a3b8;
}
.branch-wrapper {
  display: flex;
  flex-direction: column;
  align-items: center;
}
.branch-header {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 12px;
  margin-bottom: 16px;
  background: var(--n-color, #fff);
  border: 1px dashed #86efac;
  border-radius: 8px;
}
.branch-header-label {
  font-size: 12px;
  font-weight: 600;
  color: #16a34a;
}
.branch-columns {
  display: flex;
  gap: 24px;
  align-items: flex-start;
  justify-content: center;
  padding: 0 16px;
}
.branch-column {
  display: flex;
  flex-direction: column;
  align-items: center;
  width: 220px;
}
.branch-box {
  border-top: 3px solid #22c55e;
}
.branch-box.is-default {
  border-top-color: #94a3b8;
}
.branch-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11px;
  color: #94a3b8;
}
.branch-tag {
  padding: 0 6px;
  line-height: 18px;
  color: #16a34a;
  background: rgba(34, 197, 94, 0.12);
  border-radius: 4px;
}
.branch-box.is-default .branch-tag {
  color: #64748b;
  background: rgba(100, 116, 139, 0.12);
}
.branch-name {
  margin-top: 4px;
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
