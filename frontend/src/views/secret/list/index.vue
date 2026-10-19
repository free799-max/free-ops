<script setup lang="ts">
import { h, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import {
  NAlert,
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { copyText } from "@/utils/copy";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createSecret,
  deleteSecret,
  getResources,
  getSecrets,
  revealSecret,
  SECRET_TYPE_LABELS,
  SECRET_TYPE_TAG_TYPE,
  updateSecret,
  type Secret,
  type SecretResource,
  type SecretType
} from "@/api/secret";
import ModelBindings from "../components/ModelBindings.vue";

defineOptions({ name: "SecretList" });

const router = useRouter();

const SECRET_TYPE_OPTIONS = Object.entries(SECRET_TYPE_LABELS).map(
  ([value, label]) => ({ label, value })
);

// ---------------- 页签：密钥库 + 每个已接入密钥管理的模型一个动态页签 ----------------

const activeTab = ref("vault");
const resourceModels = ref<SecretResource[]>([]);
/** 首次切到的模型页签才挂载，挂载后保持 */
const visitedTabs = ref<Set<string>>(new Set());

function modelTabName(modelId: number) {
  return `model-${modelId}`;
}

async function loadResourceModels() {
  try {
    const r = await getResources({ page_size: 500 });
    resourceModels.value = r.data?.list || [];
  } catch {
    resourceModels.value = [];
  }
}

/**
 * 资源关联页「配置凭证」跳转时暂存的预选模型（与该页约定同一 key），
 * 读取后立即删除；命中则激活对应模型页签
 */
function applyStoredPreset() {
  try {
    const raw = sessionStorage.getItem("secret-list-preset");
    if (!raw) return;
    sessionStorage.removeItem("secret-list-preset");
    const v = JSON.parse(raw) || {};
    const modelId = v.model_id ? Number(v.model_id) : null;
    if (!modelId) return;
    if (!resourceModels.value.some(m => m.model === modelId)) return;
    const tab = modelTabName(modelId);
    activeTab.value = tab;
    visitedTabs.value.add(tab);
  } catch {
    // 忽略损坏的暂存值
  }
}

function onTabChange(tab: string) {
  activeTab.value = tab;
  if (!visitedTabs.value.has(tab)) visitedTabs.value.add(tab);
}

/** 多行内容的密钥类型用 textarea，其余用 password 掩码输入（同 GitPanel 凭证输入的写法） */
const MULTILINE_TYPES: SecretType[] = ["ssh_key", "kubeconfig", "custom"];

function isMultilineType(t: SecretType | null) {
  return !!t && MULTILINE_TYPES.includes(t);
}

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

// ---------------- 筛选与列表 ----------------

const filters = reactive({
  secret_type: null as SecretType | null,
  search: ""
});

let searchTimer: ReturnType<typeof setTimeout> | null = null;

function onSearchInput() {
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(search, 400);
}

const rows = ref<Secret[]>([]);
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
    const r = await getSecrets({
      page: pagination.page,
      page_size: pagination.pageSize,
      secret_type: filters.secret_type || undefined,
      search: filters.search.trim() || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch {
    // 加载失败由 n-data-table 空态兜底
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

function reset() {
  filters.secret_type = null;
  filters.search = "";
  search();
}

/**
 * 跳到资源关联页并预选该密钥；
 * 预选值暂存 sessionStorage（与资源关联页约定同一 key），
 * 避免带 query 跳转产生同名重复页签
 */
function gotoBindings(row: Secret) {
  sessionStorage.setItem(
    "secret-bindings-preset",
    JSON.stringify({ secret_id: row.id, secret_name: row.name })
  );
  router.push("/secret/bindings");
}

// ---------------- 查看明文 ----------------

const revealModal = ref(false);
const revealLoading = ref<number | null>(null);
const revealedName = ref("");
const revealedValue = ref("");

async function onReveal(row: Secret) {
  revealLoading.value = row.id;
  try {
    const r = await revealSecret(row.id);
    revealedName.value = row.name;
    revealedValue.value = r.data?.value || "";
    revealModal.value = true;
  } catch (e: any) {
    message(e?.message || "查看失败", { type: "error" });
  } finally {
    revealLoading.value = null;
  }
}

function onRevealToggle(show: boolean) {
  revealModal.value = show;
  if (!show) {
    revealedName.value = "";
    revealedValue.value = "";
  }
}

async function copyRevealed() {
  const ok = await copyText(revealedValue.value);
  if (ok) message("已复制到剪贴板", { type: "success" });
  else message("复制失败，请手动复制", { type: "error" });
}

// ---------------- 复制引用 ----------------

async function copyRef(row: Secret) {
  const ok = await copyText(`secret://${row.id}`);
  if (ok) {
    message("已复制引用，可粘贴到 Git / Jenkins 等凭证配置", {
      type: "success"
    });
  } else {
    message("复制失败，请手动复制", { type: "error" });
  }
}

// ---------------- 新建 / 编辑 ----------------

interface SecretForm {
  name: string;
  secret_type: SecretType | null;
  value: string;
  description: string;
}

const dialog = ref(false);
const saving = ref(false);
const editing = ref<Secret | null>(null);
const form = ref<SecretForm>({
  name: "",
  secret_type: null,
  value: "",
  description: ""
});

function openCreate() {
  editing.value = null;
  form.value = { name: "", secret_type: null, value: "", description: "" };
  dialog.value = true;
}

function openEdit(row: Secret) {
  editing.value = row;
  form.value = {
    name: row.name,
    secret_type: row.secret_type,
    value: "",
    description: row.description || ""
  };
  dialog.value = true;
}

async function save() {
  if (!form.value.name.trim()) {
    message("请填写名称", { type: "warning" });
    return;
  }
  if (!form.value.secret_type) {
    message("请选择类型", { type: "warning" });
    return;
  }
  if (!editing.value && !form.value.value) {
    message("请填写密钥值", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    if (editing.value) {
      const data: Record<string, any> = {
        name: form.value.name.trim(),
        secret_type: form.value.secret_type,
        description: form.value.description
      };
      // 留空则不修改密钥值
      if (form.value.value) data.value = form.value.value;
      await updateSecret(editing.value.id, data);
    } else {
      await createSecret({
        name: form.value.name.trim(),
        secret_type: form.value.secret_type,
        value: form.value.value,
        description: form.value.description
      });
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

// ---------------- 删除 ----------------

async function remove(row: Secret) {
  try {
    await deleteSecret(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    // 被资源关联等场景直接透出后端错误信息
    message(e?.message || "删除失败", { type: "error" });
  }
}

// ---------------- 表格 ----------------

const ViewIcon = useRenderIcon("ri:eye-line");
const RefIcon = useRenderIcon("ri:links-line");
const BindIcon = useRenderIcon("ri:link");
const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");
const SearchIcon = useRenderIcon("ri:search-line", {
  width: "14px",
  height: "14px"
});
const ResetIcon = useRenderIcon("ri:refresh-line", {
  width: "14px",
  height: "14px"
});

const columns: DataTableColumns<Secret> = [
  {
    title: "ID",
    key: "id",
    width: 70,
    render: row => `#${row.id}`
  },
  {
    title: "名称",
    key: "name",
    width: 180,
    ellipsis: { tooltip: true }
  },
  {
    title: "类型",
    key: "secret_type",
    width: 110,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: SECRET_TYPE_TAG_TYPE[row.secret_type] || "default",
          bordered: false
        },
        {
          default: () =>
            row.secret_type_label ||
            SECRET_TYPE_LABELS[row.secret_type] ||
            row.secret_type
        }
      )
  },
  {
    title: "关联数",
    key: "binding_count",
    width: 80,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.binding_count ? "info" : "default",
          bordered: false
        },
        { default: () => String(row.binding_count ?? 0) }
      )
  },
  {
    title: "描述",
    key: "description",
    minWidth: 160,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "创建人",
    key: "created_by_name",
    width: 90,
    render: row => row.created_by_name || "-"
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 160,
    render: row => formatTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 210,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NPopconfirm,
          { onPositiveClick: () => onReveal(row) },
          {
            default: () => "查看明文将记录审计日志，确认查看？",
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => "查看明文",
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "warning",
                        loading: revealLoading.value === row.id
                      },
                      { icon: () => h(ViewIcon) }
                    )
                }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "复制引用",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "info",
                  onClick: () => copyRef(row)
                },
                { icon: () => h(RefIcon) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "关联资源",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "success",
                  onClick: () => gotoBindings(row)
                },
                { icon: () => h(BindIcon) }
              )
          }
        ),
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
            default: () => `确认删除密钥「${row.name}」？引用它的配置将失效`,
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

onMounted(async () => {
  load();
  await loadResourceModels();
  applyStoredPreset();
});

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer);
});
</script>

<template>
  <div class="page secret-page">
    <n-tabs
      :value="activeTab"
      type="line"
      class="secret-tabs"
      @update:value="onTabChange"
    >
      <n-tab-pane name="vault" tab="密钥库">
        <div class="tab-body">
          <div class="toolbar">
            <div class="toolbar-filters">
              <n-select
                v-model:value="filters.secret_type"
                clearable
                size="small"
                :options="SECRET_TYPE_OPTIONS"
                placeholder="类型"
                class="f-type"
                @update:value="search"
              />
              <n-input
                v-model:value="filters.search"
                clearable
                size="small"
                placeholder="搜索名称"
                class="f-search"
                @update:value="onSearchInput"
                @clear="search"
              />
            </div>

            <div class="toolbar-actions">
              <n-button
                size="small"
                :render-icon="() => h(SearchIcon)"
                @click="search"
              >
                查询
              </n-button>
              <n-button
                size="small"
                quaternary
                :render-icon="() => h(ResetIcon)"
                @click="reset"
              >
                重置
              </n-button>
              <n-button size="small" type="primary" @click="openCreate">
                新建密钥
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
            :scroll-x="1300"
            striped
            flex-height
          />
        </div>
      </n-tab-pane>

      <n-tab-pane
        v-for="m in resourceModels"
        :key="m.model"
        :name="modelTabName(m.model)"
        :tab="`${m.model_name}（${m.instance_count ?? 0}）`"
        display-directive="show"
      >
        <div class="tab-body">
          <ModelBindings
            v-if="visitedTabs.has(modelTabName(m.model))"
            :model-id="m.model"
            :model-code="m.model_code"
            :model-name="m.model_name"
          />
        </div>
      </n-tab-pane>
    </n-tabs>

    <!-- 新建 / 编辑密钥 -->
    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑密钥' : '新建密钥'"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="80px">
        <n-form-item label="名称" :show-require-mark="true">
          <n-input
            v-model:value="form.name"
            placeholder="用途说明，如 生产数据库密码"
          />
        </n-form-item>
        <n-form-item label="类型" :show-require-mark="true">
          <n-select
            v-model:value="form.secret_type"
            :options="SECRET_TYPE_OPTIONS"
            placeholder="选择类型"
          />
        </n-form-item>
        <n-form-item label="密钥值" :show-require-mark="!editing">
          <n-input
            v-model:value="form.value"
            :type="isMultilineType(form.secret_type) ? 'textarea' : 'password'"
            :rows="isMultilineType(form.secret_type) ? 4 : undefined"
            show-password-on="click"
            :placeholder="
              editing ? '留空则不修改' : '粘贴密码 / 私钥 / 令牌内容'
            "
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :rows="2"
            placeholder="选填"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="dialog = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 明文展示 -->
    <n-modal
      :show="revealModal"
      preset="card"
      :title="`密钥明文：${revealedName}`"
      style="width: 520px"
      @update:show="onRevealToggle"
    >
      <n-alert type="warning" :show-icon="true" class="reveal-warning">
        本次查看已记录审计，请妥善保管，勿在公共场合展示。
      </n-alert>
      <div class="reveal-row">
        <n-input
          :value="revealedValue"
          readonly
          type="textarea"
          :rows="4"
          class="reveal-input"
        />
      </div>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="onRevealToggle(false)">关闭</n-button>
          <n-button type="primary" @click="copyRevealed">复制</n-button>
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

/* tabs 撑满页面高度，pane 内部为 flex 列布局 */
.secret-tabs {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

.secret-tabs :deep(.n-tabs-pane-wrapper) {
  flex: 1;
  min-height: 0;
}

.secret-tabs :deep(.n-tab-pane) {
  height: 100%;
  padding: 0;
}

.tab-body {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding-top: 12px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 12px;
}

.toolbar-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.toolbar-filters .f-type {
  width: 130px;
}

.toolbar-filters .f-search {
  width: 180px;
}

.toolbar-actions {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

/* 与任务列表页一致：small 尺寸 + 12px 字号，撑满页面到底部 */
.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.action-cell {
  display: flex;
  gap: 4px;
  justify-content: center;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.reveal-warning {
  margin-bottom: 16px;
}

.reveal-input :deep(textarea) {
  font-family: monospace;
}
</style>
