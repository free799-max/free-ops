<script setup lang="ts">
import { ref } from "vue";
import {
  getSecretOptions,
  SECRET_TYPE_LABELS,
  type SecretType
} from "@/api/secret";
import { secretDetailLine } from "@/views/secret/credentialMeta";

defineOptions({ name: "SecretPicker" });

/**
 * 密钥选择按钮：弹出当前用户可用密钥列表，
 * 选中后通过 select 事件抛出密钥 id，调用方一般填入 `secret://<id>` 引用
 */
const props = defineProps<{
  /** 只列出这些类型的密钥，不传则全部 */
  secretType?: SecretType | SecretType[] | null;
  disabled?: boolean;
}>();

const emit = defineEmits<{
  (e: "select", id: number): void;
}>();

const options = ref<Array<{ label: string; value: number }>>([]);
const loading = ref(false);
/** 首次展开时才请求，之后复用 */
const loaded = ref(false);

function accepted(type: SecretType) {
  if (!props.secretType) return true;
  return Array.isArray(props.secretType)
    ? props.secretType.includes(type)
    : props.secretType === type;
}

async function load() {
  if (loading.value) return;
  loading.value = true;
  try {
    const r = await getSecretOptions();
    options.value = (r.data || [])
      .filter(o => accepted(o.secret_type))
      .map(o => ({
        label: `${o.name}（${
          o.secret_type_label ||
          SECRET_TYPE_LABELS[o.secret_type] ||
          o.secret_type
        }）· ${secretDetailLine(o)}`,
        value: o.id
      }));
    loaded.value = true;
  } catch {
    options.value = [];
  } finally {
    loading.value = false;
  }
}

function onShow(show: boolean) {
  if (show && !loaded.value) load();
}

function onSelect(id: number) {
  emit("select", id);
}
</script>

<template>
  <n-popselect
    scrollable
    size="small"
    trigger="click"
    :options="options"
    :loading="loading"
    @update:show="onShow"
    @update:value="onSelect"
  >
    <n-button size="small" :disabled="disabled">选择凭证</n-button>
    <template #empty>暂无可用凭证</template>
  </n-popselect>
</template>
