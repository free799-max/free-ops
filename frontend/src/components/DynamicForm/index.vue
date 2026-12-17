<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  NCheckbox,
  NCheckboxGroup,
  NFormItem,
  NInput,
  NInputNumber,
  NRadio,
  NRadioGroup,
  NSelect,
  NSwitch
} from "naive-ui";
import {
  getOptionAssets,
  getOptionProjects,
  getOptionUsers,
  type FormField,
  type FormSchema
} from "@/api/workflow";

const props = withDefaults(
  defineProps<{
    schema?: FormSchema | null;
    modelValue?: Record<string, any>;
    readonly?: boolean;
  }>(),
  {
    schema: () => ({ fields: [] }),
    modelValue: () => ({}),
    readonly: false
  }
);

const emit = defineEmits<{
  (e: "update:modelValue", value: Record<string, any>): void;
}>();

const fields = computed<FormField[]>(() => props.schema?.fields || []);
const visibleFields = computed(() =>
  fields.value.filter(field => field.permission !== "hidden")
);
const userOptions = ref<Array<{ label: string; value: number }>>([]);
const projectOptions = ref<Array<{ label: string; value: number }>>([]);
const assetOptions = reactive<Record<string, Array<{ label: string; value: number }>>>({});

async function loadOptions() {
  const current = fields.value || [];
  if (current.some(f => f.type === "user" || f.type === "users")) {
    try {
      const res = await getOptionUsers({ limit: 200 });
      userOptions.value = (res.data || []).map(user => ({
        label: user.label,
        value: user.id
      }));
    } catch {
      userOptions.value = [];
    }
  }
  if (current.some(f => f.type === "project")) {
    try {
      const res = await getOptionProjects();
      projectOptions.value = (res.data || []).map(item => ({
        label: item.label,
        value: item.id
      }));
    } catch {
      projectOptions.value = [];
    }
  }
  for (const field of current.filter(item => item.type === "asset")) {
    const modelCode = field.props?.model_code || "project";
    try {
      const res = await getOptionAssets(modelCode);
      assetOptions[field.key] = (res.data || []).map(item => ({
        label: item.label,
        value: item.id
      }));
    } catch {
      assetOptions[field.key] = [];
    }
  }
}

watch(
  fields,
  () => {
    loadOptions();
  },
  { immediate: true, deep: true }
);

function fieldLabel(field: FormField) {
  if (!props.readonly && field.permission === "read") {
    return `${field.label}（只读）`;
  }
  return field.label || field.key;
}

function fieldValue(field: FormField) {
  if (props.modelValue && field.key in props.modelValue) {
    return props.modelValue[field.key];
  }
  if (field.default !== undefined) return field.default;
  if (field.type === "checkbox" || field.type === "users") return [];
  if (field.type === "switch") return false;
  return null;
}

function isDisabled(field: FormField) {
  return props.readonly || field.permission === "read" || field.permission === "hidden";
}

function setValue(field: FormField, value: any) {
  emit("update:modelValue", {
    ...(props.modelValue || {}),
    [field.key]: value
  });
}

function staticOptions(field: FormField) {
  return (field.options || []).map(item => {
    if (item && typeof item === "object" && "value" in item) {
      return { label: String(item.label ?? item.value), value: item.value };
    }
    return { label: String(item), value: item };
  });
}

function ensureArray(value: any): any[] {
  return Array.isArray(value) ? value : [];
}

function asNumber(value: any): number | null {
  if (value === null || value === undefined || value === "") return null;
  const num = Number(value);
  return Number.isNaN(num) ? null : num;
}

function selectOptions(field: FormField) {
  if (field.type === "user" || field.type === "users") return userOptions.value;
  if (field.type === "project") return projectOptions.value;
  if (field.type === "asset") return assetOptions[field.key] || [];
  return staticOptions(field);
}

function isMultiple(field: FormField) {
  return field.type === "users";
}

function inputType(field: FormField) {
  if (field.type === "textarea" || field.type === "rich_text") return "textarea";
  return "text";
}

function handleSelect(field: FormField, value: any) {
  setValue(field, value);
}
</script>

<template>
  <div class="dynamic-form">
    <template v-if="visibleFields.length">
      <n-form-item
        v-for="field in visibleFields"
        :key="field.key"
        :label="fieldLabel(field)"
        :required="!!field.required"
        :show-feedback="false"
        style="margin-bottom: 14px"
      >
        <n-input
          v-if="['input', 'email', 'link', 'date', 'datetime'].includes(field.type)"
          :value="fieldValue(field) ?? ''"
          :type="inputType(field)"
          :disabled="isDisabled(field)"
          :placeholder="
            field.placeholder ||
            (field.type === 'date'
              ? 'YYYY-MM-DD'
              : field.type === 'datetime'
                ? 'YYYY-MM-DD HH:mm:ss'
                : '')
          "
          clearable
          @update:value="value => setValue(field, value)"
        />
        <n-input
          v-else-if="['textarea', 'rich_text'].includes(field.type)"
          :value="fieldValue(field) ?? ''"
          type="textarea"
          :autosize="{ minRows: 3, maxRows: 8 }"
          :disabled="isDisabled(field)"
          :placeholder="field.placeholder || ''"
          @update:value="value => setValue(field, value)"
        />
        <n-input-number
          v-else-if="field.type === 'number'"
          :value="asNumber(fieldValue(field))"
          :disabled="isDisabled(field)"
          :placeholder="field.placeholder || ''"
          style="width: 100%"
          clearable
          @update:value="value => setValue(field, value)"
        />
        <n-select
          v-else-if="['select', 'radio', 'user', 'users', 'project', 'asset'].includes(field.type)"
          :value="
            isMultiple(field)
              ? ensureArray(fieldValue(field))
              : fieldValue(field) ?? null
          "
          :options="selectOptions(field)"
          :multiple="isMultiple(field)"
          :disabled="isDisabled(field)"
          :placeholder="field.placeholder || '请选择'"
          :filterable="
            ['user', 'users', 'project', 'asset'].includes(field.type)
          "
          clearable
          @update:value="value => handleSelect(field, value)"
        />
        <n-checkbox-group
          v-else-if="field.type === 'checkbox'"
          :value="ensureArray(fieldValue(field))"
          :disabled="isDisabled(field)"
          @update:value="value => setValue(field, value)"
        >
          <n-checkbox
            v-for="option in staticOptions(field)"
            :key="String(option.value)"
            :value="option.value"
            :label="option.label"
          />
        </n-checkbox-group>
        <n-switch
          v-else-if="field.type === 'switch'"
          :value="!!fieldValue(field)"
          :disabled="isDisabled(field)"
          @update:value="value => setValue(field, value)"
        />
        <n-input
          v-else
          :value="
            typeof fieldValue(field) === 'object'
              ? JSON.stringify(fieldValue(field))
              : fieldValue(field) ?? ''
          "
          :disabled="isDisabled(field)"
          :placeholder="field.placeholder || ''"
          @update:value="value => setValue(field, value)"
        />
      </n-form-item>
    </template>
    <div v-else class="empty-tip">该工单没有自定义字段</div>
  </div>
</template>

<style scoped>
.dynamic-form :deep(.n-form-item .n-form-item-label) {
  font-size: 13px;
}
.empty-tip {
  color: var(--n-text-color-3, #999);
  font-size: 13px;
  padding: 6px 0 10px;
}
</style>
