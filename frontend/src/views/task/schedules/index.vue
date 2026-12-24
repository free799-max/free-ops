<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NSelect,
  NSwitch,
  NTag,
  NTooltip,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { useRoute } from "vue-router";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useUserStoreHook } from "@/store/modules/user";
import JsonEditor from "@/components/JsonEditor/index.vue";
import {
  runTaskScheduleNow,
  taskFlows,
  taskSchedules,
  taskTemplates,
  OVERLAP_POLICY_LABELS,
  assetSyncInputs,
  type InternalAction,
  type TaskEngine,
  type TaskHostTarget,
  type TaskSchedule,
  type TaskFlow
} from "@/api/task";
import { formatTime } from "../helpers";
import InternalTaskInputs from "../components/InternalTaskInputs.vue";
import CmdbHostSelect from "../components/CmdbHostSelect.vue";
import TimeIcon from "~icons/ri/time-line";

defineOptions({ name: "TaskSchedules" });

const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const OVERLAP_OPTIONS = (
  Object.keys(OVERLAP_POLICY_LABELS) as Array<keyof typeof OVERLAP_POLICY_LABELS>
).map(value => ({ label: OVERLAP_POLICY_LABELS[value], value }));

const TIMEZONE_OPTIONS = [
  { label: "Asia/Shanghai", value: "Asia/Shanghai" },
  { label: "UTC", value: "UTC" },
  { label: "Asia/Tokyo", value: "Asia/Tokyo" },
  { label: "Asia/Singapore", value: "Asia/Singapore" },
  { label: "America/New_York", value: "America/New_York" },
  { label: "Europe/London", value: "Europe/London" }
];

const CRON_PRESETS = [
  { label: "每 5 分钟", value: "*/5 * * * *" },
  { label: "每 15 分钟", value: "*/15 * * * *" },
  { label: "每 30 分钟", value: "*/30 * * * *" },
  { label: "每小时", value: "0 * * * *" },
  { label: "每天 02:00", value: "0 2 * * *" },
  { label: "每天 03:00", value: "0 3 * * *" },
  { label: "每天 09:00", value: "0 9 * * *" },
  { label: "每周一 09:00", value: "0 9 * * 1" }
];

const rows = ref<TaskSchedule[]>([]);
const loading = ref(false);
const keyword = ref("");
const sourceFilter = ref(Number(useRoute().query.source) || null);
const internalForm = ref<InstanceType<typeof InternalTaskInputs>>();
const templateFilter = ref<number | null>(
  Number(useRoute().query.template) || null
);
const enabledFilter = ref<string | null>(null);
const templateOptions = ref<
  Array<{
    label: string;
    value: number;
    engine: TaskEngine;
    actions: InternalAction[];
  }>
>([]);

const dialog = ref(false);
const editing = ref<TaskSchedule | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const flows = ref<TaskFlow[]>([]);
const flowOptions = computed(() =>
  flows.value.map(item => ({
    label: `${item.project_name} / ${item.name}${item.published_version ? "" : "（未发布）"}`,
    value: item.id
  }))
);

const form = reactive({
  target_kind: "template" as "template" | "flow",
  template: null as number | null,
  flow: null as number | null,
  name: "",
  cron: "0 2 * * *",
  timezone: "Asia/Shanghai",
  enabled: true,
  overlap_policy: "skip",
  input_overrides: {} as Record<string, any>,
  target_hosts: [] as TaskHostTarget[]
});

const selectedActions = computed(
  () =>
    templateOptions.value.find(item => item.value === form.template)?.actions ??
    []
);
const selectedTemplateEngine = computed(
  () =>
    templateOptions.value.find(item => item.value === form.template)?.engine ||
    null
);
const internalActionLabel = computed(() => {
  const actions = selectedActions.value;
  const action =
    actions.find(item => item.action === form.input_overrides?.action) ||
    actions[0];
  return action ? `${action.module} · ${action.label}` : "内部操作";
});

const rules: FormRules = {
  template: {
    trigger: "change",
    validator: (_rule, value: number | null) => {
      if (form.target_kind === "template" && !value)
        return new Error("请选择任务模板");
      if (form.target_kind === "flow" && !form.flow)
        return new Error("请选择任务流");
      return true;
    }
  },
  flow: {
    trigger: "change",
    validator: (_rule, value: number | null) => {
      if (form.target_kind === "flow" && !value)
        return new Error("请选择任务流");
      return true;
    }
  },
  cron: {
    trigger: "blur",
    validator: (_rule, value: string) => {
      if (!value?.trim()) return new Error("请填写 Cron 表达式");
      if (value.trim().split(/\s+/).length !== 5)
        return new Error("Cron 需为五段格式：分 时 日 月 周");
      return true;
    }
  },
  target_hosts: {
    type: "array",
    trigger: "change",
    validator: (_rule, value: TaskHostTarget[]) => {
      if (selectedTemplateEngine.value === "ansible" && !value?.length) {
        return new Error("请选择目标主机");
      }
      return true;
    }
  }
};

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
  onUpdatePage(page: number) {
    pagination.page = page;
    load();
  },
  onUpdatePageSize(size: number) {
    pagination.pageSize = size;
    pagination.page = 1;
    load();
  }
});

async function loadTemplateOptions() {
  try {
    const res = await taskTemplates.list({
      page_size: 500,
      ordering: "project_id,name"
    });
    templateOptions.value = (res.data?.list || []).map(item => ({
      label: `${item.project_name} / ${item.name}`,
      value: item.id,
      engine: item.engine,
      actions: item.internal_actions
    }));
  } catch {
    templateOptions.value = [];
  }
}

async function load() {
  loading.value = true;
  try {
    const res = await taskSchedules.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      template: templateFilter.value || undefined,
      source_id: sourceFilter.value || undefined,
      enabled: enabledFilter.value || undefined,
      ordering: "next_run_at,id"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载定时任务失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

async function loadFlowOptions() {
  try {
    const res = await taskFlows.list({ page_size: 500, ordering: "project_id,name" });
    flows.value = res.data?.list || [];
  } catch {
    flows.value = [];
  }
}

const selectedFlow = computed(() =>
  flows.value.find(item => item.id === form.flow) || null
);

function onTargetKindChange() {
  form.template = null;
  form.flow = null;
  form.target_hosts = [];
  form.input_overrides = {};
  form.overlap_policy = form.target_kind === "flow" ? "parallel" : "skip";
}

function onTemplateChange() {
  form.target_hosts = [];
  form.input_overrides = {};
  if (selectedTemplateEngine.value === "internal") {
    if (form.overlap_policy === "queue" || form.overlap_policy === "parallel")
      form.overlap_policy = "skip";
  }
}

function openCreate() {
  editing.value = null;
  const flowQuery = Number(useRoute().query.flow) || null;
  form.target_kind = flowQuery ? "flow" : "template";
  form.template = flowQuery ? null : templateFilter.value;
  form.flow = flowQuery;
  form.name = "";
  form.cron = "0 2 * * *";
  form.timezone = "Asia/Shanghai";
  form.enabled = true;
  form.overlap_policy = form.target_kind === "flow" ? "parallel" : "skip";
  form.input_overrides =
    form.target_kind === "template" && sourceFilter.value
      ? assetSyncInputs(sourceFilter.value)
      : {};
  form.target_hosts = [];
  dialog.value = true;
}

function openEdit(row: TaskSchedule) {
  editing.value = row;
  form.target_kind = row.flow ? "flow" : "template";
  form.template = row.template;
  form.flow = row.flow;
  form.name = row.name || "";
  form.cron = row.cron;
  form.timezone = row.timezone;
  form.enabled = row.enabled;
  form.overlap_policy = row.overlap_policy;
  form.input_overrides = { ...row.input_overrides };
  form.target_hosts = (row.target_hosts || []).map(item => ({ ...item }));
  dialog.value = true;
}

async function save() {
  if (
    selectedTemplateEngine.value === "internal" &&
    !internalForm.value?.validate()
  )
    return;
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  saving.value = true;
  try {
    const payload: Partial<TaskSchedule> = {
      template: form.target_kind === "template" ? form.template : null,
      flow: form.target_kind === "flow" ? form.flow : null,
      name: form.name.trim(),
      cron: form.cron.trim(),
      timezone: form.timezone,
      enabled: form.enabled,
      overlap_policy: form.overlap_policy as TaskSchedule["overlap_policy"],
      input_overrides: form.input_overrides || {},
      target_hosts:
        form.target_kind === "template" && selectedTemplateEngine.value === "ansible"
          ? form.target_hosts.map(item => ({ ...item }))
          : []
    };
    if (editing.value) {
      await taskSchedules.update(editing.value.id, payload);
    } else {
      await taskSchedules.create(payload);
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function remove(row: TaskSchedule) {
  try {
    await taskSchedules.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleEnabled(row: TaskSchedule, value: boolean) {
  try {
    await taskSchedules.update(row.id, { enabled: value });
    message(value ? "已启用" : "已停用", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

async function runNow(row: TaskSchedule) {
  try {
    const res = await runTaskScheduleNow(row.id);
    message(`已入队${res.data?.id ? ` #${res.data.id}` : ""}`, {
      type: "success"
    });
  } catch (e: any) {
    message(e?.message || "触发失败", { type: "error" });
  }
}

const PlayIcon = useRenderIcon("ri:play-circle-line");
const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns = computed<DataTableColumns<TaskSchedule>>(() => [
  {
    title: "名称",
    key: "name",
    minWidth: 150,
    render: row => row.name || "-"
  },
  {
    title: "执行目标",
    key: "template_name",
    render: row =>
      row.flow
        ? `任务流 · ${row.flow_name}`
        : row.input_overrides?.module === "CMDB" &&
            row.input_overrides?.action === "sync"
          ? row.template_name + " · CMDB"
          : row.template_name,
    minWidth: 180,
    ellipsis: { tooltip: true }
  },
  {
    title: "Cron",
    key: "cron",
    width: 130,
    render: row =>
      h(NTag, { size: "small", bordered: false }, { default: () => row.cron })
  },
  { title: "时区", key: "timezone", width: 140 },
  {
    title: "重叠策略",
    key: "overlap_policy",
    width: 110,
    render: row =>
      OVERLAP_OPTIONS.find(item => item.value === row.overlap_policy)?.label ||
      row.overlap_policy
  },
  {
    title: "启用",
    key: "enabled",
    width: 76,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.enabled,
        disabled: !isAdmin.value,
        onUpdateValue: (value: boolean) => toggleEnabled(row, value)
      })
  },
  {
    title: "下次执行",
    key: "next_run_at",
    width: 170,
    render: row => formatTime(row.next_run_at)
  },
  {
    title: "上次执行",
    key: "last_run_at",
    width: 170,
    render: row => formatTime(row.last_run_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 120,
    align: "center",
    fixed: "right",
    render: row => {
      if (!isAdmin.value) return "-";
      return h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "立即执行",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => runNow(row)
                },
                { icon: () => h(PlayIcon) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "编辑",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => openEdit(row)
                },
                { icon: () => h(EditIcon) }
              )
          }
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => remove(row) },
          {
            default: () => "确认删除该定时任务？",
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => "删除",
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "error"
                      },
                      { icon: () => h(DeleteIcon) }
                    )
                }
              )
          }
        )
      ]);
    }
  }
]);

onMounted(() => {
  loadTemplateOptions();
  loadFlowOptions();
  load();
});
</script>

<template>
  <div class="page">
    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="搜索名称 / Cron"
        style="width: 220px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-select
        v-model:value="templateFilter"
        clearable
        filterable
        size="small"
        placeholder="任务模板"
        style="width: 250px"
        :options="templateOptions"
        @update:value="
          sourceFilter = null;
          search();
        "
      />
      <n-tag
        v-if="sourceFilter"
        closable
        @close="
          sourceFilter = null;
          search();
        "
        >数据源 #{{ sourceFilter }}</n-tag
      >
      <n-select
        v-model:value="enabledFilter"
        clearable
        size="small"
        placeholder="状态"
        style="width: 110px"
        :options="[
          { label: '启用', value: 'true' },
          { label: '停用', value: 'false' }
        ]"
        @update:value="search"
      />
      <n-button size="small" @click="search">查询</n-button>
      <div class="toolbar-right">
        <n-button
          v-if="isAdmin"
          type="primary"
          size="small"
          @click="openCreate"
        >
          新建定时任务
        </n-button>
      </div>
    </div>

    <n-data-table
      remote
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      :scroll-x="1300"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="schedule-modal"
      :style="{
        width: 'min(760px, calc(100vw - 32px))',
        maxHeight: 'calc(100dvh - 32px)'
      }"
      :bordered="false"
      :mask-closable="false"
      :closable="!saving"
      :content-style="{
        minHeight: '0',
        display: 'flex',
        flexDirection: 'column',
        padding: '0'
      }"
      :segmented="{ footer: true }"
    >
      <template #header>
        <div class="modal-title">
          <span class="title-icon"><TimeIcon aria-hidden="true" /></span>
          <span>{{ editing ? "编辑定时任务" : "新建定时任务" }}</span>
          <span v-if="editing?.name" class="title-context">{{
            editing.name
          }}</span>
        </div>
      </template>
      <div class="modal-body">
        <n-form
          ref="formRef"
          :model="form"
          :rules="rules"
          label-placement="top"
          @submit.prevent
        >
          <section class="form-section">
            <div class="section-title">
              <span>执行内容</span>
              <small>{{
                form.target_kind === "flow"
                  ? "定时触发已发布的任务流"
                  : selectedTemplateEngine === "internal"
                    ? `内部操作：${internalActionLabel}`
                    : "选择要定时执行的任务模板与参数"
              }}</small>
            </div>
            <div class="fields-grid">
              <n-form-item label="目标类型" class="wide">
                <n-radio-group
                  :value="form.target_kind"
                  @update:value="v => { form.target_kind = v as 'template' | 'flow'; onTargetKindChange(); }"
                >
                  <n-radio-button value="template">任务模板</n-radio-button>
                  <n-radio-button value="flow">任务流</n-radio-button>
                </n-radio-group>
              </n-form-item>
              <n-form-item
                v-if="form.target_kind === 'template'"
                label="任务模板"
                path="template"
                required
                :class="{ wide: selectedTemplateEngine !== 'internal' }"
              >
                <n-select
                  v-model:value="form.template"
                  filterable
                  placeholder="选择要定时执行的任务模板"
                  :options="templateOptions"
                  @update:value="onTemplateChange"
                />
              </n-form-item>
              <n-form-item
                v-else
                label="任务流（仅已发布可保存）"
                path="flow"
                required
                class="wide"
              >
                <n-select
                  v-model:value="form.flow"
                  filterable
                  placeholder="选择要定时执行的任务流"
                  :options="flowOptions"
                  @update:value="() => { form.input_overrides = {}; }"
                />
              </n-form-item>
              <n-form-item
                v-if="form.target_kind === 'template' && selectedTemplateEngine === 'ansible'"
                label="目标主机"
                path="target_hosts"
                required
                class="wide"
              >
                <CmdbHostSelect v-model:value="form.target_hosts" />
              </n-form-item>
              <InternalTaskInputs
                v-if="form.target_kind === 'template' && selectedTemplateEngine === 'internal'"
                ref="internalForm"
                v-model="form.input_overrides"
                :actions="selectedActions"
                scheduled
                flat
              />
              <n-form-item v-else label="变量覆盖" class="wide">
                <JsonEditor v-model="form.input_overrides" height="150px" />
                <div v-if="form.target_kind === 'flow' && selectedFlow?.input_schema?.length" class="flow-input-hint">
                  流程输入：
                  {{ selectedFlow.input_schema.map(item => `${item.name}${item.required ? '（必填）' : ''}`).join('、') }}
                </div>
              </n-form-item>
            </div>
          </section>

          <section class="form-section">
            <div class="section-title">
              <span>执行计划</span>
              <small>按所选时区的 Cron 时间触发</small>
            </div>
            <div class="fields-grid">
              <n-form-item label="名称">
                <n-input
                  v-model:value="form.name"
                  maxlength="128"
                  placeholder="选填，默认使用模板名称"
                />
              </n-form-item>
              <n-form-item label="重叠策略">
                <n-select
                  v-model:value="form.overlap_policy"
                  :options="
                    form.target_kind === 'flow'
                      ? OVERLAP_OPTIONS
                      : selectedTemplateEngine === 'internal'
                        ? OVERLAP_OPTIONS.filter(item => item.value !== 'queue' && item.value !== 'parallel')
                        : OVERLAP_OPTIONS.filter(item => item.value !== 'parallel')
                  "
                />
              </n-form-item>
            </div>
            <div class="preset-row">
              <span class="preset-label">常用周期</span>
              <div class="preset-chips">
                <button
                  v-for="item in CRON_PRESETS"
                  :key="item.value"
                  type="button"
                  class="preset-chip"
                  :class="{ active: form.cron.trim() === item.value }"
                  @click="form.cron = item.value"
                >
                  {{ item.label }}
                </button>
              </div>
            </div>
            <div class="fields-grid">
              <n-form-item label="Cron 表达式" path="cron" required>
                <n-input
                  v-model:value="form.cron"
                  maxlength="100"
                  placeholder="如 0 3 * * *"
                  class="cron-input"
                />
              </n-form-item>
              <n-form-item label="时区">
                <n-select
                  v-model:value="form.timezone"
                  :options="TIMEZONE_OPTIONS"
                />
              </n-form-item>
              <div class="cron-format wide">
                五段格式：分 时 日 月 周。例如 <code>0 3 * * *</code> 每天
                03:00，<code>*/30 * * * *</code> 每 30 分钟。
              </div>
              <div class="enable-row wide">
                <div class="enable-copy">
                  <strong>启用定时任务</strong>
                </div>
                <n-switch v-model:value="form.enabled" />
              </div>
            </div>
          </section>
        </n-form>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <n-button :disabled="saving" @click="dialog = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save"
            >保存</n-button
          >
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.toolbar {
  display: flex;
  flex: 0 0 auto;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.toolbar-right {
  margin-left: auto;
}

.action-cell {
  display: flex;
  gap: 4px;
  align-items: center;
  justify-content: center;
}

:global(.n-card.schedule-modal) {
  overflow: hidden;
  border-radius: 14px;
}

:global(.schedule-modal .n-card-header) {
  padding: 18px 24px 14px;
}

:global(.schedule-modal .n-card__footer) {
  padding: 14px 24px;
}

.modal-title {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
  font-size: 17px;
  font-weight: 600;
}

.title-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  font-size: 19px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 9px;
}

.title-context {
  min-width: 0;
  padding-left: 10px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 400;
  color: var(--text-secondary);
  white-space: nowrap;
  border-left: 1px solid var(--db-border);
}

.flow-input-hint {
  width: 100%;
  margin-top: 6px;
  font-size: 12px;
  color: var(--text-secondary);
}

.modal-body {
  min-height: 0;
  padding: 4px 24px 22px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.form-section + .form-section {
  padding-top: 18px;
  margin-top: 6px;
  border-top: 1px solid var(--db-border-light);
}

.section-title {
  display: flex;
  gap: 12px;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 12px;
  font-size: 14px;
  font-weight: 600;
  color: var(--db-text-title);
}

.section-title small {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-secondary);
}

.fields-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.wide {
  grid-column: 1 / -1;
}

.preset-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
}

.preset-label {
  flex: none;
  font-size: 13px;
  color: var(--db-text-secondary);
}

.preset-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.preset-chip {
  padding: 3px 10px;
  font: inherit;
  font-size: 12px;
  line-height: 20px;
  color: var(--db-text-body);
  cursor: pointer;
  background: var(--db-bg-inset);
  border: 1px solid transparent;
  border-radius: 6px;
  transition:
    color 0.15s,
    background-color 0.15s,
    border-color 0.15s;
}

.preset-chip:hover {
  color: var(--primary);
}

.preset-chip.active {
  color: var(--primary);
  background: var(--primary-light);
  border-color: var(--primary-mid);
}

.cron-format {
  margin: -8px 0 12px;
  font-size: 12px;
  color: var(--text-secondary);
}

.cron-format code {
  padding: 1px 5px;
  font-size: 11px;
  background: var(--db-bg-inset);
  border-radius: 4px;
}

.cron-input :deep(.n-input__input-el) {
  font-variant-numeric: tabular-nums;
}

.enable-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 11px 14px;
  margin-bottom: 4px;
  background: var(--db-bg-inset);
  border: 1px solid var(--db-border-light);
  border-radius: 9px;
}

.enable-copy strong {
  font-size: 13px;
  font-weight: 500;
  color: var(--db-text-body);
}

.dialog-footer {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: flex-end;
}

@media (width < 640px) {
  .fields-grid {
    grid-template-columns: 1fr;
  }

  .section-title small {
    display: none;
  }
}

.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  font-size: 12px;
}

.page :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>
