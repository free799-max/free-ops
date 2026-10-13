<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTooltip,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import dayjs from "dayjs";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createBuildRegion,
  deleteBuildRegion,
  getBuildRegions,
  updateBuildRegion,
  type BuildRegion
} from "@/api/cicd";

interface RegionForm {
  name: string;
  code: string;
  is_active: boolean;
  description: string;
}

const rows = ref<BuildRegion[]>([]);
const loading = ref(false);
const keyword = ref("");
const activeFilter = ref<string>("");

const dialog = ref(false);
const editing = ref<BuildRegion | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<RegionForm>({
  name: "",
  code: "",
  is_active: true,
  description: ""
});

const rules: FormRules = {
  name: { required: true, message: "请填写区域名称", trigger: "blur" },
  code: { required: true, message: "请填写区域编码", trigger: "blur" }
};

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
  onUpdatePage(p: number) {
    pagination.page = p;
    load();
  },
  onUpdatePageSize(s: number) {
    pagination.pageSize = s;
    pagination.page = 1;
    load();
  }
});

async function load() {
  loading.value = true;
  try {
    const r = await getBuildRegions({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      is_active: activeFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载构建区域失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function search() {
  pagination.page = 1;
  load();
}

function openCreate() {
  editing.value = null;
  form.value = {
    name: "",
    code: "",
    is_active: true,
    description: ""
  };
  dialog.value = true;
}

function openEdit(row: BuildRegion) {
  editing.value = row;
  form.value = {
    name: row.name,
    code: row.code,
    is_active: row.is_active,
    description: row.description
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
    const data: Partial<BuildRegion> = {
      name: form.value.name.trim(),
      code: form.value.code.trim(),
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (editing.value) {
      await updateBuildRegion(editing.value.id, data);
    } else {
      await createBuildRegion(data);
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function remove(row: BuildRegion) {
  try {
    await deleteBuildRegion(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

async function toggleActive(row: BuildRegion, value: boolean) {
  try {
    await updateBuildRegion(row.id, { is_active: value });
    row.is_active = value;
    message(value ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<BuildRegion> = [
  { title: "名称", key: "name", minWidth: 140 },
  { title: "编码", key: "code", minWidth: 130 },
  {
    title: "描述",
    key: "description",
    minWidth: 200,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "节点数",
    key: "node_count",
    width: 80,
    align: "center",
    render: row => row.node_count ?? 0
  },
  {
    title: "启用",
    key: "is_active",
    width: 80,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.is_active,
        onUpdateValue: (v: boolean) => toggleActive(row, v)
      })
  },
  {
    title: "创建人",
    key: "created_by_name",
    width: 100,
    render: row => row.created_by_name || "-"
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row =>
      row.updated_at ? dayjs(row.updated_at).format("YYYY-MM-DD HH:mm:ss") : "-"
  },
  {
    title: "操作",
    key: "actions",
    width: 100,
    align: "center",
    fixed: "right",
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
            default: () => `确认删除构建区域「${row.name}」？`,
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
  <div class="panel">
    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="搜索名称 / 编码"
        style="width: 260px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-select
        v-model:value="activeFilter"
        clearable
        size="small"
        placeholder="状态"
        style="width: 110px"
        :options="[
          { label: '启用', value: 'true' },
          { label: '停用', value: 'false' }
        ]"
        @update:value="search"
      />
      <n-button size="small" @click="search">查询</n-button>
      <div class="toolbar-right">
        <n-button type="primary" size="small" @click="openCreate">
          新建构建区域
        </n-button>
      </div>
    </div>

    <n-data-table
      remote
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="build-region-dialog"
      :title="editing ? '编辑构建区域' : '新建构建区域'"
      style="width: 720px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="80px"
      >
        <n-grid :cols="2" :x-gap="20">
          <n-form-item-gi label="名称" path="name">
            <n-input v-model:value="form.name" placeholder="如 华东-上海" />
          </n-form-item-gi>
          <n-form-item-gi label="编码" path="code">
            <n-input v-model:value="form.code" placeholder="如 cn-east-1" />
          </n-form-item-gi>
          <n-form-item-gi label="启用">
            <n-switch v-model:value="form.is_active" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="描述" :span="2">
            <n-input
              v-model:value="form.description"
              type="textarea"
              :rows="2"
              placeholder="选填"
            />
          </n-form-item-gi>
        </n-grid>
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
  </div>
</template>

<style scoped>
.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.toolbar-right {
  margin-left: auto;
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

.panel :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.panel :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.build-region-dialog .n-card-header__main {
  font-size: 15px;
}

.build-region-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.build-region-dialog .n-form-item-feedback {
  font-size: 12px;
}

.build-region-dialog .n-input,
.build-region-dialog .n-base-selection {
  font-size: 13px;
}
</style>
