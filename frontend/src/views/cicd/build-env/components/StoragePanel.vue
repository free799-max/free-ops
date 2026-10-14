<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTooltip,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import dayjs from "dayjs";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createObjectStorage,
  deleteObjectStorage,
  getObjectStorages,
  updateObjectStorage,
  type ObjectStorage
} from "@/api/cicd";

interface StorageForm {
  name: string;
  storage_type: string;
  endpoint: string;
  release_endpoint: string;
  access_key: string;
  secret_key: string;
  bucket: string;
  origin: string;
  env: string;
  secure: boolean;
  is_active: boolean;
  description: string;
}

const rows = ref<ObjectStorage[]>([]);
const loading = ref(false);
const keyword = ref("");
const activeFilter = ref<string>("");

const dialog = ref(false);
const editing = ref<ObjectStorage | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<StorageForm>({
  name: "",
  storage_type: "minio",
  endpoint: "",
  release_endpoint: "",
  access_key: "",
  secret_key: "",
  bucket: "",
  origin: "",
  env: "",
  secure: true,
  is_active: true,
  description: ""
});

const rules: FormRules = {
  name: { required: true, message: "请填写名称", trigger: "blur" },
  storage_type: {
    required: true,
    message: "请选择存储类型",
    trigger: "change"
  },
  endpoint: { required: true, message: "请填写 endpoint", trigger: "blur" },
  access_key: { required: true, message: "请填写 Access Key", trigger: "blur" },
  secret_key: {
    required: true,
    message: "请填写 Secret Key",
    trigger: "blur",
    validator: (_rule, value) => {
      // 编辑时留空表示不修改
      if (editing.value) return true;
      return !!value;
    }
  },
  bucket: { required: true, message: "请填写 bucket", trigger: "blur" },
  origin: { required: true, message: "请填写区域 origin", trigger: "blur" },
  env: { required: true, message: "请填写环境 env", trigger: "blur" }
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
    const r = await getObjectStorages({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      is_active: activeFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载对象存储失败", { type: "error" });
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
    storage_type: "minio",
    endpoint: "",
    release_endpoint: "",
    access_key: "",
    secret_key: "",
    bucket: "",
    origin: "",
    env: "",
    secure: true,
    is_active: true,
    description: ""
  };
  dialog.value = true;
}

function openEdit(row: ObjectStorage) {
  editing.value = row;
  form.value = {
    name: row.name,
    storage_type: row.storage_type,
    endpoint: row.endpoint,
    release_endpoint: row.release_endpoint || "",
    access_key: row.access_key,
    // secret_key 为 write-only，编辑时置空，留空则不修改
    secret_key: "",
    bucket: row.bucket,
    origin: row.origin,
    env: row.env,
    secure: row.secure,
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
    const data: Partial<ObjectStorage> = {
      name: form.value.name.trim(),
      storage_type: form.value.storage_type,
      endpoint: form.value.endpoint.trim(),
      release_endpoint: form.value.release_endpoint.trim() || null,
      access_key: form.value.access_key.trim(),
      bucket: form.value.bucket.trim(),
      origin: form.value.origin.trim(),
      env: form.value.env.trim(),
      secure: form.value.secure,
      is_active: form.value.is_active,
      description: form.value.description
    };
    // secret_key 留空则不提交（编辑场景表示不修改）
    if (form.value.secret_key) data.secret_key = form.value.secret_key;
    if (editing.value) {
      await updateObjectStorage(editing.value.id, data);
    } else {
      await createObjectStorage(data);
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

async function remove(row: ObjectStorage) {
  try {
    await deleteObjectStorage(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleActive(row: ObjectStorage, value: boolean) {
  try {
    await updateObjectStorage(row.id, { is_active: value });
    row.is_active = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<ObjectStorage> = [
  { title: "名称", key: "name", minWidth: 140 },
  { title: "区域", key: "origin", width: 110 },
  { title: "环境", key: "env", width: 90 },
  {
    title: "Endpoint",
    key: "endpoint",
    minWidth: 200,
    ellipsis: { tooltip: true }
  },
  { title: "Bucket", key: "bucket", minWidth: 120 },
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
    render: row =>
      row.updated_at ? dayjs(row.updated_at).format("YYYY-MM-DD HH:mm:ss") : "-"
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
            default: () => `确认删除对象存储「${row.name}」？`,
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
        placeholder="搜索名称"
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
          新建对象存储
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
      class="object-storage-dialog"
      :title="editing ? '编辑对象存储' : '新建对象存储'"
      style="width: 720px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="110px"
      >
        <n-grid :cols="2" :x-gap="20">
          <n-form-item-gi label="名称" path="name">
            <n-input v-model:value="form.name" placeholder="如 生产 MinIO" />
          </n-form-item-gi>
          <n-form-item-gi label="存储类型" path="storage_type">
            <n-select
              v-model:value="form.storage_type"
              :options="[{ label: 'MinIO', value: 'minio' }]"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Endpoint" path="endpoint">
            <n-input
              v-model:value="form.endpoint"
              placeholder="如 minio.cn-east-1.example.com:9000"
            />
          </n-form-item-gi>
          <n-form-item-gi label="发布 Endpoint">
            <n-input
              v-model:value="form.release_endpoint"
              placeholder="留空则与 endpoint 相同"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Access Key" path="access_key">
            <n-input
              v-model:value="form.access_key"
              placeholder="访问密钥 ID"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Secret Key" path="secret_key">
            <n-input
              v-model:value="form.secret_key"
              type="password"
              show-password-on="click"
              :placeholder="editing ? '留空则不修改' : '访问密钥'"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Bucket" path="bucket">
            <n-input
              v-model:value="form.bucket"
              placeholder="如 cicd-release"
            />
          </n-form-item-gi>
          <n-form-item-gi label="启用">
            <n-switch v-model:value="form.is_active" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="区域 origin" path="origin">
            <n-input v-model:value="form.origin" placeholder="如 cn-east-1" />
          </n-form-item-gi>
          <n-form-item-gi label="环境 env" path="env">
            <n-input v-model:value="form.env" placeholder="如 prod / staging" />
          </n-form-item-gi>
          <n-form-item-gi label="HTTPS">
            <n-switch v-model:value="form.secure" size="small" />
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
.object-storage-dialog .n-card-header__main {
  font-size: 15px;
}

.object-storage-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.object-storage-dialog .n-form-item-feedback {
  font-size: 12px;
}

.object-storage-dialog .n-input,
.object-storage-dialog .n-base-selection {
  font-size: 13px;
}
</style>
