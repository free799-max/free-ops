<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { TaskVariableDef } from "@/api/task";

defineOptions({ name: "FlowBindingValueInput" });

interface UpstreamOption {
  id: string;
  label: string;
  outputs: Array<{ name: string; type?: string }>;
}

const props = withDefaults(
  defineProps<{
    modelValue?: any;
    upstreamNodes?: UpstreamOption[];
    inputSchema?: TaskVariableDef[];
    allowOptional?: boolean;
    literalType?: string;
  }>(),
  {
    upstreamNodes: () => [],
    inputSchema: () => [],
    allowOptional: false,
    literalType: "string"
  }
);

const emit = defineEmits<{
  (e: "update:modelValue", value: any): void;
}>();

const BIND_KEYS = ["literal", "from", "template"];

function isBinding(value: any) {
  return (
    value !== null &&
    typeof value === "object" &&
    !Array.isArray(value) &&
    BIND_KEYS.some(key => key in value)
  );
}

const mode = computed(() => {
  if (isBinding(props.modelValue)) {
    if ("from" in props.modelValue) return "from";
    if ("template" in props.modelValue) return "template";
  }
  return "literal";
});

const MODE_OPTIONS = [
  { label: "固定值", value: "literal" },
  { label: "引用上游/输入", value: "from" },
  { label: "文本模板", value: "template" }
];

const LITERAL_TYPE_OPTIONS = [
  { label: "文本", value: "string" },
  { label: "数字", value: "number" },
  { label: "布尔", value: "bool" },
  { label: "JSON", value: "json" }
];

const literalKind = ref("string");
const literalText = ref("");
const jsonError = ref("");
let lastEmitted = "";

function normalizeLiteralKind(raw: any): string {
  if (typeof raw === "number") return "number";
  if (typeof raw === "boolean") return "bool";
  if (raw !== null && typeof raw === "object") return "json";
  if (props.literalType === "number" || props.literalType === "cmdb_source")
    return "number";
  if (props.literalType === "bool") return "bool";
  return "string";
}

function syncLiteral() {
  const raw = isBinding(props.modelValue)
    ? props.modelValue.literal
    : props.modelValue;
  literalKind.value = normalizeLiteralKind(raw);
  jsonError.value = "";
  if (raw === undefined || raw === null) literalText.value = "";
  else if (typeof raw === "string") literalText.value = raw;
  else literalText.value = JSON.stringify(raw);
}

watch(
  () => props.modelValue,
  value => {
    if (mode.value !== "literal") return;
    const text = JSON.stringify(value);
    if (text !== lastEmitted) syncLiteral();
  },
  { immediate: true, deep: true }
);

const fromPath = computed(() =>
  mode.value === "from" ? String(props.modelValue?.from || "") : ""
);
const fromOptional = computed(() =>
  mode.value === "from" ? !!props.modelValue?.optional : false
);
const templateText = computed(() =>
  mode.value === "template" ? String(props.modelValue?.template || "") : ""
);

const fromOptions = computed(() => {
  const options: Array<{ label: string; value: string }> = [];
  for (const item of props.inputSchema || []) {
    if (!item.name) continue;
    options.push({
      label: `流程输入 · ${item.label || item.name} (inputs.${item.name})`,
      value: `inputs.${item.name}`
    });
  }
  for (const node of props.upstreamNodes || []) {
    options.push({
      label: `${node.label} · 执行状态`,
      value: `nodes.${node.id}.status`
    });
    for (const output of node.outputs || []) {
      options.push({
        label: `${node.label} · 输出 ${output.name}`,
        value: `nodes.${node.id}.outputs.${output.name}`
      });
    }
  }
  return options;
});

function emitValue(value: any) {
  lastEmitted = JSON.stringify(value);
  emit("update:modelValue", value);
}

function switchMode(next: string) {
  if (next === mode.value) return;
  if (next === "from") {
    emitValue({ from: fromOptions.value[0]?.value || "inputs." });
  } else if (next === "template") {
    emitValue({ template: "" });
  } else {
    syncLiteral();
    emitValue({ literal: props.literalType === "number" ? null : "" });
  }
}

function onLiteralKindChange(kind: string) {
  literalKind.value = kind;
  if (kind === "bool") {
    emitValue({ literal: true });
    literalText.value = "true";
  } else if (kind === "number") {
    const num = Number(literalText.value);
    emitValue({ literal: literalText.value && Number.isFinite(num) ? num : null });
  } else if (kind === "json") {
    try {
      emitValue({ literal: JSON.parse(literalText.value || "{}") });
    } catch {
      emitValue({ literal: {} });
      literalText.value = "{}";
    }
  } else {
    emitValue({ literal: literalText.value });
  }
}

function onLiteralTextChange(text: string) {
  literalText.value = text;
  if (literalKind.value === "number") {
    const num = Number(text);
    emitValue({ literal: text.trim() !== "" && Number.isFinite(num) ? num : null });
    return;
  }
  if (literalKind.value === "json") {
    try {
      const parsed = JSON.parse(text);
      jsonError.value = "";
      emitValue({ literal: parsed });
    } catch {
      jsonError.value = "请输入合法 JSON（当前输入未生效）";
    }
    return;
  }
  emitValue({ literal: text });
}

function onFromChange(path: string | null) {
  emitValue({
    from: path || "",
    ...(fromOptional.value ? { optional: true } : {})
  });
}
</script>

<template>
  <div class="binding-input">
    <div class="binding-input__bar">
      <n-select
        size="tiny"
        class="binding-input__mode"
        :value="mode"
        :options="MODE_OPTIONS"
        @update:value="switchMode"
      />
      <template v-if="mode === 'from'">
        <span v-if="allowOptional" class="binding-input__optional">
          可空
          <n-switch
            size="small"
            :value="fromOptional"
            @update:value="v => emitValue({ from: fromPath, ...(v ? { optional: true } : {}) })"
          />
        </span>
      </template>
      <n-select
        v-else-if="mode === 'literal'"
        size="tiny"
        class="binding-input__type"
        :value="literalKind"
        :options="LITERAL_TYPE_OPTIONS"
        @update:value="onLiteralKindChange"
      />
    </div>

    <n-select
      v-if="mode === 'from'"
      size="small"
      filterable
      tag
      class="mt-1"
      :value="fromPath || null"
      :options="fromOptions"
      placeholder="选择上游输出或输入完整路径"
      @update:value="onFromChange"
    />
    <n-input
      v-else-if="mode === 'template'"
      size="small"
      type="textarea"
      :rows="2"
      class="mt-1"
      :value="templateText"
      placeholder="Jinja 文本模板，如：{{ nodes.create.outputs.ip }}:9100"
      @update:value="v => emitValue({ template: v })"
    />
    <template v-else>
      <n-select
        v-if="literalKind === 'bool'"
        size="small"
        class="mt-1"
        :value="literalText || 'true'"
        :options="[
          { label: 'true', value: 'true' },
          { label: 'false', value: 'false' }
        ]"
        @update:value="v => emitValue({ literal: v === 'true' })"
      />
      <n-input
        v-else
        size="small"
        class="mt-1"
        :type="literalKind === 'json' ? 'textarea' : 'text'"
        :rows="literalKind === 'json' ? 2 : undefined"
        :value="literalText"
        :status="jsonError ? 'error' : undefined"
        :placeholder="
          literalKind === 'number'
            ? '数字'
            : literalKind === 'json'
              ? '{&quot;key&quot;: &quot;value&quot;}'
              : '固定值（敏感值请填 secret://ID）'
        "
        @update:value="onLiteralTextChange"
      />
      <div v-if="jsonError" class="binding-input__error">{{ jsonError }}</div>
    </template>
  </div>
</template>

<style scoped>
.binding-input {
  min-width: 0;
}

.binding-input__bar {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
}

.binding-input__mode {
  width: 118px;
  flex-shrink: 0;
}

.binding-input__type {
  width: 78px;
}

.binding-input__optional {
  display: flex;
  gap: 4px;
  align-items: center;
  font-size: 11px;
  color: var(--text-secondary);
}

.binding-input__error {
  margin-top: 4px;
  font-size: 11px;
  color: #d03050;
}
</style>
