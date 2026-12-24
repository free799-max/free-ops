<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import {
  runTaskFlow,
  retryTaskFlowRun,
  getTaskFlowVersions,
  type TaskFlow,
  type TaskFlowRunDetail,
  type TaskFlowVersion,
  type TaskVariableDef
} from "@/api/task";
import { message } from "@/utils/message";
import SecretPicker from "@/components/SecretPicker/index.vue";
import dayjs from "dayjs";

defineOptions({ name: "RunFlowDialog" });

const props = withDefaults(
  defineProps<{
    show: boolean;
    flow?: TaskFlow | null;
    retrySource?: TaskFlowRunDetail | null;
  }>(),
  { flow: null, retrySource: null }
);

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "created", run: TaskFlowRunDetail): void;
}>();

const visible = computed({
  get: () => props.show,
  set: value => emit("update:show", value)
});

const versions = ref<TaskFlowVersion[]>([]);
const versionId = ref<number | null>(null);
const submitting = ref(false);
const loadingVersions = ref(false);
const inputs = reactive<Record<string, any>>({});

const selectedVersion = computed(
  () => versions.value.find(item => item.id === versionId.value) || null
);
const schema = computed<TaskVariableDef[]>(() =>
  (selectedVersion.value?.input_schema || []).filter(item => item?.name)
);
const versionOptions = computed(() =>
  versions.value.map(item => ({
    label: `v${item.version} · ${dayjs(item.published_at).format("MM-DD HH:mm")}${props.retrySource?.flow_version === item.id && props.retrySource ? "（原实例版本）" : ""}`,
    value: item.id
  }))
);
const heading = computed(() => {
  const name = props.retrySource?.flow_name || props.flow?.name || "任务流";
  return `${props.retrySource ? "重跑 / 调整参数" : "执行任务流"} · ${name}`;
});

function isBlank(value: any) {
  return value === null || value === undefined || value === "";
}

function resetInputs() {
  for (const key of Object.keys(inputs)) delete inputs[key];
  for (const item of schema.value) {
    if (item.type === "bool") {
      inputs[item.name] =
        item.default === true ? "true" : item.default === false ? "false" : null;
    } else {
      inputs[item.name] = item.default ?? null;
    }
  }
  const sourceInputs = props.retrySource?.inputs;
  if (sourceInputs) {
    for (const [key, value] of Object.entries(sourceInputs)) {
      if (!(key in inputs)) continue;
      if (typeof value === "string" && value.includes("***")) continue;
      const def = schema.value.find(item => item.name === key);
      inputs[key] =
        def?.type === "bool" ? String(Boolean(value)) : value;
    }
  }
}

watch(
  () => versionId.value,
  () => {
    if (props.show) resetInputs();
  }
);

watch(
  () => props.show,
  async value => {
    if (!value) return;
    const flowId = props.retrySource?.flow || props.flow?.id;
    versions.value = [];
    if (!flowId) return;
    loadingVersions.value = true;
    try {
      const res = await getTaskFlowVersions(flowId);
      versions.value = res.data || [];
      versionId.value =
        props.retrySource?.flow_version ||
        props.flow?.published_version ||
        versions.value[0]?.id ||
        null;
      if (!versionId.value) {
        message("任务流尚未发布，请先发布后再执行", { type: "warning" });
      }
      resetInputs();
    } catch (e: any) {
      message(e?.message || "加载版本失败", { type: "error" });
    } finally {
      loadingVersions.value = false;
    }
  }
);

async function submit() {
  for (const item of schema.value) {
    if (item.required && isBlank(inputs[item.name])) {
      message(`请填写变量 ${item.label || item.name}`, { type: "warning" });
      return;
    }
  }
  const payload: Record<string, any> = {};
  const typeMap = new Map(schema.value.map(item => [item.name, item.type]));
  for (const [key, value] of Object.entries(inputs)) {
    if (isBlank(value)) continue;
    payload[key] = typeMap.get(key) === "bool" ? value === true || value === "true" : value;
  }

  submitting.value = true;
  try {
    const res = props.retrySource
      ? await retryTaskFlowRun(props.retrySource.id, { inputs: payload })
      : await runTaskFlow((props.flow as TaskFlow).id, {
          inputs: payload,
          version_id: versionId.value || undefined
        });
    message(props.retrySource ? "已创建重跑实例" : "任务流已触发", {
      type: "success"
    });
    visible.value = false;
    if (res.data) emit("created", res.data);
  } catch (e: any) {
    message(e?.message || "触发失败", { type: "error" });
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <n-modal
    v-model:show="visible"
    preset="card"
    style="width: 680px; max-width: 94vw"
    :title="heading"
    :mask-closable="false"
  >
    <div class="run-flow-body">
      <div class="run-flow-field">
        <label>执行版本</label>
        <n-select
          :value="versionId"
          :options="versionOptions"
          :loading="loadingVersions"
          :disabled="!!retrySource"
          placeholder="选择已发布版本"
          @update:value="v => (versionId = v as number)"
        />
      </div>
      <div v-if="!retrySource && flow?.overlap_policy !== 'parallel'" class="run-flow-hint">
        当前流程实例重叠策略：{{
          { parallel: "允许并行", skip: "跳过", queue: "排队", cancel_previous: "取消上一次" }[flow?.overlap_policy || "parallel"]
        }}
      </div>

      <div v-if="!schema.length" class="run-flow-empty">
        该流程未声明输入参数，可直接执行。
      </div>

      <div v-else class="run-flow-vars">
        <div v-for="item in schema" :key="item.name" class="run-flow-var">
          <div class="run-flow-var__label">
            {{ item.label || item.name }}
            <span v-if="item.required" class="required">*</span>
            <span class="var-name">{{ item.name }}</span>
          </div>
          <div class="run-flow-var__control">
            <n-select
              v-if="item.type === 'choice'"
              :value="inputs[item.name]"
              size="small"
              clearable
              :options="(item.choices || []).map(c => ({ label: c, value: c }))"
              @update:value="v => (inputs[item.name] = v)"
            />
            <n-select
              v-else-if="item.type === 'bool'"
              :value="inputs[item.name]"
              size="small"
              clearable
              placeholder="未设置"
              :options="[
                { label: 'true', value: 'true' },
                { label: 'false', value: 'false' }
              ]"
              @update:value="v => (inputs[item.name] = v)"
            />
            <n-input-number
              v-else-if="item.type === 'number'"
              :value="inputs[item.name]"
              size="small"
              style="width: 100%"
              @update:value="v => (inputs[item.name] = v)"
            />
            <n-input
              v-else-if="item.type === 'text'"
              type="textarea"
              :rows="3"
              size="small"
              :value="inputs[item.name]"
              @update:value="v => (inputs[item.name] = v)"
            />
            <div v-else-if="item.type === 'secret'" class="secret-row">
              <n-input
                size="small"
                :value="inputs[item.name]"
                placeholder="secret://<ID>"
                @update:value="v => (inputs[item.name] = v)"
              />
              <SecretPicker
                @select="(id: number) => (inputs[item.name] = `secret://${id}`)"
              />
            </div>
            <n-input
              v-else
              size="small"
              :value="inputs[item.name]"
              @update:value="v => (inputs[item.name] = v)"
            />
            <div v-if="item.description" class="var-desc">
              {{ item.description }}
            </div>
          </div>
        </div>
      </div>
    </div>

    <template #footer>
      <div class="run-flow-footer">
        <n-button size="small" @click="visible = false">取消</n-button>
        <n-button
          type="primary"
          size="small"
          :loading="submitting"
          :disabled="!selectedVersion"
          @click="submit"
        >
          开始执行
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.run-flow-body {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.run-flow-field label {
  display: block;
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
}

.run-flow-hint,
.run-flow-empty,
.var-desc {
  font-size: 12px;
  color: var(--text-secondary);
}

.run-flow-vars {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.run-flow-var {
  display: grid;
  grid-template-columns: 150px minmax(0, 1fr);
  gap: 12px;
  align-items: start;
}

.run-flow-var__label {
  padding-top: 5px;
  font-size: 12px;
}

.var-name {
  display: block;
  font-size: 11px;
  color: var(--text-secondary);
}

.required {
  margin-left: 3px;
  color: #d03050;
}

.secret-row {
  display: flex;
  gap: 8px;
}

.run-flow-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
