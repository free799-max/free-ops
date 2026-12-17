<script setup lang="ts">
import { computed } from "vue";
import {
  NButton,
  NDrawer,
  NDrawerContent,
  NIcon,
  NInput,
  NInputNumber,
  NSelect,
  NSwitch,
  NTag
} from "naive-ui";
import IconPlus from "~icons/ri/add-line";
import IconClose from "~icons/ri/close-line";
import CandidateEditor from "./CandidateEditor.vue";
import {
  APPROVAL_MODE_OPTIONS,
  CONDITION_OPERATORS,
  EMPTY_POLICY_OPTIONS,
  NODE_TYPE_LABEL,
  REJECT_POLICY_OPTIONS,
  SYSTEM_CONDITION_FIELDS,
  type ConditionRule,
  type FlowNode
} from "../flowModel";
import type {
  FormField,
  FormSchema,
  GroupOption,
  RoleOption,
  UserOption
} from "@/api/workflow";

const props = defineProps<{
  show: boolean;
  node: FlowNode | null;
  schema?: FormSchema | null;
  users: UserOption[];
  roles: RoleOption[];
  groups: GroupOption[];
  allNodes?: FlowNode[];
}>();

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
}>();

const visible = computed({
  get: () => props.show,
  set: (value: boolean) => emit("update:show", value)
});

const node = computed(() => props.node);
const fields = computed<FormField[]>(() => props.schema?.fields || []);

const title = computed(() => {
  if (!node.value) return "节点配置";
  return `${NODE_TYPE_LABEL[node.value.type] || "节点"}设置`;
});

const conditionFieldOptions = computed(() => [
  ...fields.value.map(field => ({
    label: field.label || field.key,
    value: field.key
  })),
  ...SYSTEM_CONDITION_FIELDS.map(field => ({ label: field.label, value: field.key }))
]);

const returnNodeOptions = computed(() =>
  (props.allNodes || [])
    .filter(item => item.id !== node.value?.id && ["approval", "cc", "delay"].includes(item.type))
    .map(item => ({ label: `${item.name}（${NODE_TYPE_LABEL[item.type]}）`, value: item.id }))
);

const conditions = computed(() => node.value?.conditionNodes || []);

function updateCandidateStrategy(value: string) {
  if (node.value) node.value.candidateStrategy = value;
}

function updateCandidateParam(value: Record<string, any>) {
  if (node.value) node.value.candidateParam = value;
}

function permissionValue(key: string) {
  return node.value?.formPermissions?.[key] || "read";
}

function setPermission(key: string, value: "edit" | "read" | "hidden") {
  if (!node.value) return;
  node.value.formPermissions = { ...(node.value.formPermissions || {}), [key]: value };
}

function delayMinutes(): number | null {
  if (!node.value) return null;
  return Math.round((node.value.seconds || 0) / 60);
}

function setDelayMinutes(value: number | null) {
  if (!node.value) return;
  node.value.seconds = Math.max(1, Math.round(value || 0)) * 60;
}

function ruleFieldInfo(rule: ConditionRule) {
  return (
    fields.value.find(field => field.key === rule.field) ||
    SYSTEM_CONDITION_FIELDS.find(field => field.key === rule.field)
  );
}

function ruleValueOptions(rule: ConditionRule) {
  const field: any = ruleFieldInfo(rule);
  if (field?.options) {
    return field.options.map((option: any) => ({
      label: option.label ?? String(option.value),
      value: option.value
    }));
  }
  return [];
}

function isValueHidden(rule: ConditionRule) {
  return rule.op === "is_empty" || rule.op === "exists";
}

function hasValueOptions(rule: ConditionRule) {
  return ruleValueOptions(rule).length > 0 && !["in", "not_in", "contains", "not_contains"].includes(rule.op);
}

function addRule() {
  if (!node.value) return;
  if (!node.value.condition) node.value.condition = { logic: "and", rules: [] };
  node.value.condition.rules.push({ field: "", op: "eq", value: "" });
}

function removeRule(index: number) {
  if (!node.value?.condition) return;
  node.value.condition.rules.splice(index, 1);
}

function patchRule(index: number, patch: Partial<ConditionRule>) {
  if (!node.value?.condition) return;
  const rule = node.value.condition.rules[index];
  if (!rule) return;
  Object.assign(rule, patch);
  if (patch.field !== undefined && ruleValueOptions(rule).length) {
    rule.value = ruleValueOptions(rule)[0]?.value ?? "";
  }
  if (patch.op === "is_empty" || patch.op === "exists") rule.value = "";
}

function onEmptyStrategyChange(value: string) {
  if (!node.value) return;
  node.value.emptyStrategy = value || "";
  node.value.emptyParam = value === "USER" ? { user_ids: [] } : {};
}

function onRejectPolicyChange(value: string) {
  if (!node.value) return;
  node.value.rejectPolicyType = value;
  if (value !== "return_node") node.value.rejectTarget = undefined;
}

function showPlaceholderNote() {
  const map: Record<string, string> = {
    start: "发起人可填写表单的全部字段，流程中的审批节点可单独配置字段权限。",
    approval: "点击字段权限可控制审批人在本节点对表单字段的编辑、只读或隐藏。",
    cc: "流程到达本节点时会自动向抄送人发送站内通知。",
    delay: "延迟期间流程暂停，到期后由工作流 Worker 继续执行。",
    condition: "条件分支按优先级从上到下匹配，默认分支兜底。"
  };
  return node.value ? map[node.value.type] || "" : "";
}
</script>

<template>
  <n-drawer v-model:show="visible" :width="560" placement="right" :auto-focus="false">
    <n-drawer-content :title="title" closable :native-scrollbar="false">
      <template v-if="node">
        <div class="config-section">
          <div class="field-label">节点名称</div>
          <n-input v-model:value="node.name" placeholder="请输入节点名称" />
          <div v-if="showPlaceholderNote()" class="hint">{{ showPlaceholderNote() }}</div>
        </div>

        <!-- 审批节点 -->
        <template v-if="node.type === 'approval'">
          <div class="config-section">
            <div class="field-label">审批人设置</div>
            <CandidateEditor
              :strategy="node.candidateStrategy"
              :param="node.candidateParam"
              :users="users"
              :roles="roles"
              :groups="groups"
              :fields="fields"
              @update:strategy="updateCandidateStrategy"
              @update:param="updateCandidateParam"
            />
          </div>

          <div class="config-section">
            <div class="field-label">多人审批方式</div>
            <div class="mode-grid">
              <button
                v-for="item in APPROVAL_MODE_OPTIONS"
                :key="item.value"
                type="button"
                class="mode-card"
                :class="{ active: (node.approvalMode || 'any') === item.value }"
                @click="node.approvalMode = item.value as any"
              >
                {{ item.label }}
              </button>
            </div>
          </div>

          <div class="config-section two-col">
            <div>
              <div class="field-label">审批人为空时</div>
              <n-select
                :value="node.emptyStrategy || ''"
                :options="EMPTY_POLICY_OPTIONS"
                @update:value="onEmptyStrategyChange"
              />
            </div>
            <div v-if="node.emptyStrategy === 'USER'">
              <div class="field-label">兜底审批人</div>
              <n-select
                :value="node.emptyParam?.user_ids || []"
                multiple
                filterable
                :options="users.map(u => ({ label: u.label || u.nickname || u.username, value: u.id }))"
                @update:value="value => node && (node.emptyParam = { user_ids: value })"
              />
            </div>
          </div>

          <div class="config-section switch-row">
            <div>
              <div class="field-label">跳过发起人</div>
              <div class="hint">审批人包含发起人本人时自动跳过，避免自己审批自己。</div>
            </div>
            <n-switch v-model:value="node.skipStartUser" />
          </div>

          <div class="config-section">
            <div class="field-label">驳回处理</div>
            <n-select
              :value="node.rejectPolicyType || 'terminate'"
              :options="REJECT_POLICY_OPTIONS"
              @update:value="onRejectPolicyChange"
            />
            <div v-if="node.rejectPolicyType === 'return_node'" class="sub-field">
              <div class="field-label">退回到节点</div>
              <n-select
                :value="node.rejectTarget || null"
                :options="returnNodeOptions"
                placeholder="选择退回到的节点"
                @update:value="value => node && (node.rejectTarget = value || undefined)"
              />
            </div>
          </div>

          <div v-if="fields.length" class="config-section">
            <div class="field-label">表单字段权限</div>
            <div class="permission-table">
              <div v-for="field in fields" :key="field.key" class="permission-row">
                <div class="permission-field">
                  <span class="permission-label">{{ field.label || field.key }}</span>
                  <span class="permission-key">{{ field.key }}</span>
                </div>
                <n-select
                  size="small"
                  style="width: 120px"
                  :value="permissionValue(field.key)"
                  :options="[
                    { label: '可编辑', value: 'edit' },
                    { label: '只读', value: 'read' },
                    { label: '隐藏', value: 'hidden' }
                  ]"
                  @update:value="value => setPermission(field.key, value)"
                />
              </div>
            </div>
          </div>
        </template>

        <!-- 抄送节点 -->
        <template v-else-if="node.type === 'cc'">
          <div class="config-section">
            <div class="field-label">抄送人设置</div>
            <CandidateEditor
              :strategy="node.candidateStrategy"
              :param="node.candidateParam"
              :users="users"
              :roles="roles"
              :groups="groups"
              :fields="fields"
              :exclude="['APPROVE_USER_SELECT']"
              @update:strategy="updateCandidateStrategy"
              @update:param="updateCandidateParam"
            />
          </div>
        </template>

        <!-- 延迟节点 -->
        <template v-else-if="node.type === 'delay'">
          <div class="config-section">
            <div class="field-label">延迟时间</div>
            <div class="delay-row">
              <n-input-number
                :value="delayMinutes()"
                :min="1"
                :max="60 * 24 * 30"
                style="width: 180px"
                @update:value="setDelayMinutes"
              />
              <span>分钟</span>
            </div>
            <div class="hint">延迟到期后流程自动继续。</div>
          </div>
        </template>

        <!-- 条件节点 -->
        <template v-else-if="node.type === 'condition'">
          <div v-if="node.defaultFlow" class="config-section">
            <n-tag type="info" size="small">默认分支</n-tag>
            <div class="hint" style="margin-top: 8px">
              当其他条件都不满足时进入此分支。
            </div>
          </div>
          <template v-else>
            <div class="config-section">
              <div class="rule-header">
                <span class="field-label" style="margin-bottom: 0">条件规则</span>
                <div class="rule-logic">
                  <span class="hint">多条规则关系</span>
                  <n-select
                    size="small"
                    style="width: 110px"
                    :value="node.condition?.logic || 'and'"
                    :options="[
                      { label: '全部满足', value: 'and' },
                      { label: '任一满足', value: 'or' }
                    ]"
                    @update:value="value => node && node.condition && (node.condition.logic = value)"
                  />
                </div>
              </div>
              <div class="rule-list">
                <div
                  v-for="(rule, index) in node.condition?.rules || []"
                  :key="index"
                  class="rule-row"
                >
                  <n-select
                    size="small"
                    :value="rule.field || null"
                    filterable
                    :options="conditionFieldOptions"
                    placeholder="字段"
                    @update:value="value => patchRule(index, { field: value })"
                  />
                  <n-select
                    size="small"
                    :value="rule.op"
                    :options="CONDITION_OPERATORS"
                    style="width: 116px"
                    @update:value="value => patchRule(index, { op: value })"
                  />
                  <template v-if="!isValueHidden(rule)">
                    <n-select
                      v-if="hasValueOptions(rule)"
                      size="small"
                      :value="rule.value"
                      :options="ruleValueOptions(rule)"
                      placeholder="值"
                      @update:value="value => patchRule(index, { value })"
                    />
                    <n-input
                      v-else
                      size="small"
                      :value="String(rule.value ?? '')"
                      placeholder="值（列表用逗号分隔）"
                      @update:value="value => patchRule(index, { value })"
                    />
                  </template>
                  <span v-else />
                  <n-button
                    size="small"
                    quaternary
                    circle
                    type="error"
                    @click="removeRule(index)"
                  >
                    <template #icon>
                      <n-icon><IconClose /></n-icon>
                    </template>
                  </n-button>
                </div>
                <div v-if="!(node.condition?.rules || []).length" class="empty-rules">
                  暂无条件规则，请添加规则，否则该分支不会命中。
                </div>
              </div>
              <n-button size="small" dashed block @click="addRule">
                <template #icon>
                  <n-icon><IconPlus /></n-icon>
                </template>
                添加规则
              </n-button>
            </div>
          </template>
        </template>

        <template v-else-if="node.type === 'start'">
          <div class="config-section">
            <div class="hint">流程由发起人提交表单后启动。</div>
          </div>
        </template>

        <template v-else-if="node.type === 'end'">
          <div class="config-section">
            <div class="hint">流程到达结束节点后实例结束，业务单据状态自动更新。</div>
          </div>
        </template>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.config-section {
  padding: 14px 0;
  border-bottom: 1px solid rgba(128, 128, 128, 0.14);
}
.config-section:last-child {
  border-bottom: 0;
}
.field-label {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--n-text-color, #333);
}
.hint {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: #8a8f99;
}
.mode-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
}
.mode-card {
  padding: 8px 6px;
  font-size: 12px;
  color: var(--n-text-color, #333);
  cursor: pointer;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.25);
  border-radius: 6px;
}
.mode-card:hover {
  border-color: #2563eb;
  color: #2563eb;
}
.mode-card.active {
  font-weight: 600;
  color: #2563eb;
  background: rgba(37, 99, 235, 0.08);
  border-color: #2563eb;
}
.two-col {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.switch-row {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}
.sub-field {
  margin-top: 10px;
}
.permission-table {
  overflow: hidden;
  border: 1px solid rgba(128, 128, 128, 0.16);
  border-radius: 6px;
}
.permission-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  border-bottom: 1px solid rgba(128, 128, 128, 0.12);
}
.permission-row:last-child {
  border-bottom: 0;
}
.permission-field {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}
.permission-label {
  font-size: 13px;
}
.permission-key {
  font-size: 11px;
  color: #94a3b8;
}
.delay-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.rule-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.rule-logic {
  display: flex;
  gap: 8px;
  align-items: center;
}
.rule-logic .hint {
  margin-top: 0;
}
.rule-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 10px;
}
.rule-row {
  display: grid;
  grid-template-columns: 1.2fr 116px 1fr 34px;
  gap: 6px;
  align-items: center;
}
.rule-row > :nth-child(1) {
  grid-column: 1;
}
.empty-rules {
  padding: 12px;
  font-size: 12px;
  color: #8a8f99;
  text-align: center;
  border: 1px dashed rgba(128, 128, 128, 0.25);
  border-radius: 6px;
}
</style>
