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
  createBuildNode,
  deleteBuildNode,
  getBuildNodes,
  getBuildRegions,
  updateBuildNode,
  type BuildNode
} from "@/api/cicd";

interface NodeForm {
  name: string;
  region: number | null;
  host: string;
  ssh_port: number;
  auth_type: "password" | "key";
  ssh_user: string;
  credential: string;
  labels: string[];
  max_concurrent: number;
  is_active: boolean;
  description: string;
}

const rows = ref<BuildNode[]>([]);
const loading = ref(false);
const keyword = ref("");
const regionFilter = ref<number | null>(null);
const activeFilter = ref<string>("");

const regionOptions = ref<Array<{ label: string; value: number }>>([]);

const dialog = ref(false);
const editing = ref<BuildNode | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<NodeForm>({
  name: "",
  region: null,
  host: "",
  ssh_port: 22,
  auth_type: "password",
  ssh_user: "",
  credential: "",
  labels: [],
  max_concurrent: 2,
  is_active: true,
  description: ""
});

const rules: FormRules = {
  name: { required: true, message: "请填写节点名称", trigger: "blur" },
  region: {
    required: true,
    type: "number",
    message: "请选择所属区域",
    trigger: "change"
  },
  host: { required: true, message: "请填写主机地址", trigger: "blur" },
  ssh_user: { required: true, message: "请填写登录用户", trigger: "blur" }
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
    const r = await getBuildNodes({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      region: regionFilter.value ?? undefined,
      is_active: activeFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载构建节点失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadRegions() {
  try {
    const r = await getBuildRegions({ page_size: 500 });
    regionOptions.value = (r.data?.list || []).map(x => ({
      label: x.name,
      value: x.id
    }));
  } catch {
    message("加载构建区域失败", { type: "error" });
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
    region: null,
    host: "",
    ssh_port: 22,
    auth_type: "password",
    ssh_user: "",
    credential: "",
    labels: [],
    max_concurrent: 2,
    is_active: true,
    description: ""
  };
  dialog.value = true;
}

function openEdit(row: BuildNode) {
  editing.value = row;
  form.value = {
    name: row.name,
    region: row.region,
    host: row.host,
    ssh_port: row.ssh_port,
    auth_type: row.auth_type,
    ssh_user: row.ssh_user,
    credential: "",
    labels: [...(row.labels || [])],
    max_concurrent: row.max_concurrent,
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
    const data: Partial<BuildNode> = {
      name: form.value.name.trim(),
      region: form.value.region ?? undefined,
      host: form.value.host.trim(),
      ssh_port: form.value.ssh_port,
      auth_type: form.value.auth_type,
      ssh_user: form.value.ssh_user.trim(),
      labels: form.value.labels,
      max_concurrent: form.value.max_concurrent,
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (form.value.credential) {
      data.credential = form.value.credential;
    }
    if (editing.value) {
      await updateBuildNode(editing.value.id, data);
    } else {
      await createBuildNode(data);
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

async function remove(row: BuildNode) {
  try {
    await deleteBuildNode(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleActive(row: BuildNode, value: boolean) {
  try {
    await updateBuildNode(row.id, { is_active: value });
    row.is_active = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<BuildNode> = [
  { title: "名称", key: "name", minWidth: 140 },
  {
    title: "所属区域",
    key: "region_name",
    width: 130,
    render: row => row.region_name || "-"
  },
  {
    title: "主机地址",
    key: "host",
    minWidth: 160,
    render: row => `${row.host}:${row.ssh_port}`
  },
  {
    title: "认证方式",
    key: "auth_type",
    width: 100,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.auth_type === "key" ? "success" : "info"
        },
        { default: () => (row.auth_type === "key" ? "私钥" : "密码") }
      )
  },
  {
    title: "标签",
    key: "labels",
    minWidth: 160,
    render: row =>
      (row.labels || []).length
        ? h(
            "div",
            { style: "display: flex; flex-wrap: wrap; gap: 4px" },
            (row.labels || []).map(label =>
              h(
                NTag,
                { size: "small", type: "default" },
                { default: () => label }
              )
            )
          )
        : "-"
  },
  {
    title: "并发",
    key: "max_concurrent",
    width: 80,
    align: "center"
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
            default: () => `确认删除构建节点「${row.name}」？`,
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
  load();
  loadRegions();
});
</script>

<template>
  <div class="panel">
    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="搜索名称 / 主机 / 登录用户"
        style="width: 260px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-select
        v-model:value="regionFilter"
        clearable
        size="small"
        placeholder="所属区域"
        style="width: 150px"
        :options="regionOptions"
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
          新建构建节点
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
      class="build-node-dialog"
      :title="editing ? '编辑构建节点' : '新建构建节点'"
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
            <n-input v-model:value="form.name" placeholder="节点名称" />
          </n-form-item-gi>
          <n-form-item-gi label="所属区域" path="region">
            <n-select
              v-model:value="form.region"
              :options="regionOptions"
              placeholder="选择构建区域"
            />
          </n-form-item-gi>
          <n-form-item-gi label="主机地址" path="host">
            <n-input
              v-model:value="form.host"
              placeholder="IP 或域名，如 10.0.0.1"
            />
          </n-form-item-gi>
          <n-form-item-gi label="SSH 端口">
            <n-input-number
              v-model:value="form.ssh_port"
              :min="1"
              :max="65535"
              placeholder="22"
              style="width: 100%"
            />
          </n-form-item-gi>
          <n-form-item-gi label="认证方式">
            <n-radio-group v-model:value="form.auth_type">
              <n-radio-button value="password">密码</n-radio-button>
              <n-radio-button value="key">私钥</n-radio-button>
            </n-radio-group>
          </n-form-item-gi>
          <n-form-item-gi label="登录用户" path="ssh_user">
            <n-input v-model:value="form.ssh_user" placeholder="如 root" />
          </n-form-item-gi>
          <n-form-item-gi label="凭证" :span="2">
            <n-input
              v-if="form.auth_type === 'password'"
              v-model:value="form.credential"
              type="password"
              show-password-on="click"
              :placeholder="editing ? '留空则不修改' : '登录密码'"
            />
            <n-input
              v-else
              v-model:value="form.credential"
              type="textarea"
              :rows="3"
              :placeholder="editing ? '留空则不修改' : '粘贴 SSH 私钥内容'"
            />
          </n-form-item-gi>
          <n-form-item-gi label="标签" :span="2">
            <n-dynamic-tags
              v-model:value="form.labels"
              size="small"
              placeholder="如 linux、x86_64、docker"
            />
          </n-form-item-gi>
          <n-form-item-gi label="最大并发数">
            <n-input-number
              v-model:value="form.max_concurrent"
              :min="1"
              style="width: 100%"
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
.build-node-dialog .n-card-header__main {
  font-size: 15px;
}

.build-node-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.build-node-dialog .n-form-item-feedback {
  font-size: 12px;
}

.build-node-dialog .n-input,
.build-node-dialog .n-base-selection {
  font-size: 13px;
}

.build-node-dialog .n-radio-button.n-radio-button--checked {
  background: var(--primary);
  border-color: var(--primary);
  box-shadow: none;
}

.build-node-dialog
  .n-radio-button.n-radio-button--checked
  .n-radio-button__state-border,
.build-node-dialog
  .n-radio-button.n-radio-button--focus:not(:active)
  .n-radio-button__state-border {
  box-shadow: none;
}

.build-node-dialog .n-radio-button.n-radio-button--checked .n-radio__label {
  font-weight: 500;
  color: #fff;
}

.build-node-dialog .n-radio-button:not(.n-radio-button--checked):hover {
  color: var(--primary);
}
</style>
