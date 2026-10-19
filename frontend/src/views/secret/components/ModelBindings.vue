<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NTag,
  type DataTableColumns
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { getInstances, type InstanceRow } from "@/api/cmdb";
import {
  ALL_USAGES,
  createBinding,
  deleteBinding,
  getBindings,
  getSecretOptions,
  SECRET_TYPE_LABELS,
  updateBinding,
  USAGE_LABELS,
  USAGE_TAG_TYPE,
  USAGE_TYPE_SUGGEST,
  type SecretBinding,
  type SecretOption,
  type SecretUsage
} from "@/api/secret";

defineOptions({ name: "SecretModelBindings" });

/** 密钥列表页的模型页签：展示该模型的 CMDB 实例及其凭证配置 */
const props = defineProps<{
  modelId: number;
  modelCode: string;
  modelName: string;
}>();

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

// ---------------- 密钥选项 ----------------

const secretOptions = ref<SecretOption[]>([]);

async function loadSecretOptions() {
  try {
    const r = await getSecretOptions();
    secretOptions.value = r.data || [];
  } catch {
    secretOptions.value = [];
  }
}

/** 按用途建议的密钥类型过滤；无匹配时回退全部 */
function secretOptionsFor(usage: SecretUsage) {
  const suggest = USAGE_TYPE_SUGGEST[usage];
  const matched = secretOptions.value.filter(o => o.secret_type === suggest);
  const list = matched.length ? matched : secretOptions.value;
  return list.map(o => ({
    label: `${o.name}（${SECRET_TYPE_LABELS[o.secret_type] || o.secret_type}）`,
    value: o.id
  }));
}

// ---------------- 实例列表与绑定 ----------------

const rows = ref<InstanceRow[]>([]);
const loading = ref(false);
const search = ref("");
/** 实例 id → 该实例的凭证绑定 */
const bindingsMap = ref<Record<number, SecretBinding[]>>({});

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
    const r = await getInstances(props.modelCode, {
      page: pagination.page,
      page_size: pagination.pageSize,
      search: search.value.trim() || undefined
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

function doSearch() {
  pagination.page = 1;
  load();
}

async function loadBindings() {
  try {
    const r = await getBindings({
      model_id: props.modelId,
      scope: "instance",
      page_size: 500
    });
    const map: Record<number, SecretBinding[]> = {};
    (r.data?.list || []).forEach(b => {
      if (b.instance == null) return;
      (map[b.instance] ||= []).push(b);
    });
    bindingsMap.value = map;
  } catch {
    bindingsMap.value = {};
  }
}

const columns: DataTableColumns<InstanceRow> = [
  {
    title: "实例",
    key: "display_name",
    minWidth: 160,
    ellipsis: { tooltip: true },
    render: row => row.display_name || `#${row.id}`
  },
  {
    title: "已配置凭证",
    key: "bindings",
    minWidth: 240,
    render: row => {
      const list = bindingsMap.value[row.id] || [];
      if (!list.length) return h("span", { class: "no-binding" }, "未配置");
      return h(
        "div",
        { class: "binding-tags" },
        list.map(b =>
          h(
            NTag,
            {
              size: "small",
              type: USAGE_TAG_TYPE[b.usage] || "default",
              bordered: false
            },
            {
              default: () => `${b.usage_label || b.usage}：${b.secret_name}`
            }
          )
        )
      );
    }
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
    width: 110,
    align: "center",
    fixed: "right",
    render: row =>
      h(
        NButton,
        { size: "small", type: "primary", onClick: () => openConfig(row) },
        { default: () => "配置凭证" }
      )
  }
];

// ---------------- 配置凭证弹窗 ----------------

const configModal = ref(false);
const configTarget = ref<InstanceRow | null>(null);
const configBindings = ref<SecretBinding[]>([]);
const configLoading = ref(false);
const savingUsage = ref<SecretUsage | null>(null);
/** 每个用途当前选中的密钥 id */
const picked = reactive<Record<string, number | null>>({});

function bindingOf(usage: SecretUsage) {
  return configBindings.value.find(b => b.usage === usage) || null;
}

async function loadConfigBindings() {
  if (!configTarget.value) return;
  configLoading.value = true;
  try {
    const r = await getBindings({
      model_id: props.modelId,
      instance_id: configTarget.value.id,
      scope: "instance",
      page_size: 50
    });
    configBindings.value = r.data?.list || [];
  } catch {
    configBindings.value = [];
  } finally {
    configLoading.value = false;
  }
}

function openConfig(row: InstanceRow) {
  configTarget.value = row;
  ALL_USAGES.forEach(u => (picked[u] = null));
  configModal.value = true;
  loadConfigBindings();
}

/** 绑定（无现有绑定）或换绑（已有绑定） */
async function submitUsage(usage: SecretUsage) {
  const secretId = picked[usage];
  if (!secretId) {
    message("请选择密钥", { type: "warning" });
    return;
  }
  const existing = bindingOf(usage);
  savingUsage.value = usage;
  try {
    if (existing) {
      await updateBinding(existing.id, { secret_id: secretId });
      message("已换绑", { type: "success" });
    } else {
      await createBinding({
        secret_id: secretId,
        model_id: props.modelId,
        usage,
        instance_id: configTarget.value!.id
      });
      message("已绑定", { type: "success" });
    }
    picked[usage] = null;
    loadConfigBindings();
    loadBindings();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    savingUsage.value = null;
  }
}

async function unbind(usage: SecretUsage) {
  const existing = bindingOf(usage);
  if (!existing) return;
  savingUsage.value = usage;
  try {
    await deleteBinding(existing.id);
    message("已解绑", { type: "success" });
    loadConfigBindings();
    loadBindings();
  } catch (e: any) {
    message(e?.message || "解绑失败", { type: "error" });
  } finally {
    savingUsage.value = null;
  }
}

onMounted(() => {
  load();
  loadBindings();
  loadSecretOptions();
});
</script>

<template>
  <div class="model-bindings">
    <div class="toolbar">
      <n-input
        v-model:value="search"
        clearable
        size="small"
        placeholder="搜索实例"
        class="f-search"
        @keyup.enter="doSearch"
        @clear="doSearch"
      />
      <n-button size="small" @click="doSearch">查询</n-button>
    </div>

    <n-data-table
      remote
      size="small"
      class="instances-table"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      :scroll-x="800"
      striped
      flex-height
    />

    <!-- 配置凭证 -->
    <n-modal
      v-model:show="configModal"
      preset="card"
      :title="`配置凭证：${configTarget?.display_name || ''}`"
      style="width: 640px"
    >
      <n-spin :show="configLoading">
        <div class="usage-list">
          <div v-for="u in ALL_USAGES" :key="u" class="usage-row">
            <n-tag
              size="small"
              :type="USAGE_TAG_TYPE[u]"
              :bordered="false"
              class="usage-tag"
            >
              {{ USAGE_LABELS[u] }}
            </n-tag>
            <span class="usage-current" :class="{ empty: !bindingOf(u) }">
              {{ bindingOf(u)?.secret_name || "未配置" }}
            </span>
            <n-select
              v-model:value="picked[u]"
              filterable
              clearable
              size="small"
              class="usage-select"
              :options="secretOptionsFor(u)"
              placeholder="选择密钥（已按建议类型过滤）"
            />
            <n-button
              size="small"
              type="primary"
              :disabled="!picked[u]"
              :loading="savingUsage === u"
              @click="submitUsage(u)"
            >
              {{ bindingOf(u) ? "换绑" : "绑定" }}
            </n-button>
            <n-popconfirm v-if="bindingOf(u)" @positive-click="unbind(u)">
              <template #trigger>
                <n-button size="small" quaternary type="error">解绑</n-button>
              </template>
              确认解绑该用途的密钥？
            </n-popconfirm>
          </div>
        </div>
      </n-spin>
      <n-alert type="info" :show-icon="true" class="usage-tip">
        实例未配置的用途将回落到「默认密钥」中的模型级默认绑定。
      </n-alert>
    </n-modal>
  </div>
</template>

<style scoped>
.model-bindings {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.model-bindings :deep(.n-data-table) {
  font-size: 12px;
}

.toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
  padding-bottom: 12px;
}

.f-search {
  width: 200px;
}

/* 表格占满页签剩余高度 */
.instances-table {
  flex: 1;
  min-height: 0;
}

.no-binding {
  color: #a8abb2;
}

.binding-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.usage-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.usage-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.usage-tag {
  flex-shrink: 0;
  width: 76px;
  justify-content: center;
}

.usage-current {
  flex-shrink: 0;
  width: 140px;
  overflow: hidden;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.usage-current.empty {
  color: #a8abb2;
}

.usage-select {
  flex: 1;
  min-width: 0;
}

.usage-tip {
  margin-top: 12px;
}
</style>
