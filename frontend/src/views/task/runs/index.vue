<script setup lang="ts">
import {
  computed,
  h,
  onBeforeUnmount,
  onMounted,
  reactive,
  ref,
  watch,
  type Component
} from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  NButton,
  NPopconfirm,
  NSelect,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { useConfirm } from "@/utils/confirm";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useUserStoreHook } from "@/store/modules/user";
import {
  RUN_ENGINES,
  POOL_LABELS,
  retryTaskRun,
  ENGINE_TAG_TYPE,
  RUN_MODE_LABELS,
  RUN_STATUS_LABELS,
  RUN_STATUS_TAG_TYPE,
  TRIGGER_LABELS,
  cancelTaskRun,
  taskRuns,
  taskTemplates,
  type RunEngine,
  type TaskRun,
  type TaskRunPrefill,
  type TaskRunStatus,
  type TaskTemplate,
  type TaskTriggerType
} from "@/api/task";
import { formatDuration, formatTime, isRunActive } from "../helpers";
import { loadTaskProjectOptions, taskProjectOptions } from "../options";
import RunDetailDrawer from "../components/RunDetailDrawer.vue";
import RunTaskDialog from "../components/RunTaskDialog.vue";

defineOptions({ name: "TaskList" });

const route = useRoute();
const router = useRouter();
const confirm = useConfirm();
const poolFilter = ref(
  typeof route.query.pool === "string" ? route.query.pool : null
);
const workerFilter = ref(
  typeof route.query.worker_id === "string" ? route.query.worker_id : null
);
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const ENGINE_OPTIONS = (Object.keys(RUN_ENGINES) as RunEngine[]).map(value => ({
  label: RUN_ENGINES[value],
  value
}));

const STATUS_OPTIONS = (Object.keys(RUN_STATUS_LABELS) as TaskRunStatus[]).map(
  value => ({ label: RUN_STATUS_LABELS[value], value })
);

const TRIGGER_OPTIONS = (Object.keys(TRIGGER_LABELS) as TaskTriggerType[]).map(
  value => ({ label: TRIGGER_LABELS[value], value })
);

const rows = ref<TaskRun[]>([]);
const loading = ref(false);
const projectFilter = ref<number | null>(null);
const templateFilter = ref<number | null>(null);
const engineFilter = ref<RunEngine | null>(null);
const statusFilter = ref<TaskRunStatus | null>(null);
const triggerFilter = ref<TaskTriggerType | null>(null);
const templateOptions = ref<Array<{ label: string; value: number }>>([]);

const detailVisible = ref(false);
const detailRunId = ref<number | null>(null);
const runVisible = ref(false);
const runTemplate = ref<TaskTemplate | null>(null);
const runInitial = ref<TaskRunPrefill | null>(null);
const retryLoading = ref(false);
let refreshTimer: ReturnType<typeof setInterval> | null = null;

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
      value: item.id
    }));
  } catch {
    templateOptions.value = [];
  }
}

async function load(silent = false) {
  if (!silent) loading.value = true;
  try {
    const res = await taskRuns.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      pool: poolFilter.value || undefined,
      worker_id: workerFilter.value || undefined,
      project: projectFilter.value || undefined,
      template: templateFilter.value || undefined,
      engine: engineFilter.value || undefined,
      status: statusFilter.value || undefined,
      trigger_type: triggerFilter.value || undefined,
      ordering: "-id"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载执行记录失败", { type: "error" });
  } finally {
    if (!silent) loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

function openDetail(row: TaskRun) {
  detailRunId.value = row.id;
  detailVisible.value = true;
}

async function cancel(row: TaskRun) {
  try {
    await cancelTaskRun(row.id);
    message("已请求取消", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "取消失败", { type: "error" });
  }
}

function retry(row: TaskRun) {
  const sync = !!row.sync_run_id;
  if (sync && row.input_snapshot.provider === "inventory") {
    router.push({
      path: "/cmdb/sync/discovery",
      query: { source: row.input_snapshot.source_id, retry: row.id }
    });
    return;
  }
  confirm({
    title: "重试任务 #" + row.id,
    content: sync
      ? "将按当前模板重新采集，自动更新已有资产。新资源需在「资产发现」确认导入。"
      : row.engine === "jenkins_logs"
        ? "将处理当前到期的发布记录。已归档或无法匹配的历史构建会自动跳过。"
        : row.engine === "monitor_check"
          ? "将按当前监控配置刷新状态并重新求值告警，可能发送通知。"
          : "将沿用本次输入、目标和版本引用，使用当前模板重新执行。请确认可以重复执行。",
    danger: false,
    positiveText: "确认重试",
    onConfirm: async () => {
      retryLoading.value = true;
      try {
        const res = await retryTaskRun(row.id);
        message("重试已入队", { type: "success" });
        onRunCreated(res.data);
      } catch (e) {
        message((e as Error).message, { type: "error" });
      } finally {
        retryLoading.value = false;
      }
    }
  });
}

async function adjust(row: TaskRun) {
  if (!row.template) {
    message("任务模板已删除，无法重试", { type: "warning" });
    return;
  }
  retryLoading.value = true;
  try {
    const res = await taskTemplates.get(row.template);
    runTemplate.value = res.data;
    runInitial.value = {
      mode: row.mode,
      inputs: Object.fromEntries(
        Object.entries(row.inputs || {}).filter(
          ([, v]) => !JSON.stringify(v).includes('"***"')
        )
      ),
      targetHosts: row.target_hosts || [],
      ref: row.ref || null,
      debug: row.debug
    };
    runVisible.value = true;
  } catch (e: any) {
    message(e?.message || "加载任务模板失败", { type: "error" });
  } finally {
    retryLoading.value = false;
  }
}

function onRunCreated(run: TaskRun) {
  load();
  if (run?.id) {
    detailRunId.value = run.id;
    detailVisible.value = true;
  }
}

const DetailIcon = useRenderIcon("ri:file-list-2-line");
const RetryIcon = useRenderIcon("ri:refresh-line");
const CancelIcon = useRenderIcon("ri:close-circle-line");

function iconAction(
  tip: string,
  type: "primary" | "warning",
  icon: Component,
  onClick?: () => void,
  disabled = false
) {
  return h(
    NTooltip,
    { trigger: "hover" },
    {
      default: () => tip,
      trigger: () =>
        h(
          NButton,
          {
            quaternary: true,
            circle: true,
            size: "small",
            type,
            onClick,
            disabled
          },
          { icon: () => h(icon) }
        )
    }
  );
}

const columns = computed<DataTableColumns<TaskRun>>(() => [
  {
    title: "ID",
    key: "id",
    width: 72,
    render: row =>
      h(
        NButton,
        { text: true, type: "primary", onClick: () => openDetail(row) },
        { default: () => `#${row.id}` }
      )
  },
  {
    title: "任务名称",
    key: "template_name",
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: row =>
      row.sync_run_id && row.input_snapshot.source_name
        ? `CMDB · 资产同步 · ${row.input_snapshot.source_name}`
        : row.template_name || "-"
  },
  {
    title: "引擎",
    key: "engine",
    width: 105,
    render: row =>
      row.engine
        ? h(
            NTag,
            {
              size: "small",
              bordered: false,
              type:
                row.engine === "monitor_check" || row.engine === "jenkins_logs"
                  ? "info"
                  : ENGINE_TAG_TYPE[row.engine]
            },
            { default: () => RUN_ENGINES[row.engine] || row.engine }
          )
        : "-"
  },
  {
    title: "模式",
    key: "mode",
    width: 95,
    render: row =>
      row.sync_run_id
        ? row.mode === "plan"
          ? "差异预览"
          : "自动更新"
        : RUN_MODE_LABELS[row.mode] || row.mode
  },
  {
    title: "状态",
    key: "status",
    width: 95,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: RUN_STATUS_TAG_TYPE[row.status]
        },
        { default: () => RUN_STATUS_LABELS[row.status] || row.status }
      )
  },
  {
    title: "触发",
    key: "trigger_type",
    width: 100,
    render: row => TRIGGER_LABELS[row.trigger_type] || row.trigger_type
  },
  {
    title: "工作池 / Worker",
    key: "worker_id",
    minWidth: 175,
    ellipsis: { tooltip: true },
    render: row =>
      [POOL_LABELS[row.pool] || row.pool, row.worker_id]
        .filter(Boolean)
        .join(" · ")
  },
  {
    title: "执行来源",
    key: "retry_of",
    minWidth: 120,
    ellipsis: { tooltip: true },
    render: row =>
      row.retry_of
        ? "重试 #" + row.retry_of
        : row.sync_run_id
          ? "批次 #" + row.sync_run_id
          : [row.ref, row.commit_sha?.slice(0, 8)]
              .filter(Boolean)
              .join(" · ") || "—"
  },
  {
    title: "开始时间",
    key: "started_at",
    width: 170,
    render: row => formatTime(row.started_at)
  },
  {
    title: "耗时",
    key: "duration",
    width: 90,
    render: row => formatDuration(row.started_at, row.finished_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 130,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        iconAction("详情", "primary", DetailIcon, () => openDetail(row)),
        isRunActive(row.status) && isAdmin.value
          ? h(
              NPopconfirm,
              { onPositiveClick: () => cancel(row) },
              {
                default: () => "确认取消该任务？",
                trigger: () => iconAction("取消", "warning", CancelIcon)
              }
            )
          : null,
        !isRunActive(row.status) && isAdmin.value
          ? iconAction(
              "重试",
              "primary",
              RetryIcon,
              () => retry(row),
              retryLoading.value
            )
          : null
      ])
  }
]);

onMounted(async () => {
  const id = Number(route.query.run);
  if (Number.isInteger(id) && id > 0) {
    detailRunId.value = id;
    detailVisible.value = true;
  }
  await loadTaskProjectOptions();
  await loadTemplateOptions();
  const templateQuery = Number(route.query.template);
  if (Number.isFinite(templateQuery) && templateQuery > 0) {
    templateFilter.value = templateQuery;
  }
  load();
  refreshTimer = setInterval(() => {
    if (!document.hidden) load(true);
  }, 5000);
});

watch(
  () => route.query.template,
  value => {
    const id = Number(value);
    const next = Number.isFinite(id) && id > 0 ? id : null;
    if (next === templateFilter.value) return;
    templateFilter.value = next;
    search();
  }
);

onBeforeUnmount(() => {
  if (refreshTimer) clearInterval(refreshTimer);
});

function clearTemplateFilter() {
  templateFilter.value = null;
  router.replace({ path: "/task/list" });
  search();
}
</script>

<template>
  <div class="page">
    <div class="toolbar">
      <n-select
        v-model:value="projectFilter"
        clearable
        size="small"
        placeholder="项目"
        style="width: 150px"
        :options="taskProjectOptions"
        @update:value="search"
      />
      <n-select
        v-model:value="templateFilter"
        clearable
        filterable
        size="small"
        placeholder="任务模板"
        style="width: 220px"
        :options="templateOptions"
        @update:value="search"
        @clear="clearTemplateFilter"
      />
      <n-select
        v-model:value="engineFilter"
        clearable
        size="small"
        placeholder="引擎"
        style="width: 120px"
        :options="ENGINE_OPTIONS"
        @update:value="search"
      />
      <n-select
        v-model:value="statusFilter"
        clearable
        size="small"
        placeholder="状态"
        style="width: 120px"
        :options="STATUS_OPTIONS"
        @update:value="search"
      />
      <n-select
        v-model:value="triggerFilter"
        clearable
        size="small"
        placeholder="触发方式"
        style="width: 130px"
        :options="TRIGGER_OPTIONS"
        @update:value="search"
      />
      <n-select
        v-model:value="poolFilter"
        clearable
        size="small"
        placeholder="工作池"
        style="width: 135px"
        :options="
          Object.entries(POOL_LABELS).map(([value, label]) => ({
            value,
            label
          }))
        "
        @update:value="search"
      />
      <n-tag
        v-if="workerFilter"
        closable
        @close="
          workerFilter = null;
          search();
        "
        >{{ workerFilter }}</n-tag
      >
      <n-button size="small" @click="search">刷新</n-button>
    </div>

    <n-data-table
      remote
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      :scroll-x="1400"
      striped
    />

    <RunTaskDialog
      v-model:show="runVisible"
      :template="runTemplate"
      :initial="runInitial"
      @created="onRunCreated"
    />

    <RunDetailDrawer
      v-model:show="detailVisible"
      :run-id="detailRunId"
      @updated="load"
      @retry="retry"
      @adjust="adjust"
    />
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
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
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
