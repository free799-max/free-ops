<script setup lang="ts">
import type { ChatToolStep } from "@/composables/useAgentChat";

defineProps<{ tools: ChatToolStep[] }>();
</script>

<template>
  <div v-if="tools.length" class="tool-timeline">
    <div v-for="tool in tools" :key="tool.call_id" class="tool-row">
      <span class="tool-icon" :class="{ error: tool.ok === false }">
        <n-spin v-if="tool.status === 'running'" :size="12" />
        <span v-else>{{ tool.ok === false ? "✕" : "✓" }}</span>
      </span>
      <span class="tool-title">{{ tool.title }}</span>
      <span v-if="tool.summary" class="tool-summary">{{ tool.summary }}</span>
      <details v-if="tool.args_summary" class="tool-args">
        <summary>参数</summary>
        <code>{{ tool.args_summary }}</code>
      </details>
    </div>
  </div>
</template>

<style scoped>
.tool-timeline {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 6px 0;
  padding: 8px 10px;
  background: #f7f8fa;
  border-radius: 8px;
}
.tool-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: #555;
}
.tool-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 14px;
  color: #18a058;
}
.tool-icon.error {
  color: #d03050;
}
.tool-title {
  font-weight: 500;
}
.tool-summary {
  color: #8a8a8a;
}
.tool-args {
  flex-basis: 100%;
  color: #8a8a8a;
}
.tool-args summary {
  cursor: pointer;
  user-select: none;
}
.tool-args code {
  display: block;
  margin-top: 4px;
  padding: 6px 8px;
  background: #eef0f4;
  border-radius: 6px;
  font-size: 11px;
  word-break: break-all;
}
</style>
