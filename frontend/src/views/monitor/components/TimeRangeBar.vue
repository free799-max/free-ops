<script setup lang="ts">
import { RANGE_OPTIONS } from "../helpers";

defineProps<{
  range: string;
  auto?: boolean;
  loading?: boolean;
}>();

const emit = defineEmits<{
  "update:range": [string];
  "update:auto": [boolean];
  refresh: [];
}>();
</script>

<template>
  <div class="range-bar">
    <n-select
      :value="range"
      :options="RANGE_OPTIONS"
      size="small"
      style="width: 132px"
      @update:value="value => emit('update:range', value)"
    />
    <span class="auto-label">自动刷新</span>
    <n-switch
      :value="auto"
      size="small"
      @update:value="value => emit('update:auto', value)"
    />
    <n-button size="small" :loading="loading" @click="emit('refresh')">
      刷新
    </n-button>
    <slot name="extra" />
  </div>
</template>

<style scoped>
.range-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.auto-label {
  font-size: 12px;
  color: #8a8a8a;
}
</style>
