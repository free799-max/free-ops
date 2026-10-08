<script setup lang="ts">
import { computed, ref, watch } from "vue";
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
    /** 父级资源联动：只展示与 parentValue 关联的实例（如项目下的系统） */
    parentKey?: string;
    parentValue?: string;
    /** 未选父级时的占位提示 */
    parentPlaceholder?: string;
  }>(),
  {
    value: null,
    multiple: false,
    placeholder: "请选择",
    disabled: false,
    parentKey: "",
    parentValue: "",
    parentPlaceholder: "请先选择上级资源"
  }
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

const needParent = computed(() => !!props.parentKey && !props.parentValue);

async function load(search = "") {
  if (needParent.value) {
    items.value = [];
    options.value = [];
    loadError.value = "";
    return;
  }
  loading.value = true;
  try {
    const extra = props.parentKey
      ? { parent_key: props.parentKey, parent_value: props.parentValue }
      : undefined;
    const r = await getResourceOptions(
      props.resourceKey,
      search || undefined,
      extra
    );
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

watch(
  () => props.parentValue,
  (v, old) => {
    if (v === old) return;
    // 仅当父级从已有值切换/清空时才重置已选值；
    // 父级从空到首次赋值（编辑回显）不清空，避免冲掉当前值
    if (old && props.value) emit("update:value", null);
    options.value = [];
    if (v) load();
  }
);
</script>

<template>
  <n-select
    :value="props.value"
    :options="options"
    :multiple="multiple"
    :disabled="disabled || needParent"
    :loading="loading"
    :placeholder="needParent ? parentPlaceholder : loadError || placeholder"
    filterable
    remote
    clearable
    @search="load"
    @focus="load()"
    @update:value="onUpdate"
  />
</template>
