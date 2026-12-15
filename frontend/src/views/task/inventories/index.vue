<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import {
  NAlert,
  NButton,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NSelect,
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
  INVENTORY_TYPE_LABELS,
  taskInventories,
  type TaskInventory,
  type TaskInventoryType
} from "@/api/task";
import { formatTime } from "../helpers";
import { loadTaskProjectOptions, taskProjectOptions } from "../options";

defineOptions({ name: "TaskInventories" });

const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const TYPE_OPTIONS = (
  Object.keys(INVENTORY_TYPE_LABELS) as TaskInventoryType[]
).map(value => ({ label: INVENTORY_TYPE_LABELS[value], value }));

const TYPE_TAG: Record<TaskInventoryType, "default" | "info" | "warning"> = {
  static: "info",
  dynamic: "warning",
  cmdb: "default"
};

const rows = ref<TaskInventory[]>([]);
const loading = ref(false);
const keyword = ref("");
const projectFilter = ref<number | null>(null);
const typeFilter = ref<TaskInventoryType | null>(null);

const dialog = ref(false);
const editing = ref<TaskInventory | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = reactive({
  project: null as number | null,
  name: "",
  inventory_type: "static" as TaskInventoryType,
  content: "",
  cmdb_query: {} as Record<string, any>
});

const rules: FormRules = {
  project: {
    required: true,
    type: "number",
    message: "请选择项目",
    trigger: "change"
  },
  name: { required: true, message: "请填写清单名称", trigger: "blur" }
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

async function load() {
  loading.value = true;
  try {
    const res = await taskInventories.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      project: projectFilter.value || undefined,
      inventory_type: typeFilter.value || undefined,
      ordering: "project_id,name"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载主机清单失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

function openCreate() {
  editing.value = null;
  form.project = projectFilter.value;
  form.name = "";
  form.inventory_type = "static";
  form.content = "";
  form.cmdb_query = {};
  dialog.value = true;
}

function openEdit(row: TaskInventory) {
  editing.value = row;
  form.project = row.project;
  form.name = row.name;
  form.inventory_type = row.inventory_type;
  form.content = row.content || "";
  form.cmdb_query = row.cmdb_query || {};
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
    const payload: Partial<TaskInventory> = {
      project: form.project!,
      name: form.name.trim(),
      inventory_type: form.inventory_type,
      content: form.content,
      cmdb_query: form.inventory_type === "cmdb" ? form.cmdb_query || {} : {}
    };
    if (editing.value) {
      await taskInventories.update(editing.value.id, payload);
    } else {
      await taskInventories.create(payload);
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

async function remove(row: TaskInventory) {
  try {
    await taskInventories.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns = computed<DataTableColumns<TaskInventory>>(() => [
  { title: "清单名称", key: "name", width: 160 },
  { title: "项目", key: "project_name", width: 140 },
  {
    title: "类型",
    key: "inventory_type",
    width: 110,
    render: row =>
      h(
        NTag,
        { size: "small", bordered: false, type: TYPE_TAG[row.inventory_type] },
        { default: () => INVENTORY_TYPE_LABELS[row.inventory_type] }
      )
  },
  {
    title: "内容",
    key: "content",
    minWidth: 280,
    ellipsis: { tooltip: true },
    render: row => {
      if (row.inventory_type === "cmdb") {
        return JSON.stringify(row.cmdb_query || {});
      }
      return (row.content || "").replace(/\s+/g, " ").slice(0, 120) || "-";
    }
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
    width: 100,
    align: "center",
    render: row => {
      if (!isAdmin.value) return "-";
      return h("div", { class: "action-cell" }, [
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
            default: () => `确认删除清单「${row.name}」？`,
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

onMounted(async () => {
  await loadTaskProjectOptions();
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
        placeholder="搜索清单名称"
        style="width: 220px"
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
        v-model:value="typeFilter"
        clearable
        size="small"
        placeholder="类型"
        style="width: 130px"
        :options="TYPE_OPTIONS"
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
          新建主机清单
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
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑主机清单' : '新建主机清单'"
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
        <n-form-item label="项目" path="project">
          <n-select
            v-model:value="form.project"
            placeholder="选择项目"
            :options="taskProjectOptions"
          />
        </n-form-item>
        <n-form-item label="清单名称" path="name">
          <n-input v-model:value="form.name" placeholder="如 生产主机" />
        </n-form-item>
        <n-form-item label="类型">
          <n-select
            v-model:value="form.inventory_type"
            :options="TYPE_OPTIONS"
          />
        </n-form-item>
        <template v-if="form.inventory_type === 'cmdb'">
          <n-alert type="warning" :bordered="false" size="small">
            CMDB 动态清单将在下一阶段接入，目前保存后执行会明确报错。
          </n-alert>
          <n-form-item label="查询条件" label-placement="top">
            <JsonEditor v-model="form.cmdb_query" height="160px" />
          </n-form-item>
        </template>
        <template v-else>
          <n-form-item
            :label="form.inventory_type === 'dynamic' ? '脚本内容' : '清单内容'"
            label-placement="top"
          >
            <n-input
              v-model:value="form.content"
              type="textarea"
              :rows="14"
              class="mono-input"
              :placeholder="
                form.inventory_type === 'dynamic'
                  ? '#!/usr/bin/env python3\n# 输出 JSON 的可执行 inventory 脚本'
                  : '[web]\nweb01 ansible_host=10.0.0.11'
              "
            />
          </n-form-item>
        </template>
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
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.mono-input :deep(textarea) {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, monospace);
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
