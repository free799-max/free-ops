<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import type { SelectGroupOption, SelectOption } from "naive-ui";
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
    /** 追加在 CMDB 选项之前的自定义选项（可为分组），如「全部」、${VAR} 参数引用 */
    extraOptions?: Array<SelectOption | SelectGroupOption>;
    size?: "small" | "medium" | "large";
  }>(),
  {
    value: null,
    multiple: false,
    placeholder: "请选择",
    disabled: false,
    parentKey: "",
    parentValue: "",
    parentPlaceholder: "请先选择上级资源",
    extraOptions: () => [],
    size: "medium"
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

function selectedValues(): string[] {
  if (props.multiple)
    return ((props.value as string[] | null) || []).filter(Boolean);
  return props.value ? [props.value as string] : [];
}

/** extraOptions（含分组 children）里的所有 value，用于兜底选项去重 */
const extraValues = computed(() => {
  const vals = new Set<string>();
  for (const o of props.extraOptions) {
    const children = (o as SelectGroupOption).children;
    if (Array.isArray(children))
      children.forEach(c => vals.add(c.value as string));
    else vals.add(o.value as string);
  }
  return vals;
});

/** 已选值不在当次结果里时补一条兜底选项，避免回显空白 */
function withSelected(opts: Array<{ label: string; value: string }>) {
  const merged = [...opts];
  for (const v of selectedValues()) {
    if (!merged.some(o => o.value === v) && !extraValues.value.has(v)) {
      merged.unshift({ label: v, value: v });
    }
  }
  return merged;
}

/** 已选值未出现在当次结果（如超出接口返回上限）时，按值定向搜索补齐，
 * 保证回显能拿到带描述的 label 而不是裸显标识值 */
async function ensureSelectedLoaded() {
  const missing = selectedValues().filter(
    v => !items.value.some(o => o.value === v)
  );
  if (!missing.length) return;
  const extra = props.parentKey
    ? { parent_key: props.parentKey, parent_value: props.parentValue }
    : undefined;
  for (const v of missing) {
    try {
      const r = await getResourceOptions(props.resourceKey, v, extra);
      const found = (r.data || []).filter(o => o.value === v);
      if (found.length) items.value = [...found, ...items.value];
    } catch {
      // 补载失败时保留兜底裸值
    }
  }
  options.value = withSelected(items.value.map(toOption));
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
    ensureSelectedLoaded();
  } catch (e: any) {
    loadError.value = e?.message || "加载选项失败";
    options.value = withSelected([]);
  } finally {
    loading.value = false;
  }
}

/** 最终渲染选项：自定义选项（「全部」、${VAR} 引用等）固定在 CMDB 结果之前，远程搜索不冲掉 */
const mergedOptions = computed(() => [...props.extraOptions, ...options.value]);

function onUpdate(v: string | string[] | null) {
  emit("update:value", v);
}

// 挂载时即加载选项：编辑回显时已选值需要匹配到带描述的 label，
// 否则 n-select 在选项加载前只能裸显 value
onMounted(() => load());

// 弹窗组件复用时 value 会变化（如切换编辑另一条记录），确保新值能解析出 label
watch(
  () => props.value,
  () => ensureSelectedLoaded()
);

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
    :options="mergedOptions"
    :multiple="multiple"
    :size="size"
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
