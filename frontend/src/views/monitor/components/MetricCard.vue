<script setup lang="ts">
import { computed } from "vue";
import type { OverviewCard } from "@/api/monitor";
import { formatMetric } from "../helpers";

const props = defineProps<{ card: OverviewCard }>();

const color = computed(() => {
  if (props.card.status === "down") return "#d03050";
  if (props.card.status === "up") return "#18a058";
  return "#1f1f1f";
});

const display = computed(() => {
  const { value, unit } = props.card;
  if (value === null || value === undefined) return "-";
  return formatMetric(value, unit);
});
</script>

<template>
  <div class="metric-card">
    <div class="metric-label">{{ card.label }}</div>
    <div class="metric-value" :style="{ color }">{{ display }}</div>
  </div>
</template>

<style scoped>
.metric-card {
  padding: 14px 16px;
  background: #fff;
  border: 1px solid #e9ecf2;
  border-radius: 10px;
  min-width: 0;
}
.metric-label {
  font-size: 12px;
  color: #8a8a8a;
  margin-bottom: 6px;
  white-space: nowrap;
}
.metric-value {
  font-size: 22px;
  font-weight: 600;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
