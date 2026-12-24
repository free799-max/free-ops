<script setup lang="ts">
import { computed, h, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import { useUserStoreHook } from "@/store/modules/user";
import {
  OVERLAP_POLICY_LABELS,
  taskFlows,
  type TaskFlow
} from "@/api/task";
import { formatTime } from "../../helpers";
import { loadTaskProjectOptions, taskProjectOptions } from "../../options";
import RunFlowDialog from "./RunFlowDialog.vue";
import FlowRunDetailDrawer from "./FlowRunDetailDrawer.vue";

defineOptions({ name: "FlowDefinitionPanel" });

const emit = defineEmits<{
  (e: "switch-runs", flowId?: number): void;
}>();

const router = useRouter();
const route = useRoute();
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const rows = ref<TaskFlow[]>([]);
const loading = ref(false);
const keyword = ref("");
const projectFilter = ref<number | null>(null);
const enabledFilter = ref<string | null>(null);

const createVisible = ref(false);
const createSaving = ref(false);
const presetTemplate = ref<number | null>(null);
const createForm = reactive({
  project: null as number | null,
  name: "",
  code: "",
  description: ""
});

const runVisible = ref(false);
const runFlow = ref<TaskFlow | null>(null);
const detailVisible = ref(false);
const detailId = ref<number | null>(null);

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
    const res = await taskFlows.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      project: projectFilter.value || undefined,
      enabled: enabledFilter.value || undefined,
      ordering: "project_id,name"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载任务流失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function openCreate(templateId?: number | null) {
  presetTemplate.value = templateId || null;
  createForm.project = projectFilter.value;
  createForm.name = "";
  createForm.code = "";
  createForm.description = "";
  createVisible.value = true;
}

async function submitCreate() {
  if (!createForm.project) {
    message("请选择所属项目", { type: "warning" });
    return;
  }
  if (!createForm.name.trim()) {
    message("请填写任务流名称", { type: "warning" });
    return;
  }
  createSaving.value = true;
  try {
    const payload: Partial<TaskFlow> = {
      project: createForm.project,
      name: createForm.name.trim(),
      description: createForm.description.trim()
    };
    if (createForm.code.trim()) payload.code = createForm.code.trim();
    const res = await taskFlows.create(payload);
    createVisible.value = false;
    message("已创建草稿，进入编排设计", { type: "success" });
    const query = presetTemplate.value
      ? { template: presetTemplate.value }
      : undefined;
    router.push({ path: `/task/flows/${res.data.id}/design`, query });
  } catch (e: any) {
    message(e?.message || "创建失败", { type: "error" });
  } finally {
    createSaving.value = false;
  }
}

function openDesign(row: TaskFlow) {
  router.push({ path: `/task/flows/${row.id}/design` });
}

function openRun(row: TaskFlow) {
  if (!row.published_version) {
    message("请先设计并发布任务流", { type: "warning" });
    return;
  }
  runFlow.value = row;
  runVisible.value = true;
}

function openDetail(id: number) {
  detailId.value = id;
  detailVisible.value = true;
}

async function toggleEnabled(row: TaskFlow, value: boolean) {
  try {
    await taskFlows.update(row.id, { enabled: value });
    row.enabled = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

async function remove(row: TaskFlow) {
  try {
    await taskFlows.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

watch(
  () => route.query.create,
  value => {
    if (value) openCreate(Number(route.query.template) || null);
  }
);

onMounted(async () => {
  await loadTaskProjectOptions();
  await load();
  if (route.query.create) openCreate(Number(route.query.template) || null);
});

function actionButton(label: string, onClick: () => void, type = "primary") {
  return h(
    NButton,
    { size: "tiny", text: true, type: type as any, onClick },
    { default: () => label }
  );
}

const columns = computed<DataTableColumns<TaskFlow>>(() => [
  {
    title: "任务流名称",
    key: "name",
    minWidth: 180,
    render: row =>
      h(
        NButton,
        { text: true, type: "primary", onClick: () => emit("switch-runs", row.id) },
        { default: () => row.name }
      )
  },
  { title: "编码", key: "code", minWidth: 130, ellipsis: { tooltip: true } },
  { title: "项目", key: "project_name", width: 120 },
  {
    title: "版本状态",
    key: "published_version",
    width: 130,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type: row.published_version ? "success" : "warning"
        },
        {
          default: () =>
            row.published_version_number
              ? `已发布 v${row.published_version_number}`
              : "未发布草稿"
        }
      )
  },
  {
    title: "节点数",
    key: "nodes",
    width: 80,
    render: row => row.graph?.nodes?.length || 0
  },
  {
    title: "重叠策略",
    key: "overlap_policy",
    width: 110,
    render: row => OVERLAP_POLICY_LABELS[row.overlap_policy] || row.overlap_policy
  },
  {
    title: "启用",
    key: "enabled",
    width: 76,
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
    width: 168,
    render: row => formatTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 230,
    fixed: "right",
    render: row => {
      const actionNodes: any[] = [
        actionButton("设计", () => openDesign(row))
      ];
      if (isAdmin.value) actionNodes.push(actionButton("执行", () => openRun(row)));
      actionNodes.push(actionButton("记录", () => emit("switch-runs", row.id)));
      if (isAdmin.value) {
        actionNodes.push(
          actionButton("定时", () =>
            router.push({ path: "/task/schedules", query: { flow: row.id } })
          )
        );
        actionNodes.push(
          h(
            NPopconfirm,
            { onPositiveClick: () => remove(row) },
            {
              trigger: () => actionButton("删除", () => {}, "error"),
              default: () => `确认删除任务流「${row.name}」？有历史实例的任务流不可删除。`
            }
          )
        );
      }
      return h("div", { class: "action-links" }, actionNodes);
    }
  }
]);
</script>

<template>
  <div class="panel">
    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="搜索名称 / 编码 / 描述"
        style="width: 220px"
        @keyup.enter="() => { pagination.page = 1; load(); }"
        @clear="() => { pagination.page = 1; load(); }"
      />
      <n-select
        v-model:value="projectFilter"
        clearable
        size="small"
        placeholder="项目"
        style="width: 160px"
        :options="taskProjectOptions"
        @update:value="() => { pagination.page = 1; load(); }"
      />
      <n-select
        v-model:value="enabledFilter"
        clearable
        size="small"
        placeholder="启停状态"
        style="width: 120px"
        :options="[
          { label: '启用', value: 'true' },
          { label: '停用', value: 'false' }
        ]"
        @update:value="() => { pagination.page = 1; load(); }"
      />
      <n-button size="small" @click="pagination.page = 1; load()">查询</n-button>
      <div class="toolbar-right">
        <n-button
          v-if="isAdmin"
          type="primary"
          size="small"
          @click="openCreate()"
        >
          新建任务流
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
      :scroll-x="1250"
      striped
    />

    <n-modal
      v-model:show="createVisible"
      preset="card"
      title="新建任务流"
      style="width: 520px; max-width: 92vw"
    >
      <n-form label-placement="top">
        <n-form-item label="所属项目" required>
          <n-select
            v-model:value="createForm.project"
            :options="taskProjectOptions"
            placeholder="选择项目"
          />
        </n-form-item>
        <n-form-item label="任务流名称" required>
          <n-input
            v-model:value="createForm.name"
            placeholder="如：云服务器自动交付"
            maxlength="128"
          />
        </n-form-item>
        <n-form-item label="编码（可选）">
          <n-input
            v-model:value="createForm.code"
            placeholder="留空自动生成，如 vm_delivery"
            maxlength="64"
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="createForm.description"
            type="textarea"
            :rows="2"
            placeholder="用途说明"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="createVisible = false">取消</n-button>
          <n-button type="primary" :loading="createSaving" @click="submitCreate">
            创建并编排
          </n-button>
        </div>
      </template>
    </n-modal>

    <run-flow-dialog
      v-model:show="runVisible"
      :flow="runFlow"
      @created="run => openDetail(run.id)"
    />
    <flow-run-detail-drawer
      v-model:show="detailVisible"
      :run-id="detailId"
      @open-run="id => (detailId = id)"
      @updated="load"
    />
  </div>
</template>

<style scoped>
.panel {
  min-width: 0;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
}

.toolbar-right {
  margin-left: auto;
}

.action-links {
  display: flex;
  gap: 8px;
  align-items: center;
}

.modal-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

:deep(.action-links .n-button) {
  font-size: 12px;
}
</style>
