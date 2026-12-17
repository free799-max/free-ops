<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NInputNumber,
  NModal,
  NPopconfirm,
  NSelect,
  NSpace,
  NSwitch,
  NTabPane,
  NTabs,
  NTag,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import {
  CATEGORY_LABELS,
  PRIORITY_LABELS,
  getNotifyChannels,
  ticketAssignmentRules,
  ticketTypes,
  type TicketAssignmentRule,
  type TicketType
} from "@/api/ticket";
import {
  getOptionGroups,
  getOptionRoles,
  getOptionUsers,
  workflowDefinitions,
  workflowForms,
  type FormDefinition,
  type GroupOption,
  type RoleOption,
  type UserOption,
  type WorkflowDefinition
} from "@/api/workflow";
import { CATEGORY_OPTIONS, PRIORITY_OPTIONS, formatTime } from "../helpers";

defineOptions({ name: "TicketConfig" });

const activeTab = ref("types");
const loading = ref(false);
const types = ref<TicketType[]>([]);
const rules = ref<TicketAssignmentRule[]>([]);
const workflows = ref<WorkflowDefinition[]>([]);
const forms = ref<FormDefinition[]>([]);
const groups = ref<GroupOption[]>([]);
const roles = ref<RoleOption[]>([]);
const users = ref<UserOption[]>([]);
const channels = ref<Array<{ id: number; name: string; channel_type: string; enabled: boolean }>>([]);

const workflowOptions = computed(() =>
  workflows.value.map(item => ({
    label: `${item.name} v${item.version}`,
    value: item.id
  }))
);
const formOptions = computed(() =>
  forms.value.map(item => ({ label: item.name, value: item.id }))
);
const groupOptions = computed(() =>
  groups.value.map(item => ({ label: item.name, value: item.id }))
);
const userOptions = computed(() =>
  users.value.map(item => ({
    label: item.label || item.nickname || item.username,
    value: item.id
  }))
);
const roleOptions = computed(() =>
  roles.value.map(item => ({ label: `${item.name}（${item.code}）`, value: item.code }))
);
const channelOptions = computed(() =>
  channels.value.map(item => ({ label: item.name, value: item.id }))
);
const categoryOptions = computed(() =>
  CATEGORY_OPTIONS.map(item => ({ label: item.label, value: item.value }))
);

async function loadAll() {
  loading.value = true;
  try {
    const [
      typeRes,
      ruleRes,
      workflowRes,
      formRes,
      groupRes,
      roleRes,
      userRes,
      channelRes
    ] = await Promise.all([
      ticketTypes.list({ page_size: 200, ordering: "sort,id" }),
      ticketAssignmentRules.list({ page_size: 200, ordering: "sort,id" }),
      workflowDefinitions.list({ page_size: 500, status: "published", ordering: "-updated_at" }),
      workflowForms.list({ page_size: 500, ordering: "-updated_at" }),
      getOptionGroups(),
      getOptionRoles(),
      getOptionUsers({ limit: 200 }),
      getNotifyChannels()
    ]);
    types.value = typeRes.data?.list || [];
    rules.value = ruleRes.data?.list || [];
    workflows.value = workflowRes.data?.list || [];
    forms.value = formRes.data?.list || [];
    groups.value = groupRes.data || [];
    roles.value = roleRes.data || [];
    users.value = userRes.data || [];
    channels.value = channelRes.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载配置失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

// ===== 工单类型 =====
const typeDialog = ref(false);
const typeSaving = ref(false);
const editingType = ref<TicketType | null>(null);
const typeFormRef = ref<FormInst | null>(null);
const typeForm = reactive({
  code: "",
  name: "",
  category: "service_request",
  description: "",
  workflow_definition: null as number | null,
  form: null as number | null,
  default_priority: "medium",
  handler_role_codes: [] as string[],
  assignee_group_id: null as number | null,
  assignee_id: null as number | null,
  notify_channels: [] as number[],
  is_active: true,
  sort: 0
});
const typeRules: FormRules = {
  code: {
    required: true,
    pattern: /^[A-Za-z0-9_-]+$/,
    message: "编码仅支持字母、数字、下划线和短横线",
    trigger: "blur"
  },
  name: { required: true, message: "请填写名称", trigger: "blur" }
};

function openCreateType() {
  editingType.value = null;
  typeForm.code = "";
  typeForm.name = "";
  typeForm.category = "service_request";
  typeForm.description = "";
  typeForm.workflow_definition = workflows.value[0]?.id || null;
  typeForm.form = forms.value[0]?.id || null;
  typeForm.default_priority = "medium";
  typeForm.handler_role_codes = [];
  typeForm.assignee_group_id = null;
  typeForm.assignee_id = null;
  typeForm.notify_channels = [];
  typeForm.is_active = true;
  typeForm.sort = types.value.length + 1;
  typeDialog.value = true;
}

function openEditType(row: TicketType) {
  editingType.value = row;
  typeForm.code = row.code;
  typeForm.name = row.name;
  typeForm.category = row.category;
  typeForm.description = row.description || "";
  typeForm.workflow_definition = row.workflow_definition || null;
  typeForm.form = row.form || null;
  typeForm.default_priority = row.default_priority || "medium";
  typeForm.handler_role_codes = [...(row.handler_role_codes || [])];
  const config = row.assignment_config || {};
  typeForm.assignee_group_id = config.assignee_group_id || null;
  typeForm.assignee_id = config.assignee_id || null;
  typeForm.notify_channels = [...(row.notify_channels || [])];
  typeForm.is_active = row.is_active;
  typeForm.sort = row.sort ?? 0;
  typeDialog.value = true;
}

async function saveType() {
  try {
    await typeFormRef.value?.validate();
  } catch {
    return;
  }
  typeSaving.value = true;
  try {
    const payload: any = {
      code: typeForm.code.trim(),
      name: typeForm.name.trim(),
      category: typeForm.category,
      description: typeForm.description.trim(),
      workflow_definition: typeForm.workflow_definition,
      form: typeForm.form,
      default_priority: typeForm.default_priority,
      handler_role_codes: typeForm.handler_role_codes,
      assignment_config: {
        ...(typeForm.assignee_group_id ? { assignee_group_id: typeForm.assignee_group_id } : {}),
        ...(typeForm.assignee_id ? { assignee_id: typeForm.assignee_id } : {})
      },
      notify_channels: typeForm.notify_channels,
      is_active: typeForm.is_active,
      sort: typeForm.sort
    };
    if (editingType.value) {
      await ticketTypes.update(editingType.value.id, payload);
      message("工单类型已更新", { type: "success" });
    } else {
      await ticketTypes.create(payload);
      message("工单类型已创建", { type: "success" });
    }
    typeDialog.value = false;
    await loadAll();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    typeSaving.value = false;
  }
}

async function removeType(row: TicketType) {
  try {
    await ticketTypes.remove(row.id);
    message("已删除", { type: "success" });
    await loadAll();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const typeColumns: DataTableColumns<TicketType> = [
  {
    title: "名称",
    key: "name",
    minWidth: 170,
    render: row =>
      h("div", { class: "name-cell" }, [
        h("span", { class: "name-main" }, row.name),
        h("span", { class: "name-sub" }, row.description || row.code)
      ])
  },
  { title: "编码", key: "code", width: 140 },
  {
    title: "分类",
    key: "category",
    width: 100,
    render: row => CATEGORY_LABELS[row.category] || row.category
  },
  {
    title: "审批流程",
    key: "workflow_name",
    width: 160,
    render: row =>
      row.workflow_name
        ? `${row.workflow_name} v${row.workflow_version ?? ""}`
        : "无需审批"
  },
  {
    title: "默认优先级",
    key: "default_priority",
    width: 110,
    render: row => PRIORITY_LABELS[row.default_priority] || row.default_priority
  },
  {
    title: "状态",
    key: "is_active",
    width: 80,
    render: row =>
      h(
        NTag,
        { size: "small", type: row.is_active ? "success" : "default", bordered: false },
        { default: () => (row.is_active ? "启用" : "停用") }
      )
  },
  { title: "排序", key: "sort", width: 70 },
  { title: "更新时间", key: "updated_at", width: 160, render: row => formatTime(row.updated_at) },
  {
    title: "操作",
    key: "actions",
    width: 140,
    fixed: "right",
    render: row =>
      h(NSpace, { size: "small" }, {
        default: () => [
          h(
            NButton,
            { size: "tiny", type: "primary", secondary: true, onClick: () => openEditType(row) },
            { default: () => "编辑" }
          ),
          h(
            NPopconfirm,
            { onPositiveClick: () => removeType(row) },
            {
              trigger: () =>
                h(NButton, { size: "tiny", quaternary: true, type: "error" }, { default: () => "删除" }),
              default: () => "确定删除该工单类型？"
            }
          )
        ]
      })
  }
];

// ===== 分派规则 =====
const ruleDialog = ref(false);
const ruleSaving = ref(false);
const editingRule = ref<TicketAssignmentRule | null>(null);
const ruleFormRef = ref<FormInst | null>(null);
const ruleForm = reactive({
  name: "",
  sort: 0,
  enabled: true,
  match_priority: null as string | null,
  match_category: null as string | null,
  assignee_id: null as number | null,
  assignee_group_id: null as number | null
});
const ruleRules: FormRules = {
  name: { required: true, message: "请填写规则名称", trigger: "blur" }
};

function parseRuleConditions(conditions: any) {
  const result = { priority: null as string | null, category: null as string | null };
  const items: any[] = [];
  if (!conditions || typeof conditions !== "object") return result;
  if (conditions.field) items.push(conditions);
  else if (Array.isArray(conditions.all)) items.push(...conditions.all);
  else if (Array.isArray(conditions.any)) items.push(...conditions.any);
  items.forEach(item => {
    if (!item || typeof item !== "object") return;
    if (item.field === "priority" && item.op === "eq") result.priority = item.value;
    if (item.field === "category" && item.op === "eq") result.category = item.value;
  });
  return result;
}

function openCreateRule() {
  editingRule.value = null;
  ruleForm.name = "";
  ruleForm.sort = rules.value.length + 1;
  ruleForm.enabled = true;
  ruleForm.match_priority = null;
  ruleForm.match_category = null;
  ruleForm.assignee_id = null;
  ruleForm.assignee_group_id = null;
  ruleDialog.value = true;
}

function openEditRule(row: TicketAssignmentRule) {
  editingRule.value = row;
  ruleForm.name = row.name;
  ruleForm.sort = row.sort;
  ruleForm.enabled = row.enabled;
  const parsed = parseRuleConditions(row.conditions);
  ruleForm.match_priority = parsed.priority;
  ruleForm.match_category = parsed.category;
  ruleForm.assignee_id = row.assignee || null;
  ruleForm.assignee_group_id = row.assignee_group || null;
  ruleDialog.value = true;
}

async function saveRule() {
  try {
    await ruleFormRef.value?.validate();
  } catch {
    return;
  }
  if (!ruleForm.assignee_id && !ruleForm.assignee_group_id) {
    message("请选择处理人或处理组", { type: "warning" });
    return;
  }
  const matchItems: any[] = [];
  if (ruleForm.match_priority) {
    matchItems.push({ field: "priority", op: "eq", value: ruleForm.match_priority });
  }
  if (ruleForm.match_category) {
    matchItems.push({ field: "category", op: "eq", value: ruleForm.match_category });
  }
  const conditions =
    matchItems.length === 0 ? {} : matchItems.length === 1 ? matchItems[0] : { all: matchItems };
  ruleSaving.value = true;
  try {
    const payload = {
      name: ruleForm.name.trim(),
      sort: ruleForm.sort,
      enabled: ruleForm.enabled,
      conditions,
      assignee: ruleForm.assignee_id,
      assignee_group: ruleForm.assignee_group_id
    };
    if (editingRule.value) {
      await ticketAssignmentRules.update(editingRule.value.id, payload);
      message("分派规则已更新", { type: "success" });
    } else {
      await ticketAssignmentRules.create(payload);
      message("分派规则已创建", { type: "success" });
    }
    ruleDialog.value = false;
    await loadAll();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    ruleSaving.value = false;
  }
}

async function removeRule(row: TicketAssignmentRule) {
  try {
    await ticketAssignmentRules.remove(row.id);
    message("已删除", { type: "success" });
    await loadAll();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

function conditionsSummary(conditions: any) {
  const parsed = parseRuleConditions(conditions);
  const parts: string[] = [];
  if (parsed.priority) parts.push(`优先级 = ${PRIORITY_LABELS[parsed.priority] || parsed.priority}`);
  if (parsed.category) parts.push(`分类 = ${CATEGORY_LABELS[parsed.category] || parsed.category}`);
  if (parts.length) return parts.join(" 且 ");
  return Object.keys(conditions || {}).length ? JSON.stringify(conditions) : "全部工单";
}

const ruleColumns: DataTableColumns<TicketAssignmentRule> = [
  { title: "规则名称", key: "name", minWidth: 160 },
  { title: "优先级", key: "sort", width: 80 },
  {
    title: "匹配条件",
    key: "conditions",
    minWidth: 200,
    render: row => conditionsSummary(row.conditions)
  },
  {
    title: "指派给",
    key: "target",
    minWidth: 160,
    render: row => row.assignee_name || row.assignee_group_name || "-"
  },
  {
    title: "状态",
    key: "enabled",
    width: 80,
    render: row =>
      h(
        NTag,
        { size: "small", type: row.enabled ? "success" : "default", bordered: false },
        { default: () => (row.enabled ? "启用" : "停用") }
      )
  },
  { title: "更新时间", key: "updated_at", width: 160, render: row => formatTime(row.updated_at) },
  {
    title: "操作",
    key: "actions",
    width: 140,
    fixed: "right",
    render: row =>
      h(NSpace, { size: "small" }, {
        default: () => [
          h(
            NButton,
            { size: "tiny", type: "primary", secondary: true, onClick: () => openEditRule(row) },
            { default: () => "编辑" }
          ),
          h(
            NPopconfirm,
            { onPositiveClick: () => removeRule(row) },
            {
              trigger: () =>
                h(NButton, { size: "tiny", quaternary: true, type: "error" }, { default: () => "删除" }),
              default: () => "确定删除该规则？"
            }
          )
        ]
      })
  }
];

onMounted(loadAll);
</script>

<template>
  <div class="config-page">
    <div class="page-header">
      <div>
        <div class="page-title">工单配置</div>
        <div class="page-sub">配置工单类型、绑定审批流程与自定义表单，并设置自动分派规则</div>
      </div>
      <n-space size="small">
        <n-button size="small" @click="loadAll">刷新</n-button>
        <n-button
          v-if="activeTab === 'types'"
          size="small"
          type="primary"
          @click="openCreateType"
        >
          新建工单类型
        </n-button>
        <n-button v-else size="small" type="primary" @click="openCreateRule">
          新建分派规则
        </n-button>
      </n-space>
    </div>

    <div class="panel">
      <n-tabs v-model:value="activeTab" type="line" size="small">
        <n-tab-pane name="types" tab="工单类型">
          <n-data-table
            :columns="typeColumns"
            :data="types"
            :loading="loading"
            :bordered="false"
            :single-line="false"
            :row-key="row => row.id"
          />
        </n-tab-pane>
        <n-tab-pane name="rules" tab="分派规则">
          <n-data-table
            :columns="ruleColumns"
            :data="rules"
            :loading="loading"
            :bordered="false"
            :single-line="false"
            :row-key="row => row.id"
          />
        </n-tab-pane>
      </n-tabs>
    </div>

    <!-- 工单类型弹窗 -->
    <n-modal
      v-model:show="typeDialog"
      preset="card"
      :title="editingType ? '编辑工单类型' : '新建工单类型'"
      style="width: 620px; max-width: 95vw"
    >
      <n-form
        ref="typeFormRef"
        :model="typeForm"
        :rules="typeRules"
        label-placement="top"
        size="small"
      >
        <div class="form-grid-2">
          <n-form-item label="名称" path="name">
            <n-input v-model:value="typeForm.name" placeholder="如：故障报修" />
          </n-form-item>
          <n-form-item label="编码" path="code">
            <n-input
              v-model:value="typeForm.code"
              :disabled="!!editingType"
              placeholder="如：incident"
            />
          </n-form-item>
        </div>
        <div class="form-grid-2">
          <n-form-item label="分类">
            <n-select v-model:value="typeForm.category" :options="categoryOptions" />
          </n-form-item>
          <n-form-item label="默认优先级">
            <n-select v-model:value="typeForm.default_priority" :options="PRIORITY_OPTIONS" />
          </n-form-item>
        </div>
        <n-form-item label="说明">
          <n-input v-model:value="typeForm.description" placeholder="工单类型用途说明" />
        </n-form-item>
        <n-form-item label="审批流程">
          <n-select
            v-model:value="typeForm.workflow_definition"
            :options="workflowOptions"
            clearable
            filterable
            placeholder="选择已发布的流程（为空则无需审批）"
          />
        </n-form-item>
        <n-form-item label="绑定表单">
          <n-select
            v-model:value="typeForm.form"
            :options="formOptions"
            clearable
            filterable
            placeholder="选择自定义表单"
          />
        </n-form-item>
        <div class="form-grid-2">
          <n-form-item label="自动分派处理组">
            <n-select
              v-model:value="typeForm.assignee_group_id"
              :options="groupOptions"
              clearable
              filterable
              placeholder="可选"
            />
          </n-form-item>
          <n-form-item label="自动分派处理人">
            <n-select
              v-model:value="typeForm.assignee_id"
              :options="userOptions"
              clearable
              filterable
              placeholder="可选"
            />
          </n-form-item>
        </div>
        <n-form-item label="处理人角色">
          <n-select
            v-model:value="typeForm.handler_role_codes"
            multiple
            filterable
            clearable
            :options="roleOptions"
            placeholder="拥有这些角色的用户可处理该类型工单"
          />
        </n-form-item>
        <n-form-item v-if="channels.length" label="通知渠道">
          <n-select
            v-model:value="typeForm.notify_channels"
            multiple
            clearable
            :options="channelOptions"
            placeholder="可选"
          />
        </n-form-item>
        <div class="form-grid-2">
          <n-form-item label="排序">
            <n-input-number v-model:value="typeForm.sort" style="width: 100%" />
          </n-form-item>
          <n-form-item label="启用">
            <n-switch v-model:value="typeForm.is_active" />
          </n-form-item>
        </div>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button size="small" @click="typeDialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="typeSaving" @click="saveType">
            保存
          </n-button>
        </n-space>
      </template>
    </n-modal>

    <!-- 分派规则弹窗 -->
    <n-modal
      v-model:show="ruleDialog"
      preset="card"
      :title="editingRule ? '编辑分派规则' : '新建分派规则'"
      style="width: 560px; max-width: 95vw"
    >
      <n-form
        ref="ruleFormRef"
        :model="ruleForm"
        :rules="ruleRules"
        label-placement="top"
        size="small"
      >
        <div class="form-grid-2">
          <n-form-item label="规则名称" path="name">
            <n-input v-model:value="ruleForm.name" placeholder="如：紧急故障分派运维组" />
          </n-form-item>
          <n-form-item label="排序">
            <n-input-number v-model:value="ruleForm.sort" style="width: 100%" />
          </n-form-item>
        </div>
        <div class="form-grid-2">
          <n-form-item label="匹配优先级">
            <n-select
              v-model:value="ruleForm.match_priority"
              :options="PRIORITY_OPTIONS"
              clearable
              placeholder="任意"
            />
          </n-form-item>
          <n-form-item label="匹配分类">
            <n-select
              v-model:value="ruleForm.match_category"
              :options="categoryOptions"
              clearable
              placeholder="任意"
            />
          </n-form-item>
        </div>
        <div class="form-grid-2">
          <n-form-item label="指派给处理人">
            <n-select
              v-model:value="ruleForm.assignee_id"
              :options="userOptions"
              clearable
              filterable
              placeholder="可选"
            />
          </n-form-item>
          <n-form-item label="指派给处理组">
            <n-select
              v-model:value="ruleForm.assignee_group_id"
              :options="groupOptions"
              clearable
              filterable
              placeholder="可选"
            />
          </n-form-item>
        </div>
        <n-form-item label="启用">
          <n-switch v-model:value="ruleForm.enabled" />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button size="small" @click="ruleDialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="ruleSaving" @click="saveRule">
            保存
          </n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 12px;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
}
.page-sub {
  margin-top: 4px;
  font-size: 12px;
  color: #8a8f99;
}
.panel {
  padding: 10px 14px;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.14);
  border-radius: 10px;
}
:deep(.name-cell) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
:deep(.name-main) {
  font-weight: 500;
}
:deep(.name-sub) {
  overflow: hidden;
  font-size: 12px;
  color: #8a8f99;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.form-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
</style>
