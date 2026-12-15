<script setup lang="ts">
import type { AssistantConfirmPayload } from "@/api/assistant";

const props = defineProps<{
  confirm: AssistantConfirmPayload & { status?: string };
  busy?: boolean;
}>();

const emit = defineEmits<{
  confirm: [actionId: string];
  cancel: [actionId: string];
}>();

function onConfirm() {
  if (props.confirm.status === "pending" || !props.confirm.status) {
    emit("confirm", props.confirm.action_id);
  }
}

function onCancel() {
  if (props.confirm.status === "pending" || !props.confirm.status) {
    emit("cancel", props.confirm.action_id);
  }
}
</script>

<template>
  <div class="confirm-card">
    <div class="confirm-head">
      <span class="confirm-title">{{ confirm.title }}</span>
      <n-tag
        v-if="confirm.status === 'confirm'"
        size="tiny"
        type="success"
        :bordered="false"
      >
        已确认
      </n-tag>
      <n-tag
        v-else-if="confirm.status === 'cancel'"
        size="tiny"
        :bordered="false"
      >
        已取消
      </n-tag>
      <n-tag v-else size="tiny" type="warning" :bordered="false">
        待确认
      </n-tag>
    </div>
    <div class="confirm-details">
      <div v-for="row in confirm.details" :key="row.label" class="confirm-row">
        <span class="label">{{ row.label }}</span>
        <span class="value">{{ row.value }}</span>
      </div>
    </div>
    <n-alert
      v-for="warning in confirm.warnings"
      :key="warning"
      type="warning"
      :bordered="false"
      class="confirm-warning"
    >
      {{ warning }}
    </n-alert>
    <div
      v-if="!confirm.status || confirm.status === 'pending'"
      class="confirm-actions"
    >
      <n-button size="small" :disabled="busy" @click="onCancel">取消</n-button>
      <n-button
        size="small"
        type="primary"
        :disabled="busy"
        :loading="busy"
        @click="onConfirm"
      >
        确认执行
      </n-button>
    </div>
  </div>
</template>

<style scoped>
.confirm-card {
  margin-top: 8px;
  padding: 12px;
  background: #fbfbfe;
  border: 1px solid #e6e6f2;
  border-radius: 10px;
}
.confirm-head {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}
.confirm-title {
  font-size: 13px;
  font-weight: 600;
  color: #333;
}
.confirm-details {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.confirm-row {
  display: flex;
  gap: 12px;
  font-size: 12px;
}
.confirm-row .label {
  flex: 0 0 64px;
  color: #8a8a8a;
}
.confirm-row .value {
  color: #333;
  word-break: break-all;
}
.confirm-warning {
  margin-top: 8px;
}
.confirm-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 10px;
}
</style>
