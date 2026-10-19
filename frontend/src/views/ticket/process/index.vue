<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import {
  createProcess,
  deleteProcess,
  getCategories,
  getProcesses,
  updateProcess,
  type TicketCategory,
  type TicketProcess
} from "@/api/ticket";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";

defineOptions({ name: "TicketProcess" });

const router = useRouter();

const filters = reactive({
  category: null as number | null,
  is_active: null as string | null,
  search: ""
});

const categories = ref<TicketCategory[]>([]);

async function loadCategories() {
  try {
    const r = await getCategories();
    categories.value = r.data || [];
  } catch {
    // 筛选项加载失败不阻断页面
  }
}

const rows = ref<TicketProcess[]>([]);
const loading = ref(false);

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
  onUpdatePage(p: number) {
    pagination.page = p;
    load();
  },
  onUpdatePageSize(s: number) {
    pagination.pageSize = s;
    pagination.page = 1;
    load();
  }
});

async function load() {
  loading.value = true;
  try {
    const r = await getProcesses({
      category: filters.category ?? undefined,
      is_active: filters.is_active ?? undefined,
      search: filters.search.trim() || undefined,
      page: pagination.page,
      page_size: pagination.pageSize
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch {
    // 加载失败由空态兜底
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

// ---------------- 新建 / 编辑基本信息 ----------------

const dialog = ref(false);
const editing = ref<TicketProcess | null>(null);
const form = reactive({
  name: "",
  category: null as number | null,
  description: ""
});

function openCreate() {
  editing.value = null;
  form.name = "";
  form.category = null;
  form.description = "";
  dialog.value = true;
}

function openEdit(row: TicketProcess) {
  editing.value = row;
  form.name = row.name;
  form.category = row.category;
  form.description = row.description || "";
  dialog.value = true;
}

async function save() {
  if (!form.name.trim() || !form.category) {
    message("请填写名称并选择分类", { type: "warning" });
    return;
  }
  try {
    if (editing.value) {
      await updateProcess(editing.value.id, {
        name: form.name.trim(),
        category: form.category,
        description: form.description.trim()
      });
    } else {
      await createProcess({
        name: form.name.trim(),
        category: form.category,
        description: form.description.trim()
      });
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  }
}

async function remove(row: TicketProcess) {
  await deleteProcess(row.id);
  message("已删除", { type: "success" });
  load();
}

async function toggleActive(row: TicketProcess, value: boolean) {
  await updateProcess(row.id, { is_active: value });
  row.is_active = value;
  message(value ? "已启用" : "已停用", { type: "success" });
}

function goDesign(row: TicketProcess) {
  router.push(`/ticket/process/design?id=${row.id}`);
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DesignIcon = useRenderIcon("ri:flow-chart");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");
const SearchIcon = useRenderIcon("ri:search-line", {
  width: "14px",
  height: "14px"
});

const columns: DataTableColumns<TicketProcess> = [
  {
    title: "流程名称",
    key: "name",
    minWidth: 160,
    ellipsis: { tooltip: true }
  },
  {
    title: "分类",
    key: "category_name",
    width: 120,
    align: "center",
    render: row => row.category_name || "-"
  },
  {
    title: "版本",
    key: "version",
    width: 80,
    align: "center",
    render: row =>
      h(
        NTag,
        { size: "small", bordered: false },
        { default: () => `v${row.version}` }
      )
  },
  {
    title: "描述",
    key: "description",
    minWidth: 200,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "状态",
    key: "is_active",
    width: 80,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.is_active,
        "onUpdate:value": (v: boolean) => toggleActive(row, v)
      })
  },
  { title: "创建人", key: "created_by_name", width: 100, align: "center" },
  {
    title: "更新时间",
    key: "updated_at",
    width: 150,
    render: row => dayjs(row.updated_at).format("YYYY-MM-DD HH:mm")
  },
  {
    title: "操作",
    key: "actions",
    width: 130,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "设计流程",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => goDesign(row)
                },
                { icon: () => h(DesignIcon) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "编辑基本信息",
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
            default: () => "确认删除该流程？",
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
      ])
  }
];

onMounted(() => {
  loadCategories();
  load();
});
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>流程定义</h2>
      <n-button type="primary" size="small" @click="openCreate">
        新建流程
      </n-button>
    </div>

    <div class="toolbar">
      <div class="toolbar-filters">
        <n-select
          v-model:value="filters.category"
          clearable
          filterable
          size="small"
          :options="categories.map(c => ({ label: c.name, value: c.id }))"
          placeholder="分类"
          class="f-category"
          @update:value="search"
        />
        <n-select
          v-model:value="filters.is_active"
          clearable
          size="small"
          :options="[
            { label: '启用', value: 'true' },
            { label: '停用', value: 'false' }
          ]"
          placeholder="状态"
          class="f-status"
          @update:value="search"
        />
        <n-input
          v-model:value="filters.search"
          clearable
          size="small"
          placeholder="搜索流程名称"
          class="f-search"
          @keyup.enter="search"
          @clear="search"
        />
      </div>
      <div class="toolbar-actions">
        <n-button
          size="small"
          type="primary"
          :render-icon="() => h(SearchIcon)"
          @click="search"
        >
          查询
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
      :scroll-x="1100"
      striped
      flex-height
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑流程' : '新建流程'"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="流程名称" :show-require-mark="true">
          <n-input v-model:value="form.name" placeholder="如 服务器申请流程" />
        </n-form-item>
        <n-form-item label="所属分类" :show-require-mark="true">
          <n-select
            v-model:value="form.category"
            :options="categories.map(c => ({ label: c.name, value: c.id }))"
            filterable
            placeholder="选择分类"
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :autosize="{ minRows: 2 }"
            placeholder="流程用途说明"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="dialog = false">取消</n-button>
          <n-button type="primary" @click="save">保存</n-button>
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

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.page-header h2 {
  margin: 0;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 12px;
}

.toolbar-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.f-category {
  width: 150px;
}

.f-status {
  width: 100px;
}

.f-search {
  width: 190px;
}

.toolbar-actions {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.page :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>
