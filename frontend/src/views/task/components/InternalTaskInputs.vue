<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { NFormItem, NInput, NSelect, NTag } from "naive-ui";
import { type InternalAction } from "@/api/task";
import { syncApi, type Source } from "@/api/cmdbSync";
import { message } from "@/utils/message";

const props = defineProps<{
  actions: InternalAction[];
  scheduled?: boolean;
  flat?: boolean;
}>();
const params = defineModel<Record<string, any>>({ required: true });
const sources = ref<Source[]>([]);
const modules = computed(() =>
  [...new Set(props.actions.map(item => item.module))].map(value => ({
    label: value,
    value
  }))
);
const operations = computed(() =>
  props.actions.filter(item => item.module === params.value.module)
);
const selected = computed(() =>
  operations.value.find(item => item.action === params.value.action)
);
const PROVIDER_ORDER = [
  { value: "aliyun", label: "阿里云" },
  { value: "tencent", label: "腾讯云" },
  { value: "huawei", label: "华为云" },
  { value: "aws", label: "AWS" },
  { value: "openstack", label: "OpenStack" },
  { value: "netbox", label: "NetBox" },
  { value: "inventory", label: "机房管理清单" }
];
const sourceOptions = computed(() => {
  const list = sources.value.filter(
    item => !props.scheduled || item.provider !== "inventory"
  );
  const groups = PROVIDER_ORDER.map(provider => ({
    type: "group" as const,
    label: provider.label,
    key: `provider-${provider.value}`,
    children: list
      .filter(item => item.provider === provider.value)
      .map(item => ({
        label: item.name + (item.enabled ? "" : "（已停用）"),
        value: item.id,
        disabled: !item.enabled
      }))
  })).filter(group => group.children.length);
  const known = new Set(PROVIDER_ORDER.map(item => item.value));
  const others = list.filter(item => !known.has(item.provider));
  if (others.length) {
    groups.push({
      type: "group",
      label: "其他",
      key: "provider-other",
      children: others.map(item => ({
        label: item.name + (item.enabled ? "" : "（已停用）"),
        value: item.id,
        disabled: !item.enabled
      }))
    });
  }
  return groups;
});
const inventory = computed(
  () =>
    selected.value?.fields.some(field => field.type === "cmdb_source") &&
    sources.value.some(
      item =>
        item.id === params.value.source_id && item.provider === "inventory"
    )
);

function changeModule(module: string) {
  const actions = props.actions.filter(item => item.module === module);
  params.value = {
    module,
    action: actions.length === 1 ? actions[0].action : undefined
  };
}

watch(
  [() => props.actions, () => params.value.module],
  () => {
    if (!params.value.module && modules.value.length === 1)
      changeModule(modules.value[0].value);
    if (operations.value.length === 1) {
      const action = operations.value[0].action;
      if (params.value.action !== action)
        params.value = { ...params.value, action };
    }
  },
  { immediate: true }
);

onMounted(async () => {
  if (
    !props.actions.some(item =>
      item.fields.some(field => field.type === "cmdb_source")
    )
  )
    return;
  try {
    sources.value = await syncApi.sources();
  } catch (e) {
    message((e as Error).message, { type: "error" });
  }
});

function validate() {
  const missing = selected.value?.fields.find(
    field => !params.value[field.name]
  );
  if (!selected.value || missing) {
    message(missing ? "请填写" + missing.label : "请选择内部模块和操作", {
      type: "warning"
    });
    return false;
  }
  return true;
}
defineExpose({ validate, inventory });
</script>

<template>
  <div class="internal-params" :class="{ flat }">
    <div
      v-if="modules.length === 1 && operations.length === 1 && !flat"
      class="wide action-summary"
    >
      <span class="summary-label">执行操作</span>
      <n-tag size="small" type="primary" :bordered="false">{{
        params.module
      }}</n-tag>
      <strong>{{ selected?.label || operations[0]?.label }}</strong>
    </div>
    <n-form-item
      v-if="modules.length > 1"
      label="内部模块"
      label-placement="top"
      class="compact-item"
    >
      <n-select
        :value="params.module"
        :options="modules"
        placeholder="选择模块"
        @update:value="changeModule"
      />
    </n-form-item>
    <n-form-item
      v-if="operations.length > 1"
      label="操作"
      label-placement="top"
      class="compact-item"
    >
      <n-select
        :value="params.action"
        :options="
          operations.map(item => ({ label: item.label, value: item.action }))
        "
        placeholder="选择操作"
        @update:value="action => (params = { module: params.module, action })"
      />
    </n-form-item>
    <n-form-item
      v-for="field in selected?.fields"
      :key="field.name"
      :label="field.label"
      label-placement="top"
      required
      class="compact-item"
      :class="{
        wide:
          !flat &&
          (selected.fields.length === 1 || field.type === 'cmdb_source')
      }"
    >
      <n-select
        v-if="field.type === 'cmdb_source'"
        v-model:value="params[field.name]"
        filterable
        :virtual-scroll="false"
        :options="sourceOptions"
        placeholder="选择同步数据源"
      />
      <n-input
        v-else
        v-model:value="params[field.name]"
        :placeholder="'填写' + field.label"
      />
    </n-form-item>
    <div
      v-if="selected?.module === 'CMDB' && selected.action === 'sync'"
      class="wide hint"
    >
      {{
        inventory
          ? "下一步将打开机房清单导入窗口。"
          : "同步时自动更新已有资产，新资源在 CMDB「资产发现」中确认导入。"
      }}
    </div>
  </div>
</template>
<style scoped>
.internal-params {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
  width: 100%;
}

.wide {
  grid-column: 1 / -1;
}

.action-summary {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 9px 12px;
  margin-bottom: 14px;
  font-size: 13px;
  color: var(--db-text-body);
  background: var(--db-bg-inset);
  border-radius: 8px;
}

.action-summary strong {
  font-weight: 500;
}

.summary-label {
  margin-right: 4px;
  font-size: 12px;
  color: var(--text-secondary);
}

.compact-item {
  margin-bottom: 4px;
}

.hint {
  margin: 2px 0 4px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.internal-params.flat {
  display: contents;
}

.internal-params.flat .compact-item {
  margin-bottom: 0;
}

.internal-params.flat .hint {
  margin: -8px 0 6px;
}
</style>
