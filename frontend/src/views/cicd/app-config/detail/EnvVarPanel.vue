<script setup lang="ts">
import { h, ref } from "vue";
import { NButton, NPopconfirm, NTag, type DataTableColumns } from "naive-ui";
import { message } from "@/utils/message";
import {
  createEnvVar,
  deleteEnvVar,
  updateEnvVar,
  type AppEnvVar
} from "@/api/cicd";

defineOptions({ name: "EnvVarPanel" });

const props = defineProps<{
  appId: number;
  origin: string;
  env: string;
  envVars: AppEnvVar[];
}>();

const emit = defineEmits<{
  refresh: [];
}>();

const TYPE_MAP: Record<string, { label: string; type: any }> = {
  text: { label: "文本", type: "default" },
  radio: { label: "单选", type: "info" },
  checkbox: { label: "多选", type: "warning" }
};

interface EnvVarForm {
  env_key: string;
  var_type: "text" | "radio" | "checkbox";
  var_options: Array<{ label: string; value: string }>;
  env_value: string;
}

const dialog = ref(false);
const editing = ref<AppEnvVar | null>(null);
const saving = ref(false);
const form = ref<EnvVarForm>({
  env_key: "",
  var_type: "text",
  var_options: [],
  env_value: ""
});

function openCreate() {
  editing.value = null;
  form.value = {
    env_key: "",
    var_type: "text",
    var_options: [],
    env_value: ""
  };
  dialog.value = true;
}

function openEdit(row: AppEnvVar) {
  editing.value = row;
  form.value = {
    env_key: row.env_key,
    var_type: row.var_type,
    var_options: (row.var_options || []).map(o => ({ ...o })),
    env_value: row.env_value
  };
  dialog.value = true;
}

async function save() {
  if (!form.value.env_key.trim()) {
    message("请填写变量名", { type: "warning" });
    return;
  }
  if (
    form.value.var_type !== "text" &&
    form.value.var_options.some(o => !o.label.trim() || !o.value.trim())
  ) {
    message("选项的 label 和 value 均不能为空", { type: "warning" });
    return;
  }
  const payload = {
    env_key: form.value.env_key.trim(),
    var_type: form.value.var_type,
    var_options:
      form.value.var_type === "text"
        ? []
        : form.value.var_options.map(o => ({
            label: o.label.trim(),
            value: o.value.trim()
          })),
    env_value: form.value.env_value
  };
  saving.value = true;
  try {
    if (editing.value) {
      await updateEnvVar(editing.value.id, payload);
    } else {
      await createEnvVar({
        ...payload,
        app: props.appId,
        origin: props.origin,
        env: props.env
      });
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    emit("refresh");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function remove(row: AppEnvVar) {
  try {
    await deleteEnvVar(row.id);
    message("已删除", { type: "success" });
    emit("refresh");
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const columns: DataTableColumns<AppEnvVar> = [
  { title: "变量名", key: "env_key", width: 180 },
  {
    title: "类型",
    key: "var_type",
    width: 90,
    align: "center",
    render: row => {
      const t = TYPE_MAP[row.var_type] || TYPE_MAP.text;
      return h(
        NTag,
        { size: "small", type: t.type },
        { default: () => t.label }
      );
    }
  },
  {
    title: "值",
    key: "env_value",
    ellipsis: { tooltip: true },
    render: row => row.env_value || "-"
  },
  {
    title: "操作",
    key: "actions",
    width: 120,
    align: "center",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NButton,
          {
            quaternary: true,
            size: "small",
            type: "primary",
            onClick: () => openEdit(row)
          },
          { default: () => "编辑" }
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => remove(row) },
          {
            default: () => `确认删除变量「${row.env_key}」？`,
            trigger: () =>
              h(
                NButton,
                { quaternary: true, size: "small", type: "error" },
                { default: () => "删除" }
              )
          }
        )
      ])
  }
];
</script>

<template>
  <div class="env-var-panel">
    <div class="panel-header">
      <span class="panel-title">环境变量</span>
      <n-button size="small" type="primary" secondary @click="openCreate">
        新增变量
      </n-button>
    </div>

    <n-data-table
      size="small"
      :columns="columns"
      :data="envVars"
      :bordered="false"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑变量' : '新增变量'"
      style="width: 520px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="变量名" :show-require-mark="true">
          <n-input v-model:value="form.env_key" placeholder="如 JAVA_OPTS" />
        </n-form-item>
        <n-form-item label="类型">
          <n-radio-group v-model:value="form.var_type">
            <n-radio-button value="text">文本</n-radio-button>
            <n-radio-button value="radio">单选</n-radio-button>
            <n-radio-button value="checkbox">多选</n-radio-button>
          </n-radio-group>
        </n-form-item>
        <n-form-item v-if="form.var_type !== 'text'" label="选项">
          <n-dynamic-input
            v-model:value="form.var_options"
            :on-create="() => ({ label: '', value: '' })"
          >
            <template #default="{ value }">
              <div class="option-item">
                <n-input
                  v-model:value="value.label"
                  placeholder="label"
                  style="width: 45%"
                />
                <n-input
                  v-model:value="value.value"
                  placeholder="value"
                  style="width: 45%"
                />
              </div>
            </template>
          </n-dynamic-input>
        </n-form-item>
        <n-form-item label="值">
          <n-input
            v-model:value="form.env_value"
            type="textarea"
            :rows="4"
            placeholder="变量值"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="dialog = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.env-var-panel {
  margin-top: 20px;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.panel-title {
  font-size: 15px;
  font-weight: 500;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.option-item {
  display: flex;
  gap: 8px;
  justify-content: space-between;
  width: 100%;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>
