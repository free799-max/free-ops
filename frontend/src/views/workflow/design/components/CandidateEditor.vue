<script setup lang="ts">
import { computed } from "vue";
import { NCheckbox, NInput, NSelect } from "naive-ui";
import type { FormField, GroupOption, RoleOption, UserOption } from "@/api/workflow";
import { APPROVAL_STRATEGIES, strategyLabel } from "../flowModel";

const props = withDefaults(
  defineProps<{
    strategy?: string;
    param?: Record<string, any>;
    users: UserOption[];
    roles: RoleOption[];
    groups: GroupOption[];
    fields?: FormField[];
    exclude?: string[];
  }>(),
  {
    strategy: "USER",
    param: () => ({}),
    fields: () => [],
    exclude: () => []
  }
);

const emit = defineEmits<{
  (e: "update:strategy", value: string): void;
  (e: "update:param", value: Record<string, any>): void;
}>();

const strategy = computed({
  get: () => props.strategy || "USER",
  set: value => {
    emit("update:strategy", value);
    emit("update:param", defaultParam(value));
  }
});
const param = computed(() => props.param || {});

const strategies = computed(() =>
  APPROVAL_STRATEGIES.filter(item => !props.exclude.includes(item.code))
);
const userOptions = computed(() =>
  props.users.map(user => ({
    label: user.label || user.nickname || user.username,
    value: user.id
  }))
);
const roleCodes = computed(() =>
  Array.isArray(param.value.role_codes) && param.value.role_codes.length
    ? param.value.role_codes
    : (param.value.role_ids || [])
        .map((id: any) => props.roles.find(role => role.id === Number(id))?.code)
        .filter(Boolean)
);
const roleOptions = computed(() =>
  props.roles.map(role => ({ label: `${role.name}（${role.code}）`, value: role.code }))
);
const groupOptions = computed(() =>
  props.groups.map(group => ({ label: group.name, value: group.id }))
);
const userFieldOptions = computed(() =>
  props.fields
    .filter(field => ["user", "users"].includes(field.type))
    .map(field => ({ label: `${field.label}（${field.key}）`, value: field.key }))
);

function defaultParam(code: string): Record<string, any> {
  if (code === "USER") return { user_ids: [] };
  if (code === "ROLE") return { role_codes: [] };
  if (code === "USER_GROUP" || code === "GROUP_LEADER") return { group_ids: [] };
  if (code === "PROJECT_MEMBER") return { can_release: false };
  if (code === "FORM_USER") return { field: "" };
  if (code === "EXPRESSION") return { variable: "" };
  return {};
}

function patch(key: string, value: any) {
  emit("update:param", { ...param.value, [key]: value });
}
</script>

<template>
  <div class="candidate-editor">
    <div class="strategy-grid">
      <button
        v-for="item in strategies"
        :key="item.code"
        type="button"
        class="strategy-card"
        :class="{ active: strategy === item.code }"
        @click="strategy = item.code"
      >
        {{ strategyLabel(item.code) }}
      </button>
    </div>

    <div class="param-area">
      <template v-if="strategy === 'USER'">
        <n-select
          :value="param.user_ids || []"
          multiple
          filterable
          clearable
          :options="userOptions"
          placeholder="选择审批人/抄送人"
          @update:value="value => patch('user_ids', value)"
        />
      </template>
      <template v-else-if="strategy === 'ROLE'">
        <n-select
          :value="roleCodes"
          multiple
          filterable
          clearable
          :options="roleOptions"
          placeholder="选择角色"
          @update:value="value => patch('role_codes', value)"
        />
      </template>
      <template v-else-if="strategy === 'USER_GROUP' || strategy === 'GROUP_LEADER'">
        <n-select
          :value="param.group_ids || []"
          multiple
          filterable
          clearable
          :options="groupOptions"
          placeholder="选择用户组"
          @update:value="value => patch('group_ids', value)"
        />
      </template>
      <template v-else-if="strategy === 'PROJECT_MEMBER'">
        <n-checkbox
          :checked="!!param.can_release"
          @update:checked="value => patch('can_release', value)"
        >
          仅项目可发布成员
        </n-checkbox>
      </template>
      <template v-else-if="strategy === 'FORM_USER'">
        <n-select
          :value="param.field || null"
          clearable
          filterable
          :options="userFieldOptions"
          placeholder="选择表单中的用户字段"
          @update:value="value => patch('field', value || '')"
        />
        <div v-if="!userFieldOptions.length" class="muted-tip">
          当前表单没有用户类型字段，请先在表单管理中添加。
        </div>
      </template>
      <template v-else-if="strategy === 'EXPRESSION'">
        <n-input
          :value="param.variable || ''"
          placeholder="流程变量或表单字段 key，如 reporter_id"
          @update:value="value => patch('variable', value)"
        />
      </template>
      <template v-else-if="strategy === 'START_USER'">
        <div class="muted-tip">审批人为流程发起人本人，适合确认、补充信息等场景。</div>
      </template>
      <template v-else-if="strategy === 'START_USER_SELECT'">
        <div class="muted-tip">发起工单时由发起人选择该节点的审批人。</div>
      </template>
      <template v-else-if="strategy === 'APPROVE_USER_SELECT'">
        <div class="muted-tip">由上一节点审批人在通过时指定下一节点的审批人。</div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.strategy-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.strategy-card {
  padding: 9px 10px;
  font-size: 13px;
  color: var(--n-text-color, #333);
  text-align: left;
  cursor: pointer;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.25);
  border-radius: 6px;
  transition: all 0.15s;
}
.strategy-card:hover {
  border-color: #2563eb;
  color: #2563eb;
}
.strategy-card.active {
  color: #2563eb;
  background: rgba(37, 99, 235, 0.08);
  border-color: #2563eb;
  font-weight: 600;
}
.param-area {
  margin-top: 12px;
}
.muted-tip {
  font-size: 12px;
  line-height: 1.6;
  color: #8a8f99;
}
</style>
