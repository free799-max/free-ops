<script setup lang="ts">
import { ref } from "vue";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createEnvVar,
  deleteEnvVar,
  updateEnvVar,
  type AppEnvVar
} from "@/api/cicd";
import { copyText } from "@/utils/copy";

defineOptions({ name: "EnvVarPanel" });

const props = defineProps<{
  appId: number;
  origin: string;
  env: string;
  envVars: AppEnvVar[];
}>();

const emit = defineEmits<{
  refresh: [];
}>();

const CopyIcon = useRenderIcon("ri:file-copy-line");
const EditIcon = useRenderIcon("ri:edit-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-line");

const TYPE_MAP: Record<string, { label: string; type: any }> = {
  text: { label: "文本", type: "default" },
  radio: { label: "单选", type: "info" },
  checkbox: { label: "多选", type: "warning" }
};

const TYPE_ICONS: Record<string, any> = {
  text: useRenderIcon("ri:text"),
  radio: useRenderIcon("ri:radio-button-line"),
  checkbox: useRenderIcon("ri:checkbox-multiple-line")
};

function typeOf(t: string) {
  return TYPE_MAP[t] || TYPE_MAP.text;
}

function iconOf(t: string) {
  return TYPE_ICONS[t] || TYPE_ICONS.text;
}

/** 变量引用形式，如 ${JAVA_OPTS} */
function usageOf(key: string) {
  return "${" + key + "}";
}

/** 卡片底部区域的完整文本（悬停 tooltip 用） */
function fullText(v: AppEnvVar) {
  if (v.var_type === "text") return v.env_value || "";
  return (v.var_options || []).map(o => o.label).join("、");
}

async function copyUsage(v: AppEnvVar) {
  const usage = usageOf(v.env_key);
  const ok = await copyText(usage);
  if (ok) {
    message(`已复制 ${usage}`, { type: "success" });
  } else {
    message("复制失败", { type: "error" });
  }
}

interface EnvVarForm {
  env_key: string;
  var_type: "text" | "radio" | "checkbox";
  var_options: Array<{ label: string; value: string }>;
  env_value: string;
}

const dialog = ref(false);
const editing = ref<AppEnvVar | null>(null);
const saving = ref(false);
const form = ref<EnvVarForm>({
  env_key: "",
  var_type: "text",
  var_options: [],
  env_value: ""
});

function openCreate() {
  editing.value = null;
  form.value = {
    env_key: "",
    var_type: "text",
    var_options: [],
    env_value: ""
  };
  dialog.value = true;
}

function openEdit(row: AppEnvVar) {
  editing.value = row;
  form.value = {
    env_key: row.env_key,
    var_type: row.var_type,
    var_options: (row.var_options || []).map(o => ({ ...o })),
    env_value: row.env_value
  };
  dialog.value = true;
}

async function save() {
  if (!form.value.env_key.trim()) {
    message("请填写变量名", { type: "warning" });
    return;
  }
  if (
    form.value.var_type !== "text" &&
    form.value.var_options.some(o => !o.label.trim() || !o.value.trim())
  ) {
    message("选项的显示名和取值均不能为空", { type: "warning" });
    return;
  }
  const payload = {
    env_key: form.value.env_key.trim(),
    var_type: form.value.var_type,
    var_options:
      form.value.var_type === "text"
        ? []
        : form.value.var_options.map(o => ({
            label: o.label.trim(),
            value: o.value.trim()
          })),
    // 单选/多选的取值发布时从选项中选择，此处不存固定值
    env_value: form.value.var_type === "text" ? form.value.env_value : ""
  };
  saving.value = true;
  try {
    if (editing.value) {
      await updateEnvVar(editing.value.id, payload);
    } else {
      await createEnvVar({
        ...payload,
        app: props.appId,
        origin: props.origin,
        env: props.env
      });
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    emit("refresh");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function remove(row: AppEnvVar) {
  try {
    await deleteEnvVar(row.id);
    message("已删除", { type: "success" });
    emit("refresh");
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}
</script>

<template>
  <div class="env-var-panel">
    <div class="panel-header">
      <span class="panel-title">环境变量</span>
      <n-button size="small" type="primary" secondary @click="openCreate">
        新增变量
      </n-button>
    </div>

    <div v-if="envVars.length" class="var-cards">
      <div v-for="v in envVars" :key="v.id" class="var-card">
        <div class="var-card-head">
          <span class="var-key-badge" :class="`is-${v.var_type}`">
            <n-icon :component="iconOf(v.var_type)" size="15" />
          </span>
          <div class="var-head-main">
            <div class="var-title-row">
              <span class="var-key" :title="v.env_key">{{ v.env_key }}</span>
              <n-tag
                size="tiny"
                round
                :type="typeOf(v.var_type).type"
                :bordered="false"
              >
                {{ typeOf(v.var_type).label }}
              </n-tag>
            </div>
            <button
              type="button"
              class="var-usage"
              :title="`点击复制 ${usageOf(v.env_key)}`"
              @click="copyUsage(v)"
            >
              <span class="var-usage-text">{{ usageOf(v.env_key) }}</span>
              <n-icon :component="CopyIcon" size="12" />
            </button>
          </div>
          <div class="var-actions">
            <n-button text class="var-action-btn" @click="openEdit(v)">
              <n-icon :component="EditIcon" size="14" />
            </n-button>
            <n-popconfirm @positive-click="remove(v)">
              <template #trigger>
                <n-button text class="var-action-btn var-action-danger">
                  <n-icon :component="DeleteIcon" size="14" />
                </n-button>
              </template>
              确认删除变量「{{ v.env_key }}」？
            </n-popconfirm>
          </div>
        </div>
        <n-tooltip trigger="hover" :disabled="!fullText(v)">
          <template #trigger>
            <div
              class="var-value"
              :class="{
                'var-value-empty':
                  v.var_type === 'text'
                    ? !v.env_value
                    : !(v.var_options || []).length
              }"
            >
              <span v-if="v.var_type === 'text'" class="var-value-text">
                {{ v.env_value || "未设置" }}
              </span>
              <template v-else>
                <n-tag
                  v-for="o in v.var_options || []"
                  :key="o.value"
                  size="tiny"
                  round
                  :bordered="false"
                  class="var-option-tag"
                >
                  {{ o.label }}
                </n-tag>
                <span v-if="!(v.var_options || []).length">暂无选项</span>
              </template>
            </div>
          </template>
          <span class="var-tip">{{ fullText(v) }}</span>
        </n-tooltip>
      </div>
    </div>
    <n-empty v-else description="暂无环境变量" class="var-empty" />

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑变量' : '新增变量'"
      style="width: 520px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="变量名" :show-require-mark="true">
          <n-input v-model:value="form.env_key" placeholder="如 JAVA_OPTS" />
        </n-form-item>
        <n-form-item label="类型">
          <n-radio-group v-model:value="form.var_type">
            <n-radio-button value="text">文本</n-radio-button>
            <n-radio-button value="radio">单选</n-radio-button>
            <n-radio-button value="checkbox">多选</n-radio-button>
          </n-radio-group>
        </n-form-item>
        <n-form-item v-if="form.var_type !== 'text'" label="选项">
          <n-dynamic-input
            v-model:value="form.var_options"
            :on-create="() => ({ label: '', value: '' })"
          >
            <template #default="{ value }">
              <div class="option-item">
                <n-input
                  v-model:value="value.label"
                  placeholder="显示名"
                  style="width: 45%"
                />
                <n-input
                  v-model:value="value.value"
                  placeholder="取值"
                  style="width: 45%"
                />
              </div>
            </template>
          </n-dynamic-input>
        </n-form-item>
        <n-form-item v-if="form.var_type === 'text'" label="值">
          <n-input
            v-model:value="form.env_value"
            type="textarea"
            :rows="4"
            placeholder="变量值"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="dialog = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.env-var-panel {
  margin-top: 20px;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.panel-title {
  position: relative;
  padding-left: 10px;
  font-size: 15px;
  font-weight: 600;
}

.panel-title::before {
  position: absolute;
  top: 50%;
  left: 0;
  width: 4px;
  height: 14px;
  content: "";
  border-radius: 2px;
  background: var(--primary-color, #18a058);
  transform: translateY(-50%);
}

.var-cards {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 14px;
}

.var-card {
  position: relative;
  padding: 12px 14px;
  border: 1px solid var(--border-color, #e8eaf0);
  border-radius: 10px;
  background: linear-gradient(180deg, #fff 0%, #fafbfc 100%);
  transition:
    border-color 0.15s,
    box-shadow 0.15s,
    transform 0.15s;
}

.var-card:hover {
  border-color: var(--primary-color, #4f46e5);
  box-shadow: 0 4px 14px rgb(79 70 229 / 10%);
  transform: translateY(-1px);
}

.var-card-head {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  min-width: 0;
}

.var-key-badge {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 8px;
}

.var-key-badge.is-text {
  color: var(--primary-color, #4f46e5);
  background: color-mix(
    in srgb,
    var(--primary-color, #4f46e5) 10%,
    transparent
  );
}

.var-key-badge.is-radio {
  color: #2080f0;
  background: rgb(32 128 240 / 10%);
}

.var-key-badge.is-checkbox {
  color: #f0a020;
  background: rgb(240 160 32 / 12%);
}

.var-head-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.var-title-row {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
}

.var-key {
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
  font-weight: 600;
  line-height: 20px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.var-usage {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  align-self: flex-start;
  max-width: 100%;
  padding: 1px 6px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  line-height: 16px;
  color: var(--text-color-3, #999);
  cursor: pointer;
  border: none;
  border-radius: 4px;
  background: rgb(0 0 0 / 4%);
  transition:
    color 0.15s,
    background 0.15s;
}

.var-usage:hover {
  color: var(--primary-color, #4f46e5);
  background: color-mix(
    in srgb,
    var(--primary-color, #4f46e5) 10%,
    transparent
  );
}

.var-usage-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.var-value {
  display: flex;
  gap: 4px;
  align-items: center;
  min-height: 32px;
  margin-top: 10px;
  padding: 5px 10px;
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 22px;
  color: var(--text-color-2, #555);
  white-space: nowrap;
  background: rgb(0 0 0 / 4%);
  border-radius: 6px;
}

.var-value-text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.var-tip {
  display: block;
  max-width: 420px;
  font-size: 12px;
  line-height: 18px;
  white-space: pre-wrap;
  word-break: break-all;
}

.var-value-empty {
  font-size: 12px;
  font-style: italic;
  color: var(--text-color-3, #aaa);
}

.var-actions {
  display: flex;
  flex-shrink: 0;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s;
}

.var-card:hover .var-actions {
  opacity: 1;
}

.var-action-btn {
  color: #8a8f99;
}

.var-action-btn:hover {
  color: var(--primary-color, #4f46e5);
}

.var-action-danger:hover {
  color: var(--error-color, #d03050);
}

.var-empty {
  padding: 24px 0;
}

.var-option-tag {
  flex-shrink: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.option-item {
  display: flex;
  gap: 8px;
  justify-content: space-between;
  width: 100%;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>
