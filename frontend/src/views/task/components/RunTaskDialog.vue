<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  NButton,
  NIcon,
  NInput,
  NInputNumber,
  NModal,
  NSelect,
  NSwitch,
  NTag
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import SecretPicker from "@/components/SecretPicker/index.vue";
import {
  ENGINE_LABELS,
  runTaskTemplate,
  type TaskEngine,
  type TaskHostTarget,
  type TaskRun,
  type TaskRunMode,
  type TaskRunPrefill,
  type TaskTemplate,
  type TaskVariableDef
} from "@/api/task";
import { useRouter } from "vue-router";
import InternalTaskInputs from "./InternalTaskInputs.vue";
import CmdbHostSelect from "./CmdbHostSelect.vue";

defineOptions({ name: "TaskRunDialog" });

const props = withDefaults(
  defineProps<{
    show: boolean;
    template?: TaskTemplate | null;
    initial?: TaskRunPrefill | null;
  }>(),
  { template: null, initial: null }
);

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "created", run: TaskRun): void;
}>();

const visible = computed({
  get: () => props.show,
  set: value => emit("update:show", value)
});

const router = useRouter();
const internalForm = ref<InstanceType<typeof InternalTaskInputs>>();
const params = ref<Record<string, any>>({});
const mode = ref<TaskRunMode>("apply");
const targetHosts = ref<TaskHostTarget[]>([]);
const inputs = reactive<Record<string, any>>({});
const debug = ref(false);
const submitting = ref(false);

const schema = computed<TaskVariableDef[]>(() =>
  (props.template?.variable_schema || []).filter(item => item?.name)
);

const BOOL_OPTIONS = [
  { label: "true", value: "true" },
  { label: "false", value: "false" }
];

const TargetIcon = useRenderIcon("ri:server-line");
const VariableIcon = useRenderIcon("ri:list-settings-line");
const ApplyIcon = useRenderIcon("ri:play-circle-line");
const PlanIcon = useRenderIcon("ri:shield-check-line");
const DebugIcon = useRenderIcon("ri:bug-line");

const heading = computed(() => {
  if (!props.template) return "执行任务";
  const action = props.initial ? "重新执行任务" : "执行任务";
  return `${action} · ${props.template.name}`;
});

const isInternal = computed(() => props.template?.engine === "internal");
const isAnsible = computed(() => props.template?.engine === "ansible");

const modeOptions = computed(() => [
  {
    value: "apply" as TaskRunMode,
    label: "真实执行",
    description: isAnsible.value
      ? "运行 playbook，会改动目标"
      : "plan + apply，会变更资源",
    icon: ApplyIcon
  },
  {
    value: "plan" as TaskRunMode,
    label: "预检 / 计划",
    description: isAnsible.value ? "仅预演，不改动" : "只出计划，不 apply",
    icon: PlanIcon
  }
]);

function reset() {
  const initial = props.initial;
  params.value = { ...initial?.inputs };
  mode.value = isInternal.value ? "apply" : initial?.mode || "apply";
  debug.value = !!initial?.debug;
  targetHosts.value = (initial?.targetHosts || []).map(item => ({ ...item }));
  for (const key of Object.keys(inputs)) delete inputs[key];
  for (const item of schema.value) {
    if (item.type === "secret") {
      inputs[item.name] = item.default ? String(item.default) : "";
    } else if (item.type === "bool") {
      inputs[item.name] =
        item.default === true
          ? "true"
          : item.default === false
            ? "false"
            : null;
    } else if (item.default !== null && item.default !== undefined) {
      inputs[item.name] = item.default;
    }

    const value = initial?.inputs?.[item.name];
    if (value === undefined || value === null) continue;
    if (item.type === "bool") {
      inputs[item.name] =
        value === true || value === "true"
          ? "true"
          : value === false || value === "false"
            ? "false"
            : null;
    } else {
      inputs[item.name] = value;
    }
  }
}

watch(
  () => props.show,
  value => {
    if (value) reset();
  }
);

function choiceOptions(item: TaskVariableDef) {
  return (item.choices || []).map(choice => ({ label: choice, value: choice }));
}

function isBlank(value: any) {
  return value === "" || value === null || value === undefined;
}

function validate() {
  if (isAnsible.value && !targetHosts.value.length) {
    message("请选择目标主机", { type: "warning" });
    return false;
  }
  for (const item of schema.value) {
    if (item.required && isBlank(inputs[item.name])) {
      message(`请填写变量 ${item.label || item.name}`, { type: "warning" });
      return false;
    }
  }
  return true;
}

function extraInitialInputs() {
  const names = new Set(schema.value.map(item => item.name));
  const extra: Record<string, any> = {};
  for (const [key, value] of Object.entries(props.initial?.inputs || {})) {
    if (!names.has(key) && !isBlank(value)) extra[key] = value;
  }
  return extra;
}

async function submit() {
  if (!props.template) return;
  if (isInternal.value) {
    if (!internalForm.value?.validate()) return;
    if (internalForm.value.inventory) {
      visible.value = false;
      router.push({
        path: "/cmdb/sync/discovery",
        query: { source: params.value.source_id, import: "1" }
      });
      return;
    }
  }
  if (!validate()) return;
  const typeMap = new Map(schema.value.map(item => [item.name, item.type]));
  const payload: Record<string, any> = extraInitialInputs();
  for (const [key, value] of Object.entries(inputs)) {
    if (isBlank(value)) continue;
    payload[key] = typeMap.get(key) === "bool" ? value === "true" : value;
  }
  submitting.value = true;
  try {
    const res = await runTaskTemplate(props.template.id, {
      mode: mode.value,
      inputs: isInternal.value ? params.value : payload,
      ref: props.initial?.ref || undefined,
      debug: debug.value,
      target_hosts: isAnsible.value
        ? targetHosts.value.map(item => ({ ...item }))
        : []
    });
    message(
      mode.value === "plan" ? "预检已入队" : "任务已入队，等待 Worker 领取",
      { type: "success" }
    );
    visible.value = false;
    if (res.data) emit("created", res.data);
  } catch (e: any) {
    message(e?.message || "触发失败", { type: "error" });
  } finally {
    submitting.value = false;
  }
}

function pickSecret(name: string, id: number) {
  inputs[name] = `secret://${id}`;
}
</script>

<template>
  <n-modal
    v-model:show="visible"
    preset="card"
    content-scrollable
    style="width: 720px; max-width: 94vw; max-height: 88vh"
    header-style="padding: 13px 20px;"
    content-style="padding: 14px 20px 18px; background: var(--bg-page);"
    footer-style="padding: 9px 20px 10px;"
  >
    <template #header>
      <div class="run-heading">{{ heading }}</div>
    </template>

    <template v-if="template">
      <div class="run-meta">
        <div class="run-meta__item">
          <span class="run-meta__label">引擎</span>
          <span class="run-meta__value">
            {{ ENGINE_LABELS[template.engine as TaskEngine] }}
          </span>
        </div>
        <div v-if="isInternal" class="run-meta__item">
          <span class="run-meta__label">项目</span>
          <span class="run-meta__value">{{ template.project_name }}</span>
        </div>
        <div v-else class="run-meta__item">
          <span class="run-meta__label">任务仓库</span>
          <span class="run-meta__value">{{ template.repository_name }}</span>
        </div>
        <div v-if="!isInternal" class="run-meta__item">
          <span class="run-meta__label">模板版本</span>
          <span class="run-meta__value mono">{{
            initial?.ref || template.ref
          }}</span>
        </div>
        <div v-if="template.environment_name" class="run-meta__item">
          <span class="run-meta__label">环境</span>
          <span class="run-meta__value">{{ template.environment_name }}</span>
        </div>
        <div v-if="!isInternal" class="run-meta__item">
          <span class="run-meta__label">超时</span>
          <span class="run-meta__value">{{ template.timeout_seconds }} 秒</span>
        </div>
      </div>

      <section v-if="isInternal" class="run-card">
        <InternalTaskInputs
          ref="internalForm"
          v-model="params"
          :actions="template.internal_actions"
        />
      </section>
      <template v-else>
        <div class="run-title">执行模式</div>
        <div class="mode-cards" role="radiogroup" aria-label="执行模式">
          <label
            v-for="opt in modeOptions"
            :key="opt.value"
            class="mode-card"
            :class="{ 'mode-card--active': mode === opt.value }"
          >
            <input
              v-model="mode"
              class="mode-card__input"
              type="radio"
              name="task-run-mode"
              :value="opt.value"
            />
            <span class="mode-card__icon">
              <n-icon :component="opt.icon" :size="16" />
            </span>
            <span class="mode-card__body">
              <span class="mode-card__title">{{ opt.label }}</span>
              <span class="mode-card__desc">{{ opt.description }}</span>
            </span>
          </label>
        </div>

        <div class="debug-row">
          <span class="debug-icon">
            <n-icon :component="DebugIcon" :size="16" />
          </span>
          <div class="debug-text">
            <span class="debug-title">调试模式</span>
            <span class="debug-desc"
              >输出更详细日志：Ansible 增加 -vvv，Terraform 开启
              TF_LOG=DEBUG</span
            >
          </div>
          <n-switch v-model:value="debug" size="small" />
        </div>

        <section v-if="isAnsible" class="run-card">
          <header class="run-card__head">
            <span class="run-card__icon">
              <n-icon :component="TargetIcon" :size="16" />
            </span>
            <div class="run-card__heading">
              <h3>执行目标</h3>
            </div>
          </header>

          <div class="field">
            <label class="field__label">
              目标主机<span class="required">*</span>
            </label>
            <CmdbHostSelect v-model:value="targetHosts" size="small" />
          </div>
        </section>

        <section class="run-card">
          <header class="run-card__head">
            <span class="run-card__icon">
              <n-icon :component="VariableIcon" :size="16" />
            </span>
            <div class="run-card__heading">
              <h3>运行时变量</h3>
            </div>
            <div v-if="schema.length" class="run-card__extra">
              <n-tag size="small" round :bordered="false" type="info">
                {{ schema.length }} 项
              </n-tag>
            </div>
          </header>

          <div v-if="schema.length" class="var-list">
            <div v-for="item in schema" :key="item.name" class="var-row">
              <div class="var-label">
                {{ item.label || item.name }}
                <span v-if="item.required" class="required">*</span>
              </div>
              <div class="var-control">
                <n-select
                  v-if="item.type === 'choice'"
                  v-model:value="inputs[item.name]"
                  size="small"
                  clearable
                  :options="choiceOptions(item)"
                />
                <n-select
                  v-else-if="item.type === 'bool'"
                  v-model:value="inputs[item.name]"
                  size="small"
                  clearable
                  placeholder="未设置"
                  :options="BOOL_OPTIONS"
                />
                <n-input-number
                  v-else-if="item.type === 'number'"
                  v-model:value="inputs[item.name]"
                  size="small"
                  clearable
                  style="width: 100%"
                />
                <n-input
                  v-else-if="item.type === 'text'"
                  v-model:value="inputs[item.name]"
                  type="textarea"
                  :rows="3"
                  size="small"
                />
                <div v-else-if="item.type === 'secret'" class="secret-row">
                  <n-input
                    v-model:value="inputs[item.name]"
                    size="small"
                    placeholder="secret://<id>"
                  />
                  <SecretPicker
                    @select="(id: number) => pickSecret(item.name, id)"
                  />
                </div>
                <n-input
                  v-else
                  v-model:value="inputs[item.name]"
                  size="small"
                  :placeholder="item.default ? String(item.default) : ''"
                />
                <div v-if="item.description" class="var-desc">
                  {{ item.description }}
                </div>
              </div>
            </div>
          </div>

          <div v-else class="run-empty">
            <n-icon :component="VariableIcon" :size="16" />
            无运行时变量
          </div>
        </section>
      </template>
    </template>

    <template #footer>
      <div class="run-footer">
        <n-button size="small" @click="visible = false">取消</n-button>
        <n-button
          type="primary"
          size="small"
          :loading="submitting"
          :disabled="!template"
          @click="submit"
        >
          {{
            internalForm?.inventory
              ? "上传清单"
              : mode === "plan"
                ? "预检"
                : "执行"
          }}
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.run-heading {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text-primary);
}

.run-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 24px;
  padding: 10px 14px;
  margin-bottom: 16px;
  font-size: 12px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
}

.run-meta__item {
  display: flex;
  gap: 6px;
  align-items: baseline;
}

.run-meta__label {
  color: var(--text-muted);
}

.run-meta__value {
  font-weight: 500;
  color: var(--text-primary);
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.run-title {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.mode-cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}

.mode-card {
  position: relative;
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 14px;
  cursor: pointer;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease,
    background 0.15s ease;
}

.mode-card:hover {
  border-color: #c7d2fe;
}

.mode-card--active {
  background: var(--primary-light);
  border-color: var(--primary);
}

.mode-card:focus-within {
  box-shadow: 0 0 0 3px var(--primary-light);
}

.mode-card__input {
  position: absolute;
  width: 1px;
  height: 1px;
  pointer-events: none;
  opacity: 0;
}

.mode-card__icon {
  display: grid;
  flex: 0 0 26px;
  place-items: center;
  width: 26px;
  height: 26px;
  color: var(--text-secondary);
  background: var(--db-bg-inset);
  border-radius: 7px;
  transition:
    color 0.15s ease,
    background 0.15s ease;
}

.mode-card--active .mode-card__icon {
  color: var(--primary);
  background: var(--bg-card);
}

.mode-card__body {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.mode-card__title {
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text-primary);
}

.mode-card__desc {
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.mode-card--active .mode-card__desc {
  color: var(--text-primary);
}

.debug-row {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 10px 14px;
  margin-bottom: 16px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
}

.debug-icon {
  display: grid;
  flex: 0 0 26px;
  place-items: center;
  width: 26px;
  height: 26px;
  color: var(--text-secondary);
  background: var(--db-bg-inset);
  border-radius: 7px;
}

.debug-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}

.debug-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--text-primary);
}

.debug-desc {
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.debug-row :deep(.n-switch) {
  margin-left: auto;
}

.run-card {
  padding: 14px 16px;
  margin-bottom: 16px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 12px;
  box-shadow: 0 1px 2px rgb(15 23 42 / 3%);
}

.run-card:last-child {
  margin-bottom: 0;
}

.run-card__head {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;
}

.run-card__icon {
  display: grid;
  flex: 0 0 28px;
  place-items: center;
  width: 28px;
  height: 28px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 8px;
}

.run-card__heading {
  min-width: 0;
}

.run-card__heading h3 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text-primary);
}

.run-card__extra {
  margin-left: auto;
}

.field {
  min-width: 0;
}

.field__label {
  display: block;
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

.required {
  margin-left: 2px;
  color: #d03050;
}

.var-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.var-row {
  display: grid;
  grid-template-columns: 122px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}

.var-label {
  padding-top: 5px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.5;
  color: var(--text-secondary);
}

.var-control {
  min-width: 0;
}

.var-desc {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-muted);
}

.secret-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.secret-row :deep(.n-input) {
  flex: 1;
}

.run-empty {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 12px 14px;
  font-size: 12px;
  color: var(--text-secondary);
  background: var(--db-bg-inset);
  border-radius: 8px;
}

.run-footer {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: flex-end;
}
</style>
