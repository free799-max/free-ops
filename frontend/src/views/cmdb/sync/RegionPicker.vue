<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import Location from "~icons/ri/map-pin-line";
import {
  getModels,
  getInstances,
  type AssetModel,
  type InstanceFilterCondition,
  type InstanceRow
} from "@/api/cmdb";
import QueryBuilder from "../assets/components/QueryBuilder.vue";
import { cloudRegions } from "./regions";

const props = defineProps<{ provider: string }>();
const region = defineModel<string>({ required: true });
const hasBuiltin = !!cloudRegions[props.provider];
// builtin=平台内置地域；cmdb=从 CMDB 查询；manual=手动输入。OpenStack 等地域自定义的平台无内置列表。
const mode = ref<"builtin" | "cmdb" | "manual">(
  hasBuiltin ? "builtin" : "cmdb"
);
const keyword = ref("");
const models = ref<AssetModel[]>([]);
const modelCode = ref<string | null>(null);
const field = ref<string | null>(null);
const conditions = ref<InstanceFilterCondition[]>([]);
const loadingModels = ref(false);
const modelError = ref("");
const loading = ref(false);
const error = ref("");
const pageSize = 4;
const page = ref(1);
const total = ref(0);
const rows = ref<InstanceRow[]>([]);
const retry = ref(0);
const model = computed(() =>
  models.value.find(m => m.code === modelCode.value)
);
const fields = computed(() =>
  (model.value?.fields ?? []).filter(
    f => f.is_active && !["password", "json"].includes(f.field_type)
  )
);
const valueFields = computed(() =>
  fields.value.filter(f =>
    ["char", "text", "enum", "int"].includes(f.field_type)
  )
);
const cmdbProvider = computed(() =>
  props.provider === "openstack" ? "private" : props.provider
);
const incomplete = computed(() =>
  conditions.value.some(
    c =>
      !c.field ||
      !c.op ||
      (!["empty", "not_empty"].includes(c.op) && !String(c.value ?? "").trim())
  )
);

function selectModel(code: string) {
  modelCode.value = code;
  const preferred = ["region_code", "region_id", "code"];
  field.value =
    preferred.find(key => valueFields.value.some(f => f.code === key)) ?? null;
  const provider = fields.value.find(f => f.code === "provider");
  conditions.value =
    code === "region" &&
    provider &&
    ["char", "text", "enum"].includes(provider.field_type)
      ? [{ field: "provider", op: "eq", value: cmdbProvider.value }]
      : [];
}

async function loadModels() {
  loadingModels.value = true;
  modelError.value = "";
  try {
    const { data } = await getModels();
    models.value = data.filter(m => m.subscribed);
    const preferred =
      models.value.find(m => m.code === "region") ??
      models.value.find(m =>
        m.fields.some(f => f.is_active && f.code === "region_code")
      );
    if (preferred) selectModel(preferred.code);
  } catch (e) {
    modelError.value = (e as Error).message || "加载模型失败";
  } finally {
    loadingModels.value = false;
  }
}
onMounted(loadModels);

const scope = computed(() =>
  mode.value !== "cmdb"
    ? null
    : {
        model: modelCode.value,
        field: field.value,
        query: conditions.value.length
          ? JSON.stringify({ logic: "and", conditions: conditions.value })
          : undefined
      }
);

// 平台内置地域按名称或编码过滤。
const filteredGroups = computed(() => {
  const k = keyword.value.trim().toLowerCase();
  return (cloudRegions[props.provider] ?? [])
    .map(group => ({
      ...group,
      regions: group.regions.filter(
        r =>
          !k ||
          r.code.toLowerCase().includes(k) ||
          r.name.toLowerCase().includes(k)
      )
    }))
    .filter(group => group.regions.length);
});

// 变更查询范围后不可提交上一次选中的地域。翻页时保留选择。
// 选择按地域编码管理：编辑已有数据源时可直接回填，无需依赖 CMDB 实例。
type Choice = { id: number | string; name: string; code: string; reason?: string };
const parseCodes = (value: string) =>
  value
    .split(",")
    .map(r => r.trim())
    .filter(Boolean);
const selected = ref(new Map<string, Choice>());
for (const code of parseCodes(region.value)) {
  selected.value.set(code, { id: code, name: code, code });
}
watch(scope, () => {
  region.value = "";
  selected.value = new Map();
  page.value = 1;
});
// 切换选择方式后以当前地域串重建已选，手动输入的内容不会丢失。
watch(mode, () => {
  selected.value = new Map(
    parseCodes(region.value).map(code => [code, { id: code, name: code, code }])
  );
});

function syncRegion() {
  region.value = [...selected.value.keys()].join(",");
}
function toggle(choice: { code: string; name: string; id?: number | string }) {
  const next = new Map(selected.value);
  if (next.has(choice.code)) next.delete(choice.code);
  else
    next.set(choice.code, {
      id: choice.id ?? choice.code,
      name: choice.name,
      code: choice.code
    });
  selected.value = next;
  syncRegion();
}
function removeChoice(code: string) {
  const next = new Map(selected.value);
  next.delete(code);
  selected.value = next;
  syncRegion();
}

watch([scope, page, retry], ([selection, currentPage], _, onCleanup) => {
  rows.value = [];
  total.value = 0;
  error.value = "";
  loading.value = false;
  if (!selection?.model || !selection.field || incomplete.value) return;
  const { model, query } = selection;
  loading.value = true;
  let stale = false;
  const timer = setTimeout(async () => {
    try {
      const { data } = await getInstances(model, {
        page: currentPage,
        page_size: pageSize,
        query
      });
      if (stale) return;
      rows.value = data.list;
      total.value = data.total;
    } catch (e) {
      if (!stale) error.value = (e as Error).message || "查询地域失败";
    } finally {
      if (!stale) loading.value = false;
    }
  }, 220);
  onCleanup(() => {
    stale = true;
    clearTimeout(timer);
  });
});

const choices = computed(() =>
  rows.value.map(row => {
    const code = field.value ? String(row[field.value] ?? "").trim() : "";
    const mismatch =
      modelCode.value === "region" &&
      row.provider &&
      row.provider !== cmdbProvider.value;
    const reason = mismatch
      ? "所属平台不符"
      : !code
        ? "字段为空或不可见"
        : !/^[\w-]{1,64}$/.test(code)
          ? "地域编码无效"
          : "";
    return {
      id: row.id,
      name: row.display_name || row.name || code,
      code,
      reason
    };
  })
);
</script>

<template>
  <section class="region-picker">
    <div class="row">
      <h3><Location aria-hidden="true" />地域范围</h3>
      <n-radio-group v-model:value="mode" size="small" aria-label="地域选择方式">
        <n-radio-button v-if="hasBuiltin" value="builtin"
          >平台地域</n-radio-button
        >
        <n-radio-button value="cmdb">CMDB 选择</n-radio-button>
        <n-radio-button value="manual">手动输入</n-radio-button>
      </n-radio-group>
    </div>
    <div v-if="selected.size && mode !== 'manual'" class="selected-list">
      <span
        v-for="[code, c] in selected"
        :key="code"
        class="selected-tag"
        :title="c.name"
      >
        {{ c.code }}
        <button
          type="button"
          :aria-label="'移除' + c.code"
          @click="removeChoice(code)"
        >
          ×
        </button>
      </span>
    </div>
    <template v-if="mode === 'builtin'">
      <n-input
        v-model:value="keyword"
        size="small"
        clearable
        placeholder="搜索地域名称或编码"
      />
      <div
        v-for="group in filteredGroups"
        :key="group.label"
        class="region-group"
      >
        <div class="group-label">{{ group.label }}</div>
        <div class="pair" role="group" :aria-label="group.label">
          <button
            v-for="r in group.regions"
            :key="r.code"
            type="button"
            class="choice"
            :aria-pressed="selected.has(r.code)"
            :title="r.name + ' · ' + r.code"
            @click="toggle(r)"
          >
            <span>{{ r.name }}</span>
            <small>{{ r.code }}</small>
          </button>
        </div>
      </div>
      <div v-if="!filteredGroups.length" class="notice">
        没有匹配的地域，可切换到手动输入。
      </div>
    </template>
    <n-form-item v-else-if="mode === 'manual'" label="地域 ID" required>
      <n-input
        v-model:value="region"
        placeholder="输入地域编码，多个用英文逗号分隔，如 cn-hangzhou,cn-beijing"
      />
    </n-form-item>
    <div v-else-if="loadingModels" class="notice loading">
      正在加载 CMDB 模型…
    </div>
    <div v-else-if="modelError || !models.length" class="notice">
      {{ modelError || "暂无可用模型，请先在 CMDB 订阅地域模型。" }}
      <n-button text type="primary" @click="loadModels">重新加载</n-button>
    </div>
    <template v-else>
      <div class="pair">
        <n-form-item label="CMDB 模型" required>
          <n-select
            :value="modelCode"
            filterable
            placeholder="选择已订阅的模型"
            :options="
              models.map(m => ({
                value: m.code,
                label: m.name + ' · ' + m.code
              }))
            "
            @update:value="selectModel"
          />
        </n-form-item>
        <n-form-item label="地域 ID 取值字段" required>
          <n-select
            v-model:value="field"
            filterable
            :disabled="!model || !valueFields.length"
            :placeholder="
              model && !valueFields.length
                ? '没有可用字段，请更换模型'
                : '选择地域编码字段'
            "
            :options="
              valueFields.map(f => ({
                value: f.code,
                label: f.name + ' · ' + f.code
              }))
            "
          />
        </n-form-item>
      </div>
      <QueryBuilder
        v-if="model && valueFields.length"
        v-model:conditions="conditions"
        :fields="fields"
        :groups="model.field_groups"
      />
      <template v-if="field">
        <div class="row results">
          <span>地域 ID <b>*</b><span class="tip">可多选</span></span>
          <span v-if="selected.size" class="chosen"
            >已选 {{ selected.size }} 个地域</span
          >
          <span v-else-if="!loading && !error && !incomplete"
            >匹配 {{ total }} 条</span
          >
        </div>
        <div v-if="incomplete" class="notice">
          请补全筛选条件，或移除未填写的条件。
        </div>
        <div v-else-if="loading" class="notice">正在查询地域…</div>
        <div v-else-if="error" class="notice">
          {{ error }}
          <n-button text type="primary" @click="retry++">重试</n-button>
        </div>
        <div v-else-if="!rows.length" class="notice">
          没有匹配的地域，请调整模型或筛选条件。
        </div>
        <div v-else class="pair" role="group" aria-label="选择地域 ID，可多选">
          <button
            v-for="choice in choices"
            :key="choice.id"
            type="button"
            class="choice"
            :aria-pressed="selected.has(choice.code)"
            :disabled="!!choice.reason"
            :title="
              [choice.name, choice.code, choice.reason]
                .filter(Boolean)
                .join(' · ')
            "
            @click="toggle(choice)"
          >
            <span>{{ choice.name }}</span>
            <small v-if="choice.reason || choice.name !== choice.code">{{
              choice.reason || choice.code
            }}</small>
          </button>
        </div>
        <n-pagination
          v-if="total > pageSize"
          v-model:page="page"
          size="small"
          :page-size="pageSize"
          :item-count="total"
          simple
        />
      </template>
    </template>
  </section>
</template>

<style scoped>
.region-picker {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  min-width: 0;
  padding: 16px;
  container-type: inline-size;
  background: var(--db-bg-inset);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
}

.row,
h3 {
  display: flex;
  gap: 7px;
  align-items: center;
}

.row {
  justify-content: space-between;
}

h3 {
  font-size: 14px;
  font-weight: 600;
}

h3 svg,
.chosen {
  color: var(--primary);
}

h3 svg {
  font-size: 17px;
}

.pair {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
}

.results {
  font-size: 13px;
}

.choice span,
small {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.results span + span {
  min-width: 0;
  overflow-wrap: anywhere;
}

.results b {
  font-weight: normal;
  color: var(--db-error);
}

.choice {
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 40px;
  padding: 8px 12px;
  font: inherit;
  font-size: 13px;
  color: var(--db-text-body);
  cursor: pointer;
  background: var(--bg-card);
  border: 1px solid var(--db-border);
  border-radius: 7px;
}

.choice::before {
  box-sizing: border-box;
  display: grid;
  flex: none;
  place-items: center;
  width: 14px;
  height: 14px;
  font-size: 11px;
  line-height: 1;
  color: #fff;
  content: "";
  background: var(--bg-card);
  border: 1px solid var(--db-border);
  border-radius: 4px;
}

.choice:disabled {
  cursor: not-allowed;
  opacity: 0.65;
}

.choice[aria-pressed="true"],
.choice:enabled:hover {
  color: var(--primary);
  border-color: var(--primary);
}

.choice[aria-pressed="true"] {
  background: var(--primary-light);
}

.choice[aria-pressed="true"]::before {
  content: "✓";
  background: var(--primary);
  border-color: var(--primary);
}

.tip {
  margin-left: 6px;
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted);
}

.selected-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.selected-tag {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  max-width: 100%;
  padding: 2px 4px 2px 8px;
  font-size: 12px;
  line-height: 18px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 5px;
}

.selected-tag button {
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
  padding: 0;
  font-size: 13px;
  color: inherit;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 3px;
}

.selected-tag button:hover {
  background: var(--primary-mid);
}

.region-group + .region-group {
  margin-top: 4px;
}

.group-label {
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

small {
  margin-left: auto;
  font-size: 12px;
  color: var(--text-secondary);
}

.notice {
  padding: 10px;
  font-size: 13px;
  color: var(--text-secondary);
  text-align: center;
  overflow-wrap: anywhere;
}

.loading {
  display: grid;
  place-items: center;
  min-height: 225px;
}

.n-pagination {
  justify-self: end;
}

.region-picker :deep(.cond-empty) {
  display: none;
}

.region-picker :deep(.cond-list) {
  max-height: 160px;
}

.region-picker :deep(.cond-actions) {
  opacity: 1;
}
@container (width < 560px) {
  .pair {
    grid-template-columns: minmax(0, 1fr);
  }

  .region-picker :deep(.cond-row) {
    flex-wrap: wrap;
    justify-content: space-between;
  }

  .region-picker :deep(.cond-body) {
    display: grid;
    flex: 0 0 100%;
    grid-template-columns: minmax(0, 1fr) 88px;
    order: 1;
  }

  .region-picker :deep(.value-cell),
  .region-picker :deep(.no-value) {
    grid-column: 1/-1;
  }

  .region-picker :deep(.cell) {
    width: 100%;
    min-width: 0;
  }

  .region-picker :deep(.cond-list) {
    max-height: 210px;
  }
}
</style>
