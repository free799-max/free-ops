<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import type { FormInst } from "naive-ui";
import { message } from "@/utils/message";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  ALL_USAGES,
  createCredentialTemplate,
  createSecret,
  updateCredentialTemplate,
  updateSecret,
  USAGE_ACCEPTED_TYPES,
  USAGE_LABELS,
  type CreateTemplatePayload,
  type CredentialTemplate,
  type CreateSecretPayload,
  type Secret,
  type SecretMetadata,
  type SecretType,
  type SecretUsage,
  type UpdateSecretPayload,
  type UpdateTemplatePayload
} from "@/api/secret";
import { getModels } from "@/api/cmdb";
import {
  SECRET_TYPE_GROUPS,
  SECRET_TYPE_META,
  secretTypeMeta,
  type SecretFieldDef
} from "../credentialMeta";
import { groupModelOptions, type ModelOptionGroups } from "../modelOptions";

defineOptions({ name: "SecretEditorModal" });

const props = withDefaults(
  defineProps<{
    show: boolean;
    /** secret=凭证库；template=凭证模板（关联 CMDB 模型） */
    mode?: "secret" | "template";
    /** 编辑已有凭证/模板；传入后类型不可修改 */
    editing?: Secret | CredentialTemplate | null;
    /** 编辑态打开时直接展开密钥内容（更新凭证场景） */
    rotateSecret?: boolean;
    /** 从凭证槽位新建时预选类型 */
    presetType?: SecretType | null;
    presetUsage?: SecretUsage | null;
    /** 预填名称（如「生产数据库」） */
    presetName?: string;
    /** 模板模式：新建时默认关联的模型 */
    presetModelIds?: number[];
  }>(),
  {
    mode: "secret",
    editing: null,
    rotateSecret: false,
    presetType: null,
    presetUsage: null,
    presetName: "",
    presetModelIds: () => []
  }
);

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "saved", record: Secret | CredentialTemplate): void;
}>();

const formRef = ref<FormInst | null>(null);
const step = ref<"type" | "form">("type");
const selectedType = ref<SecretType | null>(null);
const saving = ref(false);
/** 编辑态：是否轮换密钥内容（默认隐藏，避免误覆盖） */
const rotate = ref(false);
/** 模板模式：用途与关联模型 */
const templateUsage = ref<SecretUsage | null>(null);
const templateModels = ref<number[]>([]);
const modelOptions = ref<ModelOptionGroups>([]);

const form = reactive({
  name: "",
  username: "",
  description: ""
});

const secretFields = reactive<Record<string, string>>({});
const metaValues = reactive<Record<string, any>>({});
const errors = reactive<Record<string, string>>({});

const meta = computed(() => secretTypeMeta(selectedType.value));
const isEditing = computed(() => !!props.editing);
const isTemplate = computed(() => props.mode === "template");
const typeLocked = computed(() => isEditing.value || !!props.presetType);
const typeFields = computed(() => meta.value.fields);
const metaFields = computed(() => meta.value.metadataFields);
const blockFields = computed(() =>
  typeFields.value.filter(field => field.type === "textarea")
);
const inlineFields = computed(() =>
  typeFields.value.filter(field => field.type !== "textarea")
);
const hasUsername = computed(() => meta.value.username !== "none");
const showSecretFields = computed(() => !isEditing.value || rotate.value);
/** 该类型可承担的用途：多数类型只有一个，access_key/custom 可选 */
const usageOptions = computed(() => {
  const type = selectedType.value;
  if (!type) return [];
  return ALL_USAGES.filter(usage =>
    (USAGE_ACCEPTED_TYPES[usage] || []).includes(type)
  ).map(usage => ({ label: USAGE_LABELS[usage], value: usage }));
});

function clearErrors() {
  Object.keys(errors).forEach(key => delete errors[key]);
}

function resetFieldValues() {
  Object.keys(secretFields).forEach(key => delete secretFields[key]);
  Object.keys(metaValues).forEach(key => delete metaValues[key]);
}

function reset() {
  clearErrors();
  resetFieldValues();
  rotate.value = !!props.editing && props.rotateSecret;
  templateUsage.value = null;
  templateModels.value = [];
  if (isTemplate.value && !props.editing) {
    templateModels.value = [...props.presetModelIds];
  }
  form.name = "";
  form.username = "";
  form.description = "";

  if (props.editing) {
    const e = props.editing;
    selectedType.value = e.secret_type;
    step.value = "form";
    form.name = e.name;
    form.username = e.username || "";
    form.description = e.description || "";
    Object.entries(e.metadata || {}).forEach(([key, value]) => {
      if (value !== null && value !== undefined && value !== "") {
        metaValues[key] = value as string | number;
      }
    });
    if (isTemplate.value) {
      const tpl = e as CredentialTemplate;
      templateUsage.value = tpl.usage;
      templateModels.value = (tpl.models || []).map(m => m.id);
    }
    return;
  }

  if (props.presetType) {
    selectedType.value = props.presetType;
    step.value = "form";
    form.name = (props.presetName || "").slice(0, 64);
    applyDefaultUsage();
    return;
  }

  selectedType.value = null;
  step.value = "type";
}

function applyDefaultUsage() {
  if (!isTemplate.value) return;
  const first = usageOptions.value[0];
  if (first && !templateUsage.value) templateUsage.value = first.value;
}

async function loadModels() {
  if (!isTemplate.value || modelOptions.value.length) return;
  try {
    const r = await getModels();
    modelOptions.value = groupModelOptions(r.data || []);
  } catch {
    modelOptions.value = [];
  }
}

watch(
  () => props.show,
  async show => {
    if (!show) return;
    reset();
    if (isTemplate.value) await loadModels();
  }
);

function chooseType(type: SecretType) {
  clearErrors();
  resetFieldValues();
  selectedType.value = type;
  step.value = "form";
  applyDefaultUsage();
}

function backToTypes() {
  if (typeLocked.value) return;
  step.value = "type";
  clearErrors();
}

function fieldError(key: string, label: string, required = false) {
  if (!required) return "";
  const val = secretFields[key];
  if (typeof val === "string" && val.trim()) return "";
  return `请填写${label}`;
}

function validate() {
  clearErrors();
  if (!form.name.trim()) errors.name = "请填写凭证名称";

  if (meta.value.username === "required" && !form.username.trim()) {
    errors.username = "请填写账号";
  }

  if (showSecretFields.value) {
    typeFields.value.forEach(field => {
      const err = fieldError(field.key, field.label, field.required);
      if (err) errors[`field:${field.key}`] = err;
    });
  }

  metaFields.value.forEach(field => {
    if (!field.required) return;
    const val = metaValues[field.key];
    if (val === undefined || val === null || String(val).trim() === "") {
      errors[`meta:${field.key}`] = `请填写${field.label}`;
    }
  });

  if (isTemplate.value) {
    if (!templateUsage.value) errors.usage = "请选择用途";
    if (!templateModels.value.length) {
      errors.model_ids = "请至少关联一个 CMDB 模型";
    }
  }

  if (Object.keys(errors).length) {
    message("请完善表单中的必填项", { type: "warning" });
    return false;
  }
  return true;
}

function buildMetadata(): SecretMetadata {
  const out: SecretMetadata = {};
  metaFields.value.forEach(field => {
    const value = metaValues[field.key];
    if (value === undefined || value === null || String(value).trim() === "") {
      return;
    }
    if (field.key === "port") {
      out.port = Number(value);
    } else {
      out[field.key] = String(value).trim();
    }
  });
  return out;
}

function buildFields() {
  const out: Record<string, string> = {};
  typeFields.value.forEach(field => {
    const value = secretFields[field.key];
    if (typeof value === "string" && value !== "") out[field.key] = value;
  });
  return out;
}

async function save() {
  if (!selectedType.value) {
    step.value = "type";
    return;
  }
  if (!validate()) return;
  saving.value = true;
  try {
    const base = {
      name: form.name.trim(),
      description: form.description.trim(),
      username: form.username.trim(),
      metadata: buildMetadata()
    };
    const changedSecret = !isEditing.value || rotate.value;
    const fields = changedSecret ? buildFields() : undefined;
    let saved: Secret | CredentialTemplate;
    if (isTemplate.value) {
      const usage = templateUsage.value;
      if (!usage) {
        message("请选择用途", { type: "warning" });
        return;
      }
      if (isEditing.value && props.editing) {
        const payload: UpdateTemplatePayload = {
          ...base,
          model_ids: templateModels.value
        };
        if (fields) payload.fields = fields;
        const r = await updateCredentialTemplate(props.editing.id, payload);
        saved = r.data;
        message("凭证模板已更新", { type: "success" });
      } else {
        const payload: CreateTemplatePayload = {
          ...base,
          secret_type: selectedType.value,
          usage,
          model_ids: templateModels.value,
          fields
        };
        const r = await createCredentialTemplate(payload);
        saved = r.data;
        message("凭证模板已创建", { type: "success" });
      }
    } else if (isEditing.value && props.editing) {
      const payload: UpdateSecretPayload = { ...base };
      if (fields) payload.fields = fields;
      const r = await updateSecret(props.editing.id, payload);
      saved = r.data;
      message("凭证已更新", { type: "success" });
    } else {
      const payload: CreateSecretPayload = {
        ...base,
        secret_type: selectedType.value,
        fields
      };
      const r = await createSecret(payload);
      saved = r.data;
      message("凭证已创建", { type: "success" });
    }
    emit("saved", saved);
    emit("update:show", false);
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

function close() {
  emit("update:show", false);
}

function fieldStatus(key: string) {
  return errors[key] ? "error" : undefined;
}

function renderFieldError(key: string) {
  return errors[key] || "";
}

function fieldFeedback(key: string, help?: string) {
  return errors[key] || help || "";
}

function selectOptions(field: SecretFieldDef) {
  return field.options || [];
}
</script>

<template>
  <n-modal
    :show="props.show"
    preset="card"
    class="secret-editor-modal"
    :title="
      isEditing
        ? `${isTemplate ? '编辑凭证模板' : '编辑凭证'}：${props.editing?.name || ''}`
        : isTemplate
          ? '新建凭证模板'
          : presetType
            ? `新建${secretTypeMeta(presetType).label}`
            : '新建凭证'
    "
    :style="{ width: 'min(820px, calc(100vw - 32px))' }"
    :bordered="false"
    @update:show="close"
  >
    <!-- 第一步：类型画廊 -->
    <div v-if="step === 'type'" class="type-gallery">
      <div
        v-for="group in SECRET_TYPE_GROUPS"
        :key="group.label"
        class="type-group"
      >
        <div class="group-title">{{ group.label }}</div>
        <div class="type-grid">
          <button
            v-for="type in group.types"
            :key="type"
            type="button"
            class="type-card"
            @click="chooseType(type)"
          >
            <span
              class="type-icon"
              :style="{
                color: SECRET_TYPE_META[type].color,
                background: `${SECRET_TYPE_META[type].color}14`
              }"
            >
              <IconifyIconOnline
                :icon="SECRET_TYPE_META[type].icon"
                width="22"
              />
            </span>
            <span class="type-body">
              <span class="type-name">{{ SECRET_TYPE_META[type].label }}</span>
              <span class="type-summary">{{
                SECRET_TYPE_META[type].summary
              }}</span>
            </span>
            <span class="type-arrow">
              <IconifyIconOnline icon="ri:arrow-right-s-line" width="18" />
            </span>
          </button>
        </div>
      </div>
    </div>

    <!-- 第二步：动态表单 -->
    <div v-else class="type-form">
      <div
        class="type-banner"
        :style="{
          background: `linear-gradient(90deg, ${meta.color}12, ${meta.color}03)`,
          borderColor: `${meta.color}33`
        }"
      >
        <span
          class="banner-icon"
          :style="{ color: '#fff', background: meta.color }"
        >
          <IconifyIconOnline :icon="meta.icon" width="20" />
        </span>
        <div class="banner-text">
          <div class="banner-title">{{ meta.label }}</div>
          <div class="banner-sub">{{ meta.summary }}</div>
        </div>
        <div class="banner-actions">
          <n-button v-if="!typeLocked" text size="small" @click="backToTypes">
            更换类型
          </n-button>
          <n-button
            v-if="isEditing"
            text
            size="small"
            :type="rotate ? 'warning' : 'primary'"
            @click="rotate = !rotate"
          >
            {{ rotate ? "取消更换" : "更换凭证" }}
          </n-button>
        </div>
      </div>

      <n-form
        ref="formRef"
        label-placement="left"
        label-width="92"
        require-mark-placement="right-hanging"
        class="secret-form"
      >
        <div class="form-grid">
          <n-form-item
            label="名称"
            class="span-2"
            :show-require-mark="true"
            :validation-status="fieldStatus('name')"
            :feedback="renderFieldError('name')"
          >
            <n-input
              v-model:value="form.name"
              maxlength="64"
              placeholder="如 生产 MySQL root"
            />
          </n-form-item>

          <template v-if="meta.metaFirst">
            <n-form-item
              v-for="field in metaFields"
              :key="field.key"
              :label="field.label"
              :show-require-mark="field.required"
              :validation-status="fieldStatus(`meta:${field.key}`)"
              :feedback="renderFieldError(`meta:${field.key}`)"
            >
              <n-input
                v-model:value="metaValues[field.key]"
                :placeholder="field.placeholder"
              />
            </n-form-item>
          </template>

          <template v-if="showSecretFields">
            <n-form-item
              v-for="field in blockFields"
              :key="field.key"
              class="span-2"
              :label="field.label"
              :show-require-mark="field.required"
              :validation-status="fieldStatus(`field:${field.key}`)"
              :feedback="fieldFeedback(`field:${field.key}`, field.help)"
            >
              <n-input
                v-model:value="secretFields[field.key]"
                type="textarea"
                :rows="field.rows || 5"
                :placeholder="field.placeholder"
                :class="{ mono: field.mono }"
              />
            </n-form-item>
          </template>

          <n-form-item
            v-if="hasUsername"
            label="账号"
            :class="{ 'span-2': !showSecretFields || !inlineFields.length }"
            :show-require-mark="meta.username === 'required'"
            :validation-status="fieldStatus('username')"
            :feedback="renderFieldError('username')"
          >
            <n-input
              v-model:value="form.username"
              placeholder="如 root / ops / deploy"
            />
          </n-form-item>

          <template v-if="showSecretFields">
            <n-form-item
              v-for="field in inlineFields"
              :key="field.key"
              :label="field.label"
              :show-require-mark="field.required"
              :validation-status="fieldStatus(`field:${field.key}`)"
              :feedback="fieldFeedback(`field:${field.key}`, field.help)"
            >
              <n-input
                v-if="field.type === 'password'"
                v-model:value="secretFields[field.key]"
                type="password"
                show-password-on="click"
                :placeholder="field.placeholder"
              />
              <n-input
                v-else
                v-model:value="secretFields[field.key]"
                :placeholder="field.placeholder"
              />
            </n-form-item>
          </template>

          <template v-if="!meta.metaFirst">
            <n-form-item
              v-for="field in metaFields"
              :key="field.key"
              :label="field.label"
              :show-require-mark="field.required"
              :validation-status="fieldStatus(`meta:${field.key}`)"
              :feedback="renderFieldError(`meta:${field.key}`)"
            >
              <n-input-number
                v-if="field.type === 'number'"
                v-model:value="metaValues[field.key]"
                :min="1"
                :max="65535"
                :placeholder="field.placeholder"
                class="full-width"
              />
              <n-select
                v-else-if="field.type === 'select'"
                v-model:value="metaValues[field.key]"
                :options="selectOptions(field)"
                :placeholder="field.placeholder"
                clearable
              />
              <n-input
                v-else
                v-model:value="metaValues[field.key]"
                :placeholder="field.placeholder"
              />
            </n-form-item>
          </template>

          <n-form-item
            v-if="isTemplate && usageOptions.length > 1"
            label="用途"
            :show-require-mark="true"
            :validation-status="fieldStatus('usage')"
            :feedback="renderFieldError('usage')"
          >
            <n-select
              v-model:value="templateUsage"
              :options="usageOptions"
              :disabled="isEditing"
            />
          </n-form-item>

          <n-form-item
            v-if="isTemplate"
            label="关联模型"
            class="span-2"
            :show-require-mark="true"
            :validation-status="fieldStatus('model_ids')"
            :feedback="renderFieldError('model_ids')"
          >
            <n-select
              v-model:value="templateModels"
              multiple
              filterable
              :options="modelOptions"
              placeholder="选择该模板适用的 CMDB 模型，可多选"
              :max-tag-count="6"
            />
          </n-form-item>

          <n-form-item label="描述" class="span-2">
            <n-input
              v-model:value="form.description"
              type="textarea"
              :rows="2"
              placeholder="选填"
            />
          </n-form-item>
        </div>
      </n-form>
    </div>

    <template #footer>
      <div class="dialog-footer">
        <n-button @click="close">取消</n-button>
        <n-button
          v-if="step === 'form'"
          type="primary"
          :loading="saving"
          @click="save"
        >
          {{ isEditing ? "保存修改" : isTemplate ? "创建模板" : "创建凭证" }}
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.secret-editor-modal :deep(.n-card__content) {
  padding-top: 8px;
}

/* ---------------- 类型画廊 ---------------- */

.type-group + .type-group {
  margin-top: 16px;
}

.group-title {
  margin-bottom: 8px;
  font-size: 12px;
  font-weight: 600;
  color: #9ca3af;
  letter-spacing: 0.5px;
}

.type-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.type-card {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 10px 12px;
  font: inherit;
  text-align: left;
  cursor: pointer;
  background: #fff;
  border: 1px solid #eceef3;
  border-radius: 10px;
  transition:
    border-color 0.15s,
    box-shadow 0.15s,
    transform 0.15s;
}

.type-card:hover {
  border-color: #c7d2fe;
  box-shadow: 0 6px 18px rgb(15 23 42 / 8%);
  transform: translateY(-1px);
}

.type-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
}

.type-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  gap: 2px;
}

.type-name {
  font-size: 14px;
  font-weight: 600;
  color: #111827;
}

.type-summary {
  font-size: 12px;
  color: #4b5563;
}

.type-arrow {
  flex-shrink: 0;
  color: #c4c7cf;
}

/* ---------------- 表单 ---------------- */

.type-banner {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 12px 14px;
  margin-bottom: 18px;
  border: 1px solid transparent;
  border-radius: 12px;
}

.banner-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: 10px;
  box-shadow: 0 2px 6px rgb(15 23 42 / 14%);
}

.banner-text {
  flex: 1;
  min-width: 0;
}

.banner-title {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.3;
  color: #111827;
}

.banner-sub {
  margin-top: 2px;
  font-size: 12px;
  color: #6b7280;
}

.banner-actions {
  display: flex;
  flex-shrink: 0;
  gap: 14px;
  align-items: center;
}

.secret-form :deep(.n-form-item) {
  margin-bottom: 14px;
}

.secret-form :deep(.n-form-item-label) {
  font-size: 13px;
  color: #4b5563;
}

.secret-form :deep(.n-form-item:last-child) {
  margin-bottom: 0;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.span-2 {
  grid-column: span 2;
}

.full-width {
  width: 100%;
}

.mono :deep(textarea),
.mono :deep(input) {
  font-family: var(
    --el-font-family-mono,
    "SFMono-Regular",
    Consolas,
    monospace
  );
  font-size: 12px;
}

.dialog-footer {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}

@media (width <= 720px) {
  .type-grid,
  .form-grid {
    grid-template-columns: 1fr;
  }

  .span-2 {
    grid-column: auto;
  }
}
</style>
