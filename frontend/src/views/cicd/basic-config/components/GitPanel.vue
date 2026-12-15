<script setup lang="ts">
import dayjs from "dayjs";
import { computed, h, onMounted, reactive, ref } from "vue";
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
import { copyText } from "@/utils/copy";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createGitConfig,
  deleteGitConfig,
  getGitConfig,
  getGitConfigs,
  updateGitConfig,
  type GitConfig
} from "@/api/cicd";
import {
  getSecretOptions,
  SECRET_TYPE_LABELS,
  type SecretOption,
  type SecretType
} from "@/api/secret";
import { secretDetailLine } from "@/views/secret/credentialMeta";

interface GitForm {
  name: string;
  provider: GitConfig["provider"];
  base_url: string;
  auth_type: GitConfig["auth_type"];
  username: string;
  credential_id: number | null;
  is_default: boolean;
  is_active: boolean;
  webhook_enabled: boolean;
  webhook_secret: string;
  webhook_events: string[];
  description: string;
}

const PROVIDER_LABELS: Record<string, string> = {
  gitlab: "GitLab",
  github: "GitHub",
  gitee: "Gitee",
  other: "其他"
};

const AUTH_LABELS: Record<string, string> = {
  token: "Access Token",
  password: "用户名密码",
  ssh_key: "SSH 私钥"
};

const AUTH_SECRET_TYPES: Record<GitConfig["auth_type"], SecretType[]> = {
  token: ["api_token"],
  password: ["password", "account_password"],
  ssh_key: ["ssh_key"]
};

const EVENT_OPTIONS = [
  { label: "Push", value: "push" },
  { label: "Tag", value: "tag" },
  { label: "Merge Request", value: "merge_request" },
  { label: "Issue", value: "issue" },
  { label: "评论", value: "note" }
];

const blankForm: GitForm = {
  name: "",
  provider: "gitlab",
  base_url: "",
  auth_type: "token",
  username: "",
  credential_id: null,
  is_default: false,
  is_active: true,
  webhook_enabled: false,
  webhook_secret: "",
  webhook_events: ["push"],
  description: ""
};

const rows = ref<GitConfig[]>([]);
const loading = ref(false);
const keyword = ref("");
const activeFilter = ref<string>("");

const dialog = ref(false);
const editing = ref<GitConfig | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<GitForm>({ ...blankForm });
const secrets = ref<SecretOption[]>([]);
const secretsLoading = ref(false);

const credentialOptions = computed(() =>
  secrets.value
    .filter(
      secret =>
        AUTH_SECRET_TYPES[form.value.auth_type].includes(secret.secret_type) &&
        (form.value.auth_type !== "password" || !!secret.username)
    )
    .map(secret => ({
      label: `${secret.name}（${
        secret.secret_type_label || SECRET_TYPE_LABELS[secret.secret_type]
      }）· ${secretDetailLine(secret)}`,
      value: secret.id
    }))
);

const credentialRequired = computed(
  () =>
    !editing.value ||
    editing.value.auth_type !== form.value.auth_type ||
    !editing.value.has_credential
);

const rules = computed<FormRules>(() => ({
  name: { required: true, message: "请填写配置名称", trigger: "blur" },
  base_url: { required: true, message: "请填写服务地址", trigger: "blur" },
  credential_id: {
    required: credentialRequired.value,
    message: "请选择认证凭据",
    trigger: ["blur", "change"],
    validator: (_rule, value) => !credentialRequired.value || !!value
  }
}));

async function loadSecrets() {
  secretsLoading.value = true;
  try {
    const r = await getSecretOptions();
    secrets.value = r.data || [];
  } catch (e: any) {
    secrets.value = [];
    message(e?.message || "加载认证凭据失败", { type: "error" });
  } finally {
    secretsLoading.value = false;
  }
}

function onAuthTypeChange() {
  form.value.username = "";
  form.value.credential_id = null;
}

function onCredentialChange(id: number) {
  const secret = secrets.value.find(item => item.id === id);
  form.value.username =
    form.value.auth_type === "password" ? secret?.username || "" : "";
}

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
    const r = await getGitConfigs({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      is_active: activeFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载 Git 配置失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

function normalizeGitConfig(row: GitConfig): GitConfig {
  const match = /^secret:\/\/(\d+)$/.exec(row.credential || "");
  const credentialId =
    row.credential_secret_id ?? (match ? Number(match[1]) : null);
  return {
    ...row,
    credential_secret_id: credentialId,
    has_credential:
      typeof row.has_credential === "boolean"
        ? row.has_credential
        : Boolean(row.credential)
  };
}

function openCreate() {
  editing.value = null;
  form.value = { ...blankForm, webhook_events: ["push"] };
  loadSecrets();
  dialog.value = true;
}

async function openEdit(row: GitConfig) {
  let current = normalizeGitConfig(row);
  try {
    const r = await getGitConfig(row.id);
    current = normalizeGitConfig(r.data || row);
  } catch {
    // 详情接口失败时使用列表行，避免编辑入口被完全阻断
  }
  editing.value = current;
  form.value = {
    name: current.name,
    provider: current.provider,
    base_url: current.base_url,
    auth_type: current.auth_type,
    username: current.username,
    credential_id: current.credential_secret_id,
    is_default: current.is_default,
    is_active: current.is_active,
    webhook_enabled: current.webhook_enabled,
    webhook_secret: current.webhook_secret,
    webhook_events: [...current.webhook_events],
    description: current.description
  };
  loadSecrets();
  dialog.value = true;
}

function genSecret() {
  const chars =
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
  form.value.webhook_secret = Array.from(
    crypto.getRandomValues(new Uint8Array(24))
  )
    .map(b => chars[b % chars.length])
    .join("");
}

async function copyCallbackUrl() {
  const url = editing.value?.callback_url;
  if (!url) return;
  const ok = await copyText(url);
  if (ok) {
    message("已复制回调地址", { type: "success" });
  } else {
    message("复制失败，请手动复制", { type: "warning" });
  }
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  saving.value = true;
  try {
    const data: Partial<GitConfig> = {
      name: form.value.name.trim(),
      provider: form.value.provider,
      base_url: form.value.base_url.trim(),
      auth_type: form.value.auth_type,
      username:
        form.value.credential_id && form.value.auth_type !== "password"
          ? ""
          : form.value.username.trim(),
      is_default: form.value.is_default,
      is_active: form.value.is_active,
      webhook_enabled: form.value.webhook_enabled,
      webhook_secret: form.value.webhook_secret.trim(),
      webhook_events: form.value.webhook_events,
      description: form.value.description
    };
    if (form.value.credential_id) {
      data.credential = `secret://${form.value.credential_id}`;
    }
    if (editing.value) {
      await updateGitConfig(editing.value.id, data);
    } else {
      await createGitConfig(data);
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

async function remove(row: GitConfig) {
  try {
    await deleteGitConfig(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleActive(row: GitConfig, value: boolean) {
  try {
    await updateGitConfig(row.id, { is_active: value });
    row.is_active = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<GitConfig> = [
  { title: "名称", key: "name", minWidth: 140 },
  {
    title: "服务商",
    key: "provider",
    width: 100,
    render: row =>
      h(
        NTag,
        { size: "small", bordered: false },
        {
          default: () => PROVIDER_LABELS[row.provider] || row.provider
        }
      )
  },
  {
    title: "服务地址",
    key: "base_url",
    minWidth: 200,
    ellipsis: { tooltip: true }
  },
  {
    title: "认证方式",
    key: "auth_type",
    width: 120,
    render: row => AUTH_LABELS[row.auth_type] || row.auth_type
  },
  {
    title: "回调",
    key: "webhook_enabled",
    width: 110,
    align: "center",
    render: row =>
      row.webhook_enabled
        ? h(
            NTag,
            { size: "small", type: "success" },
            {
              default: () => `已启用 ${row.webhook_events.length} 事件`
            }
          )
        : "-"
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
            default: () => `确认删除 Git 配置「${row.name}」？`,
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
          新建 Git 配置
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
      :scroll-x="1200"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="git-dialog"
      :title="editing ? '编辑 Git 配置' : '新建 Git 配置'"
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
            <n-input v-model:value="form.name" placeholder="配置名称" />
          </n-form-item-gi>
          <n-form-item-gi label="服务商" path="provider">
            <n-select
              v-model:value="form.provider"
              :options="
                Object.entries(PROVIDER_LABELS).map(([value, label]) => ({
                  label,
                  value
                }))
              "
            />
          </n-form-item-gi>
          <n-form-item-gi label="服务地址" path="base_url" :span="2">
            <n-input
              v-model:value="form.base_url"
              placeholder="https://gitlab.example.com"
            />
          </n-form-item-gi>
          <n-form-item-gi label="认证方式" path="auth_type">
            <n-select
              v-model:value="form.auth_type"
              :options="
                Object.entries(AUTH_LABELS).map(([value, label]) => ({
                  label,
                  value
                }))
              "
              @update:value="onAuthTypeChange"
            />
          </n-form-item-gi>
          <n-form-item-gi label="认证凭据" path="credential_id">
            <n-select
              v-model:value="form.credential_id"
              filterable
              :loading="secretsLoading"
              :options="credentialOptions"
              :placeholder="
                editing?.has_credential &&
                !editing.credential_secret_id &&
                editing.auth_type === form.auth_type
                  ? '历史手工凭证（不修改）'
                  : `请选择${AUTH_LABELS[form.auth_type]}凭据`
              "
              @update:value="onCredentialChange"
            />
          </n-form-item-gi>
          <n-form-item-gi label="默认配置">
            <n-switch v-model:value="form.is_default" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="启用">
            <n-switch v-model:value="form.is_active" size="small" />
          </n-form-item-gi>
        </n-grid>

        <n-divider class="webhook-divider">Webhook 回调</n-divider>
        <n-grid :cols="2" :x-gap="20">
          <n-form-item-gi label="启用回调">
            <n-switch v-model:value="form.webhook_enabled" size="small" />
          </n-form-item-gi>
          <n-form-item-gi v-if="editing?.callback_url" label="回调地址">
            <n-input-group>
              <n-input :value="editing.callback_url" readonly />
              <n-button size="small" @click="copyCallbackUrl">复制</n-button>
            </n-input-group>
          </n-form-item-gi>
          <template v-if="form.webhook_enabled">
            <n-form-item-gi label="回调密钥" :span="2">
              <n-input-group>
                <n-input
                  v-model:value="form.webhook_secret"
                  placeholder="Git 平台 Webhook 的 Secret Token"
                  spellcheck="false"
                />
                <n-button size="small" @click="genSecret">随机生成</n-button>
              </n-input-group>
            </n-form-item-gi>
            <n-form-item-gi label="回调事件" :span="2">
              <n-checkbox-group v-model:value="form.webhook_events">
                <n-checkbox
                  v-for="opt in EVENT_OPTIONS"
                  :key="opt.value"
                  :value="opt.value"
                  :label="opt.label"
                />
              </n-checkbox-group>
            </n-form-item-gi>
          </template>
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

.webhook-divider {
  margin: 8px 0 16px;
  font-size: 13px;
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
.git-dialog .n-card-header__main {
  font-size: 15px;
}

.git-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.git-dialog .n-form-item-feedback {
  font-size: 12px;
}

.git-dialog .n-input,
.git-dialog .n-base-selection {
  font-size: 13px;
}
</style>
