<script setup lang="ts">
import { computed, h, ref, watch } from "vue";
import { message } from "@/utils/message";
import { copyText } from "@/utils/copy";
import SecretPicker from "@/components/SecretPicker/index.vue";
import ShellEditor from "@/components/ShellEditor/index.vue";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  createModelHook,
  updateModelHook,
  type AssetModel,
  type ModelHook,
  type ModelHookActionType,
  type ModelHookCondition,
  type ModelHookConditionOp,
  type ModelHookEvent,
  type ModelHookSource
} from "@/api/cmdb";
import { taskTemplates, type TaskTemplate } from "@/api/task";
import {
  CONDITION_OP_OPTIONS,
  HOOK_EVENT_OPTIONS,
  HOOK_SOURCE_OPTIONS,
  HTTP_METHOD_OPTIONS
} from "@/views/cmdb/hookMeta";

defineOptions({ name: "CmdbModelHookEditModal" });

const props = defineProps<{
  show: boolean;
  model: AssetModel | null;
  hook: ModelHook | null;
}>();

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "saved"): void;
}>();

const visible = computed({
  get: () => props.show,
  set: value => emit("update:show", value)
});

interface HeaderRow {
  key: string;
  value: string;
}

interface InputRow {
  key: string;
  label?: string;
  description?: string;
  required?: boolean;
  value: any;
  fromSchema?: boolean;
}

interface FormState {
  name: string;
  action_type: ModelHookActionType;
  events: ModelHookEvent[];
  sources: ModelHookSource[];
  watch_fields: string[];
  conditions: Array<{
    field: string | null;
    op: ModelHookConditionOp;
    value: any;
  }>;
  is_active: boolean;
  order: number;
  method: string;
  url: string;
  headerRows: HeaderRow[];
  body_type: "json" | "raw";
  body: string;
  expected_status: Array<number | string>;
  timeout_seconds: number | null;
  verify_ssl: boolean;
  template: number | null;
  mode: "apply" | "plan";
  inputRows: InputRow[];
}

function defaultForm(): FormState {
  return {
    name: "",
    action_type: "http",
    events: ["create"],
    sources: ["manual"],
    watch_fields: [],
    conditions: [],
    is_active: true,
    order: 0,
    method: "POST",
    url: "",
    headerRows: [],
    body_type: "json",
    body: "",
    expected_status: [],
    timeout_seconds: 30,
    verify_ssl: true,
    template: null,
    mode: "apply",
    inputRows: []
  };
}

const HTTP_BODY_PLACEHOLDER =
  '{\n  "event": "{{ event }}",\n  "ip": "{{ data.ip }}",\n  "changes": {{ changes | quote }}\n}';
const RAW_BODY_PLACEHOLDER = "原始请求文本，支持 {{ data.xxx }} 模板变量";
const QUOTE_VAR_TEXT = "{{ data | quote }}";
const SAMPLE_DATA_VAR = "{{ data.字段编码 }}";
const SAMPLE_BEFORE_VAR = "{{ before.字段编码 }}";
const SECRET_REF_PREFIX = "secret://";
const CHANGES_QUOTE_VAR = "{{ changes | quote }}";
const fieldVarScope = ref<"data" | "before">("data");
const varPanelOpen = ref(false);

const ACTION_TYPE_OPTIONS: Array<{
  value: ModelHookActionType;
  label: string;
  desc: string;
  icon: string;
  theme: string;
}> = [
  {
    value: "http",
    label: "请求接口",
    desc: "发送 HTTP / Webhook 请求到外部服务",
    icon: "ri:send-plane-line",
    theme: "http"
  },
  {
    value: "task",
    label: "执行任务",
    desc: "触发任务平台的 Ansible / Terraform 作业",
    icon: "ri:terminal-box-line",
    theme: "task"
  }
];

const BUILTIN_VARS = [
  {
    label: "event（事件）",
    code: "event",
    token: "{{ event }}",
    tip: "触发事件（create / update / delete）"
  },
  {
    label: "instance_id",
    code: "instance_id",
    token: "{{ instance_id }}",
    tip: "资产实例 ID"
  },
  {
    label: "display_name",
    code: "display_name",
    token: "{{ display_name }}",
    tip: "实例展示名称"
  },
  {
    label: "operator",
    code: "operator",
    token: "{{ operator }}",
    tip: "操作人用户名（同步时可能为空）"
  },
  {
    label: "model_code",
    code: "model_code",
    token: "{{ model_code }}",
    tip: "模型编码"
  },
  {
    label: "data（对象转 JSON）",
    code: "data | quote",
    token: "{{ data | quote }}",
    tip: "当前全部字段转 JSON 字符串"
  },
  {
    label: "before（对象转 JSON）",
    code: "before | quote",
    token: "{{ before | quote }}",
    tip: "变更前字段转 JSON（更新 / 删除）"
  },
  {
    label: "changes（对象转 JSON）",
    code: "changes | quote",
    token: "{{ changes | quote }}",
    tip: "字段变更明细转 JSON 字符串"
  }
];

const form = ref<FormState>(defaultForm());
const saving = ref(false);

const templates = ref<TaskTemplate[]>([]);
const templatesLoading = ref(false);

const TEMPLATE_MENU_PROPS = {
  class: "hook-template-menu",
  style: "width: 460px; max-width: calc(100vw - 32px);"
};

const BODY_VAR_MENU_PROPS = () => ({
  style: "max-height: 320px; overflow-y: auto"
});

const templateOptions = computed(() => {
  const groups = new Map<
    string,
    Array<{
      label: string;
      value: number;
      engine: string;
      projectName: string;
      enabled: boolean;
      disabled: boolean;
    }>
  >();
  for (const t of templates.value) {
    if (t.engine === "internal") continue;
    const projectName = t.project_name || "未分组";
    if (!groups.has(projectName)) groups.set(projectName, []);
    groups.get(projectName)!.push({
      label: t.name,
      value: t.id,
      engine: t.engine,
      projectName,
      enabled: t.enabled,
      disabled: !t.enabled
    });
  }
  return Array.from(groups.entries()).map(([projectName, children]) => ({
    type: "group",
    label: projectName,
    key: `project-${projectName}`,
    children
  }));
});

const activeFields = computed(() =>
  (props.model?.fields || []).filter(
    f => f.is_active && f.field_type !== "password"
  )
);

const fieldOptions = computed(() =>
  activeFields.value.map(f => ({
    label: `${f.name}（${f.code}）`,
    value: f.code
  }))
);

const condOpOptions = computed(() =>
  CONDITION_OP_OPTIONS.map(opt =>
    opt.value === "in" ? { ...opt, label: "属于" } : opt
  )
);

const bodyVarOptions = computed(() => [
  {
    type: "group",
    label: "内置变量",
    key: "g_builtin",
    children: BUILTIN_VARS.map(v => ({ label: v.label, key: v.token }))
  },
  {
    type: "group",
    label: "模型字段（data）",
    key: "g_fields",
    children: activeFields.value.map(f => ({
      label: `${f.name}（${f.code}）`,
      key: `{{ data.${f.code} }}`
    }))
  }
]);

function fieldByCode(code: string | null) {
  return activeFields.value.find(f => f.code === code) || null;
}

function filterTemplateOption(pattern: string, option: any) {
  const kw = pattern.trim().toLowerCase();
  if (!kw) return true;
  return [option.label, option.projectName, option.engine]
    .map(v => String(v ?? "").toLowerCase())
    .some(text => text.includes(kw));
}

function renderTemplateLabel(option: any) {
  if (option.type === "group") return String(option.label ?? "");
  const engine = String(option.engine || "");
  const tagText =
    engine === "ansible"
      ? "Ansible"
      : engine === "terraform"
        ? "Terraform"
        : engine;
  const badges: any[] = [];
  if (!option.enabled) {
    badges.push(
      h(
        "span",
        {
          style:
            "font-size: 11px; line-height: 18px; padding: 0 6px; border-radius: 4px; color: #6b7280; background: #f3f4f6; white-space: nowrap;"
        },
        "已停用"
      )
    );
  }
  if (tagText) {
    const badgeColor =
      engine === "ansible"
        ? "color: #15803d; background: #dcfce7;"
        : "color: #6d28d9; background: #ede9fe;";
    badges.push(
      h(
        "span",
        {
          style: `font-size: 11px; line-height: 18px; padding: 0 6px; border-radius: 4px; font-weight: 500; white-space: nowrap; ${badgeColor}`
        },
        tagText
      )
    );
  }
  return h(
    "div",
    {
      style:
        "display: flex; align-items: center; justify-content: space-between; gap: 10px; width: 100%; min-width: 0;"
    },
    [
      h(
        "span",
        {
          title: String(option.label ?? ""),
          style:
            "flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;"
        },
        String(option.label ?? "")
      ),
      h(
        "span",
        {
          style:
            "display: inline-flex; align-items: center; gap: 6px; flex-shrink: 0;"
        },
        badges
      )
    ]
  );
}

async function loadTemplates() {
  templatesLoading.value = true;
  try {
    const res = await taskTemplates.list({ page_size: 500 });
    templates.value = res.data.list || [];
  } catch (e: any) {
    message(e?.message || "加载任务模板失败", { type: "error" });
  } finally {
    templatesLoading.value = false;
  }
}

function schemaDefaultValue(item: TaskTemplate["variable_schema"][number]) {
  if (item.type === "bool") {
    return item.default === true
      ? "true"
      : item.default === false
        ? "false"
        : "";
  }
  return item.default !== undefined && item.default !== null
    ? String(item.default)
    : "";
}

/** 按所选模板的 variable_schema 补齐参数行，保留已填写值与自定义额外行 */
function applySchemaInputs(tpl: TaskTemplate | null) {
  if (!tpl) return;
  const schema = (tpl.variable_schema || []).filter(s => s && s.name);
  const existing = new Map(form.value.inputRows.map(r => [r.key, r]));
  const rows: InputRow[] = schema.map(item => {
    const old = existing.get(item.name);
    return {
      key: item.name,
      label: item.label || item.name,
      description: item.description,
      required: item.required,
      value: old ? old.value : schemaDefaultValue(item),
      fromSchema: true
    };
  });
  const schemaNames = new Set(schema.map(s => s.name));
  for (const r of form.value.inputRows) {
    if (!schemaNames.has(r.key)) rows.push(r);
  }
  form.value.inputRows = rows;
}

function onTemplateChange(id: number | null) {
  form.value.template = id;
  applySchemaInputs(templates.value.find(t => t.id === id) || null);
}

watch(
  () => props.show,
  show => {
    if (!show) return;
    const h = props.hook;
    const base = defaultForm();
    if (h) {
      const cfg = h.action_config || {};
      base.name = h.name;
      base.action_type = h.action_type;
      base.events = [...(h.events || [])];
      base.sources = [...(h.sources || [])];
      base.watch_fields = [...(h.watch_fields || [])];
      base.conditions = (h.conditions || []).map(c => ({
        field: c.field,
        op: c.op,
        value: c.value ?? ""
      }));
      base.is_active = h.is_active;
      base.order = h.order || 0;
      base.method = cfg.method || "POST";
      base.url = cfg.url || "";
      base.headerRows = Object.entries(cfg.headers || {}).map(
        ([key, value]) => ({
          key,
          value: String(value ?? "")
        })
      );
      base.body_type = cfg.body_type || "json";
      base.body = cfg.body || "";
      base.expected_status = [...(cfg.expected_status || [])];
      base.timeout_seconds = h.timeout_seconds || 30;
      base.verify_ssl = cfg.verify_ssl !== false;
      base.template = h.template;
      base.mode = cfg.mode || "apply";
      base.inputRows = Object.entries(cfg.inputs || {}).map(([key, value]) => ({
        key,
        label: key,
        value
      }));
    }
    form.value = base;
    loadTemplates().then(() => {
      if (props.hook?.action_type === "task" && props.hook.template) {
        applySchemaInputs(
          templates.value.find(t => t.id === props.hook?.template) || null
        );
      }
    });
  }
);

function addCondition() {
  form.value.conditions.push({
    field: activeFields.value[0]?.code || null,
    op: "eq",
    value: ""
  });
}

async function copyVar(text: string) {
  const ok = await copyText(text);
  if (ok) {
    message(`已复制 ${text}`, { type: "success" });
  } else {
    message(`复制失败，请手动复制：${text}`, { type: "warning" });
  }
}

function onSelectBodyVar(key: string | number) {
  copyVar(String(key));
}

function onPickHeaderSecret(row: HeaderRow, id: number) {
  row.value = (row.value || "") + `secret://${id}`;
}

function onPickInputSecret(row: InputRow, id: number) {
  row.value = String(row.value ?? "") + `secret://${id}`;
}

async function save() {
  if (!props.model) return;
  const f = form.value;
  if (!f.name.trim()) {
    message("请填写触发器名称", { type: "warning" });
    return;
  }
  if (!f.events.length) {
    message("请至少选择一个触发事件", { type: "warning" });
    return;
  }
  if (!f.sources.length) {
    message("请至少选择一个触发来源", { type: "warning" });
    return;
  }

  const conditions: ModelHookCondition[] = [];
  for (const c of f.conditions) {
    if (!c.field) {
      message("触发条件存在未选择字段的行", { type: "warning" });
      return;
    }
    if (
      c.op !== "empty" &&
      c.op !== "not_empty" &&
      (c.value === "" || c.value === undefined || c.value === null)
    ) {
      message("请填写触发条件的比较值", { type: "warning" });
      return;
    }
    conditions.push(
      c.op === "empty" || c.op === "not_empty"
        ? { field: c.field, op: c.op }
        : { field: c.field, op: c.op, value: c.value }
    );
  }

  let payload: Partial<ModelHook>;
  if (f.action_type === "http") {
    if (!f.url.trim()) {
      message("请填写请求 URL", { type: "warning" });
      return;
    }
    const headers: Record<string, string> = {};
    for (const r of f.headerRows) {
      if (r.key.trim()) headers[r.key.trim()] = r.value;
    }
    const expected = f.expected_status
      .map(v => Number(v))
      .filter(v => Number.isInteger(v) && v >= 100 && v <= 599);
    payload = {
      model: props.model.id,
      name: f.name.trim(),
      action_type: "http",
      events: f.events,
      sources: f.sources,
      watch_fields: f.watch_fields,
      conditions,
      timeout_seconds: f.timeout_seconds || 30,
      is_active: f.is_active,
      order: f.order || 0,
      template: null,
      action_config: {
        method: f.method,
        url: f.url.trim(),
        headers,
        body_type: f.body_type,
        body: f.body,
        expected_status: expected,
        verify_ssl: f.verify_ssl
      }
    };
  } else {
    if (!f.template) {
      message("请选择任务模板", { type: "warning" });
      return;
    }
    const inputs: Record<string, any> = {};
    for (const r of f.inputRows) {
      if (r.key.trim() && r.value !== "") inputs[r.key.trim()] = r.value;
    }
    payload = {
      model: props.model.id,
      name: f.name.trim(),
      action_type: "task",
      events: f.events,
      sources: f.sources,
      watch_fields: f.watch_fields,
      conditions,
      timeout_seconds: f.timeout_seconds || 30,
      is_active: f.is_active,
      order: f.order || 0,
      template: f.template,
      action_config: {
        mode: f.mode,
        inputs
      }
    };
  }

  saving.value = true;
  try {
    if (props.hook) {
      await updateModelHook(props.hook.id, payload);
    } else {
      await createModelHook(payload);
    }
    message("已保存", { type: "success" });
    emit("update:show", false);
    emit("saved");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <n-modal
    v-model:show="visible"
    preset="card"
    class="hook-edit-modal"
    :style="{
      width: 'min(920px, calc(100vw - 32px))',
      maxHeight: 'calc(100dvh - 32px)'
    }"
    :bordered="false"
    :mask-closable="!saving"
    :closable="!saving"
    :close-on-esc="!saving"
    :content-style="{
      minHeight: '0',
      display: 'flex',
      flexDirection: 'column',
      padding: '0'
    }"
    :segmented="{ footer: true }"
  >
    <template #header>
      <div class="modal-title">
        <span>{{ hook ? "编辑触发器" : "新建触发器" }}</span>
        <span v-if="model?.name" class="title-context">
          {{ model.name
          }}<template v-if="hook?.name"> · {{ hook.name }}</template>
        </span>
      </div>
    </template>

    <div class="modal-body">
      <n-form
        size="small"
        label-placement="top"
        require-mark-placement="right-hanging"
        :show-feedback="false"
        class="hook-form"
      >
        <!-- 基础信息 -->
        <section class="form-section">
          <div class="section-head">
            <div class="section-heading">
              <span class="section-title">基础信息</span>
              <span class="section-desc">触发器名称、执行顺序与启用状态</span>
            </div>
            <div class="section-extra">
              <span class="extra-status" :class="{ off: !form.is_active }">
                {{ form.is_active ? "已启用" : "已停用" }}
              </span>
              <n-switch v-model:value="form.is_active" size="small" />
            </div>
          </div>

          <div class="name-order-row">
            <n-form-item
              label="名称"
              label-placement="left"
              :label-width="54"
              required
              class="name-item"
            >
              <n-input
                v-model:value="form.name"
                placeholder="如：主机上线后通知监控"
                maxlength="64"
              />
            </n-form-item>
            <n-form-item
              label-placement="left"
              :label-width="68"
              class="order-item"
            >
              <template #label>
                <span class="label-with-tip">
                  排序
                  <n-tooltip trigger="hover" :delay="200">
                    <template #trigger>
                      <IconifyIconOnline
                        icon="ri:question-line"
                        class="tip-icon"
                      />
                    </template>
                    同一事件命中多条触发器时，按排序值从小到大依次派发
                  </n-tooltip>
                </span>
              </template>
              <div class="order-line">
                <n-input-number
                  v-model:value="form.order"
                  :min="0"
                  :precision="0"
                  placeholder="0"
                  class="order-input"
                />
                <span class="inline-hint">数值越小越先执行</span>
              </div>
            </n-form-item>
          </div>
        </section>

        <!-- 触发规则 -->
        <section class="form-section">
          <div class="section-head">
            <div class="section-heading">
              <span class="section-title">触发规则</span>
              <span class="section-desc">满足事件、来源与条件时自动触发</span>
            </div>
          </div>

          <div class="event-source-row">
            <n-form-item
              label="触发事件"
              label-placement="left"
              :label-width="84"
              required
              class="inline-form-item"
            >
              <div class="check-line">
                <n-checkbox-group v-model:value="form.events">
                  <n-space :size="18">
                    <n-checkbox
                      v-for="opt in HOOK_EVENT_OPTIONS"
                      :key="opt.value"
                      :value="opt.value"
                      :label="opt.label"
                    />
                  </n-space>
                </n-checkbox-group>
              </div>
            </n-form-item>

            <n-form-item
              label="触发来源"
              label-placement="left"
              :label-width="84"
              required
              class="inline-form-item"
            >
              <div class="check-line">
                <n-checkbox-group v-model:value="form.sources">
                  <n-space :size="18">
                    <n-checkbox
                      v-for="opt in HOOK_SOURCE_OPTIONS"
                      :key="opt.value"
                      :value="opt.value"
                      :label="opt.label"
                    />
                  </n-space>
                </n-checkbox-group>
              </div>
            </n-form-item>
          </div>

          <n-form-item v-if="form.events.includes('update')" label="监听字段">
            <n-select
              v-model:value="form.watch_fields"
              multiple
              clearable
              filterable
              :max-tag-count="'responsive'"
              :options="fieldOptions"
              placeholder="默认全部字段变更触发；选择后仅指定字段变化时触发"
            />
          </n-form-item>

          <div class="field-block">
            <div class="field-head">
              <div class="field-title">
                触发条件
                <span class="title-hint">
                  {{
                    form.conditions.length
                      ? "多条条件为「且」关系，按变更后的字段值判断"
                      : "未设置条件时，命中事件与来源即触发"
                  }}
                </span>
              </div>
            </div>
            <div class="row-stack">
              <div
                v-for="(cond, idx) in form.conditions"
                :key="idx"
                class="cond-grid"
              >
                <span class="cond-join">{{ idx === 0 ? "当" : "且" }}</span>
                <n-select
                  v-model:value="cond.field"
                  size="small"
                  filterable
                  :options="fieldOptions"
                  placeholder="选择字段"
                />
                <n-select
                  v-model:value="cond.op"
                  size="small"
                  :options="condOpOptions"
                />
                <div class="cond-value">
                  <template
                    v-if="cond.op !== 'empty' && cond.op !== 'not_empty'"
                  >
                    <n-select
                      v-if="fieldByCode(cond.field)?.field_type === 'bool'"
                      v-model:value="cond.value"
                      size="small"
                      :options="[
                        { label: '是 (true)', value: true },
                        { label: '否 (false)', value: false }
                      ]"
                    />
                    <n-select
                      v-else-if="
                        fieldByCode(cond.field)?.field_type === 'enum' &&
                        fieldByCode(cond.field)?.options?.length
                      "
                      v-model:value="cond.value"
                      size="small"
                      :options="fieldByCode(cond.field)!.options!"
                    />
                    <n-input
                      v-else
                      v-model:value="cond.value"
                      size="small"
                      :placeholder="
                        cond.op === 'in' ? '多个值用英文逗号分隔' : '比较值'
                      "
                      spellcheck="false"
                    />
                  </template>
                  <n-input
                    v-else
                    size="small"
                    disabled
                    placeholder="无需比较值"
                  />
                </div>
                <div class="cell-center">
                  <n-button
                    quaternary
                    circle
                    size="small"
                    type="error"
                    title="删除条件"
                    @click="form.conditions.splice(idx, 1)"
                  >
                    <IconifyIconOnline
                      icon="ri:delete-bin-line"
                      class="del-icon"
                    />
                  </n-button>
                </div>
              </div>
              <n-button dashed block size="small" @click="addCondition">
                <template #icon>
                  <IconifyIconOnline icon="ri:add-line" />
                </template>
                添加条件
              </n-button>
            </div>
          </div>
        </section>

        <!-- 动作类型 -->
        <section class="form-section">
          <div class="section-head">
            <div class="section-heading">
              <span class="section-title">动作类型</span>
              <span class="section-desc">命中触发规则后执行的动作方式</span>
            </div>
          </div>
          <div class="action-picker">
            <button
              v-for="opt in ACTION_TYPE_OPTIONS"
              :key="opt.value"
              type="button"
              class="action-card"
              :class="{ active: form.action_type === opt.value }"
              @click="form.action_type = opt.value"
            >
              <span class="action-icon" :class="opt.theme">
                <IconifyIconOnline :icon="opt.icon" />
              </span>
              <span class="action-text">
                <span class="action-name">{{ opt.label }}</span>
                <span class="action-desc">{{ opt.desc }}</span>
              </span>
              <IconifyIconOnline
                v-if="form.action_type === opt.value"
                icon="ri:checkbox-circle-fill"
                class="action-check"
              />
            </button>
          </div>
        </section>

        <!-- HTTP 动作配置 -->
        <section v-if="form.action_type === 'http'" class="form-section">
          <div class="section-head">
            <div class="section-heading">
              <span class="section-title">接口请求配置</span>
              <span class="section-desc">
                通过 HTTP 回调外部接口，地址、请求头与请求体均支持模板变量
              </span>
            </div>
          </div>

          <n-form-item
            label="请求地址"
            label-placement="left"
            :label-width="84"
            required
            class="inline-label-item"
          >
            <n-input-group size="small">
              <n-select
                v-model:value="form.method"
                :options="HTTP_METHOD_OPTIONS"
                class="method-select"
              />
              <n-input
                v-model:value="form.url"
                placeholder="https://example.com/api/hook"
                spellcheck="false"
              />
            </n-input-group>
          </n-form-item>

          <div class="field-block">
            <div class="field-head">
              <div class="field-title">
                请求头
                <span class="title-hint">
                  支持模板变量；点击「选择凭证」可引用密钥库，避免明文密钥
                </span>
              </div>
            </div>
            <div class="row-stack">
              <template v-if="form.headerRows.length">
                <div class="header-grid grid-head">
                  <span>Header 名</span>
                  <span>Header 值</span>
                  <span class="head-center">密钥引用</span>
                  <span />
                </div>
                <div
                  v-for="(row, idx) in form.headerRows"
                  :key="idx"
                  class="header-grid"
                >
                  <n-input
                    v-model:value="row.key"
                    size="small"
                    placeholder="如 Authorization"
                    spellcheck="false"
                  />
                  <n-input
                    v-model:value="row.value"
                    size="small"
                    placeholder="支持 {{ data.xxx }} 或 secret://ID"
                    spellcheck="false"
                  />
                  <div class="secret-cell">
                    <SecretPicker @select="id => onPickHeaderSecret(row, id)" />
                  </div>
                  <div class="cell-center">
                    <n-button
                      quaternary
                      circle
                      size="small"
                      type="error"
                      title="删除请求头"
                      @click="form.headerRows.splice(idx, 1)"
                    >
                      <IconifyIconOnline
                        icon="ri:delete-bin-line"
                        class="del-icon"
                      />
                    </n-button>
                  </div>
                </div>
              </template>
              <n-button
                dashed
                block
                size="small"
                @click="form.headerRows.push({ key: '', value: '' })"
              >
                <template #icon>
                  <IconifyIconOnline icon="ri:add-line" />
                </template>
                添加请求头
              </n-button>
            </div>
          </div>

          <div class="field-block">
            <div class="field-head">
              <div class="field-title">
                请求体
                <span class="title-hint">
                  支持 Jinja2 变量，对象转 JSON 用 {{ QUOTE_VAR_TEXT }}
                </span>
              </div>
              <div class="body-tools">
                <n-dropdown
                  trigger="click"
                  placement="bottom-end"
                  :options="bodyVarOptions"
                  :menu-props="BODY_VAR_MENU_PROPS"
                  @select="onSelectBodyVar"
                >
                  <n-button size="small" secondary>
                    <IconifyIconOnline
                      icon="ri:braces-line"
                      class="btn-left-icon"
                    />
                    复制变量
                    <IconifyIconOnline
                      icon="ri:arrow-down-s-line"
                      class="btn-right-icon"
                    />
                  </n-button>
                </n-dropdown>
                <n-radio-group v-model:value="form.body_type" size="small">
                  <n-radio-button value="json">JSON</n-radio-button>
                  <n-radio-button value="raw">原始文本</n-radio-button>
                </n-radio-group>
              </div>
            </div>
            <ShellEditor
              v-model="form.body"
              :lang="form.body_type === 'json' ? 'json' : 'shell'"
              :label="form.body_type === 'json' ? 'JSON BODY' : 'RAW BODY'"
              height="190px"
              :placeholder="
                form.body_type === 'json'
                  ? '填写 JSON 请求体，支持 {{ data.xxx }} 模板变量'
                  : RAW_BODY_PLACEHOLDER
              "
              :example="form.body_type === 'json' ? HTTP_BODY_PLACEHOLDER : ''"
            />
          </div>

          <div class="http-advanced">
            <n-form-item
              label="预期状态码"
              label-placement="left"
              :label-width="84"
            >
              <n-select
                v-model:value="form.expected_status"
                multiple
                filterable
                tag
                :max-tag-count="3"
                :options="[
                  { label: '200', value: 200 },
                  { label: '201', value: 201 },
                  { label: '202', value: 202 },
                  { label: '204', value: 204 }
                ]"
                placeholder="默认所有 2xx"
              />
            </n-form-item>
            <n-form-item
              label="超时时间"
              label-placement="left"
              :label-width="72"
            >
              <n-input-number
                v-model:value="form.timeout_seconds"
                :min="5"
                :max="300"
                :show-button="false"
                style="width: 100%"
              >
                <template #suffix>秒</template>
              </n-input-number>
            </n-form-item>
            <n-form-item
              label-placement="left"
              :label-width="118"
              class="ssl-item"
            >
              <template #label>
                <span class="label-with-tip">
                  SSL 证书校验
                  <n-tooltip trigger="hover" :delay="200">
                    <template #trigger>
                      <IconifyIconOnline
                        icon="ri:question-line"
                        class="tip-icon"
                      />
                    </template>
                    内网自签名证书接口可关闭校验；关闭后不验证服务端证书合法性
                  </n-tooltip>
                </span>
              </template>
              <div class="switch-line">
                <n-switch v-model:value="form.verify_ssl" size="small" />
                <span class="inline-hint">
                  {{ form.verify_ssl ? "校验证书" : "跳过校验" }}
                </span>
              </div>
            </n-form-item>
          </div>
        </section>

        <!-- 任务动作配置 -->
        <section v-else class="form-section">
          <div class="section-head">
            <div class="section-heading">
              <span class="section-title">任务执行配置</span>
              <span class="section-desc">
                触发器命中后向任务平台提交作业，任务参数支持模板变量（Ansible
                默认本机执行）
              </span>
            </div>
          </div>

          <div class="fields-grid">
            <n-form-item
              label="任务模板"
              label-placement="left"
              :label-width="84"
              required
            >
              <n-select
                :value="form.template"
                filterable
                clearable
                :loading="templatesLoading"
                :options="templateOptions"
                :filter="filterTemplateOption"
                :render-label="renderTemplateLabel"
                :consistent-menu-width="false"
                :menu-props="TEMPLATE_MENU_PROPS"
                placeholder="选择 Ansible / Terraform 模板"
                @update:value="onTemplateChange"
              />
            </n-form-item>

            <n-form-item label-placement="left" :label-width="96">
              <template #label>
                <span class="label-with-tip">
                  执行模式
                  <n-tooltip trigger="hover" :delay="200">
                    <template #trigger>
                      <IconifyIconOnline
                        icon="ri:question-line"
                        class="tip-icon"
                      />
                    </template>
                    apply 真实下发执行作业；plan
                    仅生成执行计划预览，不实际变更资源
                  </n-tooltip>
                </span>
              </template>
              <div class="mode-line">
                <n-radio-group v-model:value="form.mode" size="small">
                  <n-radio-button value="apply"
                    >真实执行（apply）</n-radio-button
                  >
                  <n-radio-button value="plan">预检计划（plan）</n-radio-button>
                </n-radio-group>
              </div>
            </n-form-item>
          </div>

          <div class="field-block">
            <div class="field-head">
              <div class="field-title">
                任务参数
                <span class="title-hint">
                  留空走模板默认值；敏感值可点「选择凭证」引用密钥
                </span>
              </div>
            </div>
            <div class="row-stack">
              <template v-if="form.inputRows.length">
                <div class="input-grid grid-head">
                  <span>变量名</span>
                  <span>变量值（支持模板变量）</span>
                  <span class="head-center">密钥引用</span>
                  <span />
                </div>
                <div
                  v-for="(row, idx) in form.inputRows"
                  :key="idx"
                  class="input-grid"
                >
                  <n-input
                    v-model:value="row.key"
                    size="small"
                    placeholder="变量名"
                    :disabled="!!row.fromSchema"
                    spellcheck="false"
                  >
                    <template v-if="row.required" #suffix>
                      <span class="req-inline" title="模板必填参数">必填</span>
                    </template>
                  </n-input>
                  <n-input
                    v-model:value="row.value"
                    size="small"
                    :placeholder="
                      row.description ||
                      (row.required
                        ? '必填，支持 {{ data.xxx }}'
                        : '默认值或 {{ data.xxx }}')
                    "
                    spellcheck="false"
                  />
                  <div class="secret-cell">
                    <SecretPicker @select="id => onPickInputSecret(row, id)" />
                  </div>
                  <div class="cell-center">
                    <n-button
                      v-if="!row.fromSchema"
                      quaternary
                      circle
                      size="small"
                      type="error"
                      title="删除参数"
                      @click="form.inputRows.splice(idx, 1)"
                    >
                      <IconifyIconOnline
                        icon="ri:delete-bin-line"
                        class="del-icon"
                      />
                    </n-button>
                  </div>
                </div>
              </template>
              <n-button
                dashed
                block
                size="small"
                @click="form.inputRows.push({ key: '', value: '' })"
              >
                <template #icon>
                  <IconifyIconOnline icon="ri:add-line" />
                </template>
                添加参数
              </n-button>
            </div>
          </div>
        </section>

        <!-- 变量速查 -->
        <section class="form-section var-section">
          <div class="var-box" :class="{ expanded: varPanelOpen }">
            <button
              type="button"
              class="var-box-header"
              :aria-expanded="varPanelOpen"
              @click="varPanelOpen = !varPanelOpen"
            >
              <span class="var-icon-badge">
                <IconifyIconOnline icon="ri:braces-line" />
              </span>
              <span class="var-box-title">模板变量与字段速查</span>
              <span class="var-box-hint">点击任意变量或字段即可复制</span>
              <IconifyIconOnline
                icon="ri:arrow-down-s-line"
                class="var-chevron"
              />
            </button>
            <div class="var-box-collapse">
              <div class="var-box-inner">
                <div class="var-panel">
                  <div class="var-tips">
                    <div class="var-tip-row">
                      <span class="tip-key">
                        <IconifyIconOnline icon="ri:code-s-slash-line" />
                        字段取值
                      </span>
                      <div class="tip-val">
                        <span class="tip-label">当前值</span>
                        <code
                          class="inline-code"
                          title="点击复制当前值表达式"
                          @click="copyVar(SAMPLE_DATA_VAR)"
                          >{{ SAMPLE_DATA_VAR }}</code
                        >
                        <span class="tip-dot">·</span>
                        <span class="tip-label">变更前</span>
                        <code
                          class="inline-code"
                          title="点击复制变更前值表达式（更新 / 删除事件可用）"
                          @click="copyVar(SAMPLE_BEFORE_VAR)"
                          >{{ SAMPLE_BEFORE_VAR }}</code
                        >
                      </div>
                    </div>
                    <div class="var-tip-row">
                      <span class="tip-key">
                        <IconifyIconOnline icon="ri:braces-line" />
                        JSON 格式
                      </span>
                      <div class="tip-val">
                        <span class="tip-label">对象 / 数组转 JSON 用</span>
                        <code
                          class="inline-code"
                          title="点击复制（整个当前数据对象）"
                          @click="copyVar(QUOTE_VAR_TEXT)"
                          >{{ QUOTE_VAR_TEXT }}</code
                        >
                        <span class="tip-label">或</span>
                        <code
                          class="inline-code"
                          title="点击复制（变更明细对象）"
                          @click="copyVar(CHANGES_QUOTE_VAR)"
                          >{{ CHANGES_QUOTE_VAR }}</code
                        >
                        <span class="tip-muted"
                          >（拼入 JSON 无需再加引号）</span
                        >
                      </div>
                    </div>
                    <div class="var-tip-row">
                      <span class="tip-key">
                        <IconifyIconOnline icon="ri:lock-2-line" />
                        密钥引用
                      </span>
                      <div class="tip-val">
                        <code
                          class="inline-code format"
                          title="密钥引用格式：secret://密钥ID（点击复制 secret:// 前缀）"
                          @click="copyVar(SECRET_REF_PREFIX)"
                          >secret://密钥ID</code
                        >
                        <span class="tip-muted"
                          >引用密钥库敏感值；点「选择凭证」可自动填入</span
                        >
                      </div>
                    </div>
                  </div>

                  <div class="var-block">
                    <div class="var-block-head">
                      <span class="var-block-title">内置变量</span>
                      <span class="var-block-sub">复制完整表达式</span>
                    </div>
                    <div class="var-grid">
                      <div
                        v-for="v in BUILTIN_VARS"
                        :key="v.token"
                        class="var-card"
                        :title="`点击复制完整表达式：${v.token}`"
                        @click="copyVar(v.token)"
                      >
                        <code class="var-code">{{ v.code }}</code>
                        <span class="var-desc">{{ v.tip }}</span>
                        <IconifyIconOnline
                          icon="ri:file-copy-line"
                          class="var-copy-icon"
                        />
                      </div>
                    </div>
                  </div>

                  <div class="var-block">
                    <div class="var-block-head">
                      <span class="var-block-title">模型字段</span>
                      <div class="field-scope-switch">
                        <span class="var-block-sub">点击复制</span>
                        <n-radio-group
                          v-model:value="fieldVarScope"
                          size="tiny"
                        >
                          <n-radio-button value="data">当前值</n-radio-button>
                          <n-radio-button value="before"
                            >变更前值</n-radio-button
                          >
                        </n-radio-group>
                      </div>
                    </div>
                    <div class="field-chips scroll-chips">
                      <button
                        v-for="f in activeFields"
                        :key="f.code"
                        type="button"
                        class="field-chip"
                        :title="`点击复制：{{ ${fieldVarScope}.${f.code} }}`"
                        @click="
                          copyVar(
                            fieldVarScope === 'data'
                              ? `{{ data.${f.code} }}`
                              : `{{ before.${f.code} }}`
                          )
                        "
                      >
                        <span class="field-chip-name">{{ f.name }}</span>
                        <code class="field-chip-code">{{ f.code }}</code>
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>
      </n-form>
    </div>

    <template #footer>
      <div class="modal-footer">
        <n-button :disabled="saving" @click="visible = false">取消</n-button>
        <n-button type="primary" :loading="saving" @click="save">保存</n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
:global(.hook-edit-modal .n-card-header) {
  padding: 18px 24px 14px;
}

:global(.hook-edit-modal .n-card__footer) {
  padding: 14px 24px;
}

.modal-title {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
  font-size: 17px;
  font-weight: 600;
  color: var(--text-primary, #111827);
}

.title-context {
  min-width: 0;
  padding-left: 10px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 400;
  color: var(--text-secondary, #6b7280);
  white-space: nowrap;
  border-left: 1px solid var(--db-border, #e5e7eb);
}

.modal-body {
  min-height: 0;
  padding: 4px 24px 20px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.form-section + .form-section {
  margin-top: 10px;
}

.section-head {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 14px;
}

.section-heading {
  display: flex;
  gap: 12px;
  align-items: baseline;
  min-width: 0;
}

.section-title {
  flex-shrink: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary, #111827);
}

.section-desc {
  font-size: 12px;
  color: var(--text-muted, #9ca3af);
}

.section-extra {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
}

.extra-status {
  font-size: 12px;
  color: var(--primary, #4f46e5);
}

.extra-status.off {
  color: var(--text-muted, #9ca3af);
}

.hook-form :deep(.n-form-item) {
  margin-bottom: 12px;
}

.hook-form :deep(.n-form-item-label) {
  padding-bottom: 4px;
  font-size: 14px;
  font-weight: 500;
  color: var(--db-text-body, #374151);
}

.fields-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 20px;
  align-items: center;
}

.fields-grid :deep(.n-form-item-label),
.inline-label-item :deep(.n-form-item-label),
.http-advanced :deep(.n-form-item-label) {
  padding-right: 10px;
  padding-bottom: 0;
  white-space: nowrap;
}

.label-with-tip {
  display: inline-flex;
  gap: 4px;
  align-items: center;
}

.tip-icon {
  font-size: 14px;
  color: var(--text-muted, #9ca3af);
  cursor: help;
}

.order-line,
.mode-line,
.switch-line {
  display: flex;
  gap: 8px;
  align-items: center;
  height: 28px;
}

.hook-form :deep(.n-radio-button) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.hook-form :deep(.n-radio-button .n-radio__label) {
  line-height: 20px;
}

.name-order-row {
  display: flex;
  gap: 16px;
  align-items: flex-start;
}

.name-order-row :deep(.n-form-item-label) {
  padding-right: 10px;
  padding-bottom: 0;
  white-space: nowrap;
}

.name-item {
  flex: 1;
  min-width: 0;
}

.order-item {
  flex-shrink: 0;
}

.order-input {
  flex-shrink: 0;
  width: 120px;
}

.inline-hint {
  font-size: 12px;
  color: var(--text-muted, #9ca3af);
  white-space: nowrap;
}

.field-block {
  margin-bottom: 14px;
}

.field-head {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.field-title {
  display: flex;
  gap: 10px;
  align-items: baseline;
  font-size: 14px;
  font-weight: 500;
  color: var(--db-text-body, #374151);
}

.req-star {
  margin-left: 3px;
  color: var(--n-error-color, #d03050);
}

.title-hint {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted, #9ca3af);
}

.action-picker {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}

.action-card {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 12px 14px;
  text-align: left;
  cursor: pointer;
  background: var(--bg-card, #fff);
  border: 1px solid var(--db-border, #e5e7eb);
  border-radius: 10px;
  transition:
    border-color 0.15s,
    background-color 0.15s,
    box-shadow 0.15s;
}

.action-card:hover {
  border-color: #c7d2fe;
  box-shadow: 0 2px 8px rgba(79, 70, 229, 0.06);
}

.action-card.active {
  background: rgba(79, 70, 229, 0.04);
  border-color: var(--primary, #4f46e5);
}

.action-icon {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 36px;
  height: 36px;
  font-size: 19px;
  border-radius: 9px;
}

.action-icon.http {
  color: #4f46e5;
  background: rgba(79, 70, 229, 0.1);
}

.action-icon.task {
  color: #0d9488;
  background: rgba(13, 148, 136, 0.1);
}

.action-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.action-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary, #111827);
}

.action-desc {
  font-size: 12px;
  color: var(--text-secondary, #6b7280);
}

.action-check {
  flex-shrink: 0;
  font-size: 18px;
  color: var(--primary, #4f46e5);
}

.event-source-row {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  column-gap: 20px;
  align-items: center;
  margin-bottom: 12px;
}

.event-source-row .inline-form-item {
  min-width: 0;
  margin-bottom: 0;
}

.event-source-row :deep(.n-form-item-label) {
  padding-right: 10px;
  padding-bottom: 0;
  white-space: nowrap;
}

.check-line {
  display: flex;
  flex-wrap: nowrap;
  align-items: center;
  min-height: 28px;
}

.check-line :deep(.n-space) {
  flex-shrink: 0;
  flex-wrap: nowrap;
  align-items: center;
}

.check-line :deep(.n-checkbox) {
  flex-shrink: 0;
  white-space: nowrap;
}

.row-stack {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.grid-head {
  font-size: 12px;
  color: var(--text-secondary, #6b7280);
}

.cond-grid {
  display: grid;
  grid-template-columns: 28px 210px 132px minmax(0, 1fr) 28px;
  column-gap: 8px;
  align-items: center;
}

.cond-join {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary, #6b7280);
  text-align: center;
}

.cond-value {
  min-width: 0;
}

.header-grid {
  display: grid;
  grid-template-columns: 210px minmax(0, 1fr) 80px 28px;
  column-gap: 8px;
  align-items: center;
}

.input-grid {
  display: grid;
  grid-template-columns: 210px minmax(0, 1fr) 80px 28px;
  column-gap: 8px;
  align-items: center;
}

.req-inline {
  font-size: 12px;
  color: var(--n-error-color, #d03050);
}

.cell-center {
  display: flex;
  align-items: center;
  justify-content: center;
  min-width: 0;
}

.secret-cell {
  display: flex;
  align-items: center;
  justify-content: center;
}

.head-center {
  text-align: center;
}

.del-icon {
  font-size: 15px;
}

.method-select {
  flex-shrink: 0;
  width: 108px;
}

.body-tools {
  display: flex;
  gap: 8px;
  align-items: center;
}

.btn-left-icon {
  margin-right: 4px;
  font-size: 14px;
}

.btn-right-icon {
  margin-left: 2px;
  font-size: 14px;
}

.http-advanced {
  display: flex;
  gap: 24px;
  align-items: flex-start;
  margin-top: 4px;
}

.http-advanced > .n-form-item:nth-child(1) {
  flex: 1.3 1 0;
  min-width: 0;
}

.http-advanced > .n-form-item:nth-child(2) {
  flex: 1 1 0;
  min-width: 0;
}

.http-advanced .ssl-item {
  flex: 0 0 auto;
  margin-bottom: 12px;
}

.http-advanced .ssl-item :deep(.n-form-item-blank) {
  white-space: nowrap;
}

.var-section {
  margin-bottom: 4px;
}

.var-box {
  overflow: hidden;
  background: var(--bg-color, #fff);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 8px;
  transition: border-color 0.2s ease;
}

.var-box-header {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
  padding: 8px 12px;
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  outline: none;
  background: #f8fafc;
  border: 0;
  border-bottom: 1px solid transparent;
  transition:
    background 0.2s ease,
    border-color 0.2s ease;

  &:hover {
    background: #f1f5f9;
  }

  &:focus-visible {
    box-shadow: inset 0 0 0 2px #c7d2fe;
  }
}

.var-icon-badge {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  font-size: 14px;
  color: var(--primary, #4f46e5);
  background: #eef2ff;
  border-radius: 5px;
}

.var-box-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--db-text-body, #374151);
}

.var-box-hint {
  margin-left: 2px;
  font-size: 12px;
  color: var(--text-muted, #9ca3af);
}

.var-chevron {
  flex-shrink: 0;
  margin-left: auto;
  font-size: 18px;
  color: var(--text-muted, #6b7280);
  transition: transform 0.2s ease;
}

.var-box-collapse {
  display: grid;
  grid-template-rows: 0fr;
  transition: grid-template-rows 0.22s ease;
}

.var-box-inner {
  min-height: 0;
  overflow: hidden;
}

.var-box.expanded {
  border-color: #c7d2fe;

  .var-box-header {
    background: #f5f7ff;
    border-bottom-color: #e0e7ff;
  }

  .var-chevron {
    transform: rotate(180deg);
  }

  .var-box-collapse {
    grid-template-rows: 1fr;
  }
}

.var-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 12px;
  background: var(--bg-color-page, #f8fafc);
}

.var-tips {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 2px 2px 12px;
  border-bottom: 1px dashed var(--border-color, #e2e8f0);
}

.var-tip-row {
  display: flex;
  gap: 14px;
  align-items: center;
  font-size: 12px;
  line-height: 1.5;
}

.tip-key {
  display: inline-flex;
  flex-shrink: 0;
  gap: 5px;
  align-items: center;
  width: 78px;
  font-weight: 500;
  color: var(--db-text-body, #374151);

  svg {
    font-size: 14px;
    color: var(--primary, #6366f1);
  }
}

.tip-val {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  color: var(--text-secondary, #4b5563);
}

.tip-label {
  color: var(--text-secondary, #4b5563);
}

.tip-dot,
.tip-muted {
  color: var(--text-muted, #9ca3af);
}

.tip-dot {
  margin: 0 4px;
}

.inline-code {
  padding: 1px 7px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 18px;
  color: var(--primary, #4f46e5);
  cursor: pointer;
  background: #eef2ff;
  border: 1px solid #e0e7ff;
  border-radius: 4px;
  transition:
    background 0.15s ease,
    border-color 0.15s ease;

  &:hover {
    background: #e0e7ff;
    border-color: #c7d2fe;
  }

  &.format {
    color: #4b5563;
    background: #fff;
    border-color: #d1d5db;
    border-style: dashed;

    &:hover {
      color: var(--primary, #4f46e5);
      background: #f5f7ff;
      border-color: #a5b4fc;
    }
  }
}

.var-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.var-block-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.var-block-title {
  font-size: 12px;
  font-weight: 600;
  color: var(--db-text-body, #374151);
}

.var-block-sub {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted, #9ca3af);
}

.field-scope-switch {
  display: flex;
  gap: 8px;
  align-items: center;
}

.var-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 10px;
}

.var-copy-icon {
  flex-shrink: 0;
  font-size: 13px;
  color: var(--primary, #4f46e5);
  opacity: 0;
  transition: opacity 0.15s ease;
}

.var-card {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  padding: 5px 8px;
  cursor: pointer;
  background: var(--bg-color, #fff);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 6px;
  transition:
    border-color 0.15s ease,
    background 0.15s ease;

  &:hover {
    background: #f5f7ff;
    border-color: #c7d2fe;

    .var-copy-icon {
      opacity: 1;
    }
  }
}

.var-code {
  flex-shrink: 0;
  padding: 1px 6px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  font-weight: 500;
  color: var(--primary, #4f46e5);
  background: #eef2ff;
  border-radius: 4px;
}

.var-desc {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--text-secondary, #4b5563);
  white-space: nowrap;
}

.field-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.scroll-chips {
  max-height: 108px;
  overflow-y: auto;
}

.field-chip {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 3px 8px;
  font-size: 12px;
  cursor: pointer;
  background: var(--bg-color, #fff);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 6px;
  transition:
    border-color 0.15s ease,
    background 0.15s ease;

  &:hover {
    background: #f5f7ff;
    border-color: #c7d2fe;
  }
}

.field-chip-name {
  color: var(--db-text-body, #374151);
}

.field-chip-code {
  padding: 0 4px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  color: var(--text-secondary, #6b7280);
  background: #f3f4f6;
  border-radius: 3px;
}

.modal-footer {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}

@media (max-width: 760px) {
  .fields-grid,
  .var-grid,
  .action-picker,
  .event-source-row {
    grid-template-columns: 1fr;
  }

  .http-advanced {
    flex-direction: column;
    gap: 0;
  }

  .name-order-row {
    flex-direction: column;
    gap: 0;
  }

  .order-item {
    width: 100%;
  }

  .section-desc {
    display: none;
  }

  .cond-grid {
    grid-template-columns: 24px 1fr 110px 1fr 28px;
  }

  .header-grid,
  .input-grid {
    grid-template-columns: 1fr;
  }

  .grid-head {
    display: none;
  }
}
</style>

<style>
.n-select-menu.hook-template-menu .n-scrollbar {
  max-height: 340px;
}

.hook-template-menu .n-base-select-option .n-base-select-option__content {
  flex: 1;
  min-width: 0;
}
</style>
