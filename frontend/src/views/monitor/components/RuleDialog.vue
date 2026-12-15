<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  monitorAlertRules,
  type MonitorAlertRule,
  type MonitorDatasource,
  type PreviewItem,
  type RuleTemplate
} from "@/api/monitor";
import { message } from "@/utils/message";
import {
  OPERATOR_LABELS,
  SCOPE_LABELS,
  SCOPE_OPTIONS,
  SEVERITY_LABELS,
  labelsText
} from "../helpers";

const props = defineProps<{
  show: boolean;
  rule: MonitorAlertRule | null;
  datasources: MonitorDatasource[];
  channelOptions: Array<{ label: string; value: number }>;
}>();

const emit = defineEmits<{
  "update:show": [boolean];
  saved: [];
}>();

const saving = ref(false);
const previewing = ref(false);
const templates = ref<RuleTemplate[]>([]);
const previewItems = ref<PreviewItem[]>([]);

const emptyForm = () => ({
  name: "",
  scope: "infra" as MonitorAlertRule["scope"],
  kind: "metric" as "metric" | "log",
  datasource: null as number | null,
  expr: "",
  operator: "gt" as MonitorAlertRule["operator"],
  threshold: 0,
  for_seconds: 300,
  severity: "warning" as MonitorAlertRule["severity"],
  summary: "",
  description: "",
  channels: [] as number[],
  notify_resolved: true,
  enabled: true
});

const form = reactive(emptyForm());

const OPERATOR_OPTIONS = Object.entries(OPERATOR_LABELS).map(
  ([value, label]) => ({ value, label })
);

const SEVERITY_OPTIONS = Object.entries(SEVERITY_LABELS).map(
  ([value, label]) => ({ value, label })
);

const datasourceOptions = computed(() =>
  props.datasources
    .filter(item => item.kind === (form.kind === "log" ? "loki" : "prometheus"))
    .map(item => ({
      label: `${item.name}${item.enabled ? "" : "（停用）"}`,
      value: item.id
    }))
);

const templateOptions = computed(() =>
  templates.value.map((item, index) => ({
    label: `${item.name}（${SCOPE_LABELS[item.scope]}）`,
    value: index
  }))
);

function reset() {
  Object.assign(form, emptyForm());
  previewItems.value = [];
  if (props.rule) {
    Object.assign(form, {
      name: props.rule.name,
      scope: props.rule.scope,
      kind: props.rule.kind,
      datasource: props.rule.datasource,
      expr: props.rule.expr,
      operator: props.rule.operator,
      threshold: props.rule.threshold,
      for_seconds: props.rule.for_seconds,
      severity: props.rule.severity,
      summary: props.rule.summary,
      description: props.rule.description,
      channels: [...(props.rule.channels || [])],
      notify_resolved: props.rule.notify_resolved,
      enabled: props.rule.enabled
    });
  }
  if (!form.datasource && datasourceOptions.value.length) {
    form.datasource = datasourceOptions.value[0].value;
  }
}

async function loadTemplates() {
  if (templates.value.length) return;
  try {
    const res = await monitorAlertRules.templates();
    templates.value = res.data.templates || [];
  } catch (e: any) {
    message(e?.message || "加载规则模板失败", { type: "error" });
  }
}

function applyTemplate(index: number) {
  const item = templates.value[index];
  if (!item) return;
  Object.assign(form, {
    name: item.name,
    scope: item.scope,
    kind: item.kind,
    expr: item.expr,
    operator: item.operator,
    threshold: item.threshold,
    for_seconds: item.for_seconds,
    severity: item.severity,
    summary: item.summary,
    description: item.description
  });
  const options = datasourceOptions.value;
  if (
    options.length &&
    !options.some(option => option.value === form.datasource)
  ) {
    form.datasource = options[0].value;
  }
}

async function preview() {
  if (!form.expr.trim()) {
    message("请先填写查询表达式", { type: "warning" });
    return;
  }
  previewing.value = true;
  try {
    const res = await monitorAlertRules.preview({
      expr: form.expr,
      kind: form.kind,
      datasource: form.datasource,
      operator: form.operator,
      threshold: form.threshold
    });
    previewItems.value = res.data.items || [];
    message(`试运行完成，返回 ${previewItems.value.length} 条序列`, {
      type: "success"
    });
  } catch (e: any) {
    previewItems.value = [];
    message(e?.message || "试运行失败", { type: "error" });
  } finally {
    previewing.value = false;
  }
}

async function submit() {
  if (!form.name.trim()) {
    message("请填写规则名称", { type: "warning" });
    return;
  }
  if (!form.expr.trim()) {
    message("请填写查询表达式", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const payload = {
      ...form,
      name: form.name.trim(),
      expr: form.expr.trim(),
      summary: form.summary.trim()
    };
    if (props.rule) {
      await monitorAlertRules.update(props.rule.id, payload);
    } else {
      await monitorAlertRules.create(payload);
    }
    message("保存成功", { type: "success" });
    emit("saved");
    emit("update:show", false);
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

watch(
  () => props.show,
  show => {
    if (show) {
      reset();
      loadTemplates();
    }
  }
);

watch(
  () => form.kind,
  () => {
    const options = datasourceOptions.value;
    if (!options.some(option => option.value === form.datasource)) {
      form.datasource = options.length ? options[0].value : null;
    }
  }
);
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    :title="rule ? '编辑告警规则' : '新建告警规则'"
    style="width: 860px"
    @update:show="value => emit('update:show', value)"
  >
    <div class="template-row">
      <span class="template-label">从模板创建</span>
      <n-select
        size="small"
        style="width: 260px"
        placeholder="选择常用规则模板"
        :options="templateOptions"
        @update:value="applyTemplate"
      />
    </div>

    <n-form label-placement="left" label-width="90px" size="small">
      <n-grid :cols="2" :x-gap="16">
        <n-form-item-gi label="规则名称" required>
          <n-input v-model:value="form.name" placeholder="如：主机 CPU 过高" />
        </n-form-item-gi>
        <n-form-item-gi label="分类">
          <n-select v-model:value="form.scope" :options="SCOPE_OPTIONS" />
        </n-form-item-gi>
        <n-form-item-gi label="规则类型">
          <n-radio-group v-model:value="form.kind">
            <n-radio value="metric">指标（PromQL）</n-radio>
            <n-radio value="log">日志（LogQL）</n-radio>
          </n-radio-group>
        </n-form-item-gi>
        <n-form-item-gi label="数据源">
          <n-select
            v-model:value="form.datasource"
            clearable
            :options="datasourceOptions"
            placeholder="默认使用该类型默认数据源"
          />
        </n-form-item-gi>
        <n-form-item-gi label="查询表达式" :span="2" required>
          <n-input
            v-model:value="form.expr"
            type="textarea"
            class="mono-input"
            :autosize="{ minRows: 3, maxRows: 8 }"
            placeholder='如：100 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100'
          />
        </n-form-item-gi>
        <n-form-item-gi label="触发条件">
          <div class="inline-row">
            <n-select
              v-model:value="form.operator"
              style="width: 110px"
              :options="OPERATOR_OPTIONS"
            />
            <n-input-number
              v-model:value="form.threshold"
              style="width: 140px"
              :show-button="false"
            />
          </div>
        </n-form-item-gi>
        <n-form-item-gi label="持续时长">
          <n-input-number
            v-model:value="form.for_seconds"
            :min="0"
            style="width: 160px"
          >
            <template #suffix>秒</template>
          </n-input-number>
        </n-form-item-gi>
        <n-form-item-gi label="告警级别">
          <n-select v-model:value="form.severity" :options="SEVERITY_OPTIONS" />
        </n-form-item-gi>
        <n-form-item-gi label="通知渠道">
          <n-select
            v-model:value="form.channels"
            multiple
            clearable
            :options="channelOptions"
            placeholder="为空时发送到全部启用渠道"
          />
        </n-form-item-gi>
        <n-form-item-gi label="告警标题">
          <n-input
            v-model:value="form.summary"
            placeholder="留空使用规则名称"
          />
        </n-form-item-gi>
        <n-form-item-gi label="恢复通知">
          <n-switch v-model:value="form.notify_resolved" />
        </n-form-item-gi>
        <n-form-item-gi label="告警说明" :span="2">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 4 }"
            placeholder="会出现在通知内容里，可选"
          />
        </n-form-item-gi>
      </n-grid>
    </n-form>

    <div class="preview-bar">
      <n-button size="small" :loading="previewing" @click="preview">
        试运行表达式
      </n-button>
      <span class="preview-hint"> 仅查询当前值，不会创建告警 </span>
    </div>

    <div v-if="previewItems.length" class="preview-table">
      <n-table size="small" :single-line="false">
        <thead>
          <tr>
            <th style="width: 60%">标签</th>
            <th>当前值</th>
            <th>是否触发</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(item, index) in previewItems" :key="index">
            <td class="mono-cell">{{ labelsText(item.labels) || "-" }}</td>
            <td>{{ item.value === null ? "-" : item.value }}</td>
            <td>
              <n-tag
                size="small"
                :bordered="false"
                :type="item.breaching ? 'error' : 'success'"
              >
                {{ item.breaching ? "触发" : "正常" }}
              </n-tag>
            </td>
          </tr>
        </tbody>
      </n-table>
    </div>

    <template #footer>
      <div class="footer-row">
        <n-button size="small" @click="emit('update:show', false)"
          >取消</n-button
        >
        <n-button type="primary" size="small" :loading="saving" @click="submit">
          保存
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.template-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
  padding-bottom: 12px;
  border-bottom: 1px dashed #eee;
}
.template-label {
  font-size: 12px;
  color: #8a8a8a;
}
.inline-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.mono-input :deep(textarea) {
  font-family: Consolas, "JetBrains Mono", monospace;
  font-size: 12px;
  line-height: 1.6;
}
.preview-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 4px;
}
.preview-hint {
  font-size: 12px;
  color: #a0a0a0;
}
.preview-table {
  margin-top: 10px;
  max-height: 220px;
  overflow: auto;
}
.mono-cell {
  font-family: Consolas, monospace;
  font-size: 12px;
  word-break: break-all;
}
.footer-row {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
