<script setup lang="ts">
import { computed, h, onBeforeUnmount, onMounted, reactive, ref } from "vue";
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
import { IconifyIconOnline } from "@/components/ReIcon";
import { modelIconColor } from "@/views/cmdb/models/modelIcons";
import {
  deleteBinding,
  deleteSecret,
  getBindings,
  getResources,
  getSecrets,
  revealSecret,
  SECRET_TYPE_LABELS,
  SECRET_TYPE_TAG_TYPE,
  USAGE_TAG_TYPE,
  type Secret,
  type SecretBinding,
  type SecretResource,
  type SecretReveal,
  type SecretType
} from "@/api/secret";
import {
  SECRET_TYPE_OPTIONS,
  secretDetailLine,
  secretTypeMeta
} from "../credentialMeta";
import ModelBindings from "../components/ModelBindings.vue";
import SecretEditorModal from "../components/SecretEditorModal.vue";

defineOptions({ name: "SecretList" });

const TYPE_FILTER_OPTIONS = SECRET_TYPE_OPTIONS;

// ---------------- 左侧树：密钥库 + 每个已接入密钥管理的模型一个节点 ----------------

const selectedKey = ref("vault");
const resourceModels = ref<SecretResource[]>([]);
/** 首次选中的模型节点才挂载，挂载后保持 */
const visitedTabs = ref<Set<string>>(new Set());

function modelTabName(modelId: number) {
  return `model-${modelId}`;
}

/** 按 CMDB 模型分组归类（后端已按分组排序）；未分组的归入「未分组」 */
interface ModelGroupSection {
  key: string;
  name: string;
  models: SecretResource[];
}

const modelGroups = computed<ModelGroupSection[]>(() => {
  const map = new Map<string, ModelGroupSection>();
  for (const m of resourceModels.value) {
    const key = m.group_id != null ? `g-${m.group_id}` : "g-none";
    if (!map.has(key)) {
      map.set(key, { key, name: m.group_name || "未分组", models: [] });
    }
    map.get(key)!.models.push(m);
  }
  return [...map.values()];
});

function selectNode(key: string) {
  selectedKey.value = key;
  if (!visitedTabs.value.has(key)) visitedTabs.value.add(key);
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
 * 读取后立即删除；命中则选中对应模型节点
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
    selectedKey.value = tab;
    visitedTabs.value.add(tab);
  } catch {
    // 忽略损坏的暂存值
  }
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
/** 表格勾选的密钥 id（批量删除用） */
const checkedRowKeys = ref<Array<string | number>>([]);
const batchDeleting = ref(false);
const batchErrorModal = ref(false);
const batchErrors = ref<Array<{ name: string; message: string }>>([]);

function rowKey(row: Secret) {
  return row.id;
}

const checkedRows = computed(() => {
  const keys = new Set(checkedRowKeys.value.map(String));
  return rows.value.filter(row => keys.has(String(row.id)));
});

/** 选中项里仍被资源关联的数量，用于删除前提示 */
const checkedBoundCount = computed(
  () => checkedRows.value.filter(row => (row.binding_count ?? 0) > 0).length
);

function clearSelection() {
  checkedRowKeys.value = [];
}

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
  onUpdatePage(p: number) {
    pagination.page = p;
    clearSelection();
    load();
  },
  onUpdatePageSize(s: number) {
    pagination.pageSize = s;
    pagination.page = 1;
    clearSelection();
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
      search: filters.search.trim() || undefined,
      // 管理员查看全部（后端仅对 is_staff 生效）；普通用户仍只看自己的
      all: 1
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
  clearSelection();
  load();
}

function reset() {
  filters.secret_type = null;
  filters.search = "";
  search();
}

// ---------------- 查看明文 ----------------

const revealModal = ref(false);
const revealLoading = ref<number | null>(null);
const revealedName = ref("");
const revealedType = ref<SecretType | null>(null);
const revealedFields = ref<Record<string, string>>({});

const REVEAL_FIELD_LABELS: Record<string, string> = {
  password: "密码",
  private_key: "私钥",
  passphrase: "私钥口令",
  token: "令牌",
  secret_access_key: "SecretAccessKey",
  kubeconfig: "Kubeconfig",
  cert: "证书链",
  ca: "CA 证书",
  content: "内容",
  value: "内容"
};

function revealFieldLabel(key: string) {
  return REVEAL_FIELD_LABELS[key] || key;
}

async function onReveal(row: Secret) {
  revealLoading.value = row.id;
  try {
    const r = await revealSecret(row.id);
    revealedName.value = row.name;
    revealedType.value = r.data?.secret_type || row.secret_type;
    revealedFields.value = r.data?.fields || { value: r.data?.value || "" };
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
    revealedType.value = null;
    revealedFields.value = {};
  }
}

async function copyRevealedField(value: string) {
  const ok = await copyText(value);
  if (ok) message("已复制到剪贴板", { type: "success" });
  else message("复制失败，请手动复制", { type: "error" });
}

async function copyAllRevealed() {
  const text = Object.values(revealedFields.value).join("\n");
  await copyRevealedField(text);
}

// ---------------- 新建 / 编辑 ----------------

const editorShow = ref(false);
const editingSecret = ref<Secret | null>(null);

function openCreate() {
  editingSecret.value = null;
  editorShow.value = true;
}

function openEdit(row: Secret) {
  editingSecret.value = row;
  editorShow.value = true;
}

function onSecretSaved() {
  editorShow.value = false;
  load();
}

// ---------------- 删除 ----------------

async function remove(row: Secret) {
  try {
    await deleteSecret(row.id);
    checkedRowKeys.value = checkedRowKeys.value.filter(
      key => String(key) !== String(row.id)
    );
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    if (e?.response?.status === 409) {
      message("凭证仍有关联，请先在关联弹窗中解绑后再删除", {
        type: "warning"
      });
      openSecretBindings(row);
      return;
    }
    // 其他场景直接透出后端错误信息
    message(e?.message || "删除失败", { type: "error" });
  }
}

/** 批量删除：逐条调用现有删除接口，失败的（如仍有关联）汇总展示 */
async function batchRemove() {
  const selected = [...checkedRows.value];
  if (!selected.length) return;
  batchDeleting.value = true;
  const failures: Array<{ name: string; message: string }> = [];
  let removed = 0;
  for (const row of selected) {
    try {
      await deleteSecret(row.id);
      removed += 1;
    } catch (e: any) {
      failures.push({
        name: row.name,
        message: e?.message || "删除失败"
      });
    }
  }
  batchDeleting.value = false;
  clearSelection();
  if (removed) {
    message(`已删除 ${removed} 条凭证`, {
      type: failures.length ? "warning" : "success"
    });
  }
  if (failures.length) {
    batchErrors.value = failures;
    batchErrorModal.value = true;
  }
  load();
}

// ---------------- 关联资源 ----------------

const bindingsModal = ref(false);
const bindingsTarget = ref<Secret | null>(null);
const bindingsRows = ref<SecretBinding[]>([]);
const bindingsLoading = ref(false);
const unbindingId = ref<number | null>(null);

function openSecretBindings(row: Secret) {
  bindingsTarget.value = row;
  bindingsRows.value = [];
  bindingsModal.value = true;
  loadSecretBindings();
}

async function loadSecretBindings() {
  if (!bindingsTarget.value) return;
  bindingsLoading.value = true;
  try {
    const r = await getBindings({
      secret_id: bindingsTarget.value.id,
      all: 1,
      page_size: 500
    });
    bindingsRows.value = r.data?.list || [];
  } catch {
    bindingsRows.value = [];
  } finally {
    bindingsLoading.value = false;
  }
}

async function unbindBinding(binding: SecretBinding) {
  unbindingId.value = binding.id;
  try {
    await deleteBinding(binding.id);
    message("已解绑", { type: "success" });
    await loadSecretBindings();
    load();
  } catch (e: any) {
    message(e?.message || "解绑失败", { type: "error" });
  } finally {
    unbindingId.value = null;
  }
}

const bindingColumns: DataTableColumns<SecretBinding> = [
  {
    title: "资源",
    key: "model_name",
    minWidth: 150,
    render: row =>
      h(
        "div",
        {
          style: {
            display: "flex",
            flexDirection: "column",
            gap: "2px",
            lineHeight: "1.35"
          }
        },
        [
          h(
            "span",
            { style: { color: "#111827", fontWeight: "500" } },
            row.model_name || `#${row.model}`
          ),
          h(
            "span",
            { style: { color: "#94a3b8", fontSize: "11px" } },
            row.model_code
          )
        ]
      )
  },
  {
    title: "实例 / 范围",
    key: "instance_display",
    minWidth: 150,
    render: row =>
      row.instance_display
        ? row.instance_display
        : h(
            NTag,
            { size: "small", type: "info", bordered: false },
            { default: () => "默认绑定" }
          )
  },
  {
    title: "用途",
    key: "usage",
    width: 110,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: USAGE_TAG_TYPE[row.usage] || "default",
          bordered: false
        },
        { default: () => row.usage_label }
      )
  },
  {
    title: "来源",
    key: "scope",
    width: 100,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.scope === "default" ? "info" : "success",
          bordered: false
        },
        { default: () => (row.scope === "default" ? "默认绑定" : "实例绑定") }
      )
  },
  {
    title: "绑定时间",
    key: "created_at",
    width: 150,
    render: row => formatTime(row.created_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 90,
    align: "center",
    fixed: "right",
    render: row =>
      h(
        NPopconfirm,
        {
          onPositiveClick: () => unbindBinding(row),
          positiveButtonProps: {
            size: "tiny"
          },
          negativeButtonProps: {
            size: "tiny"
          }
        },
        {
          default: () =>
            row.scope === "default"
              ? "确认解绑该默认绑定？未单独绑定实例的回落将失效。"
              : "解绑后该实例将回落到默认绑定（如有），确认继续？",
          trigger: () =>
            h(
              NButton,
              {
                size: "tiny",
                type: "error",
                quaternary: true,
                loading: unbindingId.value === row.id
              },
              { default: () => "解绑" }
            )
        }
      )
  }
];

// ---------------- 表格 ----------------

const ViewIcon = useRenderIcon("ri:eye-line");
const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<Secret> = [
  {
    type: "selection",
    width: 42,
    fixed: "left"
  },
  {
    title: "名称",
    key: "name",
    minWidth: 220,
    ellipsis: { tooltip: true },
    render: row => {
      const meta = secretTypeMeta(row.secret_type);
      return h("div", { class: "secret-name-cell" }, [
        h(
          "span",
          {
            class: "secret-type-icon",
            style: { color: meta.color, background: `${meta.color}14` }
          },
          [h(IconifyIconOnline, { icon: meta.icon, width: 15 })]
        ),
        h("span", { class: "secret-name" }, row.name)
      ]);
    }
  },
  {
    title: "类型",
    key: "secret_type",
    width: 108,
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
    title: "账号 / 标识",
    key: "username",
    width: 170,
    ellipsis: { tooltip: true },
    render: row => {
      const detail = secretDetailLine(row);
      const isDefault = detail === secretTypeMeta(row.secret_type).summary;
      return h(
        "span",
        { class: isDefault ? "muted" : "" },
        row.username ||
          row.metadata?.access_key_id ||
          row.metadata?.cluster ||
          (isDefault ? "-" : detail)
      );
    }
  },
  {
    title: "来源",
    key: "created_by_name",
    width: 100,
    render: row =>
      row.created_by_name
        ? h("span", row.created_by_name)
        : h(
            NTag,
            {
              size: "small",
              type: "default",
              bordered: false
            },
            { default: () => "系统迁移" }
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
          bordered: false,
          class: "binding-count-tag",
          title: "查看关联资源并解绑",
          onClick: () => openSecretBindings(row)
        },
        { default: () => String(row.binding_count ?? 0) }
      )
  },
  {
    title: "描述",
    key: "description",
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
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
    width: 130,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NPopconfirm,
          {
            onPositiveClick: () => onReveal(row),
            positiveButtonProps: {
              size: "tiny"
            },
            negativeButtonProps: {
              size: "tiny"
            }
          },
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
          {
            onPositiveClick: () => remove(row),
            positiveButtonProps: {
              size: "tiny"
            },
            negativeButtonProps: {
              size: "tiny"
            }
          },
          {
            default: () => `确认删除凭证「${row.name}」？`,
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
    <div class="layout">
      <aside class="sider">
        <div
          class="nav-item"
          :class="{ active: selectedKey === 'vault' }"
          @click="selectNode('vault')"
        >
          <IconifyIconOnline icon="ri:key-2-line" class="nav-icon" />
          <span class="nav-label">凭证库</span>
        </div>

        <template v-if="modelGroups.length">
          <template v-for="g in modelGroups" :key="g.key">
            <div class="nav-group">{{ g.name }}</div>
            <div
              v-for="m in g.models"
              :key="m.model"
              class="nav-item"
              :class="{ active: selectedKey === modelTabName(m.model) }"
              @click="selectNode(modelTabName(m.model))"
            >
              <IconifyIconOnline
                :icon="m.model_icon || 'ri:database-2-line'"
                class="nav-icon"
                :style="{ color: modelIconColor(m.model_icon) }"
              />
              <span class="nav-label">{{ m.model_name }}</span>
              <span class="nav-count">{{ m.instance_count ?? 0 }}</span>
            </div>
          </template>
        </template>
        <div v-else class="nav-empty">暂无已订阅的接入模型</div>
      </aside>

      <main class="content">
        <div v-show="selectedKey === 'vault'" class="tab-body">
          <div class="toolbar">
            <div class="toolbar-filters">
              <n-select
                v-model:value="filters.secret_type"
                clearable
                size="small"
                :options="TYPE_FILTER_OPTIONS"
                placeholder="类型"
                class="f-type"
                @update:value="search"
              />
              <n-input
                v-model:value="filters.search"
                clearable
                size="small"
                placeholder="搜索名称 / 账号"
                class="f-search"
                @update:value="onSearchInput"
                @clear="search"
                @keyup.enter="search"
              />
              <span class="filter-divider" />
              <n-button size="small" type="primary" @click="search">
                查询
              </n-button>
              <n-button size="small" @click="reset">重置</n-button>
            </div>

            <div class="toolbar-actions">
              <n-popconfirm
                :disabled="!checkedRowKeys.length"
                :positive-button-props="{ size: 'tiny' }"
                :negative-button-props="{ size: 'tiny' }"
                @positive-click="batchRemove"
              >
                <template #trigger>
                  <n-button
                    size="small"
                    type="error"
                    class="batch-btn"
                    :disabled="!checkedRowKeys.length"
                    :loading="batchDeleting"
                  >
                    <template #icon>
                      <IconifyIconOnline icon="ri:delete-bin-6-line" />
                    </template>
                    批量删除<template v-if="checkedRowKeys.length">
                      （{{ checkedRowKeys.length }}）</template
                    >
                  </n-button>
                </template>
                <div class="batch-confirm">
                  确认删除选中的 {{ checkedRowKeys.length }} 条凭证？
                  <div v-if="checkedBoundCount" class="batch-warning">
                    其中
                    {{ checkedBoundCount }} 条仍有关联，删除会失败，请先解绑。
                  </div>
                  <div v-else class="batch-warning">
                    删除后引用它们的配置将失效。
                  </div>
                </div>
              </n-popconfirm>
              <n-button
                size="small"
                type="primary"
                class="create-btn"
                @click="openCreate"
              >
                <template #icon>
                  <IconifyIconOnline icon="ri:add-line" />
                </template>
                新建凭证
              </n-button>
            </div>
          </div>

          <n-data-table
            v-model:checked-row-keys="checkedRowKeys"
            remote
            size="small"
            :columns="columns"
            :data="rows"
            :row-key="rowKey"
            :loading="loading"
            :pagination="pagination"
            :bordered="false"
            :scroll-x="1300"
            striped
            flex-height
          />
        </div>

        <div
          v-for="m in resourceModels"
          v-show="selectedKey === modelTabName(m.model)"
          :key="m.model"
          class="tab-body"
        >
          <ModelBindings
            v-if="visitedTabs.has(modelTabName(m.model))"
            :model-id="m.model"
            :model-code="m.model_code"
            :model-name="m.model_name"
          />
        </div>
      </main>
    </div>

    <!-- 新建 / 编辑凭证 -->
    <SecretEditorModal
      v-model:show="editorShow"
      :editing="editingSecret"
      @saved="onSecretSaved"
    />

    <!-- 批量删除失败明细 -->
    <n-modal
      v-model:show="batchErrorModal"
      preset="card"
      :bordered="false"
      title="部分凭证未删除"
      :style="{ width: 'min(540px, calc(100vw - 32px))' }"
    >
      <n-alert type="warning" :show-icon="true" class="batch-error-tip">
        以下凭证仍被资源关联或删除失败，请先在「配置凭证」中解绑后再试。
      </n-alert>
      <div class="batch-error-list">
        <div
          v-for="item in batchErrors"
          :key="item.name"
          class="batch-error-item"
        >
          <span class="batch-error-name">{{ item.name }}</span>
          <span class="batch-error-msg">{{ item.message }}</span>
        </div>
      </div>
      <template #footer>
        <div style="display: flex; justify-content: flex-end">
          <n-button type="primary" @click="batchErrorModal = false">
            知道了
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 关联资源 -->
    <n-modal
      v-model:show="bindingsModal"
      preset="card"
      :bordered="false"
      :title="`关联资源：${bindingsTarget?.name || ''}`"
      :style="{ width: 'min(840px, calc(100vw - 32px))' }"
    >
      <div class="bindings-table-wrap">
        <n-spin :show="bindingsLoading">
          <n-data-table
            v-if="bindingsRows.length"
            size="small"
            :columns="bindingColumns"
            :data="bindingsRows"
            :loading="bindingsLoading"
            :pagination="false"
            :bordered="false"
            :max-height="360"
            :scroll-x="780"
          />
          <n-empty
            v-else-if="!bindingsLoading"
            class="bindings-empty"
            description="该凭证还没有关联任何资源"
          />
        </n-spin>
      </div>

      <template #footer>
        <div style="display: flex; justify-content: flex-end">
          <n-button type="primary" @click="bindingsModal = false">
            关闭
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 明文展示：按类型展开字段，密码/私钥/令牌分开复制 -->
    <n-modal
      :show="revealModal"
      preset="card"
      :bordered="false"
      :title="`凭证明文：${revealedName}`"
      :style="{ width: 'min(620px, calc(100vw - 32px))' }"
      @update:show="onRevealToggle"
    >
      <n-alert type="warning" :show-icon="true" class="reveal-warning">
        本次查看已记录审计，请妥善保管，勿在公共场合展示。
      </n-alert>
      <div class="reveal-fields">
        <div
          v-for="(value, key) in revealedFields"
          :key="key"
          class="reveal-field"
        >
          <div class="reveal-field-head">
            <span class="reveal-label">{{ revealFieldLabel(key) }}</span>
            <n-button text type="primary" @click="copyRevealedField(value)">
              复制
            </n-button>
          </div>
          <n-input
            :value="value"
            readonly
            type="textarea"
            :autosize="{ minRows: 1, maxRows: 6 }"
            class="reveal-input"
          />
        </div>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <n-tag v-if="revealedType" size="small" :bordered="false" type="info">
            {{ SECRET_TYPE_LABELS[revealedType] || revealedType }}
          </n-tag>
          <div class="footer-actions">
            <n-button @click="onRevealToggle(false)">关闭</n-button>
            <n-button type="primary" @click="copyAllRevealed"
              >复制全部</n-button
            >
          </div>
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

/* 左树右内容布局，撑满页面高度 */
.layout {
  display: flex;
  flex: 1;
  gap: 16px;
  min-height: 0;
}

.sider {
  flex-shrink: 0;
  width: 220px;
  padding: 8px;
  overflow: auto;
  background: rgb(0 0 0 / 2%);
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 8px;
}

.nav-group {
  padding: 10px 8px 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary, #909399);
  letter-spacing: 1px;
}

.nav-item {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 8px;
  margin-bottom: 2px;
  font-size: 13px;
  color: var(--el-text-color-regular, #606266);
  cursor: pointer;
  border-radius: 6px;
  transition:
    background 0.15s,
    color 0.15s;
}

.nav-item:hover {
  background: rgb(0 0 0 / 4%);
}

.nav-item.active {
  font-weight: 500;
  color: var(--el-color-primary, #409eff);
  background: var(--el-color-primary-light-9, #ecf5ff);
}

.nav-icon {
  flex-shrink: 0;
  width: 16px;
  height: 16px;
}

.nav-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.nav-count {
  flex-shrink: 0;
  min-width: 20px;
  padding: 0 6px;
  font-size: 12px;
  line-height: 18px;
  color: var(--el-text-color-secondary, #909399);
  text-align: center;
  background: rgb(0 0 0 / 5%);
  border-radius: 9px;
}

.nav-item.active .nav-count {
  color: var(--el-color-primary, #409eff);
  background: var(--el-color-primary-light-8, #d9ecff);
}

.nav-empty {
  padding: 6px 10px;
  font-size: 12px;
  color: var(--el-text-color-placeholder, #a8abb2);
}

.content {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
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
  width: 240px;
}

/* 筛选条件与操作按钮的轻分隔，避免一排控件糊在一起 */
.filter-divider {
  width: 1px;
  height: 18px;
  margin: 0 2px;
  background: var(--el-border-color-lighter, #e5e7eb);
}

.toolbar-actions .create-btn {
  padding-right: 14px;
  padding-left: 12px;
  border-radius: 6px;
}

.toolbar-actions .batch-btn {
  border-radius: 6px;
}

.batch-confirm {
  max-width: 270px;
  font-size: 13px;
  line-height: 1.6;
}

.batch-warning {
  margin-top: 4px;
  font-size: 12px;
  color: #b45309;
}

.batch-error-tip {
  margin-bottom: 12px;
}

.batch-error-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 280px;
  overflow-y: auto;
}

.batch-error-item {
  padding: 9px 10px;
  background: #f8fafc;
  border: 1px solid #eef1f6;
  border-radius: 8px;
}

.batch-error-name {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: #111827;
}

.batch-error-msg {
  display: block;
  margin-top: 2px;
  font-size: 12px;
  color: #b91c1c;
}

.page :deep(.binding-count-tag) {
  cursor: pointer;
  transition: filter 0.15s;
}

.page :deep(.binding-count-tag):hover {
  filter: brightness(0.96);
}

.bindings-table-wrap {
  min-height: 120px;
}

.bindings-empty {
  padding: 36px 0;
}

.toolbar-actions {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

@media (width <= 720px) {
  .toolbar-filters {
    width: 100%;
  }

  .toolbar-filters .f-search {
    flex: 1;
    width: auto;
    min-width: 180px;
  }

  .filter-divider {
    display: none;
  }
}

/* 与任务列表页一致：small 尺寸 + 12px 字号，撑满页面到底部 */
.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

/*
 * 单元格内容由列的 render 函数创建，不带本组件的 scope id，
 * 必须用 :deep 命中，否则这些类名不会生效。
 */
.page :deep(.action-cell) {
  display: flex;
  gap: 4px;
  justify-content: center;
}

.page :deep(.secret-name-cell) {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.page :deep(.secret-type-icon) {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 7px;
}

.page :deep(.secret-name) {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 500;
  white-space: nowrap;
}

.page :deep(.muted) {
  color: #a8abb2;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.footer-actions {
  display: flex;
  gap: 10px;
}

.reveal-warning {
  margin-bottom: 14px;
}

.reveal-fields {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.reveal-field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 4px;
}

.reveal-label {
  font-size: 12px;
  font-weight: 600;
  color: #64748b;
}

.reveal-input :deep(textarea) {
  font-family: var(
    --el-font-family-mono,
    "SFMono-Regular",
    Consolas,
    monospace
  );
  font-size: 12px;
}
</style>
