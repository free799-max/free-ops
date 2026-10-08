<script setup lang="ts">
import { computed, ref } from "vue";
import { message } from "@/utils/message";
import {
  applyAppConfigTemplate,
  getAppTemplate,
  type AppConfig,
  type AppTemplate,
  type AppTemplateVariable
} from "@/api/cicd";
import { BUILTIN_VARIABLES } from "../../builtinVariables";
import CmdbResourceSelect from "../../components/CmdbResourceSelect.vue";
import VariableDescTable from "../../components/VariableDescTable.vue";

defineOptions({ name: "ApplyTemplateModal" });

const props = defineProps<{
  appConfig: AppConfig;
}>();

const emit = defineEmits<{
  saved: [];
}>();

const ENV_OPTIONS = [
  { label: "开发", value: "dev" },
  { label: "测试", value: "test" },
  { label: "预发", value: "staging" },
  { label: "生产", value: "prod" }
];

const VAR_TYPE_LABELS: Record<AppTemplateVariable["type"], string> = {
  string: "字符串",
  text: "多行文本",
  number: "数字",
  bool: "布尔",
  choice: "单选"
};

const show = ref(false);
const loading = ref(false);
const saving = ref(false);
const template = ref<AppTemplate | null>(null);
const origin = ref("");
const env = ref("");
const params = ref<Record<string, any>>({});
/** 参数说明默认折叠 */
const descExpanded = ref<string[]>([]);

/** 参数在当前发布类型下是否可见：scope 缺省通用，server/kube 专用参数只在对应发布类型填写 */
function scopeVisible(v: AppTemplateVariable) {
  const scope = v.scope ?? "all";
  return scope === "all" || scope === props.appConfig.release_type;
}

const variables = computed(() =>
  (template.value?.variables || []).filter(
    v => v.name.trim() && scopeVisible(v)
  )
);

function initParams(tpl: AppTemplate) {
  const saved = props.appConfig.template_params || {};
  const out: Record<string, any> = {};
  for (const v of tpl.variables || []) {
    if (!v.name.trim() || !scopeVisible(v)) continue;
    out[v.name.trim()] =
      saved[v.name.trim()] ??
      v.default ??
      (v.type === "bool" ? false : v.type === "number" ? null : "");
  }
  params.value = out;
}

async function open(o = "", e = "") {
  origin.value = o;
  env.value = e;
  descExpanded.value = [];
  template.value = null;
  show.value = true;
  if (!props.appConfig.template) return;
  loading.value = true;
  try {
    const r = await getAppTemplate(props.appConfig.template);
    template.value = r.data || null;
    if (template.value) initParams(template.value);
  } catch (err: any) {
    message(err?.message || "加载应用模板失败", { type: "error" });
    show.value = false;
  } finally {
    loading.value = false;
  }
}

defineExpose({ open });

function varLabel(v: AppTemplateVariable) {
  return `${v.label || v.name}${v.required ? " *" : ""}`;
}

function defaultText(v: AppTemplateVariable) {
  if (v.default === undefined || v.default === null || v.default === "")
    return "-";
  return v.type === "bool" ? (v.default ? "是" : "否") : String(v.default);
}

async function save() {
  if (!origin.value || !env.value.trim()) {
    message("请选择部署区域和环境", { type: "warning" });
    return;
  }
  for (const v of variables.value) {
    if (!v.required) continue;
    const val = params.value[v.name.trim()];
    if (val === "" || val === null || val === undefined) {
      message(`请填写必填参数「${v.label || v.name}」`, { type: "warning" });
      return;
    }
  }
  saving.value = true;
  try {
    await applyAppConfigTemplate(props.appConfig.id, {
      origin: origin.value,
      env: env.value.trim(),
      params: params.value
    });
    message("已按模板渲染并写入发布配置", { type: "success" });
    show.value = false;
    emit("saved");
  } catch (e: any) {
    message(e?.message || "渲染失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="card"
    :bordered="false"
    style="width: 760px; max-width: 94vw"
    :segmented="{ content: true }"
    class="apply-template-modal"
  >
    <template #header>
      <div class="modal-header">
        <span>从模板创建发布配置</span>
        <n-tooltip v-if="template" :style="{ maxWidth: '360px' }">
          <template #trigger>
            <n-icon class="header-help-icon">
              <IconifyIconOnline icon="ri:information-line" />
            </n-icon>
          </template>
          按应用模板「{{ template.name }}」渲染并写入所选区域 /
          环境的发布配置；该区域环境已有配置时会被覆盖（部署目标除外）。
        </n-tooltip>
      </div>
    </template>
    <n-spin :show="loading">
      <template v-if="template">
        <n-form
          label-placement="left"
          :label-width="96"
          size="small"
          :show-require-mark="false"
        >
          <n-grid :cols="2" :x-gap="24">
            <n-form-item-gi label="部署区域" :show-require-mark="true">
              <CmdbResourceSelect
                :value="origin"
                resource-key="region"
                placeholder="选择部署区域（取自 CMDB）"
                @update:value="v => (origin = (v as string) || '')"
              />
            </n-form-item-gi>
            <n-form-item-gi label="环境" :show-require-mark="true">
              <n-select
                v-model:value="env"
                filterable
                tag
                :options="ENV_OPTIONS"
                placeholder="选择或输入环境"
              />
            </n-form-item-gi>
          </n-grid>

          <n-collapse
            v-model:expanded-names="descExpanded"
            arrow-placement="right"
            class="desc-collapse"
          >
            <n-collapse-item name="desc">
              <template #header>
                <span class="desc-header"
                  >参数说明（内置变量与模板参数含义）</span
                >
              </template>
              <div class="desc-group">
                <div class="desc-group-title">
                  内置变量（系统自动注入，无需填写；点击变量名复制）
                </div>
                <VariableDescTable :items="BUILTIN_VARIABLES" />
              </div>
              <div v-if="variables.length" class="desc-group">
                <div class="desc-group-title">模板参数（下方填写）</div>
                <div class="desc-table">
                  <div class="desc-row desc-row--head">
                    <span class="col-name">变量名</span>
                    <span class="col-label">展示名</span>
                    <span class="col-type">类型</span>
                    <span class="col-default">默认值</span>
                    <span class="col-required">必填</span>
                    <span class="col-desc">说明</span>
                  </div>
                  <div
                    v-for="v in variables"
                    :key="v.name"
                    class="desc-row desc-row--cols"
                  >
                    <code class="col-name">{{ v.name }}</code>
                    <span class="col-label">{{ v.label || "-" }}</span>
                    <span class="col-type">{{ VAR_TYPE_LABELS[v.type] }}</span>
                    <span class="col-default">{{ defaultText(v) }}</span>
                    <span class="col-required">{{
                      v.required ? "是" : "否"
                    }}</span>
                    <span class="col-desc">{{ v.description || "-" }}</span>
                  </div>
                </div>
              </div>
            </n-collapse-item>
          </n-collapse>

          <div class="section-title">参数替换</div>
          <template v-if="variables.length">
            <n-form-item v-for="v in variables" :key="v.name">
              <template #label>
                <span>{{ varLabel(v) }}</span>
              </template>
              <n-select
                v-if="v.type === 'choice'"
                v-model:value="params[v.name.trim()]"
                :options="(v.choices || []).map(c => ({ label: c, value: c }))"
                clearable
                placeholder="请选择"
              />
              <n-switch
                v-else-if="v.type === 'bool'"
                v-model:value="params[v.name.trim()]"
              />
              <n-input-number
                v-else-if="v.type === 'number'"
                v-model:value="params[v.name.trim()]"
                style="width: 220px"
              />
              <n-input
                v-else-if="v.type === 'text'"
                v-model:value="params[v.name.trim()]"
                type="textarea"
                :rows="2"
                :placeholder="`请输入${v.label || v.name}`"
              />
              <n-input
                v-else
                v-model:value="params[v.name.trim()]"
                :placeholder="`请输入${v.label || v.name}`"
              />
            </n-form-item>
          </template>
          <n-text v-else depth="3" class="no-params">
            该模板在当前发布类型下没有需要填写的参数，将直接使用内置变量渲染。
          </n-text>
        </n-form>
      </template>
    </n-spin>

    <template #footer>
      <div class="dialog-footer">
        <n-button size="small" @click="show = false">取消</n-button>
        <n-button
          size="small"
          type="primary"
          :loading="saving"
          :disabled="!template"
          @click="save"
        >
          渲染并写入
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.modal-header {
  display: flex;
  gap: 6px;
  align-items: center;
}

.header-help-icon {
  flex-shrink: 0;
  font-size: 16px;
  color: #909399;
  cursor: help;
}

.section-title {
  display: flex;
  gap: 8px;
  align-items: center;
  margin: 16px 0 12px;
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
}

.section-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 14px;
  content: "";
  background: var(--primary-color);
  border-radius: 2px;
}

.desc-collapse {
  margin-top: 4px;
}

.desc-collapse :deep(.n-collapse-item__header) {
  padding: 8px 0;
}

.desc-collapse :deep(.n-collapse-item__content-inner) {
  padding: 4px 0 8px;
}

.desc-header {
  font-size: 13px;
  font-weight: 500;
}

.desc-group + .desc-group {
  margin-top: 12px;
}

.desc-group-title {
  margin-bottom: 6px;
  font-size: 12px;
  opacity: 0.6;
}

.desc-table {
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.desc-row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 6px 12px;
  font-size: 12px;
}

.desc-row + .desc-row {
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.desc-row--head {
  font-weight: 500;
  background: rgba(250, 250, 252, 0.8);
}

.desc-row--cols .col-name {
  width: 120px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: var(--primary-color, #18a058);
}

.col-name {
  flex-shrink: 0;
  width: 120px;
}

.col-label {
  flex-shrink: 0;
  width: 90px;
}

.col-type {
  flex-shrink: 0;
  width: 70px;
}

.col-default {
  flex-shrink: 0;
  width: 80px;
}

.col-required {
  flex-shrink: 0;
  width: 44px;
}

.col-desc {
  flex: 1;
  min-width: 0;
}

.no-params {
  display: block;
  margin-bottom: 12px;
  font-size: 13px;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>
