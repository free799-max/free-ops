<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import * as echarts from "echarts/core";
import { BarChart, LineChart, PieChart } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  TooltipComponent
} from "echarts/components";
import { CanvasRenderer } from "echarts/renderers";
import { message } from "@/utils/message";
import { getTicketStats, type TicketStatsOverview } from "@/api/ticket";

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  CanvasRenderer
]);

defineOptions({ name: "TicketStats" });

const loading = ref(false);
const stats = ref<TicketStatsOverview | null>(null);

const statusRef = ref<HTMLDivElement>();
const categoryRef = ref<HTMLDivElement>();
const trendRef = ref<HTMLDivElement>();
const handlersRef = ref<HTMLDivElement>();

let charts: echarts.ECharts[] = [];

const PALETTE = [
  "#2080f0",
  "#18a058",
  "#f0a020",
  "#d03050",
  "#8b5cf6",
  "#14b8a6"
];

function renderCharts(data: TicketStatsOverview) {
  const inits: [HTMLDivElement | undefined, echarts.EChartsCoreOption][] = [
    [
      statusRef.value,
      {
        tooltip: { trigger: "item" },
        legend: {
          bottom: 0,
          itemWidth: 12,
          itemHeight: 12,
          textStyle: { fontSize: 11 }
        },
        series: [
          {
            type: "pie",
            radius: ["48%", "70%"],
            center: ["50%", "44%"],
            label: { show: false },
            data: (data.by_status || []).map((s, i) => ({
              name: s.label,
              value: s.count,
              itemStyle: { color: PALETTE[i % PALETTE.length] }
            }))
          }
        ]
      }
    ],
    [
      categoryRef.value,
      {
        tooltip: { trigger: "axis" },
        grid: { left: 12, right: 16, top: 24, bottom: 8, containLabel: true },
        xAxis: {
          type: "category",
          data: (data.by_category || []).map(c => c.name),
          axisLabel: { fontSize: 11 }
        },
        yAxis: { type: "value", minInterval: 1 },
        series: [
          {
            type: "bar",
            barMaxWidth: 36,
            itemStyle: { color: "#2080f0", borderRadius: [4, 4, 0, 0] },
            data: (data.by_category || []).map(c => c.count)
          }
        ]
      }
    ],
    [
      trendRef.value,
      {
        tooltip: { trigger: "axis" },
        legend: {
          top: 0,
          itemWidth: 12,
          itemHeight: 12,
          textStyle: { fontSize: 11 }
        },
        grid: { left: 12, right: 16, top: 32, bottom: 8, containLabel: true },
        xAxis: {
          type: "category",
          boundaryGap: false,
          data: (data.trend || []).map(t => t.date.slice(5)),
          axisLabel: { fontSize: 10 }
        },
        yAxis: { type: "value", minInterval: 1 },
        series: [
          {
            name: "创建",
            type: "line",
            smooth: true,
            showSymbol: false,
            areaStyle: { opacity: 0.12 },
            itemStyle: { color: "#2080f0" },
            data: (data.trend || []).map(t => t.created)
          },
          {
            name: "完成",
            type: "line",
            smooth: true,
            showSymbol: false,
            areaStyle: { opacity: 0.12 },
            itemStyle: { color: "#18a058" },
            data: (data.trend || []).map(t => t.completed)
          }
        ]
      }
    ],
    [
      handlersRef.value,
      {
        tooltip: { trigger: "axis" },
        grid: { left: 12, right: 24, top: 16, bottom: 8, containLabel: true },
        xAxis: { type: "value", minInterval: 1 },
        yAxis: {
          type: "category",
          inverse: true,
          data: (data.top_handlers || []).slice(0, 10).map(t => t.name),
          axisLabel: { fontSize: 11 }
        },
        series: [
          {
            type: "bar",
            barMaxWidth: 16,
            itemStyle: { color: "#8b5cf6", borderRadius: [0, 4, 4, 0] },
            label: { show: true, position: "right", fontSize: 11 },
            data: (data.top_handlers || []).slice(0, 10).map(t => t.count)
          }
        ]
      }
    ]
  ];
  for (const [el, option] of inits) {
    if (!el) continue;
    const chart = echarts.init(el);
    chart.setOption(option);
    charts.push(chart);
  }
}

function resizeAll() {
  charts.forEach(c => c.resize());
}

async function load() {
  loading.value = true;
  try {
    const r = await getTicketStats();
    stats.value = r.data;
    charts.forEach(c => c.dispose());
    charts = [];
    setTimeout(() => stats.value && renderCharts(stats.value), 0);
  } catch {
    message("加载统计数据失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  load();
  window.addEventListener("resize", resizeAll);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", resizeAll);
  charts.forEach(c => c.dispose());
  charts = [];
});
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>工单统计</h2>
      <n-button size="small" quaternary :loading="loading" @click="load">
        刷新
      </n-button>
    </div>

    <n-spin :show="loading">
      <template v-if="stats">
        <div class="metric-cards">
          <div class="metric-card">
            <div class="metric-value">{{ stats.total }}</div>
            <div class="metric-label">工单总数</div>
          </div>
          <div class="metric-card">
            <div class="metric-value text-info">{{ stats.running }}</div>
            <div class="metric-label">审批中</div>
          </div>
          <div class="metric-card">
            <div class="metric-value text-warning">
              {{ stats.today_created }}
            </div>
            <div class="metric-label">今日新增</div>
          </div>
          <div class="metric-card">
            <div class="metric-value text-success">
              {{ stats.avg_hours ?? "-" }}<span class="metric-unit">h</span>
            </div>
            <div class="metric-label">平均处理耗时</div>
          </div>
        </div>

        <div class="chart-grid">
          <div class="chart-card">
            <div class="chart-title">状态分布</div>
            <div ref="statusRef" class="chart" />
          </div>
          <div class="chart-card">
            <div class="chart-title">分类工单量</div>
            <div ref="categoryRef" class="chart" />
          </div>
          <div class="chart-card chart-wide">
            <div class="chart-title">近 30 天创建 / 完成趋势</div>
            <div ref="trendRef" class="chart" />
          </div>
          <div class="chart-card">
            <div class="chart-title">处理量 Top 10</div>
            <div ref="handlersRef" class="chart" />
          </div>
        </div>
      </template>
    </n-spin>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.page-header h2 {
  margin: 0;
}

.metric-cards {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 14px;
  margin-bottom: 14px;
}

.metric-card {
  padding: 18px 20px;
  background: var(--bg-card, #fff);
  border-radius: var(--radius, 8px);
  box-shadow: var(--shadow-sm);
}

.metric-value {
  font-size: 28px;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.2;
}

.metric-unit {
  margin-left: 2px;
  font-size: 13px;
  font-weight: 400;
  color: var(--text-muted, #909399);
}

.text-info {
  color: #2080f0;
}

.text-warning {
  color: #f0a020;
}

.text-success {
  color: #18a058;
}

.metric-label {
  margin-top: 4px;
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.chart-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 14px;
}

.chart-card {
  padding: 16px 18px;
  background: var(--bg-card, #fff);
  border-radius: var(--radius, 8px);
  box-shadow: var(--shadow-sm);
}

.chart-title {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
}

.chart {
  width: 100%;
  height: 260px;
}

@media (width <= 900px) {
  .chart-grid {
    grid-template-columns: 1fr;
  }
}
</style>
