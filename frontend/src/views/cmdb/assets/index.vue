<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import dayjs from "dayjs";
import {
  NButton,
  NPopconfirm,
  NPopover,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import JsonEditor from "@/components/JsonEditor/index.vue";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import {
  createInstance,
  deleteInstance,
  getInstances,
  getModels,
  type AssetModel,
  type InstanceFilterCondition,
  type InstanceFilterSpec,
  type InstanceRow,
  type ModelField
} from "@/api/cmdb";
import InstanceForm from "./components/InstanceForm.vue";
import DetailDrawer from "./components/DetailDrawer.vue";
import QueryBuilder from "./components/QueryBuilder.vue";
import { condLabel } from "./filterUtils";
import { fmtCell } from "./fieldFormat";

defineOptions({ name: "CmdbAssets" });

const route = useRoute();
const models = ref<AssetModel[]>([]);
const currentModel = ref<AssetModel | null>(null);
const rows = ref<InstanceRow[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = ref(20);
const search = ref("");
const loading = ref(false);
const loadError = ref("");
/** 模型列表请求中：此时 currentModel 为空属正常，不能按「无订阅」渲染空态 */
const modelsLoading = ref(true);

// 高级筛选（组合查询）：编辑中的条件与已生效的条件分开，
// 只有点「确定」后才随请求发出
const filterOpen = ref(false);
const filterConditions = ref<InstanceFilterCondition[]>([]);
const appliedSpec = ref<InstanceFilterSpec | null>(null);
const appliedCount = computed(() => appliedSpec.value?.conditions.length ?? 0);

/** 查询条件表达式：弹层打开时实时跟随编辑中的条件，关闭后显示已生效条件 */
const appliedText = computed(() => {
  const conds = filterOpen.value
    ? filterConditions.value.filter(c => c.field && c.op)
    : (appliedSpec.value?.conditions ?? []);
  return conds
    .map((c, i) => {
      const parts = [];
      if (i > 0) parts.push(c.logic === "or" ? "或" : "与");
      parts.push(condLabel(c, activeFields.value));
      return parts.join(" ");
    })
    .join("；");
});

// 已订阅的模型才有数据查看权
const subscribedModels = computed(() => models.value.filter(m => m.subscribed));

// 当前模型中启用状态的字段，以及用户勾选要展示的字段编码
const activeFields = computed<ModelField[]>(
  () => currentModel.value?.fields.filter(x => x.is_active) ?? []
);
const selectedFieldCodes = ref<string[]>([]);

function fieldColsStorageKey(code: string) {
  return `cmdb:asset-cols:${code}`;
}

function initSelectedFields(m: AssetModel) {
  const activeCodes = m.fields.filter(x => x.is_active).map(x => x.code);
  try {
    const saved = JSON.parse(
      localStorage.getItem(fieldColsStorageKey(m.code)) || "null"
    );
    if (Array.isArray(saved)) {
      // 本地勾选只作集合语义，列顺序沿用模型字段配置顺序，与历史展示一致
      const picked = activeCodes.filter(c => saved.includes(c));
      if (picked.length) {
        selectedFieldCodes.value = picked;
        return;
      }
    }
  } catch {
    // 忽略损坏的本地缓存
  }
  // 无本地设置时：模型默认展示字段（有序）优先，为空则展示全部启用字段
  const defaults = (m.default_fields || []).filter(c =>
    activeCodes.includes(c)
  );
  selectedFieldCodes.value = defaults.length ? defaults : activeCodes;
}

/** 列设置勾选变化：保留已有顺序，新勾选的字段按模型字段顺序追加到末尾 */
function onColsUpdate(codes: string[]) {
  const kept = selectedFieldCodes.value.filter(c => codes.includes(c));
  const added = activeFields.value
    .map(f => f.code)
    .filter(c => codes.includes(c) && !kept.includes(c));
  selectedFieldCodes.value = [...kept, ...added];
}

watch(selectedFieldCodes, codes => {
  if (!currentModel.value) return;
  localStorage.setItem(
    fieldColsStorageKey(currentModel.value.code),
    JSON.stringify(codes)
  );
});

const dialogVisible = ref(false);
const dialogTitle = ref("新增");
const formRef = ref<InstanceType<typeof InstanceForm>>();

// 详情抽屉
const detailVisible = ref(false);
const detailId = ref<number | null>(null);
/** 详情 / 关联关系按钮共用一个抽屉，进入时定位的标签页不同 */
const detailTab = ref<"data" | "relation">("data");

async function loadModels() {
  modelsLoading.value = true;
  try {
    const res = await getModels();
    models.value = res.data || [];
    applyRouteModel();
    if (!currentModel.value && subscribedModels.value.length) {
      selectModel(subscribedModels.value[0]);
    }
  } finally {
    modelsLoading.value = false;
  }
}

/** 从「资产数据」菜单进入时，按路由 meta.modelCode 预选对应模型 */
function applyRouteModel() {
  const code = route.meta?.modelCode as string | undefined;
  if (!code || currentModel.value?.code === code) return;
  const m = models.value.find(x => x.code === code);
  if (m) selectModel(m);
}

watch(() => route.meta?.modelCode, applyRouteModel);

function selectModel(m: AssetModel) {
  currentModel.value = m;
  page.value = 1;
  search.value = "";
  filterConditions.value = [];
  appliedSpec.value = null;
  initSelectedFields(m);
  loadRows();
}

async function loadRows() {
  if (!currentModel.value) return;
  loading.value = true;
  loadError.value = "";
  try {
    const res = await getInstances(currentModel.value.code, {
      page: page.value,
      page_size: pageSize.value,
      search: search.value || undefined,
      query: appliedSpec.value?.conditions.length
        ? JSON.stringify(appliedSpec.value)
        : undefined
    });
    rows.value = res.data.list;
    total.value = res.data.total;
  } catch (e: any) {
    rows.value = [];
    total.value = 0;
    loadError.value = e?.message || "加载失败";
  } finally {
    loading.value = false;
  }
}

function applyFilters() {
  const valid = filterConditions.value.filter(c => c.field && c.op);
  for (const c of valid) {
    if (
      c.op !== "empty" &&
      c.op !== "not_empty" &&
      (c.value === null || c.value === undefined || c.value === "")
    ) {
      message("请为每个条件填写比较值，或删除多余条件", { type: "warning" });
      return;
    }
  }
  appliedSpec.value = valid.length ? { logic: "and", conditions: valid } : null;
  page.value = 1;
  filterOpen.value = false;
  loadRows();
}

function clearFilters() {
  filterConditions.value = [];
  appliedSpec.value = null;
  page.value = 1;
  loadRows();
}

function can(action: "add" | "change" | "delete") {
  if (!currentModel.value) return false;
  return hasPerms([`*:*:*`, `cmdb:${currentModel.value.code}:${action}`]);
}

function openCreate() {
  dialogTitle.value = `新增${currentModel.value?.name}`;
  dialogVisible.value = true;
}

async function submitForm(values: Record<string, any>) {
  try {
    await createInstance({ model: currentModel.value!.code, ...values });
    message("创建成功", { type: "success" });
    dialogVisible.value = false;
    loadRows();
  } catch (e: any) {
    const detail = e?.response?.data?.data;
    const extra =
      detail && typeof detail === "object"
        ? Object.entries(detail)
            .map(([k, v]) => `${k}: ${v}`)
            .join("; ")
        : "";
    message(e?.message + (extra ? `（${extra}）` : ""), { type: "error" });
  }
}

async function removeRow(row: InstanceRow) {
  await deleteInstance(row.id);
  message("已删除", { type: "success" });
  loadRows();
}

function goDetail(row: InstanceRow) {
  detailId.value = row.id;
  detailTab.value = "data";
  detailVisible.value = true;
}

function goRelations(row: InstanceRow) {
  detailId.value = row.id;
  detailTab.value = "relation";
  detailVisible.value = true;
}

const DetailIcon = useRenderIcon("ri:eye-line");
const RelationIcon = useRenderIcon("ri:node-tree");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");
const FilterIcon = useRenderIcon("ri:filter-3-line");

const columns = computed<DataTableColumns<InstanceRow>>(() => {
  if (!currentModel.value) return [];
  const fieldCols: DataTableColumns<InstanceRow> = selectedFieldCodes.value
    .map(code => activeFields.value.find(x => x.code === code))
    .filter((f): f is ModelField => !!f)
    .map(f => ({
      title: f.name,
      key: f.code,
      minWidth: 100,
      ellipsis: f.field_type === "json" ? false : { tooltip: true },
      render: (row: InstanceRow) => {
        if (f.field_type === "json") {
          const v = row[f.code];
          if (v === null || v === undefined || v === "") return "-";
          return h(
            NPopover,
            { trigger: "click", style: "width: 420px" },
            {
              trigger: () =>
                h("span", { class: "json-cell" }, JSON.stringify(v)),
              default: () =>
                h(JsonEditor, {
                  modelValue: v,
                  readonly: true,
                  height: "220px"
                })
            }
          );
        }
        return String(
          fmtCell(f, row[f.code], row.ref_display?.[f.code]) ?? "-"
        );
      }
    }));
  return [
    { title: "ID", key: "id", width: 60 },
    ...fieldCols,
    {
      title: "更新时间",
      key: "updated_at",
      width: 150,
      render: row => dayjs(row.updated_at).format("YYYY-MM-DD HH:mm")
    },
    {
      title: "操作",
      key: "actions",
      width: 120,
      align: "center",
      fixed: "right",
      render(row) {
        const actions = [
          h(
            NTooltip,
            { trigger: "hover" },
            {
              default: () => "详情",
              trigger: () =>
                h(
                  NButton,
                  {
                    quaternary: true,
                    circle: true,
                    size: "small",
                    type: "primary",
                    onClick: () => goDetail(row)
                  },
                  { icon: () => h(DetailIcon) }
                )
            }
          )
        ];
        actions.push(
          h(
            NTooltip,
            { trigger: "hover" },
            {
              default: () => "关联关系",
              trigger: () =>
                h(
                  NButton,
                  {
                    quaternary: true,
                    circle: true,
                    size: "small",
                    type: "primary",
                    onClick: () => goRelations(row)
                  },
                  { icon: () => h(RelationIcon) }
                )
            }
          )
        );
        if (can("delete")) {
          actions.push(
            h(
              NPopconfirm,
              { onPositiveClick: () => removeRow(row) },
              {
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
                  ),
                default: () => "确认删除？"
              }
            )
          );
        }
        return h("div", { class: "row-actions" }, actions);
      }
    }
  ];
});

onMounted(loadModels);
</script>

<template>
  <div class="page">
    <template v-if="currentModel">
      <div class="toolbar">
        <div class="search-box">
          <n-input
            v-model:value="search"
            placeholder="按名称搜索"
            clearable
            size="small"
            style="width: 220px"
            @keyup.enter="loadRows"
            @clear="loadRows"
          />
          <n-button class="search-btn" size="small" @click="loadRows">
            搜索
          </n-button>
          <n-popover
            v-model:show="filterOpen"
            trigger="click"
            placement="bottom-start"
            :width="600"
          >
            <template #trigger>
              <n-badge
                :value="appliedCount"
                :show="appliedCount > 0"
                class="search-btn"
              >
                <n-button size="small">
                  <template #icon><FilterIcon /></template>
                  高级筛选
                </n-button>
              </n-badge>
            </template>
            <QueryBuilder
              v-model:conditions="filterConditions"
              :fields="activeFields"
              :groups="currentModel?.field_groups ?? []"
            />
            <div class="filter-footer">
              <n-button size="small" @click="clearFilters">清空</n-button>
              <n-button size="small" type="primary" @click="applyFilters">
                确定
              </n-button>
            </div>
          </n-popover>
          <span
            v-if="appliedSpec || filterOpen"
            class="applied-preview"
            :title="appliedText"
          >
            <span class="applied-label">查询条件</span>
            <span class="applied-text" :class="{ placeholder: !appliedText }">
              {{ appliedText || "暂无条件" }}
            </span>
          </span>
        </div>
        <div class="toolbar-right">
          <n-popover trigger="click" placement="bottom-end">
            <template #trigger>
              <n-button size="small">列设置</n-button>
            </template>
            <div class="field-setting">
              <div class="field-setting-header">
                <n-button
                  text
                  type="primary"
                  size="tiny"
                  @click="selectedFieldCodes = activeFields.map(f => f.code)"
                >
                  全选
                </n-button>
                <n-button
                  text
                  type="primary"
                  size="tiny"
                  @click="selectedFieldCodes = []"
                >
                  清空
                </n-button>
              </div>
              <n-checkbox-group
                :value="selectedFieldCodes"
                @update:value="onColsUpdate"
              >
                <n-space vertical>
                  <n-checkbox
                    v-for="f in activeFields"
                    :key="f.code"
                    :value="f.code"
                    :label="f.name"
                  />
                </n-space>
              </n-checkbox-group>
            </div>
          </n-popover>
          <n-button
            v-if="can('add')"
            type="primary"
            size="small"
            @click="openCreate"
          >
            新增{{ currentModel.name }}
          </n-button>
        </div>
      </div>

      <n-alert
        v-if="loadError"
        type="error"
        :bordered="false"
        class="load-error"
      >
        {{ loadError }}
      </n-alert>

      <n-data-table
        :columns="columns"
        :data="rows"
        :loading="loading"
        :bordered="true"
        size="small"
        striped
        :single-line="false"
      />

      <div class="pager">
        <n-pagination
          v-model:page="page"
          v-model:page-size="pageSize"
          :item-count="total"
          :page-sizes="[20, 50, 100]"
          show-size-picker
          @update:page="loadRows"
          @update:page-size="loadRows"
        >
          <template #prefix>共 {{ total }} 条</template>
        </n-pagination>
      </div>
    </template>
    <div v-else-if="modelsLoading" class="models-loading">
      <n-spin size="large" />
      <span class="models-loading-text">模型加载中…</span>
    </div>
    <n-empty
      v-else
      description="暂无已订阅的模型，请联系管理员开通订阅"
      class="empty"
    />

    <n-modal
      v-model:show="dialogVisible"
      preset="card"
      :title="dialogTitle"
      style="width: 760px"
      :bordered="false"
    >
      <InstanceForm ref="formRef" :model="currentModel" @submit="submitForm" />
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="dialogVisible = false">取消</n-button>
          <n-button type="primary" @click="formRef?.submit()">确定</n-button>
        </div>
      </template>
    </n-modal>

    <DetailDrawer
      v-model:show="detailVisible"
      :model="currentModel"
      :instance-id="detailId"
      :initial-tab="detailTab"
      @changed="loadRows"
    />
  </div>
</template>

<style scoped>
.toolbar-right {
  display: flex;
  flex-shrink: 0;
  gap: 12px;
  align-items: center;
}

.field-setting {
  max-height: 320px;
  overflow-y: auto;
}

.field-setting-header {
  display: flex;
  gap: 12px;
  margin-bottom: 8px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.search-box {
  display: flex;
  flex: 1;
  align-items: center;
  min-width: 0;
}

.search-btn {
  margin-left: 8px;
}

.load-error {
  margin-bottom: 12px;
}

.applied-preview {
  display: inline-flex;
  flex: 1;
  gap: 6px;
  align-items: center;
  min-width: 0;
  margin-left: 10px;
  overflow: hidden;
  font-size: 12px;
  white-space: nowrap;
}

.applied-label {
  flex-shrink: 0;
  padding: 1px 6px;
  font-weight: 500;
  color: #5b6ee1;
  background: #eef0fd;
  border-radius: 4px;
}

.applied-text {
  overflow: hidden;
  text-overflow: ellipsis;
  color: #606266;
}

.applied-text.placeholder {
  color: #a8abb2;
}

.filter-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  margin-top: 10px;
}

.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.empty {
  padding: 48px 0;
}

.models-loading {
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-items: center;
  justify-content: center;
  padding: 64px 0;
}

.models-loading-text {
  font-size: 13px;
  color: #a8abb2;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.row-actions {
  display: flex;
  gap: 4px;
  align-items: center;
  justify-content: center;
}

/* 表格字号再小一档（naive-ui small 默认 14px），并撑满卡片到底部 */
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

/* json 单元格：等宽字体单行截断，点击弹出完整内容 */
.page :deep(.json-cell) {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  white-space: nowrap;
  cursor: pointer;
}

.page :deep(.json-cell):hover {
  color: var(--primary);
}
</style>
