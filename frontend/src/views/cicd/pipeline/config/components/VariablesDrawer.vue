<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { message } from "@/utils/message";
import {
  resolvePipelineContext,
  updatePipeline,
  type Pipeline,
  type PipelineVariable
} from "@/api/cicd";
import { getInstances, getModels, type AssetModel } from "@/api/cmdb";

defineOptions({ name: "VariablesDrawer" });

const props = defineProps<{
  show: boolean;
  pipeline: Pipeline | null;
}>();

const emit = defineEmits<{
  "update:show": [boolean];
  saved: [PipelineVariable[]];
}>();

const drawerShow = computed({
  get: () => props.show,
  set: v => emit("update:show", v)
});

// ---------------- 参数定义编辑 ----------------

const TYPE_OPTIONS = [
  { label: "字符串", value: "string" },
  { label: "多行文本", value: "text" },
  { label: "数字", value: "number" },
  { label: "布尔", value: "bool" },
  { label: "单选", value: "choice" },
  { label: "密钥", value: "secret" },
  { label: "CMDB实例", value: "cmdb" }
];

const BUILTIN_VARS = [
  { name: "PIPELINE_ID", desc: "流水线 ID" },
  { name: "PIPELINE_NAME", desc: "流水线名称" }
];

const vars = ref<PipelineVariable[]>([]);
const saving = ref(false);

// CMDB 模型选项（仅已订阅的模型才能查询实例）
const cmdbModels = ref<AssetModel[]>([]);
let modelsLoaded = false;

async function ensureModels() {
  if (modelsLoaded) return;
  const res = await getModels();
  cmdbModels.value = (res.data || []).filter((m: any) => m.subscribed);
  modelsLoaded = true;
}

const modelOptions = computed(() =>
  cmdbModels.value.map(m => ({
    label: `${m.name}（${m.code}）`,
    value: m.code
  }))
);

// CMDB 实例选项缓存：model_code -> options
const instanceOptions = ref<Record<string, { label: string; value: number }[]>>(
  {}
);

async function loadInstanceOptions(modelCode?: string) {
  if (!modelCode || instanceOptions.value[modelCode]) return;
  const res = await getInstances(modelCode, { page_size: 200 });
  instanceOptions.value = {
    ...instanceOptions.value,
    [modelCode]: (res.data?.list || []).map(i => ({
      label: i.display_name,
      value: i.id
    }))
  };
}

function addVariable() {
  vars.value.push({
    name: "",
    label: "",
    type: "string",
    default: "",
    required: false,
    choices: [],
    description: ""
  });
}

function removeVariable(idx: number) {
  vars.value.splice(idx, 1);
}

function onTypeChange(v: PipelineVariable) {
  v.default = v.type === "bool" ? false : v.type === "number" ? 0 : "";
  if (v.type === "cmdb") loadInstanceOptions(v.model_code);
}

async function saveVariables() {
  if (!props.pipeline) return;
  for (const v of vars.value) {
    if (!v.name?.trim()) {
      message("存在未填写变量名的参数", { type: "warning" });
      return;
    }
    v.name = v.name.trim();
  }
  saving.value = true;
  try {
    await updatePipeline(props.pipeline.id, { variables: vars.value });
    message("参数已保存", { type: "success" });
    emit("saved", vars.value);
  } finally {
    saving.value = false;
  }
}

// ---------------- 上下文调试 ----------------

const debugValues = ref<Record<string, any>>({});
const debugResult = ref<Record<string, any> | null>(null);
const debugErrors = ref<string[]>([]);
const resolving = ref(false);

function initDebugValues() {
  const values: Record<string, any> = {};
  for (const v of vars.value) {
    values[v.name] = v.default ?? (v.type === "bool" ? false : "");
    if (v.type === "cmdb") loadInstanceOptions(v.model_code);
  }
  debugValues.value = values;
  debugResult.value = null;
  debugErrors.value = [];
}

async function runResolve() {
  if (!props.pipeline) return;
  resolving.value = true;
  debugErrors.value = [];
  debugResult.value = null;
  try {
    const res = await resolvePipelineContext(
      props.pipeline.id,
      debugValues.value
    );
    debugResult.value = res.data;
  } catch (err: any) {
    const data = err?.response?.data?.data;
    debugErrors.value = data?.errors || [err?.message || "解析失败"];
    debugResult.value = data?.context || null;
  } finally {
    resolving.value = false;
  }
}

watch(
  () => props.show,
  show => {
    if (!show) return;
    vars.value = JSON.parse(JSON.stringify(props.pipeline?.variables ?? []));
    ensureModels();
    vars.value.forEach(v => {
      if (v.type === "cmdb") loadInstanceOptions(v.model_code);
    });
    initDebugValues();
  }
);
</script>

<template>
  <n-drawer v-model:show="drawerShow" :width="560">
    <n-drawer-content closable title="流水线参数">
      <n-alert type="info" :bordered="false" class="mb-3">
        节点脚本中通过 <code>${"{VAR_NAME}"}</code> 引用参数；CMDB 实例参数可用
        <code>${"{VAR.字段编码}"}</code> 点取实例属性（如
        <code>${"{K8S_CLUSTER.api_server}"}</code>）。 内置变量：
        <code v-for="b in BUILTIN_VARS" :key="b.name" class="ml-1">
          ${"{" + b.name + "}"}
        </code>
      </n-alert>

      <n-tabs type="line">
        <!-- 参数定义 -->
        <n-tab-pane name="defs" tab="参数定义">
          <n-empty
            v-if="!vars.length"
            description="暂无参数，点击下方按钮添加"
            class="my-8"
          />
          <div v-for="(v, idx) in vars" :key="idx" class="var-card">
            <div class="var-row">
              <n-input
                v-model:value="v.name"
                placeholder="变量名，如 BRANCH"
                class="flex-1"
              />
              <n-input
                v-model:value="v.label"
                placeholder="展示名"
                class="flex-1"
              />
              <n-select
                v-model:value="v.type"
                :options="TYPE_OPTIONS"
                style="width: 120px"
                @update:value="onTypeChange(v)"
              />
            </div>
            <div class="var-row">
              <!-- 默认值：随类型变化 -->
              <n-input
                v-if="v.type === 'string'"
                v-model:value="v.default"
                placeholder="默认值"
                class="flex-1"
              />
              <n-input
                v-else-if="v.type === 'text'"
                v-model:value="v.default"
                type="textarea"
                :autosize="{ minRows: 1, maxRows: 4 }"
                placeholder="默认值"
                class="flex-1"
              />
              <n-input-number
                v-else-if="v.type === 'number'"
                v-model:value="v.default"
                class="flex-1"
              />
              <n-switch
                v-else-if="v.type === 'bool'"
                v-model:value="v.default"
              />
              <n-select
                v-else-if="v.type === 'choice'"
                v-model:value="v.default"
                :options="(v.choices || []).map(c => ({ label: c, value: c }))"
                placeholder="默认值"
                clearable
                class="flex-1"
              />
              <n-input
                v-else-if="v.type === 'secret'"
                v-model:value="v.default"
                type="password"
                show-password-on="click"
                placeholder="默认值（密钥）"
                class="flex-1"
              />
              <n-select
                v-else
                v-model:value="v.default"
                :options="instanceOptions[v.model_code || ''] || []"
                placeholder="默认实例"
                clearable
                filterable
                class="flex-1"
                @focus="loadInstanceOptions(v.model_code)"
              />
              <span class="required-label">必填</span>
              <n-switch v-model:value="v.required" />
              <n-button quaternary type="error" @click="removeVariable(idx)">
                <template #icon>
                  <IconifyIconOnline icon="ri:delete-bin-line" />
                </template>
              </n-button>
            </div>
            <div v-if="v.type === 'choice'" class="var-row">
              <span class="field-label">可选项</span>
              <n-dynamic-tags v-model:value="v.choices" class="flex-1" />
            </div>
            <div v-if="v.type === 'cmdb'" class="var-row">
              <span class="field-label">引用模型</span>
              <n-select
                v-model:value="v.model_code"
                :options="modelOptions"
                placeholder="选择 CMDB 模型"
                filterable
                class="flex-1"
                @update:value="loadInstanceOptions(v.model_code)"
              />
            </div>
            <n-input
              v-model:value="v.description"
              placeholder="参数说明（可选）"
              size="small"
            />
          </div>
          <n-button dashed block class="mt-3" @click="addVariable">
            <template #icon>
              <IconifyIconOnline icon="ri:add-line" />
            </template>
            添加参数
          </n-button>
        </n-tab-pane>

        <!-- 上下文调试 -->
        <n-tab-pane name="debug" tab="上下文调试">
          <n-empty
            v-if="!vars.length"
            description="请先定义参数"
            class="my-8"
          />
          <n-form
            v-else
            label-placement="left"
            label-width="130"
            :show-feedback="false"
          >
            <n-form-item
              v-for="v in vars"
              :key="v.name"
              :label="`${v.label || v.name}${v.required ? ' *' : ''}`"
            >
              <n-select
                v-if="v.type === 'cmdb'"
                v-model:value="debugValues[v.name]"
                :options="instanceOptions[v.model_code || ''] || []"
                placeholder="选择 CMDB 实例"
                clearable
                filterable
                @focus="loadInstanceOptions(v.model_code)"
              />
              <n-select
                v-else-if="v.type === 'choice'"
                v-model:value="debugValues[v.name]"
                :options="(v.choices || []).map(c => ({ label: c, value: c }))"
                clearable
              />
              <n-switch
                v-else-if="v.type === 'bool'"
                v-model:value="debugValues[v.name]"
              />
              <n-input-number
                v-else-if="v.type === 'number'"
                v-model:value="debugValues[v.name]"
              />
              <n-input
                v-else-if="v.type === 'secret'"
                v-model:value="debugValues[v.name]"
                type="password"
                show-password-on="click"
              />
              <n-input v-else v-model:value="debugValues[v.name]" />
            </n-form-item>
          </n-form>
          <n-alert
            v-if="!vars.length"
            type="warning"
            :bordered="false"
            class="mb-3"
          >
            调试前请先在「参数定义」中保存参数（解析以后端保存的定义为准）
          </n-alert>
          <n-button
            type="primary"
            :loading="resolving"
            :disabled="!vars.length"
            @click="runResolve"
          >
            解析执行上下文
          </n-button>
          <n-alert
            v-if="debugErrors.length"
            type="error"
            :bordered="false"
            class="mt-3"
          >
            <div v-for="(e, i) in debugErrors" :key="i">{{ e }}</div>
          </n-alert>
          <template v-if="debugResult">
            <div class="result-title">解析结果（节点可引用的全部变量）</div>
            <pre class="result-json">{{
              JSON.stringify(debugResult, null, 2)
            }}</pre>
          </template>
        </n-tab-pane>
      </n-tabs>

      <template #footer>
        <div class="drawer-footer">
          <n-button type="primary" :loading="saving" @click="saveVariables">
            保存参数定义
          </n-button>
        </div>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.var-card {
  padding: 10px;
  margin-bottom: 10px;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 8px;
}

.var-row {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 8px;
}

.required-label,
.field-label {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.result-title {
  margin: 12px 0 6px;
  font-size: 13px;
  font-weight: 600;
}

.result-json {
  max-height: 45vh;
  padding: 10px;
  overflow: auto;
  font-size: 12px;
  background: var(--el-fill-color-light, #f5f7fa);
  border-radius: 6px;
}

.drawer-footer {
  display: flex;
  justify-content: flex-end;
}
</style>
