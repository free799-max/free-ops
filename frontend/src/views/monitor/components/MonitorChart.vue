<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import * as echarts from "echarts/core";
import { BarChart, LineChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import type { OverviewChart } from "@/api/monitor";
import { formatMetric, PALETTE } from "../helpers";

echarts.use([
  LineChart,
  BarChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer
]);

const props = withDefaults(
  defineProps<{ chart: OverviewChart; height?: number }>(),
  { height: 240 }
);

const el = ref<HTMLDivElement>();
let instance: echarts.ECharts | null = null;
let observer: ResizeObserver | null = null;

function buildOption() {
  const isBar = props.chart.kind === "bar";
  const unit = props.chart.unit;
  return {
    color: PALETTE,
    animationDuration: 300,
    grid: { left: 8, right: 12, top: 30, bottom: 8, containLabel: true },
    legend:
      props.chart.series.length > 1
        ? {
            top: 0,
            right: 0,
            type: "scroll",
            itemWidth: 10,
            itemHeight: 10,
            textStyle: { fontSize: 11, color: "#666" }
          }
        : { show: false },
    tooltip: {
      trigger: "axis",
      valueFormatter: (value: number) => formatMetric(value, unit)
    },
    xAxis: {
      type: "time",
      axisLine: { lineStyle: { color: "#e0e0e6" } },
      axisTick: { show: false },
      axisLabel: { color: "#8a8a8a", fontSize: 11, hideOverlap: true }
    },
    yAxis: {
      type: "value",
      splitLine: { lineStyle: { color: "#f0f0f3" } },
      axisLabel: {
        color: "#8a8a8a",
        fontSize: 11,
        formatter: (value: number) => formatMetric(value, unit)
      }
    },
    series: props.chart.series.map(item => ({
      name: item.name,
      type: isBar ? "bar" : "line",
      showSymbol: false,
      smooth: !isBar,
      barMaxWidth: 18,
      lineStyle: { width: 2 },
      areaStyle: isBar ? undefined : { opacity: 0.08 },
      emphasis: { focus: "series" },
      data: item.points
    }))
  };
}

function render() {
  if (!el.value || !props.chart?.series?.length) return;
  if (!instance) instance = echarts.init(el.value);
  instance.setOption(buildOption(), true);
}

onMounted(async () => {
  await nextTick();
  render();
  observer = new ResizeObserver(() => instance?.resize());
  if (el.value) observer.observe(el.value);
});

onBeforeUnmount(() => {
  observer?.disconnect();
  instance?.dispose();
  instance = null;
});

watch(
  () => props.chart,
  () => render(),
  { deep: true }
);

watch(
  () => props.height,
  () => instance?.resize()
);
</script>

<template>
  <div ref="el" class="monitor-chart" :style="{ height: `${height}px` }" />
</template>

<style scoped>
.monitor-chart {
  width: 100%;
}
</style>
