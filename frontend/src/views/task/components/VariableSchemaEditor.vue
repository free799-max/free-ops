<script setup lang="ts">
import { ref, watch } from "vue";
import { NButton, NIcon, NInput, NSelect, NSwitch, NTooltip } from "naive-ui";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import type { TaskVariableDef } from "@/api/task";

defineOptions({ name: "TaskVariableSchemaEditor" });

const props = withDefaults(defineProps<{ modelValue?: TaskVariableDef[] }>(), {
  modelValue: () => []
});

const emit = defineEmits<{
  (e: "update:modelValue", value: TaskVariableDef[]): void;
}>();

interface Row {
  key: number;
  name: string;
  label: string;
  type: TaskVariableDef["type"];
  defaultText: string;
  required: boolean;
  choicesText: string;
  description: string;
}

const TYPE_OPTIONS = [
  { label: "字符串", value: "string" },
  { label: "多行文本", value: "text" },
  { label: "数字", value: "number" },
  { label: "布尔", value: "bool" },
  { label: "单选", value: "choice" },
  { label: "敏感值", value: "secret" }
];

const BOOL_OPTIONS = [
  { label: "未设置", value: "" },
  { label: "true", value: "true" },
  { label: "false", value: "false" }
];

let keySeed = 0;
const rows = ref<Row[]>([]);
/** 与父组件同步的最近一次 JSON，避免 emit → props → 重建死循环 */
let lastJson = "[]";

function defaultToText(value: any) {
  if (value === null || value === undefined) return "";
  return String(value);
}

function parseDefault(type: TaskVariableDef["type"], text: string) {
  const raw = text ?? "";
  if (raw === "") return null;
  if (type === "number") {
    const num = Number(raw);
    return Number.isFinite(num) ? num : raw;
  }
  if (type === "bool") return raw === "true";
  return raw;
}

function toRows(schema: TaskVariableDef[]): Row[] {
  return (schema || [])
    .filter(item => item && item.name)
    .map(item => ({
      key: ++keySeed,
      name: item.name,
      label: item.label || "",
      type: (item.type || "string") as TaskVariableDef["type"],
      defaultText: defaultToText(item.default),
      required: !!item.required,
      choicesText: (item.choices || []).join(", "),
      description: item.description || ""
    }));
}

function toSchema(): TaskVariableDef[] {
  return rows.value
    .filter(row => row.name.trim())
    .map(row => {
      const item: TaskVariableDef = {
        name: row.name.trim(),
        type: row.type,
        default: parseDefault(row.type, row.defaultText),
        required: row.required
      };
      if (row.label.trim()) item.label = row.label.trim();
      if (row.type === "choice") {
        item.choices = row.choicesText
          .split(/[,，]/)
          .map(choice => choice.trim())
          .filter(Boolean);
      }
      if (row.description.trim()) item.description = row.description.trim();
      return item;
    });
}

function syncFromProps() {
  const incoming = JSON.stringify(props.modelValue || []);
  if (incoming === lastJson) return;
  lastJson = incoming;
  rows.value = toRows(props.modelValue || []);
}

watch(() => props.modelValue, syncFromProps, { deep: true, immediate: true });

watch(
  rows,
  () => {
    const schema = toSchema();
    const text = JSON.stringify(schema);
    if (text === lastJson) return;
    lastJson = text;
    emit("update:modelValue", schema);
  },
  { deep: true }
);

function addRow() {
  rows.value.push({
    key: ++keySeed,
    name: "",
    label: "",
    type: "string",
    defaultText: "",
    required: false,
    choicesText: "",
    description: ""
  });
}

function removeRow(index: number) {
  rows.value.splice(index, 1);
}

const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");
const AddIcon = useRenderIcon("ri:add-line");
const InfoIcon = useRenderIcon("ri:information-line");
const EmptyIcon = useRenderIcon("ri:list-settings-line");
</script>

<template>
  <div class="schema-editor">
    <div v-if="rows.length" class="schema-table">
      <div class="schema-row schema-head">
        <span>变量名</span>
        <span>展示名</span>
        <span>类型</span>
        <span>默认值</span>
        <span class="schema-center">必填</span>
        <span>可选值</span>
        <span>说明</span>
        <span />
      </div>
      <div v-for="(row, index) in rows" :key="row.key" class="schema-row">
        <n-input
          v-model:value="row.name"
          class="schema-name"
          size="small"
          placeholder="ACCOUNT_NAME"
          :status="
            row.name && !/^[A-Za-z_][A-Za-z0-9_]*$/.test(row.name)
              ? 'error'
              : undefined
          "
        />
        <n-input v-model:value="row.label" size="small" placeholder="中文名" />
        <n-select
          v-model:value="row.type"
          size="small"
          :options="TYPE_OPTIONS"
        />
        <n-select
          v-if="row.type === 'bool'"
          v-model:value="row.defaultText"
          size="small"
          :options="BOOL_OPTIONS"
        />
        <n-input
          v-else
          v-model:value="row.defaultText"
          class="schema-name"
          size="small"
          :placeholder="
            row.type === 'secret' ? 'secret://<id> 或留空' : '默认值'
          "
        />
        <div class="schema-center">
          <n-switch v-model:value="row.required" size="small" />
        </div>
        <n-input
          v-model:value="row.choicesText"
          size="small"
          :disabled="row.type !== 'choice'"
          :placeholder="row.type === 'choice' ? '逗号分隔' : '仅单选可用'"
        />
        <n-input
          v-model:value="row.description"
          size="small"
          placeholder="用途说明"
        />
        <n-tooltip trigger="hover">
          <template #trigger>
            <n-button
              quaternary
              circle
              size="small"
              type="error"
              @click="removeRow(index)"
            >
              <template #icon>
                <n-icon :component="DeleteIcon" />
              </template>
            </n-button>
          </template>
          删除变量
        </n-tooltip>
      </div>
    </div>

    <div v-else class="schema-empty">
      <n-icon :component="EmptyIcon" :size="24" class="schema-empty__icon" />
      <div class="schema-empty__title">暂无运行时变量</div>
      <div class="schema-empty__desc">
        添加后，执行任务时会以表单形式让使用者填写。
      </div>
    </div>

    <n-button dashed size="small" class="schema-add" @click="addRow">
      <template #icon>
        <n-icon :component="AddIcon" />
      </template>
      添加变量
    </n-button>

    <div class="schema-hint">
      <n-icon :component="InfoIcon" :size="14" />
      <span>
        敏感值请使用「敏感值」类型，或在默认值/环境变量中写
        <code>secret://&lt;id&gt;</code>，明文不会落库。
      </span>
    </div>
  </div>
</template>

<style scoped>
.schema-editor {
  width: 100%;
}

.schema-table {
  overflow-x: auto;
}

.schema-row {
  display: grid;
  grid-template-columns:
    minmax(170px, 1.35fr) minmax(110px, 1fr) 100px minmax(130px, 1.2fr) 48px
    minmax(110px, 1fr) minmax(140px, 1.3fr) 32px;
  gap: 8px;
  align-items: center;
  min-width: 896px;
  padding: 6px 8px;
  border-bottom: 1px solid var(--db-border-light);
  transition: background-color 0.15s ease;
}

.schema-row:last-child {
  border-bottom: 0;
}

.schema-row:not(.schema-head):hover {
  background: var(--db-bg-hover);
}

/* 表格内控件文字与表头同级，避免比卡片标题还大 */
.schema-editor :deep(.n-input),
.schema-editor :deep(.n-base-selection) {
  --n-font-size: 12.5px !important;
}

.schema-head {
  padding-bottom: 8px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

.schema-head:hover {
  background: transparent;
}

.schema-name :deep(input) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}

.schema-center {
  display: flex;
  justify-content: center;
}

.schema-empty {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: center;
  padding: 26px 16px;
  margin-bottom: 10px;
  text-align: center;
  background: var(--db-bg-inset);
  border: 1px dashed var(--db-border);
  border-radius: 10px;
}

.schema-empty__icon {
  margin-bottom: 2px;
  color: var(--text-muted);
}

.schema-empty__title {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.schema-empty__desc {
  font-size: 12px;
  color: var(--text-secondary);
}

.schema-add {
  width: 100%;
  margin-top: 10px;
}

.schema-hint {
  display: flex;
  gap: 6px;
  align-items: baseline;
  margin-top: 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.schema-hint code {
  padding: 1px 4px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 4px;
}
</style>
