<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { NTag, type DataTableColumns } from "naive-ui";
import {
  getMonitorOverview,
  monitorDatasources,
  monitorResources,
  type MonitorDatasource,
  type MonitorOverview,
  type MonitorResource
} from "@/api/monitor";
import { message } from "@/utils/message";
import {
  detailLabel,
  formatMetric,
  formatTime,
  KIND_LABELS,
  MIDDLEWARE_KINDS,
  STATUS_LABELS,
  STATUS_TAG_TYPE
} from "../helpers";
import MetricCard from "../components/MetricCard.vue";
import MonitorChart from "../components/MonitorChart.vue";
import TimeRangeBar from "../components/TimeRangeBar.vue";
import ResourceDrawer from "../components/ResourceDrawer.vue";
import ImportDialog from "../components/ImportDialog.vue";

defineOptions({ name: "MonitorMiddleware" });

const range = ref("1h");
const auto = ref(false);
const loading = ref(false);
const refreshing = ref(false);
const overview = ref<MonitorOverview | null>(null);
const resources = ref<MonitorResource[]>([]);
const keyword = ref("");
const kind = ref<string | null>(null);
const datasources = ref<MonitorDatasource[]>([]);
const drawerShow = ref(false);
const current = ref<MonitorResource | null>(null);
const importShow = ref(false);
let timer: number | null = null;

const kindOptions = MIDDLEWARE_KINDS.map(value => ({
  label: KIND_LABELS[value],
  value
}));

async function load(silent = false) {
  if (!silent) loading.value = true;
  try {
    const [ov, list] = await Promise.all([
      getMonitorOverview({ scope: "middleware", range: range.value }).catch(
        () => null
      ),
      monitorResources.list({
        scope: "middleware",
        page_size: 200,
        kind: kind.value || undefined,
        search: keyword.value.trim() || undefined
      })
    ]);
    overview.value = ov?.data || null;
    resources.value = list.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载中间件监控失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadDatasources() {
  try {
    const res = await monitorDatasources.list({ page_size: 50 });
    datasources.value = res.data?.list || [];
  } catch {
    datasources.value = [];
  }
}

async function refreshStatus() {
  refreshing.value = true;
  try {
    const res = await monitorResources.refresh({ scope: "middleware" });
    message(`已刷新 ${res.data.refreshed} 个监控对象`, { type: "success" });
    await load();
  } catch (e: any) {
    message(e?.message || "刷新失败", { type: "error" });
  } finally {
    refreshing.value = false;
  }
}

function openResource(row: MonitorResource) {
  current.value = row;
  drawerShow.value = true;
}

function metricsText(row: MonitorResource) {
  const entries = Object.entries(row.last_detail || {}).filter(
    ([, value]) => typeof value === "number"
  );
  if (!entries.length) return "-";
  return entries
    .slice(0, 3)
    .map(
      ([key, value]) =>
        `${detailLabel(key)} ${formatMetric(value as number, "")}`
    )
    .join(" · ");
}

const columns = computed<DataTableColumns<MonitorResource>>(() => [
  {
    title: "实例",
    key: "name",
    minWidth: 170,
    render: row =>
      h("div", { class: "inst-cell" }, [
        h("span", { class: "inst-name" }, row.name),
        row.group ? h("span", { class: "inst-group" }, row.group) : null
      ])
  },
  {
    title: "类型",
    key: "kind",
    width: 110,
    render: row =>
      h(
        NTag,
        { size: "small", bordered: false, type: "default" },
        { default: () => KIND_LABELS[row.kind] || row.kind }
      )
  },
  {
    title: "状态",
    key: "last_status",
    width: 90,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: STATUS_TAG_TYPE[row.last_status]
        },
        { default: () => STATUS_LABELS[row.last_status] }
      )
  },
  {
    title: "当前指标",
    key: "metrics",
    minWidth: 240,
    render: row => metricsText(row)
  },
  {
    title: "最近采样",
    key: "last_checked_at",
    width: 160,
    render: row => formatTime(row.last_checked_at)
  },
  {
    title: "",
    key: "actions",
    width: 70,
    render: row =>
      h(
        "a",
        {
          class: "row-link",
          onClick: (event: MouseEvent) => {
            event.stopPropagation();
            openResource(row);
          }
        },
        "详情"
      )
  }
]);

const chartList = computed(() => overview.value?.charts || []);
const cards = computed(() => overview.value?.cards || []);
const errors = computed(() => overview.value?.errors || []);
const hasDatasource = computed(() => !!overview.value?.datasource);

watch([range, kind], () => load());
watch(auto, value => {
  if (timer) {
    window.clearInterval(timer);
    timer = null;
  }
  if (value) {
    timer = window.setInterval(() => load(true), 30000);
  }
});

onMounted(() => {
  load();
  loadDatasources();
});

onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer);
});
</script>

<template>
  <div class="page mon-page">
    <div class="mon-header">
      <div>
        <h2 class="mon-title">中间件监控</h2>
        <div class="mon-sub">
          MySQL / Redis / Nginx / Kafka 等实例健康与关键指标
        </div>
      </div>
      <TimeRangeBar
        v-model:range="range"
        v-model:auto="auto"
        :loading="loading"
        @refresh="load()"
      >
        <template #extra>
          <n-button size="small" :loading="refreshing" @click="refreshStatus">
            刷新状态
          </n-button>
          <n-button size="small" type="primary" @click="importShow = true">
            发现并导入
          </n-button>
        </template>
      </TimeRangeBar>
    </div>

    <n-alert v-if="!hasDatasource && !loading" type="info" :bordered="false">
      还没有可用的 Prometheus 数据源，请先到「监控 → 数据源」添加。
    </n-alert>
    <n-alert
      v-else-if="errors.length"
      type="warning"
      :bordered="false"
      class="mon-error-bar"
    >
      {{ errors.join("；") }}
    </n-alert>

    <div class="mon-kpi-grid">
      <MetricCard v-for="card in cards" :key="card.key" :card="card" />
    </div>

    <div v-if="chartList.length" class="mon-chart-grid">
      <div v-for="chart in chartList" :key="chart.key" class="mon-panel">
        <div class="mon-panel-head">
          <span class="mon-panel-title">
            {{ chart.title }}
            <span v-if="chart.unit" class="mon-panel-sub">{{
              chart.unit
            }}</span>
          </span>
        </div>
        <MonitorChart :chart="chart" :height="220" />
      </div>
    </div>

    <div class="mon-panel">
      <div class="mon-panel-head">
        <span class="mon-panel-title">
          实例列表
          <span class="mon-panel-sub">{{ resources.length }} 个</span>
        </span>
        <div class="mon-inline">
          <n-select
            v-model:value="kind"
            size="small"
            clearable
            placeholder="全部类型"
            style="width: 150px"
            :options="kindOptions"
          />
          <n-input
            v-model:value="keyword"
            size="small"
            clearable
            placeholder="搜索实例"
            style="width: 180px"
            @keyup.enter="load()"
            @clear="load()"
          />
        </div>
      </div>
      <n-data-table
        size="small"
        :columns="columns"
        :data="resources"
        :bordered="false"
        :row-props="
          row => ({
            style: 'cursor: pointer',
            onClick: () => openResource(row)
          })
        "
        :pagination="{ pageSize: 20 }"
      >
        <template #empty>
          <div class="table-empty">
            暂无监控对象，可点击「发现并导入」自动发现中间件实例
          </div>
        </template>
      </n-data-table>
    </div>

    <ResourceDrawer v-model:show="drawerShow" :resource="current" />
    <ImportDialog
      v-model:show="importShow"
      scope="middleware"
      :datasources="datasources"
      @saved="load()"
    />
  </div>
</template>

<style scoped src="../monitor.css"></style>

<style scoped>
:deep(.inst-cell) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
:deep(.inst-name) {
  font-weight: 500;
}
:deep(.inst-group) {
  font-size: 12px;
  color: #8a8a8a;
}
:deep(.row-link) {
  color: #2080f0;
  cursor: pointer;
  font-size: 12px;
}
</style>
