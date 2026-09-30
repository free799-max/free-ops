<script setup lang="ts">
import { ref, watch } from "vue";
import { getResourceOptions, type ResourceOption } from "@/api/cicd";

defineOptions({ name: "CmdbResourceSelect" });

const props = withDefaults(
  defineProps<{
    /** 资源类型 key，如 project / system / region / k8s_cluster */
    resourceKey: string;
    value?: string | string[] | null;
    multiple?: boolean;
    placeholder?: string;
    disabled?: boolean;
  }>(),
  { value: null, multiple: false, placeholder: "请选择", disabled: false }
);

const emit = defineEmits<{
  "update:value": [value: string | string[] | null];
}>();

const loading = ref(false);
const loadError = ref("");
const items = ref<ResourceOption[]>([]);
const options = ref<Array<{ label: string; value: string }>>([]);

function toOption(o: ResourceOption) {
  return {
    label:
      o.label && o.label !== o.value ? `${o.label}（${o.value}）` : o.value,
    value: o.value
  };
}

/** 已选值不在当次结果里时补一条兜底选项，避免回显空白 */
function withSelected(opts: Array<{ label: string; value: string }>) {
  const selected = props.multiple
    ? (props.value as string[] | null) || []
    : props.value
      ? [props.value as string]
      : [];
  const merged = [...opts];
  for (const v of selected) {
    if (v && !merged.some(o => o.value === v)) {
      merged.unshift({ label: v, value: v });
    }
  }
  return merged;
}

async function load(search = "") {
  loading.value = true;
  try {
    const r = await getResourceOptions(props.resourceKey, search || undefined);
    items.value = r.data || [];
    loadError.value = "";
    options.value = withSelected(items.value.map(toOption));
  } catch (e: any) {
    loadError.value = e?.message || "加载选项失败";
    options.value = withSelected([]);
  } finally {
    loading.value = false;
  }
}

function onUpdate(v: string | string[] | null) {
  emit("update:value", v);
}

watch(
  () => props.resourceKey,
  () => load()
);
</script>

<template>
  <n-select
    :value="props.value"
    :options="options"
    :multiple="multiple"
    :disabled="disabled"
    :loading="loading"
    :placeholder="loadError || placeholder"
    filterable
    remote
    clearable
    @search="load"
    @focus="load()"
    @update:value="onUpdate"
  />
</template>
