<script setup lang="ts">
import { h, onMounted, ref } from "vue";
import { message } from "@/utils/message";
import {
  NButton,
  NEllipsis,
  NPopconfirm,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createRelationDef,
  deleteRelationDef,
  getRelationDefs,
  updateRelationDef,
  type ModelRelation
} from "@/api/cmdb";

defineOptions({ name: "CmdbRelations" });

type RelationForm = Omit<Partial<ModelRelation>, "color"> & {
  color?: string | null;
};

const rows = ref<ModelRelation[]>([]);
const loading = ref(false);
const dialog = ref(false);
const editing = ref<ModelRelation | null>(null);
const form = ref<RelationForm>({});

async function load() {
  loading.value = true;
  try {
    const r = await getRelationDefs();
    rows.value = r.data || [];
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editing.value = null;
  form.value = {};
  dialog.value = true;
}

function openEdit(row: ModelRelation) {
  editing.value = row;
  form.value = { ...row };
  dialog.value = true;
}

async function save() {
  try {
    if (editing.value) {
      await updateRelationDef(editing.value.id, form.value);
    } else {
      await createRelationDef(form.value);
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  }
}

async function remove(row: ModelRelation) {
  try {
    await deleteRelationDef(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<ModelRelation> = [
  { title: "编码", key: "code", width: 200 },
  { title: "名称", key: "name", width: 180 },
  {
    title: "反向名称",
    key: "inverse_name",
    width: 180,
    render: row => (row.is_symmetric ? "（对称）" : row.inverse_name || "-")
  },
  {
    title: "描述",
    key: "description",
    minWidth: 320,
    render: row =>
      row.description
        ? h(
            NEllipsis,
            { style: "max-width: 480px" },
            { default: () => row.description }
          )
        : "-"
  },
  {
    title: "操作",
    key: "actions",
    width: 110,
    align: "center",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "编辑",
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
        ),
        h(
          NPopconfirm,
          {
            onPositiveClick: () => remove(row)
          },
          {
            default: () => "删除将移除该类型全部关系，确认？",
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => "删除",
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "error"
                      },
                      { icon: () => h(DeleteIcon) }
                    )
                }
              )
          }
        )
      ])
  }
];

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>关系定义（通用关系类型）</h2>
      <n-button type="primary" size="small" @click="openCreate">
        新建关系
      </n-button>
    </div>

    <n-data-table
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :bordered="false"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑关系' : '新建关系'"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="编码" :show-require-mark="true">
          <n-input
            v-model:value="form.code"
            :disabled="!!editing"
            placeholder="如 contain / connect"
            spellcheck="false"
          />
        </n-form-item>
        <n-form-item label="名称" :show-require-mark="true">
          <n-input v-model:value="form.name" placeholder="如 包含 / 连接" />
        </n-form-item>
        <n-form-item label="对称关系">
          <n-switch v-model:value="form.is_symmetric" />
        </n-form-item>
        <n-form-item v-if="!form.is_symmetric" label="反向名称">
          <n-input
            v-model:value="form.inverse_name"
            placeholder="从目标视角看，如 被包含；留空回退为名称"
          />
        </n-form-item>
        <n-form-item label="边颜色">
          <n-color-picker
            v-model:value="form.color"
            :show-alpha="false"
            :modes="['hex']"
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input v-model:value="form.description" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="dialog = false">取消</n-button>
          <n-button type="primary" @click="save">保存</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}

.page-header h2 {
  margin-bottom: 0;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

/* 表格与 CMDB 模型数据页一致：small 尺寸 + 12px 字号，撑满卡片到底部 */
.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.page :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>
