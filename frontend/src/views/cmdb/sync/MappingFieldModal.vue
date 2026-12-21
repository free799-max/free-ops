<script setup lang="ts">
import { computed, nextTick, ref } from "vue";
import { NAutoComplete } from "naive-ui";
import {
  createField,
  getModels,
  type AssetModel,
  type ModelField
} from "@/api/cmdb";
import { kinds, type Catalog } from "@/api/cmdbSync";
import { message } from "@/utils/message";
import FieldFormModal from "../models/components/FieldFormModal.vue";

const props = defineProps<{
  provider: string;
  kind: string;
  model: string;
  catalog: Catalog;
  existing: string[];
  options: { label: string; value: string }[];
}>();
const emit = defineEmits<{
  added: [code: string, target: string];
  created: [];
}>();
const show = ref(false);
const mapping = ref(false);
const creating = ref(false);
const busy = ref(false);
const origin = ref("");
const target = ref<string | null>(null);
const name = ref("");
const code = ref("");
const type = ref<ModelField["field_type"]>("char");
const sharedFieldModal = ref<InstanceType<typeof FieldFormModal> | null>(null);
const sharedModel = ref<AssetModel | null>(null);
const sharedModels = ref<AssetModel[]>([]);
const loadingModels = ref(false);
const modelName = computed(
  () => props.catalog.kind_names[props.model] || props.model
);
const types = [
  { value: "char", label: "短文本" },
  { value: "text", label: "长文本" },
  { value: "int", label: "整数" },
  { value: "float", label: "浮点数" },
  { value: "bool", label: "布尔" }
];
const suggestions = computed(() => {
  const items = [
    { value: "account", label: "account · 账号或项目 ID" },
    { value: "source_name", label: "source_name · 数据源名称" }
  ];
  return items.filter(
    i =>
      !props.existing.includes("extra:" + i.value) &&
      i.label.toLowerCase().includes(origin.value.trim().toLowerCase())
  );
});
const tip = computed(() => {
  if (props.provider === "inventory")
    return "填写导入清单中的字段名，拼写和大小写需与 JSON 一致。";
  if (props.provider === "netbox")
    return "填写设备属性或 custom_fields 中的字段名，例如 asset_tag。";
  return "填写平台返回的单值字段名，区分大小写。也可用 tag.标签键 读取资源标签。";
});
const error = computed(() => {
  if (mapping.value) {
    const key = origin.value.trim();
    if (!key) return "请输入来源字段";
    if (!/^(tag\.)?[a-zA-Z][a-zA-Z0-9_-]{0,63}$/.test(key))
      return "来源字段需以字母开头，支持数字、下划线和短横线";
    if (
      /password|passwd|secret|token|credential|privatekey|accesskey|apikey|userdata|authorization|kubeconfig|connectionstring|certificate|keymaterial|authdata/i.test(
        key.replace(/[^a-zA-Z0-9]/g, "")
      )
    )
      return "不能映射凭证或敏感字段";
    if (props.existing.includes(key) || props.existing.includes("extra:" + key))
      return "该来源字段已在列表中，请直接修改对应行";
    if (!creating.value && !target.value) return "请选择目标字段";
  }
  if (creating.value) {
    const key = code.value.trim();
    if (!name.value.trim() || !key) return "请输入字段名称和编码";
    if (!/^[A-Za-z][A-Za-z0-9_-]{0,63}$/.test(key))
      return "编码需以字母开头，支持数字、下划线和短横线";
    if (props.catalog.protected_fields.includes(key))
      return "此编码为受保护字段";
    if (props.catalog.targets[props.model]?.[key]) return "此模型已存在该字段";
    if (mapping.value && props.existing.includes(key))
      return "该编码已有同名来源字段，请先在主弹窗新建字段";
  }
  return "";
});
async function openSharedField() {
  if (loadingModels.value) return;
  loadingModels.value = true;
  try {
    const response = await getModels();
    sharedModels.value = response.data || [];
    const current = sharedModels.value.find(
      m => m.id === props.catalog.model_ids[props.model]
    );
    if (!current) throw new Error("目标 CMDB 模型不存在或已停用");
    sharedModel.value = current;
    await nextTick();
    sharedFieldModal.value?.openCreate();
  } catch (e) {
    message((e as Error).message, { type: "error" });
  } finally {
    loadingModels.value = false;
  }
}
function open(mode: "field" | "mapping") {
  mapping.value = mode === "mapping";
  creating.value = !mapping.value || !props.options.length;
  origin.value = name.value = code.value = "";
  target.value = null;
  type.value = "char";
  if (!mapping.value) {
    void openSharedField();
    return;
  }
  show.value = true;
}
defineExpose({ open });
async function submit() {
  if (error.value || busy.value) return;
  busy.value = true;
  try {
    let dest = target.value;
    if (creating.value) {
      dest = code.value.trim();
      await createField({
        model: props.catalog.model_ids[props.model],
        code: dest,
        name: name.value.trim(),
        field_type: type.value,
        required: false,
        is_active: true
      });
      emit("created");
      message("已在" + modelName.value + "中创建字段", { type: "success" });
    }
    if (mapping.value && dest)
      emit("added", "extra:" + origin.value.trim(), dest);
    show.value = false;
  } catch (e) {
    message((e as Error).message, { type: "error" });
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <n-modal
    v-model:show="show"
    preset="card"
    class="new-mapping-field"
    :title="mapping ? '新增映射' : '新建 CMDB 字段'"
    :style="{
      width: 'min(500px,calc(100vw - 24px))',
      maxHeight: 'calc(100dvh - 32px)',
      borderRadius: '14px'
    }"
    :content-style="{ overflow: 'auto' }"
    :mask-closable="false"
    :closable="!busy"
    :close-on-esc="!busy"
  >
    <div class="context">
      {{ catalog.providers[provider] }} · {{ kinds[kind] || kind }} →
      {{ modelName }}
    </div>
    <n-form label-placement="top" :show-feedback="false" @submit.prevent>
      <template v-if="mapping">
        <n-form-item label="来源字段" required>
          <n-auto-complete
            v-model:value="origin"
            :options="suggestions"
            placeholder="输入字段名或选择常用字段"
          />
        </n-form-item>
        <p>{{ tip }}</p>
        <n-radio-group v-model:value="creating" size="small">
          <n-radio-button :value="false" :disabled="!options.length"
            >选择已有字段</n-radio-button
          >
          <n-radio-button :value="true">新建 CMDB 字段</n-radio-button>
        </n-radio-group>
      </template>
      <template v-if="creating">
        <n-form-item label="字段名称" required
          ><n-input
            v-model:value="name"
            maxlength="64"
            placeholder="例如 计费方式"
        /></n-form-item>
        <n-form-item label="字段编码" required
          ><n-input
            v-model:value="code"
            maxlength="64"
            placeholder="例如 billing_mode"
        /></n-form-item>
        <n-form-item label="字段类型" required
          ><n-select v-model:value="type" :options="types"
        /></n-form-item>
        <p>创建后立即写入共享模型，撤销映射不会删除该字段。</p>
      </template>
      <n-form-item v-else label="对应 CMDB 字段" required>
        <n-select
          v-model:value="target"
          :options="options"
          filterable
          placeholder="搜索未占用的字段"
        />
      </n-form-item>
      <p v-if="error && (origin.trim() || code.trim())" class="error">
        {{ error }}
      </p>
    </n-form>
    <template #footer>
      <div class="buttons">
        <n-button :disabled="busy" @click="show = false">取消</n-button>
        <n-button
          :loading="busy"
          type="primary"
          :disabled="!!error"
          @click="submit"
          >{{
            creating ? (mapping ? "创建并添加" : "创建字段") : "添加映射"
          }}</n-button
        >
      </div>
    </template>
  </n-modal>
  <FieldFormModal
    v-if="sharedModel"
    ref="sharedFieldModal"
    :model="sharedModel"
    :models="sharedModels"
    :protected-fields="catalog.protected_fields"
    @saved="emit('created')"
  />
</template>
<style scoped>
.context {
  padding: 10px 12px;
  font-size: 13px;
  background: var(--db-bg-inset);
  border-radius: 8px;
}

.n-form-item,
.n-radio-group {
  margin-top: 14px;
}

p {
  margin: 6px 0 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.error {
  color: var(--db-error);
}

.buttons {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}
</style>
