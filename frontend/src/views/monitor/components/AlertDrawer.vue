<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { monitorAlerts, type MonitorAlert } from "@/api/monitor";
import { message } from "@/utils/message";
import {
  ALERT_STATUS_LABELS,
  ALERT_STATUS_TAG_TYPE,
  formatMetric,
  formatTime,
  SEVERITY_LABELS,
  SEVERITY_TAG_TYPE,
  labelsText
} from "../helpers";

const props = defineProps<{ show: boolean; alertId: number | null }>();
const emit = defineEmits<{
  "update:show": [boolean];
  updated: [];
}>();

const loading = ref(false);
const acting = ref(false);
const note = ref("");
const alert = ref<MonitorAlert | null>(null);

async function load() {
  if (!props.alertId) return;
  loading.value = true;
  try {
    const res = await monitorAlerts.get(props.alertId);
    alert.value = res.data;
    note.value = res.data?.note || "";
  } catch (e: any) {
    message(e?.message || "加载告警详情失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function ack() {
  if (!alert.value) return;
  acting.value = true;
  try {
    const res = await monitorAlerts.ack(alert.value.id, { note: note.value });
    alert.value = res.data;
    message("已确认告警", { type: "success" });
    emit("updated");
  } catch (e: any) {
    message(e?.message || "确认失败", { type: "error" });
  } finally {
    acting.value = false;
  }
}

async function resolve() {
  if (!alert.value) return;
  acting.value = true;
  try {
    const res = await monitorAlerts.resolve(alert.value.id);
    alert.value = res.data;
    message("已标记恢复", { type: "success" });
    emit("updated");
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  } finally {
    acting.value = false;
  }
}

watch(
  () => props.show,
  show => {
    if (show) load();
  }
);

const canAct = computed(() => alert.value && alert.value.status !== "resolved");

const timelineType = (action: string) => {
  if (action === "resolved") return "success";
  if (action === "fired") return "error";
  if (action === "acked") return "info";
  return "default";
};
</script>

<template>
  <n-drawer
    :show="show"
    :width="640"
    @update:show="value => emit('update:show', value)"
  >
    <n-drawer-content title="告警详情" closable>
      <n-spin :show="loading">
        <template v-if="alert">
          <div class="alert-head">
            <n-tag
              size="small"
              :bordered="false"
              :type="SEVERITY_TAG_TYPE[alert.severity]"
            >
              {{ SEVERITY_LABELS[alert.severity] }}
            </n-tag>
            <n-tag
              size="small"
              :bordered="false"
              :type="ALERT_STATUS_TAG_TYPE[alert.status]"
            >
              {{ ALERT_STATUS_LABELS[alert.status] }}
            </n-tag>
            <n-tag size="small" :bordered="false">{{
              alert.scope_label
            }}</n-tag>
            <n-tag size="small" :bordered="false" type="default">
              {{ alert.source_label }}
            </n-tag>
          </div>
          <div class="alert-title">{{ alert.summary }}</div>
          <div v-if="alert.description" class="alert-desc">
            {{ alert.description }}
          </div>

          <div class="meta-grid">
            <div class="meta-item">
              <span>当前值</span>
              <b>{{ formatMetric(alert.value, "") }}</b>
            </div>
            <div class="meta-item">
              <span>开始时间</span>
              <b>{{ formatTime(alert.started_at) }}</b>
            </div>
            <div class="meta-item">
              <span>最近发生</span>
              <b>{{ formatTime(alert.last_seen_at) }}</b>
            </div>
            <div class="meta-item">
              <span>恢复时间</span>
              <b>{{ formatTime(alert.resolved_at) }}</b>
            </div>
            <div v-if="alert.rule_name" class="meta-item">
              <span>规则</span>
              <b>{{ alert.rule_name }}</b>
            </div>
            <div v-if="alert.acked_by_name" class="meta-item">
              <span>确认人</span>
              <b
                >{{ alert.acked_by_name }} · {{ formatTime(alert.acked_at) }}</b
              >
            </div>
          </div>

          <div class="section-title">标签</div>
          <div class="label-tags">
            <n-tag
              v-for="(value, key) in alert.labels"
              :key="key"
              size="small"
              :bordered="false"
            >
              {{ key }}={{ value }}
            </n-tag>
            <span v-if="!labelsText(alert.labels)" class="muted">无标签</span>
          </div>

          <div v-if="canAct" class="action-box">
            <n-input
              v-model:value="note"
              type="textarea"
              size="small"
              placeholder="确认备注（选填），例如：已知晓，正在处理"
              :autosize="{ minRows: 2, maxRows: 3 }"
            />
            <div class="action-buttons">
              <n-button
                type="primary"
                size="small"
                :loading="acting"
                @click="ack"
              >
                确认告警
              </n-button>
              <n-button size="small" :loading="acting" @click="resolve">
                标记恢复
              </n-button>
            </div>
          </div>

          <div class="section-title">时间线</div>
          <n-timeline>
            <n-timeline-item
              v-for="item in alert.timeline || []"
              :key="item.id"
              :type="timelineType(item.action)"
              :title="`${item.action_label}${item.operator_name ? ' · ' + item.operator_name : ''}`"
              :content="item.detail"
              :time="formatTime(item.created_at)"
            />
          </n-timeline>
        </template>
        <n-empty v-else-if="!loading" description="告警不存在" />
      </n-spin>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.alert-head {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.alert-title {
  font-size: 16px;
  font-weight: 600;
  margin-top: 10px;
}
.alert-desc {
  margin-top: 6px;
  font-size: 13px;
  color: #555;
  line-height: 1.6;
}
.meta-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-top: 14px;
}
.meta-item {
  background: #f8f9fb;
  border-radius: 8px;
  padding: 8px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: #8a8a8a;
}
.meta-item b {
  font-size: 13px;
  color: #1f1f1f;
  font-weight: 500;
  word-break: break-all;
}
.section-title {
  font-size: 12px;
  color: #8a8a8a;
  margin: 16px 0 8px;
}
.label-tags {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.muted {
  font-size: 12px;
  color: #a0a0a0;
}
.action-box {
  margin-top: 16px;
  padding: 12px;
  background: #f8f9fb;
  border-radius: 10px;
}
.action-buttons {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
}
</style>
