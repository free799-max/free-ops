<script setup lang="ts">
import { computed, ref } from "vue";
import { message } from "@/utils/message";
import {
  applyAppConfigTemplate,
  getAppTemplate,
  getAppTemplates,
  type AppConfigDetail,
  type AppManifestDoc,
  type AppTemplate,
  type AppTemplateApplyPreview,
  type AppTemplateVariable
} from "@/api/cicd";
import { BUILTIN_VARIABLES } from "../../builtinVariables";
import CmdbResourceSelect from "../../components/CmdbResourceSelect.vue";
import VariableDescTable from "../../components/VariableDescTable.vue";
import ManifestDocsView from "../../components/ManifestDocsView.vue";

defineOptions({ name: "ApplyTemplateModal" });

const props = defineProps<{
  appConfig: AppConfigDetail;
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

const ENV_LABELS: Record<string, string> = Object.fromEntries(
  ENV_OPTIONS.map(o => [o.value, o.label])
);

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
const previewing = ref(false);
const templateId = ref<number | null>(null);
const template = ref<AppTemplate | null>(null);
const templates = ref<AppTemplate[]>([]);
const origin = ref("");
const env = ref("");
/** true = 按模板重新渲染已有配置（区域/环境锁定，提交带 overwrite） */
const overwrite = ref(false);
const params = ref<Record<string, any>>({});
/** 预览渲染结果（任何输入变化后需重新预览） */
const previewResult = ref<AppTemplateApplyPreview | null>(null);
/** 参数说明默认折叠 */
const descExpanded = ref<string[]>([]);

/** 与应用开发语言匹配的模板选项 */
const templateOptions = computed(() =>
  templates.value
    .filter(t => t.dev_language === props.appConfig.dev_language)
    .map(t => ({ label: t.name, value: t.id }))
);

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

/** 模板适用范围：origin/env 空 = 不限；已选区域/环境需与之相同 */
const originOk = computed(() => {
  const t = template.value;
  return !origin.value || !t?.origin || t.origin === origin.value;
});

const envOk = computed(() => {
  const t = template.value;
  const e = env.value.trim();
  return !e || !t?.env || t.env === e;
});

/** 模板是否限定了适用范围（用于展示提示） */
const scopeLimited = computed(
  () => !!template.value?.origin || !!template.value?.env
);

/** 所选区域/环境已有的发布配置：存在时禁止写入，避免覆盖 */
const existingConfig = computed(() => {
  const e = env.value.trim();
  if (!origin.value || !e) return null;
  return (
    props.appConfig.deploy_configs?.find(
      dc => dc.origin === origin.value && dc.env === e
    ) || null
  );
});

const scopeText = computed(() => {
  const t = template.value;
  if (!t) return "";
  const parts: string[] = [];
  if (t.origin) parts.push(`区域：${t.origin}`);
  if (t.env) parts.push(`环境：${ENV_LABELS[t.env] || t.env}`);
  return parts.join("；");
});

const isKube = computed(() => props.appConfig.release_type === "kube");

const previewDocs = computed<AppManifestDoc[]>(
  () => previewResult.value?.manifest_docs || []
);

/** server 型预览：渲染后的配置键值（对象值 JSON 化展示） */
const previewConfigEntries = computed(() =>
  Object.entries(previewResult.value?.config || {}).map(([k, v]) => ({
    key: k,
    value:
      v === null || v === undefined
        ? ""
        : typeof v === "object"
          ? JSON.stringify(v)
          : String(v)
  }))
);

function initParams(tpl: AppTemplate) {
  const out: Record<string, any> = {};
  for (const v of tpl.variables || []) {
    if (!v.name.trim() || !scopeVisible(v)) continue;
    out[v.name.trim()] =
      v.default ??
      (v.type === "bool" ? false : v.type === "number" ? null : "");
  }
  params.value = out;
}

async function onTemplateChange(id: number | null) {
  templateId.value = id;
  template.value = null;
  previewResult.value = null;
  if (!id) return;
  loading.value = true;
  try {
    const r = await getAppTemplate(id);
    template.value = r.data || null;
    if (template.value) initParams(template.value);
  } catch (err: any) {
    message(err?.message || "加载应用模板失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

/** 输入变化后预览结果失效 */
function invalidatePreview() {
  previewResult.value = null;
}

async function open(o = "", e = "", rerender = false) {
  origin.value = o;
  env.value = e;
  overwrite.value = rerender;
  descExpanded.value = [];
  templateId.value = null;
  template.value = null;
  previewResult.value = null;
  show.value = true;
  loading.value = true;
  try {
    const r = await getAppTemplates();
    templates.value = r.data || [];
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

/** 提交前校验：区域/环境、适用范围、必填参数；通过返回 true */
function checkInputs() {
  if (!templateId.value || !template.value) {
    message("请先选择应用模板", { type: "warning" });
    return false;
  }
  if (!origin.value || !env.value.trim()) {
    message("请选择部署区域和环境", { type: "warning" });
    return false;
  }
  if (!originOk.value || !envOk.value) {
    message("所选区域/环境不在模板适用范围内", { type: "warning" });
    return false;
  }
  if (existingConfig.value && !overwrite.value) {
    message(
      "该区域环境已存在发布配置，不能覆盖；如需按模板重建，请先删除原配置",
      {
        type: "warning"
      }
    );
    return false;
  }
  for (const v of variables.value) {
    if (!v.required) continue;
    const val = params.value[v.name.trim()];
    if (val === "" || val === null || val === undefined) {
      message(`请填写必填参数「${v.label || v.name}」`, { type: "warning" });
      return false;
    }
  }
  return true;
}

async function preview() {
  if (!checkInputs()) return;
  previewing.value = true;
  try {
    const r = await applyAppConfigTemplate(props.appConfig.id, {
      template_id: templateId.value!,
      origin: origin.value,
      env: env.value.trim(),
      params: params.value,
      preview: true
    });
    previewResult.value = (r.data as AppTemplateApplyPreview) || null;
  } catch (e: any) {
    message(e?.message || "预览渲染失败", { type: "error" });
  } finally {
    previewing.value = false;
  }
}

async function save() {
  if (!checkInputs()) return;
  saving.value = true;
  try {
    await applyAppConfigTemplate(props.appConfig.id, {
      template_id: templateId.value!,
      origin: origin.value,
      env: env.value.trim(),
      params: params.value,
      overwrite: overwrite.value
    });
    message(
      overwrite.value ? "已按模板重新渲染" : "已按模板渲染并写入发布配置",
      { type: "success" }
    );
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
    style="width: 860px; max-width: 94vw"
    :segmented="{ content: true }"
    class="apply-template-modal"
  >
    <template #header>
      <div class="modal-header">
        <span>{{ overwrite ? "按模板重新渲染" : "从模板创建发布配置" }}</span>
        <n-tooltip :style="{ maxWidth: '360px' }">
          <template #trigger>
            <n-icon class="header-help-icon">
              <IconifyIconOnline icon="ri:information-line" />
            </n-icon>
          </template>
          {{
            overwrite
              ? "选择应用模板并填写参数，重新渲染当前区域 / 环境的发布配置；渲染结果将替换现有配置（部署目标保留），可先预览确认。"
              : "选择与应用开发语言匹配的应用模板，填写参数后可先预览渲染，确认无误再写入所选区域 / 环境的发布配置；该区域环境已有配置时无法写入，会提示报错。"
          }}
        </n-tooltip>
      </div>
    </template>
    <n-spin :show="loading">
      <n-form
        label-placement="left"
        :label-width="96"
        size="small"
        :show-require-mark="false"
      >
        <n-form-item label="应用模板" :show-require-mark="true">
          <n-select
            :value="templateId"
            clearable
            filterable
            :options="templateOptions"
            placeholder="选择应用模板（仅列出与应用开发语言匹配的模板）"
            @update:value="onTemplateChange"
          />
        </n-form-item>

        <template v-if="template">
          <n-grid :cols="2" :x-gap="24">
            <n-form-item-gi label="部署区域" :show-require-mark="true">
              <CmdbResourceSelect
                :value="origin"
                resource-key="region"
                placeholder="选择部署区域（取自 CMDB）"
                :disabled="overwrite"
                @update:value="
                  v => {
                    origin = (v as string) || '';
                    invalidatePreview();
                  }
                "
              />
            </n-form-item-gi>
            <n-form-item-gi label="环境" :show-require-mark="true">
              <n-select
                v-model:value="env"
                filterable
                tag
                :options="ENV_OPTIONS"
                placeholder="选择或输入环境"
                :disabled="overwrite"
                @update:value="invalidatePreview"
              />
            </n-form-item-gi>
          </n-grid>

          <n-alert
            v-if="scopeLimited"
            type="info"
            :bordered="false"
            class="scope-alert"
          >
            该模板限用于 {{ scopeText }}
          </n-alert>
          <n-alert
            v-if="!originOk || !envOk"
            type="warning"
            :bordered="false"
            class="scope-alert"
          >
            所选{{
              !originOk ? "区域" : "环境"
            }}不在模板适用范围内，无法应用该模板
          </n-alert>
          <n-alert
            v-if="overwrite"
            type="warning"
            :bordered="false"
            class="scope-alert"
          >
            按模板重新渲染将替换当前区域环境的发布配置（部署目标保留），请确认后再写入
          </n-alert>
          <n-alert
            v-if="existingConfig && !overwrite"
            type="error"
            :bordered="false"
            class="scope-alert"
          >
            该区域环境已存在发布配置，不能覆盖；如需按模板重建，请先删除原配置
          </n-alert>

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
            <n-grid :cols="2" :x-gap="24">
              <n-form-item-gi
                v-for="v in variables"
                :key="v.name"
                :span="v.type === 'text' ? 2 : 1"
              >
                <template #label>
                  <span>{{ varLabel(v) }}</span>
                </template>
                <CmdbResourceSelect
                  v-if="v.type === 'choice' && v.resource_key"
                  :value="params[v.name.trim()]"
                  :resource-key="v.resource_key"
                  size="small"
                  @update:value="
                    val => {
                      params[v.name.trim()] = (val as string) || '';
                      invalidatePreview();
                    }
                  "
                />
                <n-select
                  v-else-if="v.type === 'choice'"
                  v-model:value="params[v.name.trim()]"
                  :options="
                    (v.choices || []).map(c => ({ label: c, value: c }))
                  "
                  clearable
                  placeholder="请选择"
                  @update:value="invalidatePreview"
                />
                <n-switch
                  v-else-if="v.type === 'bool'"
                  v-model:value="params[v.name.trim()]"
                  @update:value="invalidatePreview"
                />
                <n-input-number
                  v-else-if="v.type === 'number'"
                  v-model:value="params[v.name.trim()]"
                  style="width: 220px"
                  @update:value="invalidatePreview"
                />
                <n-input
                  v-else-if="v.type === 'text'"
                  v-model:value="params[v.name.trim()]"
                  type="textarea"
                  :rows="2"
                  :placeholder="`请输入${v.label || v.name}`"
                  @update:value="invalidatePreview"
                />
                <n-input
                  v-else
                  v-model:value="params[v.name.trim()]"
                  :placeholder="`请输入${v.label || v.name}`"
                  @update:value="invalidatePreview"
                />
              </n-form-item-gi>
            </n-grid>
          </template>
          <n-text v-else depth="3" class="no-params">
            该模板在当前发布类型下没有需要填写的参数，将直接使用内置变量渲染。
          </n-text>

          <template v-if="previewResult">
            <div class="section-title">渲染预览</div>
            <ManifestDocsView v-if="isKube" :docs="previewDocs" />
            <n-descriptions
              v-else
              bordered
              size="small"
              label-placement="left"
              :column="1"
            >
              <n-descriptions-item
                v-for="item in previewConfigEntries"
                :key="item.key"
                :label="item.key"
              >
                <span class="config-value">{{ item.value || "-" }}</span>
              </n-descriptions-item>
            </n-descriptions>
          </template>
        </template>
      </n-form>
    </n-spin>

    <template #footer>
      <div class="dialog-footer">
        <n-button size="small" @click="show = false">取消</n-button>
        <n-button
          size="small"
          :loading="previewing"
          :disabled="!template || !originOk || !envOk"
          @click="preview"
        >
          预览渲染
        </n-button>
        <n-button
          size="small"
          type="primary"
          :loading="saving"
          :disabled="
            !template || !originOk || !envOk || (!!existingConfig && !overwrite)
          "
          @click="save"
        >
          {{ overwrite ? "重新渲染并写入" : "渲染并写入" }}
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

.scope-alert {
  margin-bottom: 12px;
  font-size: 12px;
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

.config-value {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  word-break: break-all;
  white-space: pre-wrap;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>
