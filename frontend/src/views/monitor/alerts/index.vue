<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  type DataTableColumns
} from "naive-ui";
import {
  monitorAlertRules,
  monitorAlerts,
  monitorDatasources,
  monitorSilences,
  type AlertStats,
  type MonitorAlert,
  type MonitorAlertRule,
  type MonitorDatasource,
  type MonitorSilence
} from "@/api/monitor";
import { getNotifyChannels } from "@/api/notify";
import { message } from "@/utils/message";
import {
  ALERT_STATUS_LABELS,
  ALERT_STATUS_TAG_TYPE,
  formatDuration,
  formatMetric,
  formatShortTime,
  formatTime,
  labelsText,
  SCOPE_LABELS,
  SCOPE_OPTIONS,
  SEVERITY_LABELS,
  SEVERITY_TAG_TYPE
} from "../helpers";
import AlertDrawer from "../components/AlertDrawer.vue";
import RuleDialog from "../components/RuleDialog.vue";
import SilenceDialog from "../components/SilenceDialog.vue";

defineOptions({ name: "MonitorAlerts" });

const SEVERITY_OPTIONS = Object.entries(SEVERITY_LABELS).map(
  ([value, label]) => ({ value, label })
);
const ALERT_STATUS_OPTIONS = Object.entries(ALERT_STATUS_LABELS).map(
  ([value, label]) => ({ value, label })
);

const tab = ref<"active" | "events" | "rules" | "silences">("active");
const loading = ref(false);
const stats = ref<AlertStats | null>(null);

const scopeFilter = ref<string | null>(null);
const severityFilter = ref<string | null>(null);
const statusFilter = ref<string | null>(null);
const keyword = ref("");

const alerts = ref<MonitorAlert[]>([]);
const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: false
});

const rules = ref<MonitorAlertRule[]>([]);
const silences = ref<MonitorSilence[]>([]);
const datasources = ref<MonitorDatasource[]>([]);
const channelOptions = ref<Array<{ label: string; value: number }>>([]);

const drawerShow = ref(false);
const drawerAlertId = ref<number | null>(null);

const ruleDialogShow = ref(false);
const editingRule = ref<MonitorAlertRule | null>(null);
const silenceDialogShow = ref(false);
const editingSilence = ref<MonitorSilence | null>(null);

async function loadStats() {
  try {
    const res = await monitorAlerts.stats();
    stats.value = res.data;
  } catch {
    stats.value = null;
  }
}

async function loadAlerts() {
  loading.value = true;
  try {
    const params: Record<string, any> = {
      page: pagination.page,
      page_size: pagination.pageSize,
      ordering: "-started_at",
      scope: scopeFilter.value || undefined,
      severity: severityFilter.value || undefined,
      search: keyword.value.trim() || undefined
    };
    if (tab.value === "active") {
      params.active = 1;
    } else if (statusFilter.value) {
      params.status = statusFilter.value;
    }
    const res = await monitorAlerts.list(params);
    alerts.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载告警失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadRules() {
  loading.value = true;
  try {
    const res = await monitorAlertRules.list({ page_size: 100 });
    rules.value = res.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载规则失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadSilences() {
  loading.value = true;
  try {
    const res = await monitorSilences.list({ page_size: 100 });
    silences.value = res.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载静默失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadOptions() {
  try {
    const [ds, channels] = await Promise.all([
      monitorDatasources.list({ page_size: 50 }),
      getNotifyChannels({ page_size: 100 })
    ]);
    datasources.value = ds.data?.list || [];
    channelOptions.value = (channels.data?.list || [])
      .filter(item => item.enabled)
      .map(item => ({ label: item.name, value: item.id }));
  } catch {
    datasources.value = [];
    channelOptions.value = [];
  }
}

async function reloadTab() {
  if (tab.value === "active" || tab.value === "events") await loadAlerts();
  else if (tab.value === "rules") await loadRules();
  else await loadSilences();
  loadStats();
}

function switchTab(value: "active" | "events" | "rules" | "silences") {
  tab.value = value;
  pagination.page = 1;
  if (value === "active" || value === "events") loadAlerts();
  else if (value === "rules") loadRules();
  else loadSilences();
}

function openAlert(row: MonitorAlert) {
  drawerAlertId.value = row.id;
  drawerShow.value = true;
}

async function quickAck(row: MonitorAlert) {
  try {
    await monitorAlerts.ack(row.id, {});
    message("已确认", { type: "success" });
    await reloadTab();
  } catch (e: any) {
    message(e?.message || "确认失败", { type: "error" });
  }
}

async function toggleRule(row: MonitorAlertRule, enabled: boolean) {
  try {
    await monitorAlertRules.update(row.id, { enabled });
    row.enabled = enabled;
    message(enabled ? "规则已启用" : "规则已停用", { type: "success" });
  } catch (e: any) {
    row.enabled = !enabled;
    message(e?.message || "操作失败", { type: "error" });
  }
}

async function removeRule(row: MonitorAlertRule) {
  try {
    await monitorAlertRules.remove(row.id);
    message("规则已删除", { type: "success" });
    loadRules();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function testRule(row: MonitorAlertRule) {
  try {
    await monitorAlertRules.test(row.id);
    message("测试通知已发送", { type: "success" });
  } catch (e: any) {
    message(e?.message || "发送失败", { type: "error" });
  }
}

async function removeSilence(row: MonitorSilence) {
  try {
    await monitorSilences.remove(row.id);
    message("静默已删除", { type: "success" });
    loadSilences();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

function openRule(row: MonitorAlertRule | null) {
  editingRule.value = row;
  ruleDialogShow.value = true;
}

function openSilence(row: MonitorSilence | null) {
  editingSilence.value = row;
  silenceDialogShow.value = true;
}

const alertColumns = computed<DataTableColumns<MonitorAlert>>(() => [
  {
    title: "级别",
    key: "severity",
    width: 80,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: SEVERITY_TAG_TYPE[row.severity]
        },
        { default: () => SEVERITY_LABELS[row.severity] }
      )
  },
  {
    title: "告警",
    key: "summary",
    minWidth: 220,
    ellipsis: { tooltip: true }
  },
  {
    title: "分类",
    key: "scope_label",
    width: 110
  },
  {
    title: "对象",
    key: "labels",
    minWidth: 200,
    ellipsis: { tooltip: true },
    render: row => labelsText(row.labels) || "-"
  },
  {
    title: "当前值",
    key: "value",
    width: 90,
    render: row => formatMetric(row.value, "")
  },
  {
    title: "状态",
    key: "status",
    width: 90,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: ALERT_STATUS_TAG_TYPE[row.status]
        },
        { default: () => ALERT_STATUS_LABELS[row.status] }
      )
  },
  {
    title: "开始时间",
    key: "started_at",
    width: 150,
    render: row => formatTime(row.started_at)
  },
  {
    title: "持续",
    key: "duration",
    width: 90,
    render: row =>
      formatDuration((Date.now() - new Date(row.started_at).getTime()) / 1000)
  },
  {
    title: "操作",
    key: "actions",
    width: 120,
    render: row =>
      h("div", { class: "op-cell" }, [
        h(
          "a",
          {
            class: "row-link",
            onClick: (event: MouseEvent) => {
              event.stopPropagation();
              openAlert(row);
            }
          },
          "详情"
        ),
        row.status !== "resolved" && row.status !== "acknowledged"
          ? h(
              "a",
              {
                class: "row-link",
                onClick: (event: MouseEvent) => {
                  event.stopPropagation();
                  quickAck(row);
                }
              },
              "确认"
            )
          : null
      ])
  }
]);

const ruleColumns = computed<DataTableColumns<MonitorAlertRule>>(() => [
  {
    title: "规则名称",
    key: "name",
    minWidth: 150,
    ellipsis: { tooltip: true }
  },
  {
    title: "分类",
    key: "scope_label",
    width: 110
  },
  {
    title: "级别",
    key: "severity",
    width: 80,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: SEVERITY_TAG_TYPE[row.severity]
        },
        { default: () => SEVERITY_LABELS[row.severity] }
      )
  },
  {
    title: "表达式",
    key: "expr",
    minWidth: 220,
    ellipsis: { tooltip: true },
    render: row => h("span", { class: "mono-cell" }, row.expr)
  },
  {
    title: "条件",
    key: "condition",
    width: 130,
    render: row =>
      `${row.operator_label} ${row.threshold} · ${formatDuration(
        row.for_seconds
      )}`
  },
  {
    title: "最近状态",
    key: "last_state",
    width: 90,
    render: row => {
      if (row.last_state === "error")
        return h(
          NTag,
          { size: "small", bordered: false, type: "error" },
          { default: () => "异常" }
        );
      if (row.last_state === "firing")
        return h(
          NTag,
          { size: "small", bordered: false, type: "error" },
          { default: () => "告警" }
        );
      return h(
        NTag,
        { size: "small", bordered: false, type: "success" },
        { default: () => "正常" }
      );
    }
  },
  {
    title: "最近求值",
    key: "last_eval_at",
    width: 150,
    render: row => formatShortTime(row.last_eval_at)
  },
  {
    title: "启用",
    key: "enabled",
    width: 70,
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.enabled,
        "onUpdate:value": (value: boolean) => toggleRule(row, value)
      })
  },
  {
    title: "操作",
    key: "actions",
    width: 150,
    render: row =>
      h("div", { class: "op-cell" }, [
        h("a", { class: "row-link", onClick: () => openRule(row) }, "编辑"),
        h("a", { class: "row-link", onClick: () => testRule(row) }, "测试"),
        h(
          NPopconfirm,
          { onPositiveClick: () => removeRule(row) },
          {
            trigger: () => h("a", { class: "row-link danger" }, "删除"),
            default: () => "确认删除该规则？"
          }
        )
      ])
  }
]);

const silenceColumns = computed<DataTableColumns<MonitorSilence>>(() => [
  {
    title: "名称",
    key: "name",
    minWidth: 150,
    ellipsis: { tooltip: true }
  },
  {
    title: "分类",
    key: "scope_label",
    width: 110,
    render: row => row.scope_label || "全部"
  },
  {
    title: "匹配条件",
    key: "matchers",
    minWidth: 220,
    ellipsis: { tooltip: true },
    render: row =>
      (row.matchers || [])
        .map(
          item => `${item.label}${item.regex ? "=~" : "="}${item.value || "*"}`
        )
        .join(", ") || "-"
  },
  {
    title: "开始时间",
    key: "starts_at",
    width: 150,
    render: row => formatTime(row.starts_at)
  },
  {
    title: "结束时间",
    key: "ends_at",
    width: 150,
    render: row => formatTime(row.ends_at)
  },
  {
    title: "状态",
    key: "active",
    width: 90,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: row.active ? "warning" : "default"
        },
        { default: () => (row.active ? "生效中" : "未生效") }
      )
  },
  {
    title: "操作",
    key: "actions",
    width: 120,
    render: row =>
      h("div", { class: "op-cell" }, [
        h("a", { class: "row-link", onClick: () => openSilence(row) }, "编辑"),
        h(
          NPopconfirm,
          { onPositiveClick: () => removeSilence(row) },
          {
            trigger: () => h("a", { class: "row-link danger" }, "删除"),
            default: () => "确认删除该静默？"
          }
        )
      ])
  }
]);

const statsCards = computed(() => {
  const data = stats.value;
  if (!data) return [];
  return [
    { label: "活跃告警", value: data.active, color: "#d03050" },
    { label: "严重", value: data.critical, color: "#d03050" },
    { label: "警告", value: data.warning, color: "#f0a020" },
    { label: "待触发", value: data.pending, color: "#8b5cf6" },
    { label: "今日恢复", value: data.today_resolved, color: "#18a058" }
  ];
});

onMounted(() => {
  loadStats();
  loadAlerts();
  loadOptions();
});
</script>

<template>
  <div class="page mon-page">
    <div class="mon-header">
      <div>
        <h2 class="mon-title">告警管理</h2>
        <div class="mon-sub">统一告警：规则求值、事件确认、静默与通知</div>
      </div>
      <div class="mon-toolbar">
        <n-button size="small" :loading="loading" @click="reloadTab">
          刷新
        </n-button>
      </div>
    </div>

    <div class="stat-strip">
      <div v-for="item in statsCards" :key="item.label" class="stat-item">
        <span class="stat-label">{{ item.label }}</span>
        <span class="stat-value" :style="{ color: item.color }">
          {{ item.value }}
        </span>
      </div>
    </div>

    <div class="mon-panel">
      <n-tabs :value="tab" type="line" @update:value="switchTab">
        <n-tab-pane name="active" tab="活跃告警">
          <div class="filter-bar">
            <n-select
              v-model:value="scopeFilter"
              size="small"
              clearable
              placeholder="全部分类"
              style="width: 140px"
              :options="SCOPE_OPTIONS"
              @update:value="loadAlerts"
            />
            <n-select
              v-model:value="severityFilter"
              size="small"
              clearable
              placeholder="全部级别"
              style="width: 120px"
              :options="SEVERITY_OPTIONS"
              @update:value="loadAlerts"
            />
            <n-input
              v-model:value="keyword"
              size="small"
              clearable
              placeholder="搜索告警"
              style="width: 200px"
              @keyup.enter="loadAlerts"
              @clear="loadAlerts"
            />
          </div>
          <n-data-table
            remote
            size="small"
            :columns="alertColumns"
            :data="alerts"
            :loading="loading"
            :bordered="false"
            :pagination="pagination"
            :row-props="
              row => ({
                style: 'cursor: pointer',
                onClick: () => openAlert(row)
              })
            "
            @update:page="
              page => {
                pagination.page = page;
                loadAlerts();
              }
            "
          />
        </n-tab-pane>

        <n-tab-pane name="events" tab="全部事件">
          <div class="filter-bar">
            <n-select
              v-model:value="scopeFilter"
              size="small"
              clearable
              placeholder="全部分类"
              style="width: 140px"
              :options="SCOPE_OPTIONS"
              @update:value="loadAlerts"
            />
            <n-select
              v-model:value="severityFilter"
              size="small"
              clearable
              placeholder="全部级别"
              style="width: 120px"
              :options="SEVERITY_OPTIONS"
              @update:value="loadAlerts"
            />
            <n-select
              v-model:value="statusFilter"
              size="small"
              clearable
              placeholder="全部状态"
              style="width: 120px"
              :options="ALERT_STATUS_OPTIONS"
              @update:value="loadAlerts"
            />
            <n-input
              v-model:value="keyword"
              size="small"
              clearable
              placeholder="搜索告警"
              style="width: 200px"
              @keyup.enter="loadAlerts"
              @clear="loadAlerts"
            />
          </div>
          <n-data-table
            remote
            size="small"
            :columns="alertColumns"
            :data="alerts"
            :loading="loading"
            :bordered="false"
            :pagination="pagination"
            :row-props="
              row => ({
                style: 'cursor: pointer',
                onClick: () => openAlert(row)
              })
            "
            @update:page="
              page => {
                pagination.page = page;
                loadAlerts();
              }
            "
          />
        </n-tab-pane>

        <n-tab-pane name="rules" tab="告警规则">
          <div class="filter-bar">
            <n-button size="small" type="primary" @click="openRule(null)">
              新建规则
            </n-button>
          </div>
          <n-data-table
            size="small"
            :columns="ruleColumns"
            :data="rules"
            :loading="loading"
            :bordered="false"
            :pagination="{ pageSize: 20 }"
          />
        </n-tab-pane>

        <n-tab-pane name="silences" tab="静默">
          <div class="filter-bar">
            <n-button size="small" type="primary" @click="openSilence(null)">
              新建静默
            </n-button>
          </div>
          <n-data-table
            size="small"
            :columns="silenceColumns"
            :data="silences"
            :loading="loading"
            :bordered="false"
            :pagination="{ pageSize: 20 }"
          />
        </n-tab-pane>
      </n-tabs>
    </div>

    <AlertDrawer
      v-model:show="drawerShow"
      :alert-id="drawerAlertId"
      @updated="reloadTab"
    />
    <RuleDialog
      v-model:show="ruleDialogShow"
      :rule="editingRule"
      :datasources="datasources"
      :channel-options="channelOptions"
      @saved="loadRules"
    />
    <SilenceDialog
      v-model:show="silenceDialogShow"
      :silence="editingSilence"
      @saved="loadSilences"
    />
  </div>
</template>

<style scoped src="../monitor.css"></style>

<style scoped>
.stat-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
}
.stat-item {
  background: #fff;
  border: 1px solid #f0f0f3;
  border-radius: 10px;
  padding: 12px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.stat-label {
  font-size: 12px;
  color: #8a8a8a;
}
.stat-value {
  font-size: 22px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.filter-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
:deep(.op-cell) {
  display: flex;
  gap: 10px;
  align-items: center;
}
:deep(.row-link) {
  color: #2080f0;
  cursor: pointer;
  font-size: 12px;
}
:deep(.row-link.danger) {
  color: #d03050;
}
:deep(.mono-cell) {
  font-family: Consolas, "JetBrains Mono", monospace;
  font-size: 12px;
}
@media (max-width: 1100px) {
  .stat-strip {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}
</style>
