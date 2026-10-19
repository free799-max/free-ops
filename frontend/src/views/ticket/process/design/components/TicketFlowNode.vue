<script setup lang="ts">
import { computed } from "vue";
import { Handle, Position } from "@vue-flow/core";
import type { NodeProps } from "@vue-flow/core";
import { IconifyIconOnline } from "@/components/ReIcon";

defineOptions({ name: "TicketFlowNode" });

const props = defineProps<NodeProps>();

const nodeType = computed(() => (props.data?.nodeType as string) || "approval");
const label = computed(
  () =>
    (props.data?.label as string) ||
    { start: "发起", approval: "审批", cc: "抄送", end: "结束" }[
      nodeType.value
    ] ||
    "节点"
);

const assigneeCount = computed(() => {
  const list = props.data?.assignees;
  return Array.isArray(list) ? list.length : 0;
});
</script>

<template>
  <!-- 发起：绿色胶囊 -->
  <div v-if="nodeType === 'start'" class="tf-node tf-pill tf-start">
    <IconifyIconOnline icon="ri:play-line" width="14" />
    <span>{{ label }}</span>
    <Handle type="source" :position="Position.Bottom" />
  </div>

  <!-- 结束：红色胶囊 -->
  <div v-else-if="nodeType === 'end'" class="tf-node tf-pill tf-end">
    <Handle type="target" :position="Position.Top" />
    <IconifyIconOnline icon="ri:stop-line" width="14" />
    <span>{{ label }}</span>
  </div>

  <!-- 审批：卡片 -->
  <div v-else-if="nodeType === 'approval'" class="tf-node tf-card tf-approval">
    <Handle type="target" :position="Position.Top" />
    <div class="tf-card-title">
      <IconifyIconOnline icon="ri:checkbox-circle-line" width="14" />
      <span>{{ label }}</span>
    </div>
    <div class="tf-card-sub">
      审批人 {{ assigneeCount ? `${assigneeCount} 人/个` : "未配置" }}
    </div>
    <Handle type="source" :position="Position.Bottom" />
  </div>

  <!-- 抄送：蓝色卡片 -->
  <div v-else class="tf-node tf-card tf-cc">
    <Handle type="target" :position="Position.Top" />
    <div class="tf-card-title">
      <IconifyIconOnline icon="ri:mail-send-line" width="14" />
      <span>{{ label }}</span>
    </div>
    <div class="tf-card-sub">
      抄送 {{ assigneeCount ? `${assigneeCount} 人/个` : "未配置" }}
    </div>
    <Handle type="source" :position="Position.Bottom" />
  </div>
</template>

<style scoped>
.tf-node {
  font-size: 12px;
  box-shadow: 0 1px 4px rgb(15 23 42 / 10%);
}

.tf-pill {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 6px 18px;
  font-weight: 600;
  color: #fff;
  border-radius: 999px;
}

.tf-start {
  background: #18a058;
}

.tf-end {
  background: #d03050;
}

.tf-card {
  min-width: 140px;
  padding: 8px 12px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.tf-approval {
  border-left: 3px solid #f0a020;
}

.tf-cc {
  border-left: 3px solid #2080f0;
}

.tf-card-title {
  display: flex;
  gap: 6px;
  align-items: center;
  font-weight: 600;
  color: #1e293b;
}

.tf-card-sub {
  margin-top: 3px;
  font-size: 11px;
  color: #94a3b8;
}
</style>
