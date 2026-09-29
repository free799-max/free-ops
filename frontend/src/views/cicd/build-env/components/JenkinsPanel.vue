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
  createJenkinsInstance,
  deleteJenkinsInstance,
  getJenkinsInstances,
  updateJenkinsInstance,
  type JenkinsInstance
} from "@/api/cicd";

interface JenkinsForm {
  name: string;
  base_url: string;
  username: string;
  api_token: string;
  is_default: boolean;
  is_active: boolean;
  description: string;
}

const rows = ref<JenkinsInstance[]>([]);
const loading = ref(false);
const keyword = ref("");
const activeFilter = ref<string>("");

const dialog = ref(false);
const editing = ref<JenkinsInstance | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<JenkinsForm>({
  name: "",
  base_url: "",
  username: "",
  api_token: "",
  is_default: false,
  is_active: true,
  description: ""
});

const rules: FormRules = {
  name: { required: true, message: "请填写实例名称", trigger: "blur" },
  base_url: { required: true, message: "请填写服务地址", trigger: "blur" }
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
    const r = await getJenkinsInstances({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      is_active: activeFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载 Jenkins 实例失败", { type: "error" });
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
    base_url: "",
    username: "",
    api_token: "",
    is_default: false,
    is_active: true,
    description: ""
  };
  dialog.value = true;
}

function openEdit(row: JenkinsInstance) {
  editing.value = row;
  form.value = {
    name: row.name,
    base_url: row.base_url,
    username: row.username,
    api_token: "",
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
    const data: Partial<JenkinsInstance> = {
      name: form.value.name.trim(),
      base_url: form.value.base_url.trim(),
      username: form.value.username.trim(),
      is_default: form.value.is_default,
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (form.value.api_token) {
      data.api_token = form.value.api_token;
    }
    if (editing.value) {
      await updateJenkinsInstance(editing.value.id, data);
    } else {
      await createJenkinsInstance(data);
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

async function remove(row: JenkinsInstance) {
  try {
    await deleteJenkinsInstance(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleActive(row: JenkinsInstance, value: boolean) {
  try {
    await updateJenkinsInstance(row.id, { is_active: value });
    row.is_active = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<JenkinsInstance> = [
  { title: "名称", key: "name", minWidth: 140 },
  {
    title: "服务地址",
    key: "base_url",
    minWidth: 220,
    ellipsis: { tooltip: true }
  },
  {
    title: "用户名",
    key: "username",
    width: 120,
    render: row => row.username || "-"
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
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => row.updated_at || "-"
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
            default: () => `确认删除 Jenkins 实例「${row.name}」？`,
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
        placeholder="搜索名称 / 服务地址"
        style="width: 260px"
        @keyup.enter="search"
        @clear="search"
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
          新建 Jenkins 实例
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
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="jenkins-dialog"
      :title="editing ? '编辑 Jenkins 实例' : '新建 Jenkins 实例'"
      style="width: 720px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="80px"
      >
        <n-grid :cols="2" :x-gap="20">
          <n-form-item-gi label="名称" path="name">
            <n-input v-model:value="form.name" placeholder="实例名称" />
          </n-form-item-gi>
          <n-form-item-gi label="服务地址" path="base_url">
            <n-input
              v-model:value="form.base_url"
              placeholder="https://jenkins.example.com"
            />
          </n-form-item-gi>
          <n-form-item-gi label="用户名">
            <n-input v-model:value="form.username" placeholder="选填" />
          </n-form-item-gi>
          <n-form-item-gi label="API Token">
            <n-input
              v-model:value="form.api_token"
              type="password"
              show-password-on="click"
              :placeholder="editing ? '留空则不修改' : '选填'"
            />
          </n-form-item-gi>
          <n-form-item-gi label="默认实例">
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
.jenkins-dialog .n-card-header__main {
  font-size: 15px;
}

.jenkins-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.jenkins-dialog .n-form-item-feedback {
  font-size: 12px;
}

.jenkins-dialog .n-input,
.jenkins-dialog .n-base-selection {
  font-size: 13px;
}
</style>
