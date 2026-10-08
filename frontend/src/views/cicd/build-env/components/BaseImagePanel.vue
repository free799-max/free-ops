<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  NTooltip,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createBaseImage,
  deleteBaseImage,
  getBaseImages,
  updateBaseImage,
  type BuildBaseImage
} from "@/api/cicd";

type Category = "java" | "node" | "go" | "python" | "custom";

interface BaseImageForm {
  name: string;
  category: Category;
  image: string;
  is_active: boolean;
  description: string;
}

const CATEGORY_MAP: Record<string, { label: string; type: any }> = {
  java: { label: "Java", type: "warning" },
  node: { label: "Node.js", type: "success" },
  go: { label: "Go", type: "primary" },
  python: { label: "Python", type: "info" },
  custom: { label: "自定义", type: "default" }
};

const CATEGORY_OPTIONS = [
  { label: "Java", value: "java" },
  { label: "Node.js", value: "node" },
  { label: "Go", value: "go" },
  { label: "Python", value: "python" },
  { label: "自定义", value: "custom" }
];

const rows = ref<BuildBaseImage[]>([]);
const loading = ref(false);
const keyword = ref("");
const categoryFilter = ref<string>("");
const activeFilter = ref<string>("");

const dialog = ref(false);
const editing = ref<BuildBaseImage | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<BaseImageForm>({
  name: "",
  category: "java",
  image: "",
  is_active: true,
  description: ""
});

const rules: FormRules = {
  name: { required: true, message: "请填写名称", trigger: "blur" },
  category: { required: true, message: "请选择类型", trigger: "change" },
  image: { required: true, message: "请填写镜像地址", trigger: "blur" }
};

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
    const r = await getBaseImages({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      category: categoryFilter.value || undefined,
      is_active: activeFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载基础镜像失败", { type: "error" });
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
  form.value = {
    name: "",
    category: "java",
    image: "",
    is_active: true,
    description: ""
  };
  dialog.value = true;
}

function openEdit(row: BuildBaseImage) {
  editing.value = row;
  form.value = {
    name: row.name,
    category: row.category,
    image: row.image,
    is_active: row.is_active,
    description: row.description
  };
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
    const data: Partial<BuildBaseImage> = {
      name: form.value.name.trim(),
      category: form.value.category,
      image: form.value.image.trim(),
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (editing.value) {
      await updateBaseImage(editing.value.id, data);
    } else {
      await createBaseImage(data);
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

async function remove(row: BuildBaseImage) {
  try {
    await deleteBaseImage(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleActive(row: BuildBaseImage, value: boolean) {
  try {
    await updateBaseImage(row.id, { is_active: value });
    row.is_active = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<BuildBaseImage> = [
  { title: "名称", key: "name", minWidth: 160 },
  {
    title: "类型",
    key: "category",
    width: 100,
    align: "center",
    render: row => {
      const cat = CATEGORY_MAP[row.category] || {
        label: row.category,
        type: "default"
      };
      return h(
        NTag,
        { size: "small", type: cat.type },
        { default: () => cat.label }
      );
    }
  },
  {
    title: "镜像地址",
    key: "image",
    minWidth: 260,
    ellipsis: { tooltip: true },
    render: row => row.image || "-"
  },
  {
    title: "描述",
    key: "description",
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "启用",
    key: "is_active",
    width: 80,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.is_active,
        onUpdateValue: (v: boolean) => toggleActive(row, v)
      })
  },
  {
    title: "操作",
    key: "actions",
    width: 100,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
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
            default: () => `确认删除基础镜像「${row.name}」？`,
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

onMounted(load);
</script>

<template>
  <div class="panel">
    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="搜索名称 / 镜像地址"
        style="width: 260px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-select
        v-model:value="categoryFilter"
        clearable
        size="small"
        placeholder="类型"
        style="width: 130px"
        :options="CATEGORY_OPTIONS"
        @update:value="search"
      />
      <n-select
        v-model:value="activeFilter"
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
        <n-button type="primary" size="small" @click="openCreate">
          新建基础镜像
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
      :scroll-x="1000"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="base-image-dialog"
      :title="editing ? '编辑基础镜像' : '新建基础镜像'"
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
        <n-grid :cols="2" :x-gap="20">
          <n-form-item-gi label="名称" path="name">
            <n-input v-model:value="form.name" placeholder="如 JRE 17 运行时" />
          </n-form-item-gi>
          <n-form-item-gi label="类型" path="category">
            <n-select
              v-model:value="form.category"
              :options="CATEGORY_OPTIONS"
              placeholder="选择类型"
            />
          </n-form-item-gi>
          <n-form-item-gi label="镜像地址" path="image" :span="2">
            <n-input
              v-model:value="form.image"
              placeholder="完整镜像地址，如 openjdk:17-jre-slim"
            />
          </n-form-item-gi>
          <n-form-item-gi label="启用">
            <n-switch v-model:value="form.is_active" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="描述" :span="2">
            <n-input
              v-model:value="form.description"
              type="textarea"
              :rows="2"
              placeholder="选填"
            />
          </n-form-item-gi>
        </n-grid>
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
.toolbar {
  display: flex;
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

.panel :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.panel :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.base-image-dialog .n-card-header__main {
  font-size: 15px;
}

.base-image-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.base-image-dialog .n-form-item-feedback {
  font-size: 12px;
}

.base-image-dialog .n-input,
.base-image-dialog .n-base-selection {
  font-size: 13px;
}
</style>
