<script setup lang="ts">
import { computed, h, onBeforeUnmount, reactive, ref, watch } from "vue";
import { NButton, type DataTableColumns } from "naive-ui";
import { getSecrets, type Secret, type SecretType } from "@/api/secret";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  SECRET_TYPE_OPTIONS,
  secretDetailLine,
  secretTypeMeta
} from "@/views/secret/credentialMeta";

defineOptions({ name: "SecretPicker" });

/**
 * 密钥选择按钮：点击弹出凭证选择弹窗（支持搜索、类型筛选与服务端分页），
 * 选中后通过 select 事件抛出密钥 id，调用方一般填入 `secret://<id>` 引用
 */
const props = defineProps<{
  /** 只列出这些类型的密钥，不传则全部 */
  secretType?: SecretType | SecretType[] | null;
  disabled?: boolean;
}>();

const emit = defineEmits<{
  (e: "select", id: number): void;
}>();

const fixedType = computed<SecretType | null>(() => {
  if (typeof props.secretType === "string") return props.secretType;
  if (Array.isArray(props.secretType) && props.secretType.length === 1) {
    return props.secretType[0];
  }
  return null;
});

const allowedTypes = computed<SecretType[] | null>(() => {
  if (!props.secretType) return null;
  return Array.isArray(props.secretType)
    ? props.secretType
    : [props.secretType];
});

const typeOptions = computed(() => {
  const allowed = allowedTypes.value;
  if (!allowed) return SECRET_TYPE_OPTIONS;
  const set = new Set<string>(allowed);
  return SECRET_TYPE_OPTIONS.map(group => ({
    ...group,
    children: group.children.filter(c => set.has(c.value))
  })).filter(group => group.children.length > 0);
});

const showModal = ref(false);
const rows = ref<Secret[]>([]);
const loading = ref(false);
const search = ref("");
const typeFilter = ref<SecretType | null>(null);

let searchTimer: ReturnType<typeof setTimeout> | null = null;
let reqSeq = 0;

const pagination = reactive({
  size: "small" as const,
  page: 1,
  pageSize: 10,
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
  const seq = ++reqSeq;
  loading.value = true;
  try {
    const params: Parameters<typeof getSecrets>[0] = {
      page: pagination.page,
      page_size: pagination.pageSize,
      search: search.value.trim() || undefined,
      all: 1
    };
    const selectedType = typeFilter.value || fixedType.value;
    if (selectedType) {
      params.secret_type = selectedType;
    } else if (allowedTypes.value?.length) {
      params.secret_type__in = allowedTypes.value.join(",");
    }
    const r = await getSecrets(params);
    if (seq !== reqSeq) return;
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch {
    if (seq !== reqSeq) return;
    rows.value = [];
    pagination.itemCount = 0;
  } finally {
    if (seq === reqSeq) loading.value = false;
  }
}

function searchNow() {
  if (searchTimer) clearTimeout(searchTimer);
  pagination.page = 1;
  load();
}

watch(search, () => {
  if (!showModal.value) return;
  if (searchTimer) clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    pagination.page = 1;
    load();
  }, 350);
});

function onTypeChange() {
  pagination.page = 1;
  load();
}

function openModal() {
  if (searchTimer) clearTimeout(searchTimer);
  search.value = "";
  typeFilter.value = null;
  pagination.page = 1;
  showModal.value = true;
  load();
}

function choose(row: Secret) {
  emit("select", row.id);
  showModal.value = false;
}

function rowProps(row: Secret) {
  return {
    style: "cursor: pointer;",
    onClick: () => choose(row)
  };
}

const TABLE_THEME_OVERRIDES = {
  tdPaddingSmall: "5px 12px",
  thPaddingSmall: "8px 12px"
};

const ELLIPSIS_STYLE =
  "display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;";

const columns: DataTableColumns<Secret> = [
  {
    title: "名称",
    key: "name",
    width: 196,
    render: row =>
      h(
        "span",
        {
          title: row.name,
          style: `${ELLIPSIS_STYLE} font-weight: 500; color: #1f2937;`
        },
        row.name
      )
  },
  {
    title: "类型",
    key: "secret_type",
    width: 132,
    render: row => {
      const meta = secretTypeMeta(row.secret_type);
      return h(
        "div",
        {
          style: "display: flex; align-items: center; gap: 6px; min-width: 0;",
          title: row.secret_type_label || meta.label
        },
        [
          h(IconifyIconOnline, {
            icon: meta.icon,
            style: `color: ${meta.color}; font-size: 14px; flex-shrink: 0;`
          }),
          h(
            "span",
            { style: ELLIPSIS_STYLE },
            row.secret_type_label || meta.label
          )
        ]
      );
    }
  },
  {
    title: "账号 / 属性",
    key: "detail",
    width: 180,
    render: row => {
      const text = secretDetailLine(row) || "—";
      return h("span", { style: ELLIPSIS_STYLE, title: text }, text);
    }
  },
  {
    title: "描述",
    key: "description",
    width: 168,
    render: row => {
      const text = row.description || "—";
      return h("span", { style: ELLIPSIS_STYLE, title: text }, text);
    }
  },
  {
    title: "操作",
    key: "actions",
    width: 72,
    align: "center",
    fixed: "right",
    render: row =>
      h(
        NButton,
        {
          size: "tiny",
          type: "primary",
          secondary: true,
          onClick: (e: MouseEvent) => {
            e.stopPropagation();
            choose(row);
          }
        },
        { default: () => "选择" }
      )
  }
];

onBeforeUnmount(() => {
  if (searchTimer) clearTimeout(searchTimer);
});
</script>

<template>
  <n-button size="small" :disabled="disabled" @click="openModal">
    选择凭证
  </n-button>

  <n-modal
    v-model:show="showModal"
    preset="card"
    title="选择凭证"
    :style="{ width: 'min(840px, calc(100vw - 32px))' }"
    :bordered="false"
    class="secret-picker-modal"
  >
    <div class="picker-tip">
      <IconifyIconOnline icon="ri:key-2-line" class="tip-icon" />
      <span>选择一条凭证，将自动填入</span>
      <code>secret://密钥ID</code>
      <span>引用，运行时才解密使用，全程不展示明文。</span>
    </div>

    <div class="picker-toolbar">
      <n-input
        v-model:value="search"
        size="small"
        clearable
        placeholder="搜索名称、账号或描述"
        class="picker-search"
        @keyup.enter="searchNow"
        @clear="searchNow"
      >
        <template #prefix>
          <IconifyIconOnline icon="ri:search-line" />
        </template>
      </n-input>
      <n-select
        v-if="!fixedType"
        :value="typeFilter"
        size="small"
        clearable
        filterable
        :options="typeOptions"
        placeholder="全部类型"
        class="picker-type-select"
        @update:value="
          v => {
            typeFilter = v;
            onTypeChange();
          }
        "
      />
      <span class="picker-total">共 {{ pagination.itemCount }} 条</span>
    </div>

    <n-data-table
      remote
      size="small"
      striped
      :theme-overrides="TABLE_THEME_OVERRIDES"
      :columns="columns"
      :data="rows"
      :row-key="(row: Secret) => row.id"
      :loading="loading"
      :pagination="pagination"
      :max-height="390"
      :scroll-x="748"
      :bordered="false"
      :row-props="rowProps"
    />
  </n-modal>
</template>

<style scoped>
.picker-tip {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  padding: 8px 12px;
  margin-bottom: 12px;
  font-size: 12px;
  color: #475569;
  background: #f8fafc;
  border: 1px solid #eef1f6;
  border-radius: 6px;

  code {
    padding: 1px 6px;
    font-size: 12px;
    color: #4f46e5;
    background: #eef2ff;
    border-radius: 4px;
  }

  .tip-icon {
    font-size: 14px;
    color: #4f46e5;
  }
}

.picker-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;

  .picker-search {
    flex: 1;
    min-width: 180px;
  }

  .picker-type-select {
    flex-shrink: 0;
    width: 190px;
  }

  .picker-total {
    flex-shrink: 0;
    font-size: 12px;
    color: #64748b;
    white-space: nowrap;
  }
}
</style>
