<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { NButton, NProgress } from "naive-ui";
import { message } from "@/utils/message";
import {
  CATEGORY_LABELS,
  PRIORITY_LABELS,
  STATUS_LABELS,
  ticketApi,
  type TicketStats
} from "@/api/ticket";

defineOptions({ name: "TicketStats" });

const loading = ref(false);
const stats = ref<TicketStats | null>(null);

async function load() {
  loading.value = true;
  try {
    const res = await ticketApi.stats();
    stats.value = res.data;
  } catch (e: any) {
    message(e?.message || "加载统计失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function maxCount(list: Array<{ count: number }>) {
  return Math.max(1, ...list.map(item => item.count));
}

const statusRows = computed(() =>
  (stats.value?.by_status || []).map(item => ({
    label: STATUS_LABELS[item.status] || item.status,
    count: item.count,
    percent: Math.round((item.count / Math.max(1, stats.value?.total || 1)) * 100)
  }))
);
const priorityRows = computed(() =>
  (stats.value?.by_priority || []).map(item => ({
    label: PRIORITY_LABELS[item.priority] || item.priority,
    count: item.count,
    percent: Math.round((item.count / maxCount(stats.value?.by_priority || [])) * 100)
  }))
);
const typeRows = computed(() =>
  (stats.value?.by_type || []).map(item => ({
    label: `${item.name}（${CATEGORY_LABELS[item.category] || item.category}）`,
    count: item.count,
    percent: Math.round((item.count / maxCount(stats.value?.by_type || [])) * 100)
  }))
);

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <div class="page-title">工单统计</div>
        <div class="page-sub">查看当前可见工单的数量、状态、优先级和类型分布</div>
      </div>
      <n-button size="small" :loading="loading" @click="load">刷新</n-button>
    </div>

    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-label">工单总数</div>
        <div class="stat-value">{{ stats?.total ?? 0 }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">进行中</div>
        <div class="stat-value primary">{{ stats?.active ?? 0 }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">待分派</div>
        <div class="stat-value">{{ stats?.unassigned ?? 0 }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">我处理的进行中</div>
        <div class="stat-value">{{ stats?.my_assigned ?? 0 }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">近 7 天新建</div>
        <div class="stat-value">{{ stats?.recent_created ?? 0 }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">近 7 天解决</div>
        <div class="stat-value success">{{ stats?.recent_resolved ?? 0 }}</div>
      </div>
    </div>

    <div class="dist-grid">
      <div class="panel">
        <div class="panel-title">状态分布</div>
        <div v-for="row in statusRows" :key="row.label" class="dist-row">
          <div class="dist-head">
            <span>{{ row.label }}</span>
            <span>{{ row.count }}</span>
          </div>
          <n-progress type="line" :percentage="row.percent" :show-indicator="false" :height="8" />
        </div>
        <div v-if="!statusRows.length" class="muted">暂无数据</div>
      </div>

      <div class="panel">
        <div class="panel-title">优先级分布</div>
        <div v-for="row in priorityRows" :key="row.label" class="dist-row">
          <div class="dist-head">
            <span>{{ row.label }}</span>
            <span>{{ row.count }}</span>
          </div>
          <n-progress type="line" :percentage="row.percent" :show-indicator="false" :height="8" />
        </div>
        <div v-if="!priorityRows.length" class="muted">暂无数据</div>
      </div>

      <div class="panel">
        <div class="panel-title">类型分布</div>
        <div v-for="row in typeRows" :key="row.label" class="dist-row">
          <div class="dist-head">
            <span>{{ row.label }}</span>
            <span>{{ row.count }}</span>
          </div>
          <n-progress type="line" :percentage="row.percent" :show-indicator="false" :height="8" />
        </div>
        <div v-if="!typeRows.length" class="muted">暂无数据</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 14px;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
}
.page-sub {
  margin-top: 4px;
  font-size: 12px;
  color: #8a8f99;
}
.stat-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
@media (max-width: 1100px) {
  .stat-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
.stat-card,
.panel {
  padding: 14px 16px;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.14);
  border-radius: 10px;
}
.stat-label {
  font-size: 12px;
  color: #64748b;
}
.stat-value {
  margin-top: 4px;
  font-size: 24px;
  font-weight: 600;
  line-height: 1.2;
}
.stat-value.primary {
  color: #2563eb;
}
.stat-value.success {
  color: #16a34a;
}
.dist-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
}
@media (max-width: 1000px) {
  .dist-grid {
    grid-template-columns: 1fr;
  }
}
.panel-title {
  margin-bottom: 12px;
  font-size: 13px;
  font-weight: 600;
}
.dist-row {
  margin-bottom: 12px;
  font-size: 13px;
}
.dist-head {
  display: flex;
  justify-content: space-between;
  margin-bottom: 4px;
}
.muted {
  font-size: 12px;
  color: #94a3b8;
}
</style>
