<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NForm,
  NFormItem,
  NGrid,
  NGridItem,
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
import { getSecretOptions, type SecretOption } from "@/api/secret";
import { taskRepositories, type TaskRepository } from "@/api/task";
import { formatTime } from "../helpers";
import { loadTaskProjectOptions, taskProjectOptions } from "../options";

defineOptions({ name: "TaskRepositories" });

const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const PROVIDER_OPTIONS = [
  { label: "Gitee", value: "gitee" },
  { label: "GitHub", value: "github" },
  { label: "GitLab", value: "gitlab" },
  { label: "其他", value: "other" }
];

const rows = ref<TaskRepository[]>([]);
const loading = ref(false);
const keyword = ref("");
const projectFilter = ref<number | null>(null);
const providerFilter = ref<string | null>(null);
const secrets = ref<SecretOption[]>([]);

const credentialOptions = computed(() =>
  secrets.value
    .filter(item =>
      ["ssh_key", "api_token", "account_password", "password"].includes(
        item.secret_type
      )
    )
    .map(item => ({
      label: `${item.name}（${item.secret_type_label || item.secret_type}）`,
      value: item.id
    }))
);

const secretNames = computed(() => {
  const map: Record<number, string> = {};
  for (const item of secrets.value) map[item.id] = item.name;
  return map;
});

const dialog = ref(false);
const editing = ref<TaskRepository | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = reactive({
  project: null as number | null,
  name: "",
  description: "",
  git_url: "",
  provider: "other",
  credential: null as number | null,
  default_branch: "main",
  subdir: "",
  sparse_paths: ""
});

const rules: FormRules = {
  project: {
    required: true,
    type: "number",
    message: "请选择项目",
    trigger: "change"
  },
  name: { required: true, message: "请填写仓库名称", trigger: "blur" },
  git_url: { required: true, message: "请填写 Git 地址", trigger: "blur" }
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
    const res = await taskRepositories.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      project: projectFilter.value || undefined,
      provider: providerFilter.value || undefined,
      ordering: "project_id,name"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载仓库失败", { type: "error" });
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
  form.git_url = "";
  form.provider = "other";
  form.credential = null;
  form.default_branch = "main";
  form.subdir = "";
  form.sparse_paths = "";
  dialog.value = true;
}

function openEdit(row: TaskRepository) {
  editing.value = row;
  form.project = row.project;
  form.name = row.name;
  form.description = row.description || "";
  form.git_url = row.git_url;
  form.provider = row.provider;
  form.credential = row.credential;
  form.default_branch = row.default_branch;
  form.subdir = row.subdir || "";
  form.sparse_paths = (row.sparse_paths || []).join(", ");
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
    const payload: Partial<TaskRepository> = {
      project: form.project!,
      name: form.name.trim(),
      description: form.description.trim(),
      git_url: form.git_url.trim(),
      provider: form.provider as TaskRepository["provider"],
      credential: form.credential,
      default_branch: form.default_branch.trim() || "main",
      subdir: form.subdir.trim(),
      sparse_paths: form.sparse_paths
        .split(/[,，]/)
        .map(item => item.trim())
        .filter(Boolean)
    };
    if (editing.value) {
      await taskRepositories.update(editing.value.id, payload);
    } else {
      await taskRepositories.create(payload);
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

async function remove(row: TaskRepository) {
  try {
    await taskRepositories.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败（可能仍被模板引用）", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns = computed<DataTableColumns<TaskRepository>>(() => [
  {
    title: "仓库名称",
    key: "name",
    width: 180,
    ellipsis: { tooltip: true }
  },
  {
    title: "说明",
    key: "description",
    minWidth: 240,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "项目",
    key: "project_name",
    width: 120,
    ellipsis: { tooltip: true }
  },
  {
    title: "Git 地址",
    key: "git_url",
    minWidth: 260,
    ellipsis: { tooltip: true }
  },
  {
    title: "默认分支",
    key: "default_branch",
    width: 100,
    ellipsis: { tooltip: true }
  },
  {
    title: "凭证",
    key: "credential",
    width: 120,
    ellipsis: { tooltip: true },
    render: row =>
      row.credential
        ? secretNames.value[row.credential] || `#${row.credential}`
        : "-"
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
    width: 90,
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
            default: () => `确认删除仓库「${row.name}」？`,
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
  getSecretOptions()
    .then(res => {
      secrets.value = res.data || [];
    })
    .catch(() => {
      secrets.value = [];
    });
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
        placeholder="搜索名称 / 地址"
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
        v-model:value="providerFilter"
        clearable
        size="small"
        placeholder="提供商"
        style="width: 120px"
        :options="PROVIDER_OPTIONS"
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
          接入仓库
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
      :title="editing ? '编辑仓库' : '接入任务仓库'"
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
          <n-form-item-gi label="项目" path="project">
            <n-select
              v-model:value="form.project"
              placeholder="选择项目"
              :options="taskProjectOptions"
            />
          </n-form-item-gi>
          <n-form-item-gi label="仓库名称" path="name">
            <n-input
              v-model:value="form.name"
              placeholder="如 infra-terraform"
            />
          </n-form-item-gi>
          <n-form-item-gi label="说明" :span="2">
            <n-input
              v-model:value="form.description"
              placeholder="中文名称与用途，如：Docker 容器管理"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Git 地址" path="git_url" :span="2">
            <n-input
              v-model:value="form.git_url"
              placeholder="https://git.example.com/group/repo.git 或 git@host:group/repo.git"
            />
          </n-form-item-gi>
          <n-form-item-gi label="提供商">
            <n-select
              v-model:value="form.provider"
              :options="PROVIDER_OPTIONS"
            />
          </n-form-item-gi>
          <n-form-item-gi label="访问凭证">
            <n-select
              v-model:value="form.credential"
              clearable
              filterable
              placeholder="HTTPS Token 或 SSH 私钥"
              :options="credentialOptions"
            />
          </n-form-item-gi>
          <n-form-item-gi label="默认分支">
            <n-input v-model:value="form.default_branch" placeholder="main" />
          </n-form-item-gi>
          <n-form-item-gi label="仓库子目录">
            <n-input v-model:value="form.subdir" placeholder="选填" />
          </n-form-item-gi>
          <n-form-item-gi label="稀疏检出" :span="2">
            <n-input
              v-model:value="form.sparse_paths"
              placeholder="逗号分隔的路径，留空表示完整检出"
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
