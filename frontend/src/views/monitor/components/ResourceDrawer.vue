<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  monitorResources,
  type MonitorResource,
  type ResourceMetrics
} from "@/api/monitor";
import { message } from "@/utils/message";
import {
  formatMetric,
  formatTime,
  KIND_LABELS,
  STATUS_LABELS,
  STATUS_TAG_TYPE,
  labelsText
} from "../helpers";
import MonitorChart from "./MonitorChart.vue";

const props = defineProps<{
  show: boolean;
  resource: MonitorResource | null;
}>();

const emit = defineEmits<{ "update:show": [boolean] }>();

const DETAIL_LABELS: Record<string, string> = {
  cpu: "CPU",
  memory: "内存",
  disk: "磁盘",
  net: "网络",
  load: "负载",
  conn: "连接数",
  clients: "连接数",
  qps: "QPS",
  slow: "慢查询",
  buffer: "Buffer Pool",
  mem: "内存",
  hit: "命中率",
  active: "活跃连接",
  requests: "请求",
  "5xx": "5xx 比例",
  lag: "消费积压",
  partitions: "分区",
  produce: "写入",
  ready: "待消费",
  consumers: "消费者",
  publish: "投递",
  status: "集群状态",
  docs: "文档数",
  search: "查询",
  heap: "堆内存",
  nodes: "节点",
  pods: "Pod",
  restarts: "重启",
  errors: "错误率",
  p99: "P99",
  probe: "探活",
  tps: "TPS",
  locks: "锁",
  ops: "操作"
};

const range = ref("1h");
const loading = ref(false);
const metrics = ref<ResourceMetrics>({ charts: [], errors: [] });

async function load() {
  if (!props.resource) return;
  loading.value = true;
  try {
    const res = await monitorResources.metrics(props.resource.id, {
      range: range.value
    });
    metrics.value = res.data || { charts: [], errors: [] };
  } catch (e: any) {
    message(e?.message || "加载指标失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.show,
  show => {
    if (show) load();
  }
);

watch(range, () => {
  if (props.show) load();
});

const detailItems = computed(() =>
  Object.entries(props.resource?.last_detail || {})
    .filter(([, value]) => typeof value === "number")
    .map(([key, value]) => ({
      key,
      label: DETAIL_LABELS[key] || key,
      value: formatMetric(value as number, "")
    }))
);

const errorText = computed(() => (metrics.value.errors || []).join("；"));
</script>

<template>
  <n-drawer
    :show="show"
    :width="720"
    @update:show="value => emit('update:show', value)"
  >
    <n-drawer-content :title="resource?.name || '监控详情'" closable>
      <template v-if="resource">
        <div class="detail-head">
          <n-tag size="small" :bordered="false">
            {{ KIND_LABELS[resource.kind] || resource.kind }}
          </n-tag>
          <n-tag
            size="small"
            :bordered="false"
            :type="STATUS_TAG_TYPE[resource.last_status]"
          >
            {{ STATUS_LABELS[resource.last_status] }}
          </n-tag>
          <span v-if="resource.group" class="detail-meta">
            {{ resource.group }}
          </span>
          <span class="detail-meta">
            最近采样 {{ formatTime(resource.last_checked_at) }}
          </span>
          <div class="detail-spacer" />
          <n-select
            v-model:value="range"
            size="small"
            style="width: 120px"
            :options="[
              { label: '最近 1 小时', value: '1h' },
              { label: '最近 6 小时', value: '6h' },
              { label: '最近 24 小时', value: '24h' },
              { label: '最近 7 天', value: '7d' }
            ]"
          />
        </div>

        <div class="detail-block">
          <div class="block-title">实例标签</div>
          <div class="detail-tags">
            <n-tag
              v-for="(value, key) in resource.labels"
              :key="key"
              size="small"
              :bordered="false"
              type="default"
            >
              {{ key }}={{ value }}
            </n-tag>
            <span v-if="!labelsText(resource.labels)" class="detail-meta">
              未设置标签
            </span>
          </div>
        </div>

        <div v-if="detailItems.length" class="detail-block">
          <div class="block-title">当前指标</div>
          <div class="detail-grid">
            <div
              v-for="item in detailItems"
              :key="item.key"
              class="detail-metric"
            >
              <span class="detail-metric-label">{{ item.label }}</span>
              <span class="detail-metric-value">{{ item.value }}</span>
            </div>
          </div>
        </div>

        <n-spin :show="loading">
          <div v-if="metrics.charts.length" class="chart-grid">
            <div v-for="chart in metrics.charts" :key="chart.key" class="panel">
              <div class="chart-title">
                {{ chart.title }}
                <span v-if="chart.unit" class="chart-unit">{{
                  chart.unit
                }}</span>
              </div>
              <MonitorChart :chart="chart" :height="200" />
            </div>
          </div>
          <n-empty
            v-else-if="!loading"
            description="暂无指标数据，请确认导出器与标签匹配"
            class="drawer-empty"
          />
        </n-spin>

        <n-alert
          v-if="errorText"
          type="warning"
          :bordered="false"
          class="drawer-alert"
        >
          {{ errorText }}
        </n-alert>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.detail-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding-bottom: 12px;
  border-bottom: 1px solid #f0f0f3;
}
.detail-spacer {
  flex: 1;
}
.detail-meta {
  font-size: 12px;
  color: #8a8a8a;
}
.detail-block {
  margin-top: 14px;
}
.block-title {
  font-size: 12px;
  color: #8a8a8a;
  margin-bottom: 8px;
}
.detail-tags {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.detail-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 10px;
}
.detail-metric {
  padding: 10px 12px;
  background: #f8f9fb;
  border-radius: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.detail-metric-label {
  font-size: 12px;
  color: #8a8a8a;
}
.detail-metric-value {
  font-size: 17px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.chart-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 14px;
}
.panel {
  background: #fff;
  border: 1px solid #f0f0f3;
  border-radius: 10px;
  padding: 10px 12px 4px;
}
.chart-title {
  font-size: 13px;
  font-weight: 500;
  margin-bottom: 4px;
}
.chart-unit {
  font-size: 11px;
  color: #a0a0a0;
  font-weight: 400;
}
.drawer-empty {
  margin: 32px 0;
}
.drawer-alert {
  margin-top: 14px;
}
</style>
