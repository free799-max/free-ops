<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  NButton,
  NInput,
  NPopconfirm,
  NSelect,
  NSwitch,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useUserStoreHook } from "@/store/modules/user";
import {
  ENGINE_LABELS,
  ENGINE_TAG_TYPE,
  REF_POLICY_LABELS,
  taskTemplates,
  type TaskEngine,
  type TaskRun,
  type TaskTemplate
} from "@/api/task";
import { formatTime } from "../helpers";
import { loadTaskProjectOptions, taskProjectOptions } from "../options";
import TemplateEditorDrawer from "../components/TemplateEditorDrawer.vue";
import RunTaskDialog from "../components/RunTaskDialog.vue";

defineOptions({ name: "TaskTemplates" });

const router = useRouter();
const route = useRoute();
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const ENGINE_OPTIONS = (Object.keys(ENGINE_LABELS) as TaskEngine[]).map(
  value => ({ label: ENGINE_LABELS[value], value })
);

const rows = ref<TaskTemplate[]>([]);
const loading = ref(false);
const keyword = ref("");
const projectFilter = ref<number | null>(Number(route.query.project) || null);
const engineFilter = ref<TaskEngine | null>(null);
const enabledFilter = ref<string | null>(null);

const editorVisible = ref(false);
const editingTemplate = ref<TaskTemplate | null>(null);
const runVisible = ref(false);
const runTemplate = ref<TaskTemplate | null>(null);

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

async function load() {
  loading.value = true;
  try {
    const res = await taskTemplates.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      project: projectFilter.value || undefined,
      engine: engineFilter.value || undefined,
      enabled: enabledFilter.value || undefined,
      ordering: "project_id,name"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载任务模板失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

function openCreate() {
  editingTemplate.value = null;
  editorVisible.value = true;
}

function openEdit(row: TaskTemplate) {
  editingTemplate.value = row;
  editorVisible.value = true;
}

function openRun(row: TaskTemplate) {
  if (!row.enabled) {
    message("请先启用任务模板", { type: "warning" });
    return;
  }
  runTemplate.value = row;
  runVisible.value = true;
}

function onRunCreated(run: TaskRun) {
  if (!run?.id) return;
  const query = run.template ? { template: String(run.template) } : {};
  router.push({ path: "/task/list", query });
}

function openRuns(row: TaskTemplate) {
  router.push({ path: "/task/list", query: { template: String(row.id) } });
}

async function toggleEnabled(row: TaskTemplate, value: boolean) {
  try {
    await taskTemplates.update(row.id, { enabled: value });
    row.enabled = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

async function remove(row: TaskTemplate) {
  try {
    await taskTemplates.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const PlayIcon = useRenderIcon("ri:play-circle-line");
const ScheduleIcon = useRenderIcon("ri:time-line");
const HistoryIcon = useRenderIcon("ri:file-list-3-line");
const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

function iconButton(options: {
  icon: any;
  tip: string;
  type?: "primary" | "error" | "default";
  onClick: () => void;
}) {
  return h(
    NTooltip,
    { trigger: "hover" },
    {
      default: () => options.tip,
      trigger: () =>
        h(
          NButton,
          {
            quaternary: true,
            circle: true,
            size: "small",
            type: options.type || "default",
            onClick: options.onClick
          },
          { icon: () => h(options.icon) }
        )
    }
  );
}

const columns = computed<DataTableColumns<TaskTemplate>>(() => [
  {
    title: "模板名称",
    key: "name",
    minWidth: 170,
    render: row =>
      h(
        NButton,
        {
          text: true,
          type: "primary",
          style: "font-size: 12px",
          onClick: () => openRuns(row)
        },
        { default: () => row.name }
      )
  },
  { title: "项目", key: "project_name", width: 120 },
  {
    title: "引擎",
    key: "engine",
    width: 110,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: ENGINE_TAG_TYPE[row.engine]
        },
        { default: () => ENGINE_LABELS[row.engine] || row.engine }
      )
  },
  {
    title: "仓库版本 / 模块",
    key: "repository_name",
    minWidth: 190,
    render: row =>
      row.engine === "internal"
        ? [...new Set(row.internal_actions.map(item => item.module))].join("、")
        : `${row.repository_name} · ${REF_POLICY_LABELS[row.ref_policy]} ${row.ref}`
  },
  {
    title: "入口",
    key: "entrypoint",
    render: row => (row.engine === "internal" ? "运行时传参" : row.entrypoint),
    minWidth: 180,
    ellipsis: { tooltip: true }
  },
  {
    title: "环境",
    key: "environment_name",
    width: 110,
    render: row => row.environment_name || "-"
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
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => formatTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 164,
    className: "ops-col",
    align: "center",
    fixed: "right",
    render: row => {
      if (!isAdmin.value) {
        return h("div", { class: "action-cell" }, [
          iconButton({
            icon: HistoryIcon,
            tip: "执行记录",
            type: "primary",
            onClick: () => openRuns(row)
          })
        ]);
      }
      return h("div", { class: "action-cell" }, [
        iconButton({
          icon: PlayIcon,
          tip: "执行",
          type: "primary",
          onClick: () => openRun(row)
        }),
        iconButton({
          icon: HistoryIcon,
          tip: "执行记录",
          type: "primary",
          onClick: () => openRuns(row)
        }),
        iconButton({
          icon: ScheduleIcon,
          tip: "定时任务",
          type: "primary",
          onClick: () =>
            router.push({
              path: "/task/schedules",
              query: { template: row.id }
            })
        }),
        iconButton({
          icon: EditIcon,
          tip: "编辑",
          type: "primary",
          onClick: () => openEdit(row)
        }),
        row.engine === "internal"
          ? null
          : h(
              NPopconfirm,
              { onPositiveClick: () => remove(row) },
              {
                default: () =>
                  `确认删除模板「${row.name}」？已有执行记录会保留。`,
                trigger: () =>
                  iconButton({
                    icon: DeleteIcon,
                    tip: "删除",
                    type: "error",
                    onClick: () => {}
                  })
              }
            )
      ]);
    }
  }
]);

onMounted(async () => {
  await loadTaskProjectOptions();
  load();
  if (!isAdmin.value) return;
  if (Number(route.query.edit)) {
    try {
      openEdit((await taskTemplates.get(Number(route.query.edit))).data);
    } catch (e) {
      message((e as Error).message, { type: "error" });
    }
  }
});
</script>

<template>
  <div class="page">
    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="搜索模板名称 / 入口"
        style="width: 240px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-select
        v-model:value="projectFilter"
        clearable
        size="small"
        placeholder="项目"
        style="width: 160px"
        :options="taskProjectOptions"
        @update:value="search"
      />
      <n-select
        v-model:value="engineFilter"
        clearable
        size="small"
        placeholder="引擎"
        style="width: 130px"
        :options="ENGINE_OPTIONS"
        @update:value="search"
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
          新建模板
        </n-button>
      </div>
    </div>

    <n-data-table
      remote
      size="small"
      :scroll-x="1290"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      striped
    />

    <TemplateEditorDrawer
      v-model:show="editorVisible"
      :template="editingTemplate"
      :default-project="projectFilter"
      @saved="load"
    />
    <RunTaskDialog
      v-model:show="runVisible"
      :template="runTemplate"
      @created="onRunCreated"
    />
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  min-width: 0;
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

.toolbar-right {
  margin-left: auto;
}

.action-cell {
  display: flex;
  gap: 3px;
  align-items: center;
  justify-content: center;
}

.page :deep(.ops-col) {
  padding-right: 6px !important;
  padding-left: 6px !important;
}

.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  font-size: 12px;
}

.page :deep(.n-data-table-wrapper) {
  flex: 1;
  min-width: 0;
  min-height: 0;
}

.page :deep(.n-data-table__pagination) {
  /* 避开右下角的助手悬浮按钮 */
  padding-right: 48px;
}
</style>
