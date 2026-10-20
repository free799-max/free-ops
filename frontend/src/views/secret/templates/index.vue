<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import { useRoute } from "vue-router";
import {
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { IconifyIconOnline } from "@/components/ReIcon";
import { getModels, type AssetModel } from "@/api/cmdb";
import {
  deleteCredentialTemplate,
  getCredentialTemplates,
  revealCredentialTemplate,
  SECRET_TYPE_LABELS,
  SECRET_TYPE_TAG_TYPE,
  USAGE_LABELS,
  USAGE_TAG_TYPE,
  type CredentialTemplate,
  type SecretType
} from "@/api/secret";
import { secretDetailLine, secretTypeMeta } from "../credentialMeta";
import { groupModelOptions } from "../modelOptions";
import SecretEditorModal from "../components/SecretEditorModal.vue";

defineOptions({ name: "SecretTemplates" });

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm") : "-";
}

// ---------------- 模型选项 ----------------

const models = ref<AssetModel[]>([]);

const modelOptions = computed(() => groupModelOptions(models.value));

async function loadModels() {
  try {
    const r = await getModels();
    models.value = r.data || [];
  } catch {
    models.value = [];
  }
}

// ---------------- 列表 ----------------

const route = useRoute();
const initialModelId = Number(route.query.model_id);

const filters = reactive({
  search: "",
  model_id:
    Number.isFinite(initialModelId) && initialModelId > 0
      ? initialModelId
      : (null as number | null)
});

const rows = ref<CredentialTemplate[]>([]);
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
    const r = await getCredentialTemplates({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: filters.search.trim() || undefined,
      model_id: filters.model_id || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch {
    rows.value = [];
    pagination.itemCount = 0;
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

function resetSearch() {
  filters.search = "";
  filters.model_id = null;
  search();
}

// ---------------- 新建 / 编辑 ----------------

const editorShow = ref(false);
const editing = ref<CredentialTemplate | null>(null);

function openCreate() {
  editing.value = null;
  editorShow.value = true;
}

function openEdit(row: CredentialTemplate) {
  editing.value = row;
  editorShow.value = true;
}

function onSaved() {
  editorShow.value = false;
  load();
}

// ---------------- 查看明文 ----------------

const revealShow = ref(false);
const revealLoading = ref<number | null>(null);
const revealedName = ref("");
const revealedType = ref<SecretType | null>(null);
const revealedFields = ref<Record<string, string>>({});

const REVEAL_FIELD_LABELS: Record<string, string> = {
  password: "密码",
  private_key: "私钥",
  passphrase: "私钥口令",
  token: "令牌",
  secret_access_key: "SecretKey",
  kubeconfig: "Kubeconfig",
  cert: "证书链",
  ca: "CA 证书",
  content: "内容"
};

function revealFieldLabel(key: string) {
  return REVEAL_FIELD_LABELS[key] || key;
}

async function onReveal(row: CredentialTemplate) {
  revealLoading.value = row.id;
  try {
    const r = await revealCredentialTemplate(row.id);
    revealedName.value = row.name;
    revealedType.value = r.data?.secret_type || row.secret_type;
    revealedFields.value = r.data?.fields || {
      value: r.data?.value || ""
    };
    revealShow.value = true;
  } catch (e: any) {
    message(e?.message || "查看失败", { type: "error" });
  } finally {
    revealLoading.value = null;
  }
}

function onRevealToggle(show: boolean) {
  revealShow.value = show;
  if (!show) {
    revealedName.value = "";
    revealedType.value = null;
    revealedFields.value = {};
  }
}

// ---------------- 删除 ----------------

async function remove(row: CredentialTemplate) {
  try {
    await deleteCredentialTemplate(row.id);
    message("凭证模板已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const ViewIcon = useRenderIcon("ri:eye-line");
const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

function modelTags(row: CredentialTemplate) {
  const names = (row.models || []).map(m => m.name || m.code);
  if (!names.length) return [h("span", { class: "muted" }, "未关联")];
  const shown = names.slice(0, 3);
  const tags = shown.map(name =>
    h(
      NTag,
      { size: "small", bordered: false, type: "default" },
      { default: () => name }
    )
  );
  if (names.length > shown.length) {
    tags.push(
      h(
        NTooltip,
        { trigger: "hover" },
        {
          default: () => names.join("、"),
          trigger: () =>
            h(
              NTag,
              { size: "small", bordered: false, type: "default" },
              { default: () => `+${names.length - shown.length}` }
            )
        }
      )
    );
  }
  return tags;
}

const columns: DataTableColumns<CredentialTemplate> = [
  {
    title: "模板名称",
    key: "name",
    width: 260,
    ellipsis: { tooltip: true },
    render: row => {
      const meta = secretTypeMeta(row.secret_type);
      return h("div", { class: "name-cell" }, [
        h(
          "span",
          {
            class: "name-icon",
            style: { color: meta.color, background: `${meta.color}14` }
          },
          [h(IconifyIconOnline, { icon: meta.icon, width: 15 })]
        ),
        h("span", { class: "name-text" }, row.name)
      ]);
    }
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
          default: () => SECRET_TYPE_LABELS[row.secret_type] || row.secret_type
        }
      )
  },
  {
    title: "用途",
    key: "usage",
    width: 110,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: USAGE_TAG_TYPE[row.usage] || "default",
          bordered: false
        },
        { default: () => row.usage_label || USAGE_LABELS[row.usage] }
      )
  },
  {
    title: "账号 / 标识",
    key: "username",
    width: 170,
    ellipsis: { tooltip: true },
    render: row => row.username || secretDetailLine(row)
  },
  {
    title: "关联模型",
    key: "models",
    width: 240,
    render: row => h("div", { class: "model-tags" }, modelTags(row))
  },
  {
    title: "创建人",
    key: "created_by_name",
    width: 100,
    render: row => row.created_by_name || "-"
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 150,
    render: row => formatTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 124,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "查看明文（记审计）",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "warning",
                  loading: revealLoading.value === row.id,
                  onClick: () => onReveal(row)
                },
                { icon: () => h(ViewIcon) }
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
            default: () =>
              `删除模板「${row.name}」？关联的 ${row.model_count} 个模型将失去该模板`,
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
  loadModels();
  load();
});
</script>

<template>
  <div class="page">
    <div class="toolbar">
      <div class="toolbar-filters">
        <n-input
          v-model:value="filters.search"
          clearable
          size="small"
          placeholder="搜索模板名称"
          class="f-search"
          @keyup.enter="search"
        />
        <n-select
          v-model:value="filters.model_id"
          clearable
          filterable
          size="small"
          :options="modelOptions"
          placeholder="按模型筛选"
          class="f-model"
          @update:value="search"
        />
        <n-button size="small" type="primary" @click="search">查询</n-button>
        <n-button size="small" @click="resetSearch">重置</n-button>
      </div>
      <div class="toolbar-actions">
        <n-button size="small" type="primary" @click="openCreate">
          新建模板
        </n-button>
      </div>
    </div>

    <n-data-table
      remote
      size="small"
      class="records-table"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      :scroll-x="1264"
      striped
      flex-height
    />

    <!-- 新建 / 编辑 -->
    <SecretEditorModal
      v-model:show="editorShow"
      mode="template"
      :editing="editing"
      :preset-model-ids="filters.model_id ? [filters.model_id] : []"
      @saved="onSaved"
    />

    <!-- 查看明文 -->
    <n-modal
      :show="revealShow"
      preset="card"
      :bordered="false"
      :title="`模板明文：${revealedName}`"
      :style="{ width: 'min(620px, calc(100vw - 32px))' }"
      @update:show="onRevealToggle"
    >
      <n-alert type="warning" :show-icon="true" class="reveal-warning">
        本次查看已记录审计，请勿在公共场合展示。
      </n-alert>
      <div class="reveal-fields">
        <div
          v-for="(value, key) in revealedFields"
          :key="key"
          class="reveal-field"
        >
          <div class="reveal-field-head">
            <span class="reveal-label">{{ revealFieldLabel(key) }}</span>
          </div>
          <n-input
            :value="value"
            readonly
            type="textarea"
            :autosize="{ minRows: 1, maxRows: 6 }"
          />
        </div>
      </div>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="onRevealToggle(false)">关闭</n-button>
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

.f-search {
  width: 200px;
}

.f-model {
  width: 180px;
}

.toolbar-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.records-table {
  flex: 1;
  min-height: 0;
}

/* 与凭证列表一致：表头与单元格统一 12px */
.page :deep(.n-data-table) {
  font-size: 12px;
}

/*
 * 单元格内容由列的 render 函数创建，不携带本组件的 scope id，
 * 因此这里统一用 :deep 命中，否则类名形同虚设。
 */
.page :deep(.name-cell) {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.page :deep(.name-icon) {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 7px;
}

.page :deep(.name-text) {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 500;
  white-space: nowrap;
}

.page :deep(.model-tags) {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
}

.page :deep(.action-cell) {
  display: flex;
  gap: 4px;
  justify-content: center;
}

.page :deep(.muted) {
  color: #9ca3af;
}

.reveal-warning {
  margin-bottom: 12px;
}

.reveal-field + .reveal-field {
  margin-top: 12px;
}

.reveal-field-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.reveal-label {
  font-size: 12px;
  font-weight: 600;
  color: #4b5563;
}

.dialog-footer {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}
</style>
