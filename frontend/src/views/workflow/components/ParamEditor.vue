<script setup lang="ts">
import { computed } from "vue";
import { NCheckbox, NInput, NSelect } from "naive-ui";
import type {
  GroupOption,
  RoleOption,
  UserOption
} from "@/api/workflow";

const props = withDefaults(
  defineProps<{
    strategy?: string;
    modelValue?: Record<string, any>;
    users?: UserOption[];
    roles?: RoleOption[];
    groups?: GroupOption[];
    disabled?: boolean;
  }>(),
  {
    strategy: "",
    modelValue: () => ({}),
    users: () => [],
    roles: () => [],
    groups: () => [],
    disabled: false
  }
);

const emit = defineEmits<{
  (e: "update:modelValue", value: Record<string, any>): void;
}>();

const strategy = computed(() => (props.strategy || "").toUpperCase());
const userOptions = computed(() =>
  (props.users || []).map(user => ({
    label: user.label || user.nickname || user.username,
    value: user.id
  }))
);
const roleOptions = computed(() =>
  (props.roles || []).map(role => ({
    label: `${role.name} (${role.code})`,
    value: role.code
  }))
);
const groupOptions = computed(() =>
  (props.groups || []).map(group => ({
    label: `${group.name} (${group.code})`,
    value: group.id
  }))
);

function setParam(key: string, value: any) {
  emit("update:modelValue", { ...(props.modelValue || {}), [key]: value });
}

function omitParam(key: string) {
  const next = { ...(props.modelValue || {}) };
  delete next[key];
  emit("update:modelValue", next);
}
</script>

<template>
  <div class="param-editor">
    <template v-if="strategy === 'USER'">
      <n-select
        :value="modelValue.user_ids || []"
        :options="userOptions"
        multiple
        filterable
        clearable
        size="small"
        placeholder="选择用户"
        :disabled="disabled"
        @update:value="value => setParam('user_ids', value)"
      />
    </template>
    <template v-else-if="strategy === 'ROLE'">
      <n-select
        :value="modelValue.role_codes || []"
        :options="roleOptions"
        multiple
        filterable
        clearable
        size="small"
        placeholder="选择角色"
        :disabled="disabled"
        @update:value="value => setParam('role_codes', value)"
      />
    </template>
    <template v-else-if="['USER_GROUP', 'GROUP_LEADER'].includes(strategy)">
      <n-select
        :value="modelValue.group_ids || []"
        :options="groupOptions"
        multiple
        filterable
        clearable
        size="small"
        placeholder="选择用户组"
        :disabled="disabled"
        @update:value="value => setParam('group_ids', value)"
      />
    </template>
    <template v-else-if="strategy === 'FORM_USER'">
      <n-input
        :value="modelValue.field || ''"
        size="small"
        placeholder="表单字段 key，如 approver"
        :disabled="disabled"
        @update:value="value => setParam('field', value)"
      />
    </template>
    <template v-else-if="strategy === 'EXPRESSION'">
      <n-input
        :value="modelValue.variable || ''"
        size="small"
        placeholder="流程变量或表单字段名"
        :disabled="disabled"
        @update:value="value => setParam('variable', value)"
      />
    </template>
    <template v-else-if="strategy === 'PROJECT_MEMBER'">
      <n-checkbox
        :checked="!!modelValue.can_release"
        :disabled="disabled"
        @update:checked="
          value => (value ? setParam('can_release', true) : omitParam('can_release'))
        "
      >
        仅项目可发布成员
      </n-checkbox>
    </template>
    <template v-else-if="strategy">
      <span class="no-param">无需参数</span>
    </template>
  </div>
</template>

<style scoped>
.param-editor {
  width: 100%;
}
.no-param {
  color: #999;
  font-size: 12px;
}
</style>
