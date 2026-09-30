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
  createBuildRuntime,
  deleteBuildRuntime,
  getBuildRuntimes,
  updateBuildRuntime,
  type BuildRuntime
} from "@/api/cicd";

type Category = "java" | "node" | "go" | "python" | "custom";

interface RuntimeForm {
  name: string;
  category: Category;
  version: string;
  image: string;
  cache_host_path: string;
  cache_mount_path: string;
  is_default: boolean;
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

const rows = ref<BuildRuntime[]>([]);
const loading = ref(false);
const keyword = ref("");
const categoryFilter = ref<string>("");
const activeFilter = ref<string>("");

const dialog = ref(false);
const editing = ref<BuildRuntime | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<RuntimeForm>({
  name: "",
  category: "java",
  version: "",
  image: "",
  cache_host_path: "",
  cache_mount_path: "",
  is_default: false,
  is_active: true,
  description: ""
});

const rules: FormRules = {
  name: { required: true, message: "请填写名称", trigger: "blur" },
  category: { required: true, message: "请选择类型", trigger: "change" },
  version: { required: true, message: "请填写版本", trigger: "blur" }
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
    const r = await getBuildRuntimes({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      category: categoryFilter.value || undefined,
      is_active: activeFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载构建环境失败", { type: "error" });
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
    version: "",
    image: "",
    cache_host_path: "",
    cache_mount_path: "",
    is_default: false,
    is_active: true,
    description: ""
  };
  dialog.value = true;
}

function openEdit(row: BuildRuntime) {
  editing.value = row;
  form.value = {
    name: row.name,
    category: row.category,
    version: row.version,
    image: row.image,
    cache_host_path: row.cache_host_path,
    cache_mount_path: row.cache_mount_path,
    is_default: row.is_default,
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
    const data: Partial<BuildRuntime> = {
      name: form.value.name.trim(),
      category: form.value.category,
      version: form.value.version.trim(),
      image: form.value.image.trim(),
      cache_host_path: form.value.cache_host_path.trim(),
      cache_mount_path: form.value.cache_mount_path.trim(),
      is_default: form.value.is_default,
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (editing.value) {
      await updateBuildRuntime(editing.value.id, data);
    } else {
      await createBuildRuntime(data);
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

async function remove(row: BuildRuntime) {
  try {
    await deleteBuildRuntime(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleActive(row: BuildRuntime, value: boolean) {
  try {
    await updateBuildRuntime(row.id, { is_active: value });
    row.is_active = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<BuildRuntime> = [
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
  { title: "版本", key: "version", width: 110 },
  {
    title: "构建镜像",
    key: "image",
    minWidth: 220,
    ellipsis: { tooltip: true },
    render: row => row.image || "-"
  },
  {
    title: "默认",
    key: "is_default",
    width: 80,
    align: "center",
    render: row =>
      row.is_default
        ? h(NTag, { size: "small", type: "primary" }, { default: () => "默认" })
        : "-"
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
            default: () => `确认删除构建环境「${row.name}」？`,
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
        placeholder="搜索名称 / 版本 / 镜像"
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
          新建构建环境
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
      class="build-runtime-dialog"
      :title="editing ? '编辑构建环境' : '新建构建环境'"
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
            <n-input
              v-model:value="form.name"
              placeholder="如 JDK17 + Maven3.9"
            />
          </n-form-item-gi>
          <n-form-item-gi label="类型" path="category">
            <n-select
              v-model:value="form.category"
              :options="CATEGORY_OPTIONS"
              placeholder="选择类型"
            />
          </n-form-item-gi>
          <n-form-item-gi label="版本" path="version">
            <n-input
              v-model:value="form.version"
              placeholder="如 17 / 20.x / 1.22"
            />
          </n-form-item-gi>
          <n-form-item-gi label="构建镜像">
            <n-input
              v-model:value="form.image"
              placeholder="如 maven:3.9-eclipse-temurin-17"
            />
          </n-form-item-gi>
          <n-form-item-gi label="缓存宿主机目录" :span="2">
            <n-input
              v-model:value="form.cache_host_path"
              placeholder="选填，如 /opt/jenkins/maven/maven-3.9-jdk-17"
            />
          </n-form-item-gi>
          <n-form-item-gi label="缓存挂载点" :span="2">
            <n-input
              v-model:value="form.cache_mount_path"
              placeholder="选填，如 /root/.m2、/root/.npm"
            />
          </n-form-item-gi>
          <n-form-item-gi label="默认">
            <n-switch v-model:value="form.is_default" size="small" />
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
.build-runtime-dialog .n-card-header__main {
  font-size: 15px;
}

.build-runtime-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.build-runtime-dialog .n-form-item-feedback {
  font-size: 12px;
}

.build-runtime-dialog .n-input,
.build-runtime-dialog .n-base-selection {
  font-size: 13px;
}
</style>
