<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  NButton,
  NDrawer,
  NDrawerContent,
  NForm,
  NFormItem,
  NFormItemGi,
  NGrid,
  NIcon,
  NInput,
  NInputNumber,
  NSelect,
  NSwitch,
  NTag,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import JsonEditor from "@/components/JsonEditor/index.vue";
import {
  ENGINE_LABELS,
  taskEnvironments,
  taskRepositories,
  taskTemplates,
  type TaskEngine,
  type TaskEngineOptions,
  type TaskEnvironment,
  type TaskOutputDef,
  type TaskRefPolicy,
  type TaskRepository,
  type TaskTemplate,
  type TaskVariableDef
} from "@/api/task";
import { entrypointLabel, entrypointPlaceholder } from "../helpers";
import { loadTaskProjectOptions, taskProjectOptions } from "../options";
import VariableSchemaEditor from "./VariableSchemaEditor.vue";
import OutputSchemaEditor from "./OutputSchemaEditor.vue";

defineOptions({ name: "TaskTemplateDrawer" });

const props = withDefaults(
  defineProps<{
    show: boolean;
    /** null 表示新建 */
    template?: TaskTemplate | null;
    defaultProject?: number | null;
  }>(),
  { template: null, defaultProject: null }
);

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "saved"): void;
}>();

const drawerVisible = computed({
  get: () => props.show,
  set: value => emit("update:show", value)
});

const ENGINE_OPTIONS = computed(() =>
  (Object.keys(ENGINE_LABELS) as TaskEngine[])
    .filter(
      engine => engine !== "internal" || editing.value?.engine === "internal"
    )
    .map(value => ({ label: ENGINE_LABELS[value], value }))
);

const REF_POLICY_OPTIONS: Array<{ label: string; value: TaskRefPolicy }> = [
  { label: "分支", value: "branch" },
  { label: "Tag", value: "tag" },
  { label: "固定 Commit", value: "commit" }
];

const form = reactive({
  project: null as number | null,
  name: "",
  engine: "ansible" as TaskEngine,
  repository: null as number | null,
  ref_policy: "branch" as TaskRefPolicy,
  ref: "main",
  entrypoint: "",
  workdir: "",
  environment: null as number | null,
  variable_schema: [] as TaskVariableDef[],
  output_schema: [] as TaskOutputDef[],
  timeout_seconds: 3600,
  concurrency_key: "",
  enabled: true
});

const options = reactive({
  forks: null as number | null,
  state_key: "",
  state_bucket: "",
  state_endpoint: "",
  state_region: "",
  tfvars: {} as Record<string, any>
});

const repositories = ref<TaskRepository[]>([]);
const environments = ref<TaskEnvironment[]>([]);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const editing = ref<TaskTemplate | null>(null);

const isInternal = computed(() => form.engine === "internal");
const repositoryOptions = computed(() =>
  repositories.value.map(item => ({
    label: `${item.name}（${item.default_branch}）`,
    value: item.id
  }))
);

const environmentOptions = computed(() =>
  environments.value.map(item => ({ label: item.name, value: item.id }))
);

const rules: FormRules = {
  project: {
    required: true,
    type: "number",
    message: "请选择项目",
    trigger: "change"
  },
  name: { required: true, message: "请填写模板名称", trigger: "blur" },
  repository: {
    required: true,
    type: "number",
    message: "请选择任务仓库",
    trigger: "change"
  },
  entrypoint: { required: true, message: "请填写入口路径", trigger: "blur" }
};

const HeaderIcon = useRenderIcon("ri:file-list-3-line");
const BasicIcon = useRenderIcon("ri:profile-line");
const VersionIcon = useRenderIcon("ri:git-branch-line");
const CodeIcon = useRenderIcon("ri:code-box-line");
const VariableIcon = useRenderIcon("ri:list-settings-line");

function resetForm(project: number | null) {
  editing.value = null;
  form.project = project ?? null;
  form.name = "";
  form.engine = "ansible";
  form.repository = null;
  form.ref_policy = "branch";
  form.ref = "main";
  form.entrypoint = "";
  form.workdir = "";
  form.environment = null;
  form.variable_schema = [];
  form.output_schema = [];
  form.timeout_seconds = 3600;
  form.concurrency_key = "";
  form.enabled = true;
  Object.assign(options, {
    forks: null,
    state_key: "",
    state_bucket: "",
    state_endpoint: "",
    state_region: "",
    tfvars: {}
  });
}

function fillForm(template: TaskTemplate) {
  editing.value = template;
  form.project = template.project;
  form.name = template.name;
  form.engine = template.engine;
  form.repository = template.repository;
  form.ref_policy = template.ref_policy;
  form.ref = template.ref;
  form.entrypoint = template.entrypoint;
  form.workdir = template.workdir || "";
  form.environment = template.environment;
  form.variable_schema = template.variable_schema || [];
  form.output_schema = template.output_schema || [];
  form.timeout_seconds = template.timeout_seconds || 3600;
  form.concurrency_key = template.concurrency_key || "";
  form.enabled = template.enabled;

  const opts: TaskEngineOptions = template.engine_options || {};
  Object.assign(options, {
    forks: opts.forks ?? null,
    state_key: opts.state_key || "",
    state_bucket: opts.state_bucket || "",
    state_endpoint: opts.state_endpoint || "",
    state_region: opts.state_region || "",
    tfvars: opts.tfvars || {}
  });
}

async function loadScoped(project: number | null, reset: boolean) {
  if (!project) {
    repositories.value = [];
    environments.value = [];
    return;
  }
  const params = { project, page_size: 500 };
  const [repoRes, envRes] = await Promise.all([
    taskRepositories.list(params).catch(() => null),
    taskEnvironments.list(params).catch(() => null)
  ]);
  repositories.value = repoRes?.data?.list || [];
  environments.value = envRes?.data?.list || [];
  if (reset) {
    form.repository = null;
    form.environment = null;
  }
}

async function load() {
  await loadTaskProjectOptions();
  if (props.template) {
    fillForm(props.template);
  } else {
    resetForm(props.defaultProject);
  }
  if (!isInternal.value) await loadScoped(form.project, false);
}

watch(
  () => props.show,
  value => {
    if (value) load();
  }
);

async function onProjectChange(value: number | null) {
  form.repository = null;
  form.environment = null;
  if (!isInternal.value) await loadScoped(value, false);
}

/** 清空空字符串/空对象/空数字，避免后端存下一堆无意义参数 */
function isEmpty(value: any) {
  if (value === null || value === undefined || value === "") return true;
  if (typeof value === "object" && !Array.isArray(value)) {
    return Object.keys(value).length === 0;
  }
  return false;
}

function buildEngineOptions(): TaskEngineOptions {
  const base: TaskEngineOptions = { ...(editing.value?.engine_options || {}) };
  if (form.engine === "ansible") {
    if (options.forks === null) {
      delete base.forks;
    } else {
      base.forks = options.forks;
    }
    return base;
  }

  const managed = [
    "state_key",
    "state_bucket",
    "state_endpoint",
    "state_region",
    "tfvars"
  ];
  for (const key of managed) delete base[key];

  const put = (key: string, value: any) => {
    if (!isEmpty(value)) base[key] = value;
  };

  put("state_key", options.state_key);
  put("state_bucket", options.state_bucket);
  put("state_endpoint", options.state_endpoint);
  put("state_region", options.state_region);
  put("tfvars", options.tfvars);
  return base;
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  saving.value = true;
  try {
    const payload: Partial<TaskTemplate> = isInternal.value
      ? {
          project: form.project!,
          name: form.name.trim(),
          engine: form.engine,
          enabled: form.enabled
        }
      : {
          project: form.project!,
          name: form.name.trim(),
          engine: form.engine,
          repository: form.repository!,
          ref_policy: form.ref_policy,
          ref: form.ref.trim() || "main",
          entrypoint: form.entrypoint.trim(),
          workdir: form.workdir.trim(),
          environment: form.environment,
          variable_schema: form.variable_schema,
          output_schema: form.output_schema,
          engine_options: buildEngineOptions(),
          timeout_seconds: form.timeout_seconds || 3600,
          concurrency_key: form.concurrency_key.trim(),
          enabled: form.enabled
        };
    if (editing.value) {
      await taskTemplates.update(editing.value.id, payload);
    } else {
      await taskTemplates.create(payload);
    }
    message("已保存", { type: "success" });
    drawerVisible.value = false;
    emit("saved");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <n-drawer
    v-model:show="drawerVisible"
    :width="'min(1080px, 96vw)'"
    placement="right"
  >
    <n-drawer-content
      closable
      body-content-style="padding: 20px 24px 24px; background: var(--bg-page);"
    >
      <template #header>
        <div class="drawer-head">
          <span class="drawer-head__icon">
            <n-icon :component="HeaderIcon" :size="18" />
          </span>
          <div class="drawer-head__text">
            <div class="drawer-head__title">
              {{ editing ? "编辑任务模板" : "新建任务模板" }}
            </div>
            <div class="drawer-head__meta">
              {{ editing ? editing.name : "选择所属项目、执行引擎和任务配置" }}
            </div>
          </div>
          <n-tag
            v-if="editing"
            size="small"
            round
            :bordered="false"
            :type="form.enabled ? 'success' : 'default'"
          >
            {{ form.enabled ? "已启用" : "已停用" }}
          </n-tag>
        </div>
      </template>

      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="medium"
        label-placement="top"
        class="template-form"
      >
        <section class="form-card">
          <header class="form-card__head">
            <span class="form-card__icon">
              <n-icon :component="BasicIcon" :size="16" />
            </span>
            <div class="form-card__heading">
              <h3>基本信息</h3>
              <p>模板归属、执行引擎与任务来源</p>
            </div>
            <div class="form-card__extra">
              <span class="form-card__extra-label">启用</span>
              <n-switch v-model:value="form.enabled" size="small" />
            </div>
          </header>

          <n-grid :cols="12" :x-gap="16" :y-gap="2">
            <n-form-item-gi :span="6" label="所属项目" path="project">
              <n-select
                v-model:value="form.project"
                placeholder="选择项目"
                :options="taskProjectOptions"
                @update:value="onProjectChange"
              />
            </n-form-item-gi>
            <n-form-item-gi :span="6" label="模板名称" path="name">
              <n-input
                v-model:value="form.name"
                placeholder="如 生产环境发布"
              />
            </n-form-item-gi>
            <n-form-item-gi :span="6" label="执行引擎" path="engine">
              <n-select
                v-model:value="form.engine"
                :options="ENGINE_OPTIONS"
                :disabled="editing?.engine === 'internal'"
              />
            </n-form-item-gi>
            <n-form-item-gi
              v-if="!isInternal"
              :span="6"
              label="任务仓库"
              path="repository"
            >
              <n-select
                v-model:value="form.repository"
                placeholder="选择仓库"
                :options="repositoryOptions"
              />
            </n-form-item-gi>
            <n-form-item-gi
              v-if="!isInternal"
              :span="form.engine === 'ansible' ? 6 : 9"
              :label="entrypointLabel(form.engine)"
              path="entrypoint"
            >
              <n-input
                v-model:value="form.entrypoint"
                class="mono-input"
                :placeholder="entrypointPlaceholder(form.engine)"
              />
            </n-form-item-gi>
            <n-form-item-gi v-if="!isInternal" :span="3" label="超时（秒）">
              <n-input-number
                v-model:value="form.timeout_seconds"
                :min="30"
                :step="60"
                style="width: 100%"
              />
            </n-form-item-gi>
            <n-form-item-gi
              v-if="form.engine === 'ansible'"
              :span="3"
              label="并发数"
            >
              <n-input-number
                v-model:value="options.forks"
                :min="1"
                clearable
                placeholder="默认"
                style="width: 100%"
              />
            </n-form-item-gi>
          </n-grid>
          <div v-if="isInternal" class="form-hint">
            内部任务共用此模板，执行时或创建定时任务时选择模块、操作并填写参数。停用后将暂停所有内部任务的新增执行。
            <div
              v-for="item in editing?.internal_actions"
              :key="item.module + item.action"
            >
              {{ item.module }} / {{ item.label }} ·
              {{ item.fields.map(field => field.label).join("、") }}
            </div>
          </div>
        </section>

        <section v-if="form.engine === 'terraform'" class="form-card">
          <header class="form-card__head">
            <span class="form-card__icon">
              <n-icon :component="VersionIcon" :size="16" />
            </span>
            <div class="form-card__heading">
              <h3>版本与运行</h3>
              <p>代码版本、执行目录与环境变量集</p>
            </div>
          </header>

          <n-grid :cols="12" :x-gap="16" :y-gap="2">
            <n-form-item-gi :span="4" label="版本策略">
              <n-select
                v-model:value="form.ref_policy"
                :options="REF_POLICY_OPTIONS"
              />
            </n-form-item-gi>
            <n-form-item-gi :span="8" label="分支 / Tag / Commit">
              <n-input
                v-model:value="form.ref"
                class="mono-input"
                placeholder="如 main / v1.2.0"
              />
            </n-form-item-gi>
            <n-form-item-gi :span="6" label="仓库内工作目录">
              <n-input
                v-model:value="form.workdir"
                class="mono-input"
                placeholder="留空为仓库根目录"
              />
            </n-form-item-gi>
            <n-form-item-gi :span="6" label="环境变量集">
              <n-select
                v-model:value="form.environment"
                clearable
                placeholder="可选"
                :options="environmentOptions"
              />
            </n-form-item-gi>
          </n-grid>
        </section>

        <section v-if="form.engine === 'terraform'" class="form-card">
          <header class="form-card__head">
            <span class="form-card__icon">
              <n-icon :component="CodeIcon" :size="16" />
            </span>
            <div class="form-card__heading">
              <h3>Terraform 参数</h3>
              <p>State 存储默认由平台从 MinIO 配置注入</p>
            </div>
          </header>

          <n-grid :cols="12" :x-gap="16" :y-gap="2">
            <n-form-item-gi :span="6" label="State Key">
              <n-input
                v-model:value="options.state_key"
                class="mono-input"
                placeholder="留空自动生成"
              />
            </n-form-item-gi>
            <n-form-item-gi :span="6" label="State Bucket">
              <n-input
                v-model:value="options.state_bucket"
                class="mono-input"
                placeholder="默认 free-ops-tfstate"
              />
            </n-form-item-gi>
            <n-form-item-gi :span="6" label="S3 Endpoint">
              <n-input
                v-model:value="options.state_endpoint"
                class="mono-input"
                placeholder="默认 http://127.0.0.1:9100"
              />
            </n-form-item-gi>
            <n-form-item-gi :span="6" label="Region">
              <n-input
                v-model:value="options.state_region"
                class="mono-input"
                placeholder="默认 us-east-1"
              />
            </n-form-item-gi>
          </n-grid>

          <n-form-item label="tfvars" :show-feedback="false">
            <JsonEditor v-model="options.tfvars" height="150px" />
          </n-form-item>

          <div class="form-hint">
            代码需声明空的 <code>backend "s3" {}</code>；state 凭证由平台从
            MinIO 配置注入，无需在模板中填写。
          </div>
        </section>

        <section v-if="!isInternal" class="form-card">
          <header class="form-card__head">
            <span class="form-card__icon">
              <n-icon :component="VariableIcon" :size="16" />
            </span>
            <div class="form-card__heading">
              <h3>运行时变量</h3>
              <p>执行任务时按表单填写，留空则使用默认值</p>
            </div>
            <div class="form-card__extra">
              <n-tag size="small" round :bordered="false" type="info">
                {{ form.variable_schema.length }} 个
              </n-tag>
            </div>
          </header>

          <VariableSchemaEditor v-model="form.variable_schema" />
        </section>

        <section v-if="!isInternal" class="form-card">
          <header class="form-card__head">
            <span class="form-card__icon">
              <n-icon :component="CodeIcon" :size="16" />
            </span>
            <div class="form-card__heading">
              <h3>结构化输出（供任务流下游引用）</h3>
              <p>
                Ansible 写入环境变量 TASK_OUTPUT_FILE 指向的 JSON 文件；Terraform 自动读取 output
              </p>
            </div>
          </header>
          <OutputSchemaEditor v-model="form.output_schema" />
        </section>

        <section v-if="!isInternal" class="form-card">
          <n-form-item label="并发键（可选，支持 Jinja 变量模板）">
            <n-input
              v-model:value="form.concurrency_key"
              placeholder="留空按模板+环境串行，如 tfstate:{{ env }}/{{ hostname }}"
            />
          </n-form-item>
          <div class="form-hint">
            相同并发键的任务串行执行。任务流并行分支若复用同一模板，可在此或流程节点上配置按资源区分的并发键。
          </div>
        </section>
      </n-form>

      <template #footer>
        <div class="drawer-footer">
          <span class="drawer-footer__hint">
            保存后入口与参数变更仅对新的执行生效。
          </span>
          <n-button @click="drawerVisible = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save">
            保存模板
          </n-button>
        </div>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.drawer-head {
  display: flex;
  gap: 12px;
  align-items: center;
  width: 100%;
}

.drawer-head__icon {
  display: grid;
  flex: 0 0 32px;
  place-items: center;
  width: 32px;
  height: 32px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 9px;
}

.drawer-head__text {
  min-width: 0;
}

.drawer-head__title {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--text-primary);
}

.drawer-head__meta {
  margin-top: 1px;
  overflow: hidden;
  font-size: 12px;
  color: var(--text-secondary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.template-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.template-form :deep(.n-form-item-label) {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

.form-card {
  padding: 16px 18px 8px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 12px;
  box-shadow: 0 1px 2px rgb(15 23 42 / 3%);
}

.form-card__head {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  margin-bottom: 14px;
}

.form-card__icon {
  display: grid;
  flex: 0 0 28px;
  place-items: center;
  width: 28px;
  height: 28px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 8px;
}

.form-card__heading {
  min-width: 0;
  padding-top: 1px;
}

.form-card__heading h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text-primary);
}

.form-card__heading p {
  margin: 1px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.form-card__extra {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-left: auto;
  padding-top: 4px;
}

.form-card__extra-label {
  font-size: 12px;
  color: var(--text-secondary);
}

.mono-input :deep(input),
.mono-input :deep(textarea) {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}

.form-hint {
  display: flex;
  gap: 6px;
  align-items: baseline;
  padding: 8px 10px;
  margin: 2px 0 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
  background: var(--db-bg-inset);
  border-radius: 8px;
}

.form-hint code {
  padding: 1px 4px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 4px;
}

.drawer-footer {
  display: flex;
  gap: 10px;
  align-items: center;
  width: 100%;
}

.drawer-footer__hint {
  margin-right: auto;
  overflow: hidden;
  font-size: 12px;
  color: var(--text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
