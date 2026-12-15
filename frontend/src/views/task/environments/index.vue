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
  NTooltip,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useUserStoreHook } from "@/store/modules/user";
import JsonEditor from "@/components/JsonEditor/index.vue";
import { taskEnvironments, type TaskEnvironment } from "@/api/task";
import { formatTime } from "../helpers";
import { loadTaskProjectOptions, taskProjectOptions } from "../options";

defineOptions({ name: "TaskEnvironments" });

const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const rows = ref<TaskEnvironment[]>([]);
const loading = ref(false);
const keyword = ref("");
const projectFilter = ref<number | null>(null);

const dialog = ref(false);
const editing = ref<TaskEnvironment | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = reactive({
  project: null as number | null,
  name: "",
  description: "",
  variables: {} as Record<string, any>
});

const rules: FormRules = {
  project: {
    required: true,
    type: "number",
    message: "请选择项目",
    trigger: "change"
  },
  name: { required: true, message: "请填写环境名称", trigger: "blur" }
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
    const res = await taskEnvironments.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      project: projectFilter.value || undefined,
      ordering: "project_id,name"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载环境变量集失败", { type: "error" });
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
  form.description = "";
  form.variables = {};
  dialog.value = true;
}

function openEdit(row: TaskEnvironment) {
  editing.value = row;
  form.project = row.project;
  form.name = row.name;
  form.description = row.description || "";
  form.variables = row.variables || {};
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
    const payload: Partial<TaskEnvironment> = {
      project: form.project!,
      name: form.name.trim(),
      description: form.description.trim(),
      variables: form.variables || {}
    };
    if (editing.value) {
      await taskEnvironments.update(editing.value.id, payload);
    } else {
      await taskEnvironments.create(payload);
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

async function remove(row: TaskEnvironment) {
  try {
    await taskEnvironments.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns = computed<DataTableColumns<TaskEnvironment>>(() => [
  { title: "环境名称", key: "name", width: 160 },
  { title: "项目", key: "project_name", width: 140 },
  {
    title: "变量",
    key: "variables",
    minWidth: 260,
    render: row => {
      const keys = Object.keys(row.variables || {});
      return keys.length ? keys.join(", ") : "-";
    }
  },
  {
    title: "描述",
    key: "description",
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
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
            default: () => `确认删除环境「${row.name}」？`,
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
        placeholder="搜索名称 / 描述"
        style="width: 240px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-select
        v-model:value="projectFilter"
        clearable
        size="small"
        placeholder="项目"
        style="width: 180px"
        :options="taskProjectOptions"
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
          新建环境变量集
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
      :title="editing ? '编辑环境变量集' : '新建环境变量集'"
      style="width: 720px"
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
        <n-form-item label="环境名称" path="name">
          <n-input v-model:value="form.name" placeholder="如 prod / staging" />
        </n-form-item>
        <n-form-item label="描述">
          <n-input v-model:value="form.description" placeholder="选填" />
        </n-form-item>
        <n-form-item label="变量" label-placement="top">
          <JsonEditor v-model="form.variables" height="220px" />
        </n-form-item>
      </n-form>
      <div class="form-hint">
        变量会注入 Ansible extra vars / Terraform tfvars；敏感值请写成
        <code>secret://&lt;id&gt;</code>，执行时从密钥库解析，明文不会落库。
      </div>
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

.form-hint {
  margin-top: 8px;
  font-size: 12px;
  color: var(--text-secondary);
}

.form-hint code {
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
