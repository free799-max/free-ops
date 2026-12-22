<script setup lang="ts">
import { computed } from "vue";
import type {
  InstanceFilterCondition,
  ModelField,
  ModelFieldGroup
} from "@/api/cmdb";
import AddIcon from "~icons/ri/add-line";
import CloseIcon from "~icons/ri/close-line";
import CopyIcon from "~icons/ri/file-copy-line";
import { OP_LABELS } from "../filterUtils";

defineOptions({ name: "QueryBuilder" });

const props = defineProps<{
  fields: ModelField[];
  groups?: ModelFieldGroup[];
}>();
const conditions = defineModel<InstanceFilterCondition[]>("conditions", {
  default: () => []
});

const TEXT_OPS = [
  "contains",
  "not_contains",
  "eq",
  "ne",
  "starts",
  "ends",
  "empty",
  "not_empty"
];
const NUM_OPS = ["eq", "ne", "gt", "gte", "lt", "lte", "empty", "not_empty"];
const ENUM_OPS = ["eq", "ne", "empty", "not_empty"];
const ENUM_MULTI_OPS = ["contains", "not_contains", "empty", "not_empty"];
const BOOL_OPS = ["eq", "empty", "not_empty"];
const DATE_OPS = ["eq", "ne", "gt", "gte", "lt", "lte", "empty", "not_empty"];

const TEXT_TYPES = ["char", "text", "url", "time", "password"];
const NUM_TYPES = ["int", "float", "ref"];

const LOGIC_OPTIONS = [
  { label: "与", value: "and" },
  { label: "或", value: "or" }
];

// json 类型后端不支持筛选
const filterableFields = computed(() =>
  props.fields.filter(f => f.field_type !== "json")
);

/** 字段下拉按模型分组归类，未分组字段直接平铺 */
const fieldOptions = computed(() => {
  const byGroup = new Map<number, ModelField[]>();
  const loose: ModelField[] = [];
  for (const f of filterableFields.value) {
    if (f.group && props.groups?.some(g => g.id === f.group)) {
      byGroup.set(f.group, [...(byGroup.get(f.group) ?? []), f]);
    } else {
      loose.push(f);
    }
  }
  const opts: any[] = loose.map(f => ({ label: f.name, value: f.code }));
  for (const g of props.groups ?? []) {
    const children = byGroup.get(g.id);
    if (children?.length) {
      opts.push({
        type: "group",
        label: g.name,
        key: `g-${g.id}`,
        children: children.map(f => ({ label: f.name, value: f.code }))
      });
    }
  }
  return opts;
});

const boolOptions = [
  { label: "是", value: true },
  { label: "否", value: false }
];

function fieldOf(c: InstanceFilterCondition) {
  return filterableFields.value.find(f => f.code === c.field);
}

function opsFor(f?: ModelField) {
  if (!f) return [];
  let list: string[] = [];
  if (TEXT_TYPES.includes(f.field_type)) list = TEXT_OPS;
  else if (NUM_TYPES.includes(f.field_type)) list = NUM_OPS;
  else if (f.field_type === "bool") list = BOOL_OPS;
  else if (f.field_type === "enum") list = ENUM_OPS;
  else if (f.field_type === "enum_multi") list = ENUM_MULTI_OPS;
  else if (f.field_type === "date" || f.field_type === "datetime")
    list = DATE_OPS;
  return list.map(o => ({ label: OP_LABELS[o], value: o }));
}

function isEnum(c: InstanceFilterCondition) {
  const ft = fieldOf(c)?.field_type;
  return ft === "enum" || ft === "enum_multi";
}

function isNum(c: InstanceFilterCondition) {
  const ft = fieldOf(c)?.field_type;
  return !!ft && NUM_TYPES.includes(ft);
}

function needsValue(c: InstanceFilterCondition) {
  return !!c.op && c.op !== "empty" && c.op !== "not_empty";
}

function onFieldChange(c: InstanceFilterCondition) {
  c.op = opsFor(fieldOf(c))[0]?.value ?? "";
  c.value = null;
}

function addCondition() {
  conditions.value = [
    ...conditions.value,
    { field: "", op: "", value: null, logic: "and" }
  ];
}

function duplicateCondition(i: number) {
  const copy = { ...conditions.value[i] };
  const list = [...conditions.value];
  list.splice(i + 1, 0, copy);
  conditions.value = list;
}

function removeCondition(i: number) {
  conditions.value = conditions.value.filter((_, idx) => idx !== i);
}
</script>

<template>
  <div class="query-builder">
    <div v-if="conditions.length" class="cond-list">
      <div v-for="(c, i) in conditions" :key="i" class="cond-row">
        <div class="connector">
          <n-select
            v-if="i > 0"
            v-model:value="c.logic"
            :options="LOGIC_OPTIONS"
            size="small"
          />
          <span v-else class="first-tag">条件</span>
        </div>
        <div class="cond-body">
          <n-select
            v-model:value="c.field"
            :options="fieldOptions"
            placeholder="选择字段"
            filterable
            size="small"
            class="cell field-cell"
            :virtual-scroll="false"
            @update:value="onFieldChange(c)"
          />
          <n-select
            v-model:value="c.op"
            :options="opsFor(fieldOf(c))"
            placeholder="操作符"
            size="small"
            class="cell op-cell"
          />
          <template v-if="needsValue(c)">
            <n-select
              v-if="isEnum(c)"
              v-model:value="c.value"
              :options="fieldOf(c)?.options ?? []"
              placeholder="选择值"
              filterable
              clearable
              size="small"
              class="cell value-cell"
            />
            <n-select
              v-else-if="fieldOf(c)?.field_type === 'bool'"
              v-model:value="c.value"
              :options="boolOptions"
              placeholder="选择值"
              clearable
              size="small"
              class="cell value-cell"
            />
            <n-input-number
              v-else-if="isNum(c)"
              v-model:value="c.value"
              :show-button="false"
              placeholder="数值"
              size="small"
              class="cell value-cell"
            />
            <n-date-picker
              v-else-if="fieldOf(c)?.field_type === 'date'"
              v-model:formatted-value="c.value"
              type="date"
              value-format="yyyy-MM-dd"
              clearable
              size="small"
              class="cell value-cell"
            />
            <n-date-picker
              v-else-if="fieldOf(c)?.field_type === 'datetime'"
              v-model:formatted-value="c.value"
              type="datetime"
              value-format="yyyy-MM-dd HH:mm:ss"
              clearable
              size="small"
              class="cell value-cell"
            />
            <n-input
              v-else
              v-model:value="c.value"
              placeholder="输入值"
              clearable
              size="small"
              class="cell value-cell"
            />
          </template>
          <n-input
            v-else
            :placeholder="c.op ? '无需输入值' : '请先选择字段'"
            disabled
            size="small"
            class="cell value-cell"
          />
        </div>

        <div class="cond-actions">
          <n-tooltip trigger="hover" :delay="300">
            <template #trigger>
              <n-button
                quaternary
                circle
                size="tiny"
                aria-label="复制条件"
                @click="duplicateCondition(i)"
              >
                <template #icon><CopyIcon /></template>
              </n-button>
            </template>
            复制
          </n-tooltip>
          <n-tooltip trigger="hover" :delay="300">
            <template #trigger>
              <n-button
                quaternary
                circle
                size="tiny"
                type="error"
                aria-label="删除条件"
                @click="removeCondition(i)"
              >
                <template #icon><CloseIcon /></template>
              </n-button>
            </template>
            删除
          </n-tooltip>
        </div>
      </div>
    </div>
    <n-empty
      v-else
      description="暂无条件，点击下方按钮添加"
      size="small"
      class="cond-empty"
    />

    <div class="qb-footer">
      <n-button
        text
        type="primary"
        size="small"
        class="add-btn"
        :disabled="conditions.length >= 20"
        @click="addCondition"
      >
        <template #icon><AddIcon /></template>
        新增条件
      </n-button>
      <div class="footer-actions">
        <slot name="footer" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.query-builder {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.cond-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 50vh;
  overflow-y: auto;
}

/* 与/或连接符：每行行首，首行显示「条件」 */
.connector {
  flex-shrink: 0;
  width: 56px;
}

.first-tag {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 28px;
  font-size: 12px;
  color: #8a8f99;
}

.cond-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.cond-body {
  display: flex;
  flex: 1;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.cell {
  background: #fff;
}

.field-cell {
  flex: 0 0 148px;
  width: 148px;
}

.op-cell {
  flex: 0 0 104px;
  width: 104px;
}

.value-cell {
  flex: 1;
  width: 100%;
  min-width: 0;
}

.cond-actions {
  display: flex;
  flex-shrink: 0;
  gap: 2px;
  align-items: center;
}

.cond-empty {
  padding: 4px 0;
}

.qb-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 10px;
  border-top: 1px solid #f0f0f0;
}

.footer-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}
</style>
