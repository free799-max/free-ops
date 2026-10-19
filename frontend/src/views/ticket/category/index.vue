<script setup lang="ts">
import { h, onMounted, ref } from "vue";
import { message } from "@/utils/message";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import {
  createCategory,
  deleteCategory,
  getCategories,
  updateCategory,
  type TicketCategory
} from "@/api/ticket";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { IconifyIconOnline } from "@/components/ReIcon";

defineOptions({ name: "TicketCategory" });

const rows = ref<TicketCategory[]>([]);
const loading = ref(false);

async function load() {
  loading.value = true;
  try {
    const r = await getCategories();
    rows.value = r.data || [];
  } finally {
    loading.value = false;
  }
}

// ---------------- 新建 / 编辑 ----------------

const dialog = ref(false);
const editing = ref<TicketCategory | null>(null);
const form = ref<Partial<TicketCategory>>({});

function openCreate() {
  editing.value = null;
  form.value = { icon: "ri:file-list-3-line", order: 0, enabled: true };
  dialog.value = true;
}

function openEdit(row: TicketCategory) {
  editing.value = row;
  form.value = { ...row };
  dialog.value = true;
}

async function save() {
  if (!form.value.code?.trim() || !form.value.name?.trim()) {
    message("请填写编码与名称", { type: "warning" });
    return;
  }
  try {
    if (editing.value) {
      await updateCategory(editing.value.id, form.value);
    } else {
      await createCategory(form.value);
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  }
}

async function remove(row: TicketCategory) {
  await deleteCategory(row.id);
  message("已删除", { type: "success" });
  load();
}

async function toggleEnabled(row: TicketCategory, value: boolean) {
  await updateCategory(row.id, { enabled: value });
  row.enabled = value;
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<TicketCategory> = [
  {
    title: "图标",
    key: "icon",
    width: 60,
    align: "center",
    render: row =>
      h(IconifyIconOnline, {
        icon: row.icon || "ri:file-list-3-line",
        width: "18"
      })
  },
  { title: "编码", key: "code", width: 160 },
  { title: "名称", key: "name", width: 160 },
  { title: "排序", key: "order", width: 70, align: "center" },
  {
    title: "描述",
    key: "description",
    minWidth: 240,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "状态",
    key: "enabled",
    width: 80,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.enabled ? "success" : "default",
          bordered: false
        },
        { default: () => (row.enabled ? "启用" : "停用") }
      )
  },
  {
    title: "启用",
    key: "enabled-switch",
    width: 70,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.enabled,
        "onUpdate:value": (v: boolean) => toggleEnabled(row, v)
      })
  },
  {
    title: "操作",
    key: "actions",
    width: 100,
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
          { onPositiveClick: () => remove(row) },
          {
            default: () => "删除分类将影响其下流程，确认删除？",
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
      <h2>工单分类</h2>
      <n-button type="primary" size="small" @click="openCreate">
        新建分类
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
      :title="editing ? '编辑分类' : '新建分类'"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="编码" :show-require-mark="true">
          <n-input
            v-model:value="form.code"
            :disabled="!!editing"
            placeholder="如 server / network"
            spellcheck="false"
          />
        </n-form-item>
        <n-form-item label="名称" :show-require-mark="true">
          <n-input v-model:value="form.name" placeholder="如 服务器运维" />
        </n-form-item>
        <n-form-item label="图标">
          <n-input
            v-model:value="form.icon"
            placeholder="iconify 图标名，如 ri:server-line"
            spellcheck="false"
          >
            <template #prefix>
              <IconifyIconOnline
                v-if="form.icon"
                :icon="form.icon"
                width="16"
              />
            </template>
          </n-input>
        </n-form-item>
        <n-form-item label="排序">
          <n-input-number
            v-model:value="form.order"
            :min="0"
            class="full-width"
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="form.description"
            placeholder="分类用途说明"
          />
        </n-form-item>
        <n-form-item label="启用">
          <n-switch v-model:value="form.enabled" />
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

.full-width {
  width: 100%;
}

.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}
</style>
