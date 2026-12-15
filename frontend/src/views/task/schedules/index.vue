<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NForm,
  NFormItem,
  NGrid,
  NGridItem,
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
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useUserStoreHook } from "@/store/modules/user";
import JsonEditor from "@/components/JsonEditor/index.vue";
import {
  runTaskScheduleNow,
  taskSchedules,
  taskTemplates,
  type TaskEngine,
  type TaskHostTarget,
  type TaskSchedule
} from "@/api/task";
import { formatTime } from "../helpers";
import CmdbHostSelect from "../components/CmdbHostSelect.vue";

defineOptions({ name: "TaskSchedules" });

const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const OVERLAP_OPTIONS = [
  { label: "跳过", value: "skip" },
  { label: "排队", value: "queue" },
  { label: "取消上一次", value: "cancel_previous" }
];

const TIMEZONE_OPTIONS = [
  { label: "Asia/Shanghai", value: "Asia/Shanghai" },
  { label: "UTC", value: "UTC" },
  { label: "Asia/Tokyo", value: "Asia/Tokyo" },
  { label: "Asia/Singapore", value: "Asia/Singapore" },
  { label: "America/New_York", value: "America/New_York" },
  { label: "Europe/London", value: "Europe/London" }
];

const rows = ref<TaskSchedule[]>([]);
const loading = ref(false);
const keyword = ref("");
const enabledFilter = ref<string | null>(null);
const templateOptions = ref<
  Array<{ label: string; value: number; engine: TaskEngine }>
>([]);

const dialog = ref(false);
const editing = ref<TaskSchedule | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = reactive({
  template: null as number | null,
  name: "",
  cron: "0 2 * * *",
  timezone: "Asia/Shanghai",
  enabled: true,
  overlap_policy: "skip",
  input_overrides: {} as Record<string, any>,
  target_hosts: [] as TaskHostTarget[]
});

const selectedTemplateEngine = computed(
  () =>
    templateOptions.value.find(item => item.value === form.template)?.engine ||
    null
);

const rules: FormRules = {
  template: {
    required: true,
    type: "number",
    message: "请选择任务模板",
    trigger: "change"
  },
  cron: { required: true, message: "请填写 Cron 表达式", trigger: "blur" },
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
      engine: item.engine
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

function onTemplateChange() {
  form.target_hosts = [];
}

function openCreate() {
  editing.value = null;
  form.template = null;
  form.name = "";
  form.cron = "0 2 * * *";
  form.timezone = "Asia/Shanghai";
  form.enabled = true;
  form.overlap_policy = "skip";
  form.input_overrides = {};
  form.target_hosts = [];
  dialog.value = true;
}

function openEdit(row: TaskSchedule) {
  editing.value = row;
  form.template = row.template;
  form.name = row.name || "";
  form.cron = row.cron;
  form.timezone = row.timezone;
  form.enabled = row.enabled;
  form.overlap_policy = row.overlap_policy;
  form.input_overrides = row.input_overrides || {};
  form.target_hosts = (row.target_hosts || []).map(item => ({ ...item }));
  dialog.value = true;
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  saving.value = true;
  try {
    const payload: Partial<TaskSchedule> = {
      template: form.template!,
      name: form.name.trim(),
      cron: form.cron.trim(),
      timezone: form.timezone,
      enabled: form.enabled,
      overlap_policy: form.overlap_policy as TaskSchedule["overlap_policy"],
      input_overrides: form.input_overrides || {},
      target_hosts:
        selectedTemplateEngine.value === "ansible"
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
    title: "任务模板",
    key: "template_name",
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
      :title="editing ? '编辑定时任务' : '新建定时任务'"
      style="width: 760px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="100px"
      >
        <n-grid :cols="2" :x-gap="20">
          <n-form-item-gi label="任务模板" path="template" :span="2">
            <n-select
              v-model:value="form.template"
              filterable
              placeholder="选择要定时执行的任务模板"
              :options="templateOptions"
              @update:value="onTemplateChange"
            />
          </n-form-item-gi>
          <n-form-item-gi
            v-if="selectedTemplateEngine === 'ansible'"
            label="目标主机"
            path="target_hosts"
            :span="2"
            required
          >
            <CmdbHostSelect v-model:value="form.target_hosts" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="名称">
            <n-input v-model:value="form.name" placeholder="选填" />
          </n-form-item-gi>
          <n-form-item-gi label="时区">
            <n-select
              v-model:value="form.timezone"
              :options="TIMEZONE_OPTIONS"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Cron" path="cron">
            <n-input v-model:value="form.cron" placeholder="分 时 日 月 周" />
          </n-form-item-gi>
          <n-form-item-gi label="重叠策略">
            <n-select
              v-model:value="form.overlap_policy"
              :options="OVERLAP_OPTIONS"
            />
          </n-form-item-gi>
          <n-form-item-gi label="启用">
            <n-switch v-model:value="form.enabled" size="small" />
          </n-form-item-gi>
        </n-grid>
        <div class="cron-hint">
          5 段 Cron：分钟 小时 日 月 星期，例如
          <code>0 2 * * *</code> 每天 02:00，<code>*/30 * * * *</code> 每 30
          分钟。
        </div>
        <n-form-item label="变量覆盖" label-placement="top">
          <JsonEditor v-model="form.input_overrides" height="160px" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="dialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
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

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.cron-hint {
  margin: -4px 0 12px;
  font-size: 12px;
  color: var(--text-secondary);
}

.cron-hint code {
  padding: 1px 4px;
  background: var(--primary-light);
  border-radius: 4px;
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
