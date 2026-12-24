<script setup lang="ts">
import { ref, watch } from "vue";
import { NButton, NInput, NSelect, NSwitch, type DataTableColumns } from "naive-ui";
import { h } from "vue";
import type { TaskOutputDef } from "@/api/task";

defineOptions({ name: "TaskOutputSchemaEditor" });

const props = withDefaults(defineProps<{ modelValue?: TaskOutputDef[] }>(), {
  modelValue: () => []
});
const emit = defineEmits<{
  (e: "update:modelValue", value: TaskOutputDef[]): void;
}>();

const rows = ref<TaskOutputDef[]>([]);
let lastJson = "";

watch(
  () => props.modelValue,
  value => {
    const text = JSON.stringify(value || []);
    if (text !== lastJson) {
      lastJson = text;
      rows.value = (value || []).map(item => ({ ...item }));
    }
  },
  { immediate: true, deep: true }
);

watch(
  rows,
  value => {
    const clean = value
      .filter(item => (item.name || "").trim())
      .map(item => {
        const out: TaskOutputDef = {
          name: item.name.trim(),
          type: item.type || "any"
        };
        if (item.label) out.label = item.label;
        if (item.source) out.source = item.source;
        if (item.required) out.required = true;
        if (item.sensitive) out.sensitive = true;
        return out;
      });
    const text = JSON.stringify(clean);
    if (text !== lastJson) {
      lastJson = text;
      emit("update:modelValue", clean);
    }
  },
  { deep: true }
);

const TYPE_OPTIONS = [
  { label: "任意类型", value: "any" },
  { label: "字符串", value: "string" },
  { label: "数字", value: "number" },
  { label: "布尔", value: "bool" },
  { label: "对象", value: "object" },
  { label: "数组", value: "list" }
];

function addRow() {
  rows.value = [
    ...rows.value,
    { name: "", type: "string", source: "", required: false, sensitive: false }
  ];
}

const columns: DataTableColumns<TaskOutputDef> = [
  {
    title: "输出变量名",
    key: "name",
    width: 160,
    render: row =>
      h(NInput, {
        value: row.name,
        size: "small",
        placeholder: "如 private_ip",
        onUpdateValue: v => {
          row.name = v;
          rows.value = [...rows.value];
        }
      })
  },
  {
    title: "类型",
    key: "type",
    width: 120,
    render: row =>
      h(NSelect, {
        value: row.type || "any",
        size: "small",
        options: TYPE_OPTIONS,
        onUpdateValue: v => {
          row.type = v as TaskOutputDef["type"];
          rows.value = [...rows.value];
        }
      })
  },
  {
    title: "来源字段（可选）",
    key: "source",
    width: 180,
    render: row =>
      h(NInput, {
        value: row.source || "",
        size: "small",
        placeholder: "默认同变量名",
        onUpdateValue: v => {
          row.source = v;
          rows.value = [...rows.value];
        }
      })
  },
  {
    title: "必填",
    key: "required",
    width: 70,
    render: row =>
      h(NSwitch, {
        value: !!row.required,
        size: "small",
        onUpdateValue: v => {
          row.required = v;
          rows.value = [...rows.value];
        }
      })
  },
  {
    title: "敏感",
    key: "sensitive",
    width: 70,
    render: row =>
      h(NSwitch, {
        value: !!row.sensitive,
        size: "small",
        onUpdateValue: v => {
          row.sensitive = v;
          rows.value = [...rows.value];
        }
      })
  },
  {
    title: "",
    key: "actions",
    width: 70,
    render: (_row, index) =>
      h(
        NButton,
        {
          size: "tiny",
          quaternary: true,
          type: "error",
          onClick: () => {
            rows.value = rows.value.filter((_, i) => i !== index);
          }
        },
        { default: () => "删除" }
      )
  }
];
</script>

<template>
  <div>
    <n-data-table
      :columns="columns"
      :data="rows"
      :pagination="false"
      size="small"
      :bordered="false"
    />
    <n-button size="small" dashed class="mt-2 w-full" @click="addRow">
      + 添加输出字段
    </n-button>
  </div>
</template>
