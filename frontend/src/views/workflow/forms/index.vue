<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NRadio,
  NRadioGroup,
  NSpace,
  NTag,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import IconAdd from "~icons/ri/add-line";
import { workflowForms, type FormDefinition, type FormField } from "@/api/workflow";
import { formatTime } from "@/views/ticket/helpers";
import FormDesigner from "./FormDesigner.vue";
import { validateFields } from "./formSchemaAdapter";

defineOptions({ name: "WorkflowForms" });

const rows = ref<FormDefinition[]>([]);
const loading = ref(false);
const keyword = ref("");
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

const columns: DataTableColumns<FormDefinition> = [
  {
    title: "表单名称",
    key: "name",
    minWidth: 180,
    render: row =>
      h("div", { class: "name-cell" }, [
        h("span", { class: "name-main" }, row.name),
        row.description ? h("span", { class: "name-sub" }, row.description) : null
      ])
  },
  {
    title: "编码",
    key: "code",
    width: 180,
    render: row => row.code || "-"
  },
  {
    title: "字段数",
    key: "field_count",
    width: 90,
    render: row => row.field_count ?? (row.schema?.fields || []).length
  },
  {
    title: "版本",
    key: "version",
    width: 80,
    render: row => `v${row.version}`
  },
  {
    title: "状态",
    key: "is_active",
    width: 90,
    render: row =>
      h(
        NTag,
        { size: "small", type: row.is_active ? "success" : "default", bordered: false },
        { default: () => (row.is_active ? "启用" : "停用") }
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
    width: 200,
    fixed: "right",
    render: row =>
      h(NSpace, { size: "small" }, {
        default: () => [
          h(
            NButton,
            { size: "tiny", type: "primary", secondary: true, onClick: () => openDesign(row) },
            { default: () => "设计表单" }
          ),
          h(
            NPopconfirm,
            { onPositiveClick: () => removeForm(row) },
            {
              trigger: () => h(NButton, { size: "tiny", quaternary: true, type: "error" }, { default: () => "删除" }),
              default: () => "确定删除该表单？"
            }
          )
        ]
      })
  }
];

async function load() {
  loading.value = true;
  try {
    const res = await workflowForms.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      ordering: "-updated_at"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载表单失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

async function removeForm(row: FormDefinition) {
  try {
    await workflowForms.remove(row.id);
    message("已删除", { type: "success" });
    await load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

// ===== 表单设计器入口 =====
const designerOpen = ref(false);
const editingId = ref<number | null>(null);
const designerFields = ref<FormField[]>([]);
const designerRef = ref<InstanceType<typeof FormDesigner> | null>(null);
const saving = ref(false);
const saveDialogOpen = ref(false);
const meta = reactive({
  name: "",
  code: "",
  description: "",
  is_active: true
});

function openCreate() {
  editingId.value = null;
  meta.name = "";
  meta.code = "";
  meta.description = "";
  meta.is_active = true;
  designerFields.value = [];
  designerOpen.value = true;
}

function openDesign(row: FormDefinition) {
  editingId.value = row.id;
  meta.name = row.name;
  meta.code = row.code || "";
  meta.description = row.description || "";
  meta.is_active = row.is_active;
  designerFields.value = JSON.parse(JSON.stringify(row.schema?.fields || []));
  designerOpen.value = true;
}

function closeDesigner() {
  designerOpen.value = false;
  saveDialogOpen.value = false;
}

function openSaveDialog() {
  saveDialogOpen.value = true;
}

async function submitForm() {
  if (!meta.name.trim()) {
    message("请填写表单名称", { type: "warning" });
    return;
  }
  const fields = designerRef.value?.getFields() || [];
  const error = validateFields(fields);
  if (error) {
    message(error, { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const payload: any = {
      name: meta.name.trim(),
      code: meta.code.trim() || null,
      description: meta.description.trim(),
      is_active: meta.is_active,
      schema: { fields: JSON.parse(JSON.stringify(fields)) }
    };
    if (editingId.value) {
      await workflowForms.update(editingId.value, payload);
      message("表单已保存", { type: "success" });
    } else {
      await workflowForms.create(payload);
      message("表单已创建", { type: "success" });
    }
    saveDialogOpen.value = false;
    designerOpen.value = false;
    await load();
  } catch (e: any) {
    message(e?.message || "保存表单失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div class="forms-page">
    <!-- 列表 -->
    <template v-if="!designerOpen">
      <div class="page-header">
        <div>
          <div class="page-title">表单管理</div>
          <div class="page-sub">为工单配置自定义表单，流程设计器中可直接按字段配置权限</div>
        </div>
        <n-space size="small">
          <n-input
            v-model:value="keyword"
            size="small"
            clearable
            placeholder="搜索表单名称/编码"
            style="width: 220px"
            @keyup.enter="search"
            @clear="search"
          />
          <n-button size="small" @click="search">搜索</n-button>
          <n-button size="small" type="primary" @click="openCreate">
            <template #icon>
              <n-icon><IconAdd /></n-icon>
            </template>
            新建表单
          </n-button>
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
    </template>

    <!-- 设计器 -->
    <FormDesigner
      v-else
      ref="designerRef"
      :fields="designerFields"
      @back="closeDesigner"
      @save="openSaveDialog"
    />

    <n-modal
      v-model:show="saveDialogOpen"
      preset="card"
      title="保存表单"
      style="width: 540px"
      :bordered="false"
      :mask-closable="false"
    >
      <n-form
        label-placement="left"
        label-width="88"
        :show-feedback="false"
        class="save-form"
      >
        <n-form-item label="表单名称" required>
          <n-input v-model:value="meta.name" placeholder="请输入表单名" />
        </n-form-item>
        <n-form-item label="表单编码">
          <n-input v-model:value="meta.code" placeholder="请输入表单编码（可选）" />
        </n-form-item>
        <n-form-item label="状态">
          <n-radio-group v-model:value="meta.is_active">
            <n-radio :value="true">启用</n-radio>
            <n-radio :value="false">停用</n-radio>
          </n-radio-group>
        </n-form-item>
        <n-form-item label="表单说明">
          <n-input
            v-model:value="meta.description"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 4 }"
            placeholder="请输入说明（可选）"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="save-footer">
          <n-button @click="saveDialogOpen = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="submitForm">
            确定
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.forms-page {
  display: flex;
  flex-direction: column;
  height: 100%;
}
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
.save-form {
  padding-top: 4px;
}
.save-form :deep(.n-form-item) {
  margin-bottom: 14px;
}
.save-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
