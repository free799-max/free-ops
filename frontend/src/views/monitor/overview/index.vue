<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  getMonitorOverview,
  monitorAlerts,
  type MonitorAlert,
  type MonitorOverview,
  type MonitorScope
} from "@/api/monitor";
import {
  ALERT_STATUS_LABELS,
  formatShortTime,
  SCOPE_LABELS,
  SEVERITY_COLORS,
  SEVERITY_LABELS
} from "../helpers";
import MetricCard from "../components/MetricCard.vue";
import AlertDrawer from "../components/AlertDrawer.vue";

defineOptions({ name: "MonitorOverview" });

const router = useRouter();
const loading = ref(false);
const overviews = ref<Partial<Record<MonitorScope, MonitorOverview>>>({});
const activeAlerts = ref<MonitorAlert[]>([]);
const drawerShow = ref(false);
const drawerAlertId = ref<number | null>(null);

const SCOPES: MonitorScope[] = ["infra", "middleware", "log", "application"];

const ROUTES: Record<MonitorScope, string> = {
  infra: "/monitor/infra",
  middleware: "/monitor/middleware",
  log: "/monitor/logs",
  application: "/monitor/apps"
};

async function loadScope(scope: MonitorScope) {
  try {
    const res = await getMonitorOverview({
      scope,
      range: "1h",
      charts: 0
    });
    return res.data;
  } catch {
    return undefined;
  }
}

async function load() {
  loading.value = true;
  try {
    const [infra, middleware, log, application, alerts] = await Promise.all([
      loadScope("infra"),
      loadScope("middleware"),
      loadScope("log"),
      loadScope("application"),
      monitorAlerts
        .list({ active: 1, page_size: 8, ordering: "-started_at" })
        .catch(() => null)
    ]);
    overviews.value = { infra, middleware, log, application };
    activeAlerts.value = alerts?.data?.list || [];
  } finally {
    loading.value = false;
  }
}

function openAlert(id: number) {
  drawerAlertId.value = id;
  drawerShow.value = true;
}

const datasources = computed(() => {
  const seen = new Map<number, NonNullable<MonitorOverview["datasource"]>>();
  SCOPES.forEach(scope => {
    const health = overviews.value[scope]?.datasource;
    if (health) seen.set(health.id, health);
  });
  return Array.from(seen.values());
});

const hasDatasource = computed(() => datasources.value.length > 0);

onMounted(load);
</script>

<template>
  <div class="page mon-page">
    <div class="mon-header">
      <div>
        <h2 class="mon-title">监控总览</h2>
        <div class="mon-sub">四类监控概览、数据源健康与活跃告警</div>
      </div>
      <div class="mon-toolbar">
        <n-button size="small" :loading="loading" @click="load">刷新</n-button>
      </div>
    </div>

    <n-alert
      v-if="!hasDatasource && !loading"
      type="info"
      :bordered="false"
      class="mon-error-bar"
    >
      还没有可用的监控数据源，请先到「监控 → 数据源」添加 Prometheus / Loki。
      <n-button
        text
        type="primary"
        size="small"
        @click="router.push('/monitor/datasources')"
      >
        去配置
      </n-button>
    </n-alert>

    <div class="category-grid">
      <div v-for="scope in SCOPES" :key="scope" class="mon-panel">
        <div class="mon-panel-head">
          <span class="mon-panel-title">{{ SCOPE_LABELS[scope] }}</span>
          <span class="mon-link" @click="router.push(ROUTES[scope])">
            进入 →
          </span>
        </div>
        <div class="category-metrics">
          <MetricCard
            v-for="card in (overviews[scope]?.cards || []).slice(0, 4)"
            :key="card.key"
            :card="card"
          />
        </div>
        <div class="mon-muted category-foot">
          <template v-if="overviews[scope]?.datasource">
            {{ overviews[scope]?.datasource?.name }} ·
            {{ overviews[scope]?.datasource?.ok ? "可用" : "不可用" }}
          </template>
          <template v-else>未配置数据源</template>
        </div>
      </div>
    </div>

    <div class="mon-panel">
      <div class="mon-panel-head">
        <span class="mon-panel-title">
          活跃告警
          <span class="mon-panel-sub">{{ activeAlerts.length }} 条</span>
        </span>
        <span class="mon-link" @click="router.push('/monitor/alerts')">
          全部告警 →
        </span>
      </div>
      <div v-if="activeAlerts.length" class="alert-list">
        <div
          v-for="alert in activeAlerts"
          :key="alert.id"
          class="alert-row"
          @click="openAlert(alert.id)"
        >
          <span
            class="mon-dot"
            :style="{ background: SEVERITY_COLORS[alert.severity] }"
          />
          <span class="alert-name">{{ alert.summary }}</span>
          <n-tag size="tiny" :bordered="false">
            {{ alert.scope_label }}
          </n-tag>
          <n-tag
            size="tiny"
            :bordered="false"
            :type="alert.status === 'acknowledged' ? 'info' : 'error'"
          >
            {{ ALERT_STATUS_LABELS[alert.status] }}
          </n-tag>
          <span class="mon-muted alert-sev">
            {{ SEVERITY_LABELS[alert.severity] }}
          </span>
          <span class="mon-muted alert-time">
            {{ formatShortTime(alert.started_at) }}
          </span>
        </div>
      </div>
      <n-empty v-else class="mon-empty" description="暂无活跃告警，一切正常" />
    </div>

    <div class="mon-panel">
      <div class="mon-panel-head">
        <span class="mon-panel-title">数据源健康</span>
        <span class="mon-link" @click="router.push('/monitor/datasources')">
          管理数据源 →
        </span>
      </div>
      <div v-if="datasources.length" class="ds-list">
        <div v-for="item in datasources" :key="item.id" class="ds-row">
          <span
            class="mon-dot"
            :style="{ background: item.ok ? '#18a058' : '#d03050' }"
          />
          <span class="ds-name">{{ item.name }}</span>
          <n-tag size="tiny" :bordered="false">
            {{ item.kind === "loki" ? "Loki" : "Prometheus" }}
          </n-tag>
          <span class="mon-muted ds-url">{{ item.base_url }}</span>
          <span v-if="item.ok" class="mon-muted">
            {{ item.latency_ms }}ms
          </span>
          <span v-else class="ds-error">{{ item.error }}</span>
        </div>
      </div>
      <n-empty v-else class="mon-empty" description="尚未配置数据源" />
    </div>

    <AlertDrawer
      v-model:show="drawerShow"
      :alert-id="drawerAlertId"
      @updated="load"
    />
  </div>
</template>

<style scoped src="../monitor.css"></style>

<style scoped>
.category-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.category-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.category-metrics :deep(.metric-card) {
  border-color: #f5f5f8;
  background: #fafbfc;
}
.category-foot {
  margin-top: 10px;
}
.alert-list {
  display: flex;
  flex-direction: column;
}
.alert-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 4px;
  border-bottom: 1px solid #f5f5f8;
  cursor: pointer;
}
.alert-row:last-child {
  border-bottom: none;
}
.alert-row:hover {
  background: #fafbfc;
}
.alert-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 13px;
}
.alert-sev {
  width: 40px;
}
.alert-time {
  width: 96px;
  text-align: right;
}
.ds-list {
  display: flex;
  flex-direction: column;
}
.ds-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 4px;
  border-bottom: 1px solid #f5f5f8;
  font-size: 13px;
}
.ds-row:last-child {
  border-bottom: none;
}
.ds-name {
  font-weight: 500;
}
.ds-url {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ds-error {
  font-size: 12px;
  color: #d03050;
  max-width: 45%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
@media (max-width: 1100px) {
  .category-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
