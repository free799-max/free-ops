<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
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
import { getModels, type AssetModel } from "@/api/cmdb";
import {
  createBinding,
  deleteBinding,
  getBindings,
  getSecretOptions,
  SECRET_TYPE_LABELS,
  SECRET_TYPE_TAG_TYPE,
  updateBinding,
  USAGE_LABELS,
  USAGE_TAG_TYPE,
  USAGE_TYPE_SUGGEST,
  type SecretBinding,
  type SecretOption,
  type SecretUsage
} from "@/api/secret";

defineOptions({ name: "SecretDefaultBindings" });

const USAGE_OPTIONS = Object.entries(USAGE_LABELS).map(([value, label]) => ({
  label,
  value
}));

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

// ---------------- 模型 / 密钥选项 ----------------

const models = ref<AssetModel[]>([]);
const secretOptions = ref<SecretOption[]>([]);

const modelOptions = computed(() =>
  models.value.map(m => ({ label: m.name, value: m.id }))
);

/** 密钥选项，按用途建议的密钥类型过滤；无匹配时回退全部 */
function secretOptionsFor(usage: SecretUsage | null) {
  const suggest = usage ? USAGE_TYPE_SUGGEST[usage] : null;
  const matched = suggest
    ? secretOptions.value.filter(o => o.secret_type === suggest)
    : [];
  const list = matched.length ? matched : secretOptions.value;
  return list.map(o => ({
    label: `${o.name}（${SECRET_TYPE_LABELS[o.secret_type] || o.secret_type}）`,
    value: o.id
  }));
}

async function loadModels() {
  try {
    const r = await getModels();
    models.value = r.data || [];
  } catch {
    models.value = [];
  }
}

async function loadSecretOptions() {
  try {
    const r = await getSecretOptions();
    secretOptions.value = r.data || [];
  } catch {
    secretOptions.value = [];
  }
}

// ---------------- 默认绑定列表 ----------------

const filters = reactive({
  model_id: null as number | null
});

const rows = ref<SecretBinding[]>([]);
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
    const r = await getBindings({
      page: pagination.page,
      page_size: pagination.pageSize,
      scope: "default",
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

// ---------------- 设置默认 ----------------

const setModal = ref(false);
const setSaving = ref(false);
const setForm = reactive({
  model_id: null as number | null,
  usage: null as SecretUsage | null,
  secret_id: null as number | null
});

const setSecretOptions = computed(() => secretOptionsFor(setForm.usage));

function openSet() {
  setForm.model_id = null;
  setForm.usage = null;
  setForm.secret_id = null;
  setModal.value = true;
}

async function submitSet() {
  if (!setForm.model_id || !setForm.usage || !setForm.secret_id) {
    message("请选择模型、用途和密钥", { type: "warning" });
    return;
  }
  setSaving.value = true;
  try {
    await createBinding({
      secret_id: setForm.secret_id,
      model_id: setForm.model_id,
      usage: setForm.usage
    });
    message("已设置默认密钥", { type: "success" });
    setModal.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "设置失败", { type: "error" });
  } finally {
    setSaving.value = false;
  }
}

// ---------------- 更换 / 移除 ----------------

const rebindModal = ref(false);
const rebindSaving = ref(false);
const rebindTarget = ref<SecretBinding | null>(null);
const rebindSecretId = ref<number | null>(null);

const rebindSecretOptions = computed(() =>
  secretOptionsFor(rebindTarget.value?.usage || null)
);

function openRebind(row: SecretBinding) {
  rebindTarget.value = row;
  rebindSecretId.value = null;
  rebindModal.value = true;
}

async function submitRebind() {
  if (!rebindTarget.value) return;
  if (!rebindSecretId.value) {
    message("请选择新密钥", { type: "warning" });
    return;
  }
  rebindSaving.value = true;
  try {
    await updateBinding(rebindTarget.value.id, {
      secret_id: rebindSecretId.value
    });
    message("已更换", { type: "success" });
    rebindModal.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "更换失败", { type: "error" });
  } finally {
    rebindSaving.value = false;
  }
}

async function remove(row: SecretBinding) {
  try {
    await deleteBinding(row.id);
    message("已移除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "移除失败", { type: "error" });
  }
}

const RebindIcon = useRenderIcon("ri:exchange-line");
const RemoveIcon = useRenderIcon("ri:close-circle-line");
const SearchIcon = useRenderIcon("ri:search-line", {
  width: "14px",
  height: "14px"
});

const columns: DataTableColumns<SecretBinding> = [
  {
    title: "模型",
    key: "model_name",
    width: 140,
    render: row => row.model_name || `#${row.model}`
  },
  {
    title: "用途",
    key: "usage",
    width: 120,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: USAGE_TAG_TYPE[row.usage] || "default",
          bordered: false
        },
        { default: () => row.usage_label || USAGE_LABELS[row.usage] || row.usage }
      )
  },
  {
    title: "默认密钥",
    key: "secret_name",
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: row =>
      h("div", { class: "secret-cell" }, [
        h("span", row.secret_name || `#${row.secret}`),
        h(
          NTag,
          {
            size: "tiny",
            type: SECRET_TYPE_TAG_TYPE[row.secret_type] || "default",
            bordered: false
          },
          {
            default: () =>
              SECRET_TYPE_LABELS[row.secret_type] || row.secret_type
          }
        )
      ])
  },
  {
    title: "设置人",
    key: "created_by_name",
    width: 90,
    render: row => row.created_by_name || "-"
  },
  {
    title: "设置时间",
    key: "created_at",
    width: 160,
    render: row => formatTime(row.created_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 110,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "更换",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => openRebind(row)
                },
                { icon: () => h(RebindIcon) }
              )
          }
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => remove(row) },
          {
            default: () =>
              "确认移除该默认密钥？未单独绑定的实例将无可用凭证",
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => "移除",
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "error"
                      },
                      { icon: () => h(RemoveIcon) }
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
  loadSecretOptions();
  load();
});
</script>

<template>
  <div class="default-bindings">
    <div class="toolbar">
      <div class="toolbar-filters">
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
      </div>
      <div class="toolbar-actions">
        <n-button
          size="small"
          :render-icon="() => h(SearchIcon)"
          @click="search"
        >
          查询
        </n-button>
        <n-button size="small" type="primary" @click="openSet">
          设置默认
        </n-button>
      </div>
    </div>

    <n-alert type="info" :show-icon="true" class="scope-tip">
      默认密钥在实例未单独绑定时自动回落使用；实例级绑定优先于模型默认。
    </n-alert>

    <n-data-table
      remote
      size="small"
      class="records-table"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      :scroll-x="900"
      striped
      flex-height
    />

    <!-- 设置默认 -->
    <n-modal
      v-model:show="setModal"
      preset="card"
      title="设置模型默认密钥"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="资源模型" :show-require-mark="true">
          <n-select
            v-model:value="setForm.model_id"
            filterable
            :options="modelOptions"
            placeholder="选择模型"
          />
        </n-form-item>
        <n-form-item label="用途" :show-require-mark="true">
          <n-select
            v-model:value="setForm.usage"
            :options="USAGE_OPTIONS"
            placeholder="选择凭证用途"
            @update:value="setForm.secret_id = null"
          />
        </n-form-item>
        <n-form-item label="密钥" :show-require-mark="true">
          <n-select
            v-model:value="setForm.secret_id"
            filterable
            :options="setSecretOptions"
            :disabled="!setForm.usage"
            placeholder="选择密钥（已按建议类型过滤）"
          />
        </n-form-item>
      </n-form>
      <n-alert type="info" :show-icon="true" class="bind-tip">
        同一模型同一用途已有默认密钥时将自动更换为新密钥。
      </n-alert>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="setModal = false">取消</n-button>
          <n-button type="primary" :loading="setSaving" @click="submitSet">
            设置
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 更换 -->
    <n-modal
      v-model:show="rebindModal"
      preset="card"
      title="更换默认密钥"
      style="width: 480px"
    >
      <n-form v-if="rebindTarget" label-placement="left" label-width="90px">
        <n-form-item label="模型">
          <span>{{ rebindTarget.model_name }}</span>
        </n-form-item>
        <n-form-item label="用途">
          <span>{{ rebindTarget.usage_label }}</span>
        </n-form-item>
        <n-form-item label="当前密钥">
          <span>{{ rebindTarget.secret_name }}</span>
        </n-form-item>
        <n-form-item label="新密钥" :show-require-mark="true">
          <n-select
            v-model:value="rebindSecretId"
            filterable
            :options="rebindSecretOptions"
            placeholder="选择密钥（已按建议类型过滤）"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="rebindModal = false">取消</n-button>
          <n-button type="primary" :loading="rebindSaving" @click="submitRebind">
            更换
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.default-bindings {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.default-bindings :deep(.n-data-table) {
  display: flex;
  flex-direction: column;
  font-size: 12px;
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

.f-model {
  width: 200px;
}

.toolbar-actions {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

.scope-tip {
  margin-bottom: 12px;
}

/* 表格占满剩余高度 */
.records-table {
  flex: 1;
  min-height: 0;
}

.secret-cell {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
}

.secret-cell span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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

.bind-tip {
  margin-top: 8px;
}
</style>
