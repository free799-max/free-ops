<script setup lang="ts">
import { ref, watch } from "vue";
import { IconifyIconOnline } from "@/components/ReIcon";
import type { EnumOption } from "../fieldTypes";

const props = defineProps<{
  modelValue: EnumOption[] | null;
}>();

const emit = defineEmits<{
  "update:modelValue": [options: EnumOption[]];
}>();

const rows = ref<EnumOption[]>([{ label: "", value: "" }]);

watch(
  () => props.modelValue,
  v => {
    rows.value = v?.length
      ? v.map(o => ({ label: o.label ?? "", value: o.value ?? "" }))
      : [{ label: "", value: "" }];
  },
  { immediate: true }
);

function sync() {
  emit(
    "update:modelValue",
    rows.value.map(r => ({ ...r }))
  );
}

function addRow(i: number) {
  rows.value.splice(i + 1, 0, { label: "", value: "" });
  sync();
}

function removeRow(i: number) {
  rows.value.splice(i, 1);
  if (!rows.value.length) rows.value.push({ label: "", value: "" });
  sync();
}

function reset() {
  rows.value = [{ label: "", value: "" }];
  sync();
}
</script>

<template>
  <div class="enum-editor">
    <div class="enum-head">
      <span class="col-value">枚举值</span>
      <span class="col-label">标签</span>
      <span class="col-ops" />
    </div>
    <div v-for="(row, i) in rows" :key="i" class="enum-row">
      <n-input
        v-model:value="row.value"
        class="col-value"
        size="small"
        placeholder="请输入枚举值"
        @update:value="sync"
      />
      <n-input
        v-model:value="row.label"
        class="col-label"
        size="small"
        placeholder="请输入标签（默认同枚举值）"
        @update:value="sync"
      />
      <span class="col-ops">
        <n-button size="tiny" circle secondary @click="addRow(i)">
          <template #icon>
            <IconifyIconOnline icon="ri:add-line" />
          </template>
        </n-button>
        <n-button
          size="tiny"
          circle
          secondary
          :disabled="rows.length <= 1"
          @click="removeRow(i)"
        >
          <template #icon>
            <IconifyIconOnline icon="ri:subtract-line" />
          </template>
        </n-button>
      </span>
    </div>
    <div class="enum-foot">
      <n-button size="tiny" class="enum-reset" @click="reset">重置</n-button>
    </div>
  </div>
</template>

<style scoped>
.enum-editor {
  width: 100%;
}

.enum-head,
.enum-row {
  display: grid;
  grid-template-columns: 1fr 1fr 60px;
  gap: 8px;
  align-items: center;
}

.enum-head {
  margin-bottom: 6px;
  font-size: 12px;
  color: var(--text-secondary);
}

.enum-row {
  margin-bottom: 8px;
}

.col-ops {
  display: inline-flex;
  gap: 6px;
  align-items: center;
}

/* 与上方输入行同栅格，重置按钮落在「标签」列右端 */
.enum-foot {
  display: grid;
  grid-template-columns: 1fr 1fr 60px;
  gap: 8px;
  margin-top: 2px;
}

.enum-reset {
  grid-column: 2;
  justify-self: end;
}
</style>
