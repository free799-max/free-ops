<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import {
  NAlert,
  NButton,
  NInput,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { isAllEmpty } from "@pureadmin/utils";
import { message } from "@/utils/message";
import { copyText } from "@/utils/copy";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { useUserStoreHook } from "@/store/modules/user";
import {
  createApiKey,
  deleteApiKey,
  getApiKeys,
  type ApiKey
} from "@/api/user";

defineOptions({ name: "Profile" });

const userStore = useUserStoreHook();

/** 昵称（如果昵称为空则显示用户名） */
const username = computed(() =>
  isAllEmpty(userStore?.nickname) ? userStore?.username : userStore?.nickname
);

const avatarLetter = computed(() =>
  (username.value || "U").charAt(0).toUpperCase()
);

const rows = ref<ApiKey[]>([]);
const loading = ref(false);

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
    const r = await getApiKeys({
      page: pagination.page,
      page_size: pagination.pageSize
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载 API Key 列表失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

// ---------------- 新建密钥 ----------------

interface KeyForm {
  name: string;
  /** 过期时间（时间戳），null 表示永不过期 */
  expiresAt: number | null;
}

const dialog = ref(false);
const saving = ref(false);
const form = ref<KeyForm>({ name: "", expiresAt: null });

function openCreate() {
  form.value = { name: "", expiresAt: null };
  dialog.value = true;
}

async function save() {
  if (!form.value.name.trim()) {
    message("请填写名称", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const r = await createApiKey({
      name: form.value.name.trim(),
      expires_at: form.value.expiresAt
        ? new Date(form.value.expiresAt).toISOString()
        : null
    });
    dialog.value = false;
    createdKey.value = r.data?.key || "";
    keyDialog.value = true;
  } catch (e: any) {
    message(e?.message || "创建失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

// ---------------- 创建成功（明文只显示一次） ----------------

const keyDialog = ref(false);
const createdKey = ref("");

function onKeyDialogToggle(show: boolean) {
  keyDialog.value = show;
  if (!show) {
    createdKey.value = "";
    load();
  }
}

async function copyKey() {
  const ok = await copyText(createdKey.value);
  if (ok) message("已复制到剪贴板", { type: "success" });
  else message("复制失败，请手动复制", { type: "error" });
}

async function copyPrefix(text: string) {
  const ok = await copyText(text);
  if (ok) message("已复制", { type: "success" });
  else message("复制失败", { type: "error" });
}

async function remove(row: ApiKey) {
  try {
    await deleteApiKey(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

function formatTime(v: string | null) {
  return v ? v.replace("T", " ").slice(0, 19) : "-";
}

function isExpired(row: ApiKey) {
  return !!row.expires_at && new Date(row.expires_at).getTime() < Date.now();
}

const CopyIcon = useRenderIcon("ri:file-copy-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<ApiKey> = [
  { title: "名称", key: "name", minWidth: 140 },
  {
    title: "前缀",
    key: "prefix",
    width: 190,
    render: row =>
      h("div", { class: "prefix-cell" }, [
        h("code", null, row.prefix),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "复制前缀",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "tiny",
                  onClick: () => copyPrefix(row.prefix)
                },
                { icon: () => h(CopyIcon) }
              )
          }
        )
      ])
  },
  {
    title: "状态",
    key: "is_active",
    width: 90,
    align: "center",
    render: row =>
      h(
        NTag,
        { size: "small", type: row.is_active ? "success" : "default" },
        { default: () => (row.is_active ? "启用" : "禁用") }
      )
  },
  {
    title: "过期时间",
    key: "expires_at",
    width: 200,
    render: row => {
      if (!row.expires_at) return "永不过期";
      if (isExpired(row))
        return h(
          "span",
          { class: "expired-text" },
          `${formatTime(row.expires_at)}（已过期）`
        );
      return formatTime(row.expires_at);
    }
  },
  {
    title: "最近使用",
    key: "last_used_at",
    width: 170,
    render: row => formatTime(row.last_used_at)
  },
  {
    title: "创建时间",
    key: "created_at",
    width: 170,
    render: row => formatTime(row.created_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 80,
    align: "center",
    render: row =>
      h(
        NPopconfirm,
        { onPositiveClick: () => remove(row) },
        {
          default: () =>
            `确认删除密钥「${row.name}」？删除后使用该密钥的调用将立即失效`,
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
  }
];

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>个人中心</h2>
    </div>

    <!-- 用户信息 -->
    <n-card size="small" :bordered="false" class="profile-card">
      <div class="user-info">
        <span class="avatar">{{ avatarLetter }}</span>
        <div class="user-meta">
          <div class="user-name">{{ username }}</div>
          <div class="user-sub">
            <span>用户名：{{ userStore?.username || "-" }}</span>
            <span class="user-roles">
              角色：
              <template v-if="userStore?.roles?.length">
                <n-tag
                  v-for="r in userStore.roles"
                  :key="r"
                  size="small"
                  class="role-tag"
                >
                  {{ r }}
                </n-tag>
              </template>
              <template v-else>-</template>
            </span>
          </div>
        </div>
      </div>
    </n-card>

    <!-- API Key 管理 -->
    <n-card size="small" :bordered="false" class="keys-card">
      <div class="keys-header">
        <h3>API Key</h3>
        <n-button type="primary" size="small" @click="openCreate">
          新建 API Key
        </n-button>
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
    </n-card>

    <!-- 新建密钥 -->
    <n-modal
      v-model:show="dialog"
      preset="card"
      title="新建 API Key"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="名称" :show-require-mark="true">
          <n-input
            v-model:value="form.name"
            placeholder="用途说明，如 Jenkins 发布程序"
          />
        </n-form-item>
        <n-form-item label="过期时间">
          <n-date-picker
            v-model:value="form.expiresAt"
            type="datetime"
            clearable
            placeholder="留空则永不过期"
            style="width: 100%"
            :is-date-disabled="(ts: number) => ts < Date.now() - 86400000"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="dialog = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save">
            创建
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 创建成功：明文密钥只显示一次 -->
    <n-modal
      :show="keyDialog"
      preset="card"
      title="密钥创建成功"
      style="width: 520px"
      @update:show="onKeyDialogToggle"
    >
      <n-alert type="warning" :show-icon="true" class="key-warning">
        密钥只显示一次，关闭后将无法再次查看，请立即复制并妥善保存。
      </n-alert>
      <div class="key-row">
        <n-input :value="createdKey" readonly class="key-input" />
        <n-button type="primary" @click="copyKey">复制</n-button>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <n-button type="primary" @click="onKeyDialogToggle(false)">
            我已保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.profile-card {
  margin-bottom: 16px;
}

.user-info {
  display: flex;
  gap: 16px;
  align-items: center;
}

.avatar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 56px;
  height: 56px;
  font-size: 22px;
  font-weight: 700;
  color: #fff;
  background: var(--primary);
  border-radius: 50%;
}

.user-name {
  margin-bottom: 6px;
  font-size: 16px;
  font-weight: 600;
}

.user-sub {
  display: flex;
  gap: 16px;
  align-items: center;
  font-size: 13px;
  color: var(--text-secondary);
}

.user-roles {
  display: flex;
  gap: 4px;
  align-items: center;
}

.keys-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.keys-header h3 {
  margin: 0;
  font-size: 15px;
}

.prefix-cell {
  display: flex;
  gap: 4px;
  align-items: center;
}

.prefix-cell code {
  font-family: monospace;
}

.expired-text {
  color: #d03050;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.key-warning {
  margin-bottom: 16px;
}

.key-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.key-input :deep(input) {
  font-family: monospace;
}

/* 与用户管理页一致：small 尺寸 + 12px 字号 */
.keys-card :deep(.n-data-table) {
  font-size: 12px;
}
</style>
