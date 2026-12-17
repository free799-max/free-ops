<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import {
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NSelect,
  NSpace,
  NTag,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import {
  cloneWorkflow,
  disableWorkflow,
  publishWorkflow,
  workflowCategories,
  workflowDefinitions,
  workflowForms,
  type FormDefinition,
  type WorkflowCategory,
  type WorkflowDefinition
} from "@/api/workflow";
import { formatTime } from "@/views/ticket/helpers";

defineOptions({ name: "WorkflowDefinitions" });

const router = useRouter();
const rows = ref<WorkflowDefinition[]>([]);
const loading = ref(false);
const keyword = ref("");
const statusFilter = ref<string | null>(null);
const forms = ref<FormDefinition[]>([]);
const categories = ref<WorkflowCategory[]>([]);
const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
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

const STATUS_LABELS: Record<string, string> = {
  draft: "草稿",
  published: "已发布",
  disabled: "已停用",
  archived: "已归档"
};
const STATUS_TYPES: Record<string, "default" | "info" | "success" | "warning" | "error"> = {
  draft: "warning",
  published: "success",
  disabled: "default",
  archived: "default"
};

const formOptions = ref<Array<{ label: string; value: number }>>([]);
const categoryOptions = ref<Array<{ label: string; value: number }>>([]);

const columns: DataTableColumns<WorkflowDefinition> = [
  {
    title: "流程名称",
    key: "name",
    minWidth: 200,
    render: row =>
      h("div", { class: "name-cell" }, [
        h("span", { class: "name-main" }, row.name),
        h("span", { class: "name-sub" }, row.description || row.key)
      ])
  },
  {
    title: "流程标识",
    key: "key",
    width: 180,
    render: row => h("code", { class: "key-code" }, row.key)
  },
  {
    title: "表单",
    key: "form_name",
    width: 160,
    render: row => row.form_name || "-"
  },
  {
    title: "版本",
    key: "version",
    width: 80,
    render: row => `v${row.version}`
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
          type: STATUS_TYPES[row.status] || "default",
          bordered: false
        },
        { default: () => STATUS_LABELS[row.status] || row.status }
      )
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
    width: 300,
    fixed: "right",
    render: row => {
      const actions: any[] = [
        h(
          NButton,
          {
            size: "tiny",
            type: "primary",
            secondary: true,
            onClick: () => router.push(`/workflow/design/${row.id}`)
          },
          { default: () => (row.status === "draft" ? "设计流程" : "查看流程") }
        )
      ];
      if (row.status === "draft") {
        actions.push(
          h(
            NButton,
            { size: "tiny", quaternary: true, onClick: () => openEdit(row) },
            { default: () => "编辑信息" }
          ),
          h(
            NPopconfirm,
            { onPositiveClick: () => handlePublish(row) },
            {
              trigger: () =>
                h(
                  NButton,
                  { size: "tiny", quaternary: true, type: "success" },
                  { default: () => "发布" }
                ),
              default: () => "发布后将替代同标识的旧版本，确定发布？"
            }
          )
        );
      }
      if (row.status === "published") {
        actions.push(
          h(
            NPopconfirm,
            { onPositiveClick: () => handleDisable(row) },
            {
              trigger: () =>
                h(
                  NButton,
                  { size: "tiny", quaternary: true, type: "warning" },
                  { default: () => "停用" }
                ),
              default: () => "停用后新工单不再使用该流程，确定停用？"
            }
          )
        );
      }
      if (row.status !== "draft") {
        actions.push(
          h(
            NButton,
            { size: "tiny", quaternary: true, onClick: () => handleClone(row) },
            { default: () => "复制新版本" }
          )
        );
      }
      if (row.status === "draft") {
        actions.push(
          h(
            NPopconfirm,
            { onPositiveClick: () => handleDelete(row) },
            {
              trigger: () =>
                h(
                  NButton,
                  { size: "tiny", quaternary: true, type: "error" },
                  { default: () => "删除" }
                ),
              default: () => "确定删除该流程草稿？"
            }
          )
        );
      }
      return h(NSpace, { size: 2, wrap: false }, { default: () => actions });
    }
  }
];

async function load() {
  loading.value = true;
  try {
    const res = await workflowDefinitions.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      status: statusFilter.value || undefined,
      ordering: "-updated_at"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载流程失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadOptions() {
  try {
    const [formRes, catRes] = await Promise.all([
      workflowForms.list({ page_size: 500, ordering: "-updated_at" }),
      workflowCategories.list({ page_size: 200 })
    ]);
    forms.value = formRes.data?.list || [];
    categories.value = catRes.data?.list || [];
    formOptions.value = forms.value.map(item => ({ label: item.name, value: item.id }));
    categoryOptions.value = categories.value.map(item => ({ label: item.name, value: item.id }));
  } catch {
    // ignore
  }
}

function search() {
  pagination.page = 1;
  load();
}

async function handlePublish(row: WorkflowDefinition) {
  try {
    await publishWorkflow(row.id);
    message("流程已发布", { type: "success" });
    await load();
  } catch (e: any) {
    message(e?.message || "发布失败", { type: "error" });
  }
}

async function handleDisable(row: WorkflowDefinition) {
  try {
    await disableWorkflow(row.id);
    message("流程已停用", { type: "success" });
    await load();
  } catch (e: any) {
    message(e?.message || "停用失败", { type: "error" });
  }
}

async function handleClone(row: WorkflowDefinition) {
  try {
    const res = await cloneWorkflow(row.id);
    message("已复制为新版本草稿", { type: "success" });
    router.push(`/workflow/design/${res.data.id}`);
  } catch (e: any) {
    message(e?.message || "复制失败", { type: "error" });
  }
}

async function handleDelete(row: WorkflowDefinition) {
  try {
    await workflowDefinitions.remove(row.id);
    message("已删除", { type: "success" });
    await load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

// ===== 新建 / 编辑弹窗 =====
const modalVisible = ref(false);
const modalSaving = ref(false);
const editing = ref<WorkflowDefinition | null>(null);
const formRef = ref<FormInst | null>(null);
const formModel = reactive({
  name: "",
  key: "",
  form: null as number | null,
  category: null as number | null,
  description: ""
});
const rules: FormRules = {
  name: { required: true, message: "请填写流程名称", trigger: "blur" },
  key: {
    required: true,
    pattern: /^[A-Za-z_][A-Za-z0-9_-]*$/,
    message: "流程标识需以字母或下划线开头，仅含字母、数字、下划线、短横线",
    trigger: "blur"
  }
};

function openCreate() {
  if (!forms.value.length) {
    message("请先在「表单管理」中创建表单", { type: "warning" });
  }
  editing.value = null;
  formModel.name = "";
  formModel.key = `flow_${Date.now().toString(36)}`;
  formModel.form = forms.value[0]?.id || null;
  formModel.category = null;
  formModel.description = "";
  modalVisible.value = true;
}

function openEdit(row: WorkflowDefinition) {
  editing.value = row;
  formModel.name = row.name;
  formModel.key = row.key;
  formModel.form = row.form || null;
  formModel.category = row.category || null;
  formModel.description = row.description || "";
  modalVisible.value = true;
}

async function submitModal() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  modalSaving.value = true;
  try {
    const payload = {
      name: formModel.name.trim(),
      key: formModel.key.trim(),
      form: formModel.form,
      category: formModel.category,
      description: formModel.description.trim()
    };
    if (editing.value) {
      await workflowDefinitions.update(editing.value.id, payload);
      message("已保存", { type: "success" });
      modalVisible.value = false;
      await load();
    } else {
      const res = await workflowDefinitions.create(payload);
      message("流程已创建，进入流程设计", { type: "success" });
      modalVisible.value = false;
      router.push(`/workflow/design/${res.data.id}`);
    }
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    modalSaving.value = false;
  }
}

onMounted(async () => {
  await Promise.all([loadOptions(), load()]);
});
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <div class="page-title">流程管理</div>
        <div class="page-sub">配置审批流程、审批人、条件分支与字段权限，发布后可绑定到工单类型</div>
      </div>
      <n-space size="small">
        <n-input
          v-model:value="keyword"
          size="small"
          clearable
          placeholder="搜索流程名称/标识"
          style="width: 200px"
          @keyup.enter="search"
          @clear="search"
        />
        <n-select
          v-model:value="statusFilter"
          size="small"
          clearable
          placeholder="状态"
          style="width: 120px"
          :options="[
            { label: '草稿', value: 'draft' },
            { label: '已发布', value: 'published' },
            { label: '已停用', value: 'disabled' }
          ]"
          @update:value="search"
        />
        <n-button size="small" @click="search">搜索</n-button>
        <n-button size="small" type="primary" @click="openCreate">新建流程</n-button>
      </n-space>
    </div>
    <div class="panel">
      <n-data-table
        :columns="columns"
        :data="rows"
        :loading="loading"
        :bordered="false"
        :single-line="false"
        remote
        :pagination="pagination"
      />
    </div>

    <n-modal
      v-model:show="modalVisible"
      preset="card"
      :title="editing ? '编辑流程信息' : '新建流程'"
      style="width: 560px; max-width: 95vw"
    >
      <n-form ref="formRef" :model="formModel" :rules="rules" label-placement="top" size="small">
        <n-form-item label="流程名称" path="name">
          <n-input v-model:value="formModel.name" placeholder="如：变更审批流程" />
        </n-form-item>
        <n-form-item label="流程标识" path="key">
          <n-input
            v-model:value="formModel.key"
            :disabled="!!editing"
            placeholder="英文标识，如 ticket_change"
          />
        </n-form-item>
        <n-form-item label="绑定表单">
          <n-select
            v-model:value="formModel.form"
            :options="formOptions"
            clearable
            filterable
            placeholder="选择自定义表单（可选）"
          />
        </n-form-item>
        <n-form-item v-if="categoryOptions.length" label="流程分类">
          <n-select
            v-model:value="formModel.category"
            :options="categoryOptions"
            clearable
            placeholder="可选"
          />
        </n-form-item>
        <n-form-item label="流程说明">
          <n-input
            v-model:value="formModel.description"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 5 }"
            placeholder="简要说明流程用途"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button size="small" @click="modalVisible = false">取消</n-button>
          <n-button size="small" type="primary" :loading="modalSaving" @click="submitModal">
            保存
          </n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 12px;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
}
.page-sub {
  margin-top: 4px;
  font-size: 12px;
  color: #8a8f99;
}
.panel {
  padding: 8px;
  background: var(--n-color, #fff);
  border-radius: 10px;
}
:deep(.name-cell) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
:deep(.name-main) {
  font-weight: 500;
}
:deep(.name-sub) {
  overflow: hidden;
  font-size: 12px;
  color: #8a8f99;
  text-overflow: ellipsis;
  white-space: nowrap;
}
:deep(.key-code) {
  padding: 2px 6px;
  font-size: 12px;
  color: #475569;
  background: #f1f5f9;
  border-radius: 4px;
}
</style>
