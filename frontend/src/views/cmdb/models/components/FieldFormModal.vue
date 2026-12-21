<script setup lang="ts">
import { computed, ref } from "vue";
import JsonEditor from "@/components/JsonEditor/index.vue";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  createField,
  updateField,
  type AssetModel,
  type ModelField
} from "@/api/cmdb";
import { message } from "@/utils/message";
import {
  FIELD_TYPE_META,
  SELECTABLE_FIELD_TYPES,
  typeColor,
  typeIcon,
  type EnumOption
} from "../fieldTypes";
import EnumOptionsEditor from "./EnumOptionsEditor.vue";

const props = defineProps<{
  model: AssetModel;
  models: AssetModel[];
  protectedFields?: string[];
}>();
const emit = defineEmits<{
  saved: [field: ModelField];
}>();

const show = ref(false);
const saving = ref(false);
const form = ref<Partial<ModelField>>({ options: [] });
const editing = ref<ModelField | null>(null);
const enumOptions = ref<EnumOption[]>([]);
const defaultJson = ref<any>(null);
const defaultJsonEditorRef = ref<{ isValid: () => boolean } | null>(null);

const typeOptions = computed(() => {
  const options = SELECTABLE_FIELD_TYPES.map(t => ({
    label: t.label,
    value: t.value
  }));
  const current = form.value.field_type;
  if (current && !options.some(o => o.value === current)) {
    const meta = FIELD_TYPE_META.find(x => x.value === current);
    options.push({ label: meta?.label ?? current, value: current });
  }
  return options;
});
const showDefault = computed(
  () => !["ref", "enum", "enum_multi"].includes(form.value.field_type || "")
);
const fieldGroupOptions = computed(() => [
  { label: "未分组", value: null as number | null },
  ...(props.model.field_groups || []).map(g => ({
    label: g.name,
    value: g.id as number | null
  }))
]);

function openCreate(
  groupId: number | null = null,
  preset: Partial<ModelField> = {}
) {
  editing.value = null;
  form.value = {
    field_type: "char",
    required: false,
    unique_in_model: false,
    default: null,
    is_active: true,
    ...preset,
    model: props.model.id,
    group: groupId,
    order: props.model.fields.length || 0
  };
  enumOptions.value = (preset.options || []).map(o => ({
    label: o.label,
    value: o.value
  }));
  defaultJson.value = preset.default ?? null;
  show.value = true;
}

function openEdit(field: ModelField) {
  editing.value = field;
  form.value = { ...field };
  enumOptions.value = (field.options || []).map(o => ({
    label: o.label,
    value: o.value
  }));
  defaultJson.value = field.default ?? null;
  show.value = true;
}

defineExpose({ openCreate, openEdit });

function pickType(type: string) {
  if (!editing.value) form.value.field_type = type as ModelField["field_type"];
}

function buildEnumOptions() {
  const list = enumOptions.value
    .map(o => ({ value: o.value.trim(), label: o.label.trim() }))
    .filter(o => o.value);
  if (!list.length) {
    message("请至少填写一个枚举值", { type: "warning" });
    return null;
  }
  if (new Set(list.map(o => o.value)).size !== list.length) {
    message("枚举值不能重复", { type: "warning" });
    return null;
  }
  return list.map(o => ({ value: o.value, label: o.label || o.value }));
}

async function save() {
  if (saving.value) return;
  const payload = { ...form.value };
  if (props.protectedFields?.includes(payload.code || "")) {
    message("此编码为受保护字段", { type: "warning" });
    return;
  }
  const type = payload.field_type;
  if (type === "enum" || type === "enum_multi") {
    payload.options = buildEnumOptions();
    if (!payload.options) return;
    payload.default = null;
  } else {
    payload.options = null;
  }
  if (type !== "ref") {
    payload.ref_model = null;
  } else {
    if (!payload.ref_model) {
      message("请选择引用模型", { type: "warning" });
      return;
    }
    payload.default = null;
  }
  if (type === "json") {
    if (defaultJsonEditorRef.value && !defaultJsonEditorRef.value.isValid()) {
      message("默认值不是合法 JSON", { type: "warning" });
      return;
    }
    payload.default = defaultJson.value ?? null;
  }
  if (payload.default === "") payload.default = null;
  saving.value = true;
  try {
    const response = editing.value
      ? await updateField(editing.value.id, payload)
      : await createField(payload);
    message("已保存", { type: "success" });
    show.value = false;
    emit("saved", response.data);
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="dialog"
    :title="editing ? `编辑字段 ${editing.code}` : '新增字段'"
    style="width: 720px; max-width: calc(100vw - 32px)"
    :mask-closable="!saving"
    :closable="!saving"
    :close-on-esc="!saving"
  >
    <n-form label-placement="left" label-width="auto" class="dialog-form">
      <n-grid :cols="4" :x-gap="20">
        <n-form-item-gi :span="2" label="编码" required>
          <n-input
            v-model:value="form.code"
            :disabled="!!editing"
            placeholder="小写字母/数字/下划线"
            spellcheck="false"
          />
        </n-form-item-gi>
        <n-form-item-gi :span="2" label="名称" required>
          <n-input v-model:value="form.name" placeholder="字段展示名称" />
        </n-form-item-gi>
        <n-form-item-gi :span="2" label="分组">
          <n-select v-model:value="form.group" :options="fieldGroupOptions" />
        </n-form-item-gi>
        <n-form-item-gi :span="1" label="必填">
          <n-switch v-model:value="form.required" />
        </n-form-item-gi>
        <n-form-item-gi :span="1" label="模型内唯一">
          <n-switch v-model:value="form.unique_in_model" />
        </n-form-item-gi>
        <n-form-item-gi :span="4" label="类型" required>
          <div class="type-picker" :class="{ disabled: !!editing }">
            <div
              v-for="t in typeOptions"
              :key="t.value"
              class="type-option"
              :class="{ selected: form.field_type === t.value }"
              :style="
                form.field_type === t.value
                  ? {
                      color: typeColor(t.value),
                      borderColor: typeColor(t.value),
                      background: typeColor(t.value) + '14'
                    }
                  : {}
              "
              @click="pickType(t.value)"
            >
              <IconifyIconOnline
                :icon="typeIcon(t.value)"
                :style="{ color: typeColor(t.value) }"
                class="type-option-icon"
              />
              <span>{{ t.label }}</span>
            </div>
          </div>
        </n-form-item-gi>
        <n-form-item-gi
          v-if="form.field_type === 'enum' || form.field_type === 'enum_multi'"
          :span="4"
          label="枚举选项"
          class="enum-form-item"
          required
        >
          <EnumOptionsEditor v-model="enumOptions" />
        </n-form-item-gi>
        <n-form-item-gi
          v-if="form.field_type === 'ref'"
          :span="2"
          label="引用模型"
          required
        >
          <n-select
            v-model:value="form.ref_model"
            :options="models.map(m => ({ label: m.name, value: m.id }))"
          />
        </n-form-item-gi>
        <n-form-item-gi v-if="showDefault" :span="4" label="默认值">
          <n-input
            v-if="form.field_type === 'char'"
            v-model:value="form.default"
            placeholder="请输入默认值"
          />
          <n-input
            v-else-if="form.field_type === 'text'"
            v-model:value="form.default"
            type="textarea"
            :rows="3"
          />
          <n-input
            v-else-if="form.field_type === 'url'"
            v-model:value="form.default"
            placeholder="https://..."
          />
          <n-input
            v-else-if="form.field_type === 'password'"
            v-model:value="form.default"
            type="password"
            show-password-on="click"
          />
          <n-input-number
            v-else-if="form.field_type === 'int'"
            v-model:value="form.default"
            style="width: 100%"
          />
          <n-input-number
            v-else-if="form.field_type === 'float'"
            v-model:value="form.default"
            :precision="2"
            style="width: 100%"
          />
          <n-switch
            v-else-if="form.field_type === 'bool'"
            :value="!!form.default"
            @update:value="v => (form.default = v)"
          />
          <n-date-picker
            v-else-if="form.field_type === 'date'"
            v-model:formatted-value="form.default"
            type="date"
            value-format="yyyy-MM-dd"
            style="width: 100%"
          />
          <n-date-picker
            v-else-if="form.field_type === 'datetime'"
            v-model:formatted-value="form.default"
            type="datetime"
            value-format="yyyy-MM-dd'T'HH:mm:ss"
            style="width: 100%"
          />
          <n-time-picker
            v-else-if="form.field_type === 'time'"
            v-model:formatted-value="form.default"
            format="HH:mm:ss"
            value-format="HH:mm:ss"
            style="width: 100%"
          />
          <JsonEditor
            v-else-if="form.field_type === 'json'"
            ref="defaultJsonEditorRef"
            v-model="defaultJson"
            height="180px"
          />
        </n-form-item-gi>
      </n-grid>
    </n-form>
    <template #action>
      <n-button :disabled="saving" @click="show = false">取消</n-button>
      <n-button type="primary" :loading="saving" @click="save">保存</n-button>
    </template>
  </n-modal>
</template>

<style scoped>
.dialog-form {
  margin-top: 24px;
}

.enum-form-item :deep(.n-form-item-label) {
  align-content: start;
  align-items: start;
  padding-top: 4px;
}

.enum-form-item :deep(.n-form-item-label .n-form-item-label__asterisk) {
  align-self: start;
}

.type-picker {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 8px;
  width: 100%;
}

.type-picker.disabled {
  opacity: 0.6;
}

.type-option {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
  padding: 7px 4px;
  font-size: 13px;
  color: var(--text-secondary);
  cursor: pointer;
  background: var(--bg-page);
  border: 1px solid transparent;
  border-radius: 8px;
  transition:
    color 0.15s,
    border-color 0.15s,
    background 0.15s;
}

.type-option:hover {
  border-color: #d5d8e2;
}

.type-option.selected {
  font-weight: 600;
}

.type-picker.disabled .type-option {
  cursor: not-allowed;
}

.type-option-icon {
  flex-shrink: 0;
  font-size: 16px;
}
</style>
