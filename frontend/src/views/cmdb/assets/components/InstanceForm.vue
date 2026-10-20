<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import JsonEditor from "@/components/JsonEditor/index.vue";
import { getInstances, type AssetModel, type ModelField } from "@/api/cmdb";

defineOptions({ name: "CmdbInstanceForm" });

const props = defineProps<{
  model: AssetModel | null;
  /** 编辑时传入的初始值 */
  initial?: Record<string, any> | null;
  /** 可写字段（不传则全部可写） */
  writableCodes?: string[] | null;
}>();

const emit = defineEmits<{
  (e: "submit", values: Record<string, any>): void;
}>();

const formRef = ref<FormInst>();
const form = ref<Record<string, any>>({});
/** json 字段编辑器实例，用于提交前校验内容是否合法 */
const jsonEditorRefs: Record<string, { isValid: () => boolean }> = {};
const setJsonEditorRef = (code: string) => (el: any) => {
  if (el) jsonEditorRefs[code] = el;
};
/** ref 类型字段的候选实例 {fieldCode: [{id, display_name}]} */
const refOptions = ref<Record<string, Array<{ id: number; label: string }>>>(
  {}
);

function isWritable(f: ModelField) {
  return !props.writableCodes || props.writableCodes.includes(f.code);
}

async function loadRefOptions() {
  if (!props.model) return;
  for (const f of props.model.fields) {
    if (f.field_type !== "ref" || !f.ref_model_code) continue;
    try {
      const res = await getInstances(f.ref_model_code, { page_size: 500 });
      refOptions.value[f.code] = (res.data.list || []).map(i => ({
        id: i.id,
        label: i.display_name
      }));
    } catch {
      refOptions.value[f.code] = [];
    }
  }
}

function initForm() {
  const values: Record<string, any> = {};
  props.model?.fields.forEach(f => {
    if (!f.is_active) return;
    // password 字段不再存值（在密钥管理维护），不进入表单
    if (f.field_type === "password") return;
    if (props.initial && f.code in props.initial) {
      values[f.code] = props.initial[f.code];
    } else if (f.default !== null && f.default !== undefined) {
      values[f.code] = f.default;
    } else {
      values[f.code] = f.field_type === "enum_multi" ? [] : null;
    }
  });
  form.value = values;
  loadRefOptions();
}

watch(() => [props.model, props.initial], initForm, {
  immediate: true,
  deep: true
});

// ---------------- 按字段分组排列 ----------------

interface FieldSection {
  key: string;
  /** 无分组字段且存在命名分组时显示「未分组」，全模型无分组时为 null（不显示标题） */
  name: string | null;
  fields: ModelField[];
}

const sections = computed<FieldSection[]>(() => {
  const m = props.model;
  if (!m) return [];
  const active = m.fields.filter(f => f.is_active);
  const byOrder = (a: ModelField, b: ModelField) => a.order - b.order;
  const list: FieldSection[] = [...(m.field_groups || [])]
    .sort((a, b) => a.order - b.order)
    .map(g => ({
      key: `g-${g.id}`,
      name: g.name,
      fields: active.filter(f => f.group === g.id).sort(byOrder)
    }))
    .filter(s => s.fields.length > 0);
  const ungrouped = active.filter(f => f.group == null).sort(byOrder);
  if (ungrouped.length) {
    list.push({
      key: "ungrouped",
      // 整个模型都没有分组时不显示标题，保持简洁
      name: list.length ? "未分组" : null,
      fields: ungrouped
    });
  }
  return list;
});

/** 长文本类字段独占一行，其余字段每行两个 */
const isWide = (f: ModelField) =>
  f.field_type === "text" || f.field_type === "json";

const rules = ref<FormRules>({});

watch(
  () => props.model,
  m => {
    const r: FormRules = {};
    m?.fields.forEach(f => {
      // password 字段不参与表单校验（密钥在密钥管理维护）
      if (f.field_type === "password") return;
      const items: NonNullable<FormRules[string]> = [];
      if (f.required) {
        items.push({
          required: true,
          message: `请输入${f.name}`,
          trigger: "blur"
        });
      }
      if (f.field_type === "json") {
        items.push({
          validator: () => {
            const ed = jsonEditorRefs[f.code];
            return !ed || ed.isValid() ? true : new Error("JSON 格式不正确");
          },
          trigger: "blur"
        });
      }
      if (items.length) r[f.code] = items;
    });
    rules.value = r;
  },
  { immediate: true }
);

async function submit() {
  if (!formRef.value) return;
  try {
    await formRef.value.validate();
    // 剔除 password 字段：凭证在密钥管理维护，不随实例提交
    const passwordCodes = new Set(
      (props.model?.fields || [])
        .filter(f => f.field_type === "password")
        .map(f => f.code)
    );
    const values: Record<string, any> = {};
    Object.entries(form.value).forEach(([k, v]) => {
      if (!passwordCodes.has(k)) values[k] = v;
    });
    emit("submit", values);
  } catch {
    // 校验未通过，naive-ui 会自动展示错误信息
  }
}

defineExpose({ submit, formRef });
</script>

<template>
  <n-form
    v-if="model"
    ref="formRef"
    :model="form"
    :rules="rules"
    label-placement="left"
    :label-width="110"
  >
    <div v-for="sec in sections" :key="sec.key" class="field-section">
      <div v-if="sec.name" class="section-title">{{ sec.name }}</div>
      <n-grid :cols="2" :x-gap="24">
        <n-form-item-gi
          v-for="f in sec.fields"
          :key="f.code"
          :label="f.name"
          :path="f.code"
          :span="isWide(f) ? 2 : 1"
        >
          <n-input
            v-if="f.field_type === 'char'"
            v-model:value="form[f.code]"
            :disabled="!isWritable(f)"
            :placeholder="`请输入${f.name}`"
          />
          <n-input
            v-else-if="f.field_type === 'text'"
            v-model:value="form[f.code]"
            type="textarea"
            :rows="3"
            :disabled="!isWritable(f)"
          />
          <n-time-picker
            v-else-if="f.field_type === 'time'"
            v-model:formatted-value="form[f.code]"
            value-format="HH:mm:ss"
            :disabled="!isWritable(f)"
            style="width: 100%"
          />
          <JsonEditor
            v-else-if="f.field_type === 'json'"
            :ref="setJsonEditorRef(f.code)"
            v-model="form[f.code]"
            :readonly="!isWritable(f)"
            height="180px"
          />
          <div v-else-if="f.field_type === 'password'" class="password-hint">
            <span class="hint-text">
              认证凭证请在「凭证管理 - 资源关联」中维护
            </span>
            <router-link to="/secret/bindings" class="hint-link">
              前往维护
            </router-link>
          </div>
          <n-input
            v-else-if="f.field_type === 'url'"
            v-model:value="form[f.code]"
            placeholder="https://"
            :disabled="!isWritable(f)"
          />
          <n-input-number
            v-else-if="f.field_type === 'int'"
            v-model:value="form[f.code]"
            :disabled="!isWritable(f)"
            style="width: 100%"
          />
          <n-input-number
            v-else-if="f.field_type === 'float'"
            v-model:value="form[f.code]"
            :disabled="!isWritable(f)"
            :precision="2"
            style="width: 100%"
          />
          <n-switch
            v-else-if="f.field_type === 'bool'"
            v-model:value="form[f.code]"
            :disabled="!isWritable(f)"
          />
          <n-date-picker
            v-else-if="f.field_type === 'date'"
            v-model:formatted-value="form[f.code]"
            type="date"
            value-format="yyyy-MM-dd"
            :disabled="!isWritable(f)"
            style="width: 100%"
          />
          <n-date-picker
            v-else-if="f.field_type === 'datetime'"
            v-model:formatted-value="form[f.code]"
            type="datetime"
            value-format="yyyy-MM-dd'T'HH:mm:ss"
            :disabled="!isWritable(f)"
            style="width: 100%"
          />
          <n-select
            v-else-if="f.field_type === 'enum'"
            v-model:value="form[f.code]"
            clearable
            :disabled="!isWritable(f)"
            :options="f.options || []"
          />
          <n-select
            v-else-if="f.field_type === 'enum_multi'"
            v-model:value="form[f.code]"
            multiple
            :disabled="!isWritable(f)"
            :options="f.options || []"
          />
          <n-select
            v-else-if="f.field_type === 'ref'"
            v-model:value="form[f.code]"
            clearable
            filterable
            :disabled="!isWritable(f)"
            :placeholder="`选择${f.ref_model_code || ''}实例`"
            :options="
              (refOptions[f.code] || []).map(o => ({
                label: o.label,
                value: o.id
              }))
            "
          />
        </n-form-item-gi>
      </n-grid>
    </div>
  </n-form>
  <n-empty v-else description="请先选择模型" />
</template>

<style scoped>
.password-hint {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
  font-size: 12px;
  color: #a8abb2;
}

.password-hint .hint-link {
  color: var(--primary-color);
}

.field-section + .field-section {
  margin-top: 4px;
}

.section-title {
  padding-left: 8px;
  margin: 4px 0 12px;
  font-size: 14px;
  font-weight: 600;
  line-height: 1.4;
  border-left: 3px solid var(--primary-color);
}
</style>
