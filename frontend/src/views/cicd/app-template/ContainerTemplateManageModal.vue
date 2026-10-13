<script setup lang="ts">
import { h, ref, watch } from "vue";
import {
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import ShellEditor from "@/components/ShellEditor/index.vue";
import {
  createContainerTemplate,
  deleteContainerTemplate,
  getContainerTemplates,
  updateContainerTemplate,
  type AppContainerTemplate
} from "@/api/cicd";

defineOptions({ name: "ContainerTemplateManageModal" });

const props = defineProps<{ show: boolean }>();
const emit = defineEmits<{
  (e: "update:show", v: boolean): void;
  (e: "changed"): void;
}>();

const fmtTime = (v?: string) =>
  v ? dayjs(v).format("YYYY-MM-DD HH:mm:ss") : "-";

/** 模板写法说明（{{ }} 写在字符串里避免被 Vue 误判为插值） */
const USAGE_HELP =
  "模板为一个容器 spec 列表项（以 - name: 开头），支持 Jinja 与 ${VAR} 占位符；在应用模板「附加容器」中勾选后，渲染进 Deployment/StatefulSet 的 initContainers / containers";

const CATEGORY_LABEL: Record<AppContainerTemplate["category"], string> = {
  init: "初始化容器",
  sidecar: "边车容器"
};

// ---------------- 列表 ----------------

const rows = ref<AppContainerTemplate[]>([]);
const loading = ref(false);

async function load() {
  loading.value = true;
  try {
    const r = await getContainerTemplates();
    rows.value = r.data || [];
  } catch (e: any) {
    message(e?.message || "加载容器模板失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.show,
  v => {
    if (v) load();
  }
);

// ---------------- 新建 / 编辑 ----------------

const dialog = ref(false);
const editing = ref<AppContainerTemplate | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<{
  name: string;
  category: AppContainerTemplate["category"];
  description: string;
  template: string;
}>({ name: "", category: "sidecar", description: "", template: "" });

const rules: FormRules = {
  name: [
    { required: true, message: "请填写模板名称", trigger: "blur" },
    {
      pattern: /^[A-Za-z_][A-Za-z0-9_-]*$/,
      message: "名称须为字母/下划线开头，可含数字、中划线",
      trigger: "blur"
    }
  ],
  category: { required: true, message: "请选择类型", trigger: "change" },
  template: { required: true, message: "请填写模板内容", trigger: "blur" }
};

function openCreate() {
  editing.value = null;
  form.value = { name: "", category: "sidecar", description: "", template: "" };
  dialog.value = true;
}

function openEdit(row: AppContainerTemplate) {
  editing.value = row;
  form.value = {
    name: row.name,
    category: row.category,
    description: row.description || "",
    template: row.template || ""
  };
  dialog.value = true;
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  saving.value = true;
  try {
    const data: Partial<AppContainerTemplate> = {
      name: form.value.name.trim(),
      category: form.value.category,
      description: form.value.description,
      template: form.value.template
    };
    if (editing.value) {
      await updateContainerTemplate(editing.value.id, data);
    } else {
      await createContainerTemplate(data);
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
    emit("changed");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function remove(row: AppContainerTemplate) {
  try {
    await deleteContainerTemplate(row.id);
    message("已删除", { type: "success" });
    load();
    emit("changed");
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

// ---------------- 表格列 ----------------

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<AppContainerTemplate> = [
  {
    title: "名称",
    key: "name",
    minWidth: 160,
    render: row => h("code", row.name)
  },
  {
    title: "类型",
    key: "category",
    width: 110,
    align: "center",
    render: row =>
      h(
        NTag,
        { size: "small", type: row.category === "init" ? "info" : "success" },
        { default: () => CATEGORY_LABEL[row.category] || row.category }
      )
  },
  {
    title: "描述",
    key: "description",
    minWidth: 180,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "内置",
    key: "is_builtin",
    width: 80,
    align: "center",
    render: row =>
      row.is_builtin
        ? h(NTag, { size: "small", type: "primary" }, { default: () => "内置" })
        : "-"
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => fmtTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 100,
    align: "center",
    fixed: "right",
    render: row => {
      const editBtn = h(
        NTooltip,
        { trigger: "hover" },
        {
          default: () =>
            row.is_builtin ? "编辑（内置模板，谨慎修改）" : "编辑",
          trigger: () =>
            h(
              NButton,
              {
                quaternary: true,
                circle: true,
                size: "small",
                type: "primary",
                onClick: () => openEdit(row)
              },
              { icon: () => h(EditIcon) }
            )
        }
      );
      const deleteTrigger = () =>
        h(
          NButton,
          {
            quaternary: true,
            circle: true,
            size: "small",
            type: "error",
            disabled: row.is_builtin
          },
          { icon: () => h(DeleteIcon) }
        );
      const deleteBtn = row.is_builtin
        ? h(
            NTooltip,
            { trigger: "hover" },
            {
              default: () => "内置容器模板不允许删除",
              trigger: deleteTrigger
            }
          )
        : h(
            NPopconfirm,
            { onPositiveClick: () => remove(row) },
            {
              default: () => `确认删除容器模板「${row.name}」？`,
              trigger: () =>
                h(
                  NTooltip,
                  { trigger: "hover" },
                  { default: () => "删除", trigger: deleteTrigger }
                )
            }
          );
      return h("div", { class: "action-cell" }, [editBtn, deleteBtn]);
    }
  }
];
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    class="container-template-manage-dialog"
    title="容器模板"
    style="width: 900px; max-width: 94vw"
    @update:show="emit('update:show', $event)"
  >
    <div class="toolbar">
      <span class="usage-help">{{ USAGE_HELP }}</span>
      <n-button type="primary" size="small" @click="openCreate">
        <template #icon>
          <IconifyIconOnline icon="ri:add-line" />
        </template>
        新建容器模板
      </n-button>
    </div>

    <n-data-table
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="{ pageSize: 10 }"
      :bordered="false"
      :scroll-x="860"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑容器模板' : '新建容器模板'"
      style="width: 720px; max-width: 92vw"
    >
      <n-alert
        v-if="editing?.is_builtin"
        type="warning"
        :bordered="false"
        class="builtin-alert"
      >
        内置容器模板被所有应用模板共享，修改会影响所有引用它的模板
      </n-alert>
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="80px"
      >
        <n-form-item label="名称" path="name">
          <n-input
            v-model:value="form.name"
            :disabled="!!editing?.is_builtin"
            placeholder="如 filebeat-sidecar，字母/下划线开头，可含数字、中划线"
          />
        </n-form-item>
        <n-form-item label="类型" path="category">
          <n-radio-group v-model:value="form.category">
            <n-radio-button value="init">初始化容器</n-radio-button>
            <n-radio-button value="sidecar">边车容器</n-radio-button>
          </n-radio-group>
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="form.description"
            placeholder="说明容器模板的用途，选填"
          />
        </n-form-item>
        <n-form-item label="模板" path="template">
          <ShellEditor
            v-model="form.template"
            lang="yaml"
            :lint="false"
            label="YAML + JINJA"
            placeholder="一个容器 spec 列表项，以 - name: 开头，支持 Jinja 与 ${VAR} 占位符"
            height="320px"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="dialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </n-modal>
</template>

<style scoped>
.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.usage-help {
  font-size: 12px;
  line-height: 1.6;
  opacity: 0.6;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.builtin-alert {
  margin-bottom: 12px;
  font-size: 12px;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.container-template-manage-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}
</style>
