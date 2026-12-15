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
  formatMetric,
  formatTime,
  KIND_LABELS,
  STATUS_LABELS,
  STATUS_TAG_TYPE
} from "../helpers";
import MetricCard from "../components/MetricCard.vue";
import MonitorChart from "../components/MonitorChart.vue";
import TimeRangeBar from "../components/TimeRangeBar.vue";
import ResourceDrawer from "../components/ResourceDrawer.vue";
import ImportDialog from "../components/ImportDialog.vue";

defineOptions({ name: "MonitorInfra" });

const range = ref("1h");
const auto = ref(false);
const loading = ref(false);
const refreshing = ref(false);
const overview = ref<MonitorOverview | null>(null);
const resources = ref<MonitorResource[]>([]);
const keyword = ref("");
const datasources = ref<MonitorDatasource[]>([]);
const drawerShow = ref(false);
const current = ref<MonitorResource | null>(null);
const importShow = ref(false);
let timer: number | null = null;

async function load(silent = false) {
  if (!silent) loading.value = true;
  try {
    const [ov, list] = await Promise.all([
      getMonitorOverview({ scope: "infra", range: range.value }).catch(
        () => null
      ),
      monitorResources.list({
        scope: "infra",
        page_size: 200,
        search: keyword.value.trim() || undefined
      })
    ]);
    overview.value = ov?.data || null;
    resources.value = list.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载基础监控失败", { type: "error" });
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
    const res = await monitorResources.refresh({ scope: "infra" });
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

const columns = computed<DataTableColumns<MonitorResource>>(() => [
  {
    title: "主机",
    key: "name",
    minWidth: 160,
    render: row =>
      h("div", { class: "host-cell" }, [
        h("span", { class: "host-name" }, row.name),
        row.group ? h("span", { class: "host-group" }, row.group) : null
      ])
  },
  {
    title: "类型",
    key: "kind",
    width: 90,
    render: row => KIND_LABELS[row.kind] || row.kind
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
    title: "CPU",
    key: "cpu",
    width: 90,
    render: row => formatMetric(row.last_detail?.cpu, "%")
  },
  {
    title: "内存",
    key: "memory",
    width: 90,
    render: row => formatMetric(row.last_detail?.memory, "%")
  },
  {
    title: "磁盘",
    key: "disk",
    width: 90,
    render: row => formatMetric(row.last_detail?.disk, "%")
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

watch(range, () => load());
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
        <h2 class="mon-title">基础监控</h2>
        <div class="mon-sub">
          主机在线状态、CPU / 内存 / 磁盘趋势（node_exporter）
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
          <span v-if="chart.description" class="mon-panel-sub">
            {{ chart.description }}
          </span>
        </div>
        <MonitorChart :chart="chart" :height="220" />
      </div>
    </div>

    <div class="mon-panel">
      <div class="mon-panel-head">
        <span class="mon-panel-title">
          主机列表
          <span class="mon-panel-sub">{{ resources.length }} 台</span>
        </span>
        <n-input
          v-model:value="keyword"
          size="small"
          clearable
          placeholder="搜索主机"
          style="width: 200px"
          @keyup.enter="load()"
          @clear="load()"
        />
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
            暂无监控对象，可点击右上角「发现并导入」自动发现主机
          </div>
        </template>
      </n-data-table>
    </div>

    <ResourceDrawer v-model:show="drawerShow" :resource="current" />
    <ImportDialog
      v-model:show="importShow"
      scope="infra"
      :datasources="datasources"
      @saved="load()"
    />
  </div>
</template>

<style scoped src="../monitor.css"></style>

<style scoped>
:deep(.host-cell) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
:deep(.host-name) {
  font-weight: 500;
}
:deep(.host-group) {
  font-size: 12px;
  color: #8a8a8a;
}
:deep(.row-link) {
  color: #2080f0;
  cursor: pointer;
  font-size: 12px;
}
</style>
