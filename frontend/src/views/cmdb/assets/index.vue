<script setup lang="ts">
import { computed, h, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import dayjs from "dayjs";
import {
  NButton,
  NPopconfirm,
  NPopover,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import DetailIcon from "~icons/ri/eye-line";
import RelationIcon from "~icons/ri/node-tree";
import DeleteIcon from "~icons/ri/delete-bin-6-line";
import FilterIcon from "~icons/ri/filter-3-line";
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
import { useServiceTrees } from "@/store/modules/serviceTrees";
import {
  treeRows,
  type ResourceCount,
  type TreeMenu
} from "@/api/serviceTrees";
import TreeNavigation from "./components/TreeNavigation.vue";
import ModelNavigation from "./components/ModelNavigation.vue";
import InstanceForm from "./components/InstanceForm.vue";
import DetailDrawer from "./components/DetailDrawer.vue";
import QueryBuilder from "./components/QueryBuilder.vue";
import { condLabel } from "./filterUtils";
import { fmtCell } from "./fieldFormat";

defineOptions({ name: "CmdbAssets" });

const route = useRoute();
const treeId = route.params.treeId;
const serviceTrees = useServiceTrees();
const tree = ref<TreeMenu | null>(null);
const path = ref("");
const missing = ref("");
const totals = ref<ResourceCount[]>([]);
const target = ref<number>();
const modelById = (id: number) => subscribedModels.value.find(m => m.id === id);

const subscribedModels = ref<AssetModel[]>([]);
const modelsError = ref("");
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
  const list = filterOpen.value
    ? filterConditions.value
    : (appliedSpec.value?.conditions ?? []);
  const conds = list.filter(
    c =>
      c.field &&
      c.op &&
      (c.op === "empty" ||
        c.op === "not_empty" ||
        (c.value !== null && c.value !== undefined && c.value !== ""))
  );
  return conds
    .map((c, i) => {
      const parts = [];
      if (i > 0) parts.push(c.logic === "or" ? "或" : "与");
      parts.push(condLabel(c, activeFields.value));
      return parts.join(" ");
    })
    .join("；");
});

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
  saveSelectedFields([...kept, ...added]);
}

// 切换模型时仅恢复列设置，避免把模型的默认列覆盖为个人偏好。
function saveSelectedFields(codes: string[]) {
  selectedFieldCodes.value = codes;
  if (!currentModel.value) return;
  localStorage.setItem(
    fieldColsStorageKey(currentModel.value.code),
    JSON.stringify(codes)
  );
}

const dialogVisible = ref(false);
const dialogTitle = ref("新增");
const formRef = ref<InstanceType<typeof InstanceForm>>();

// 详情抽屉
const detailVisible = ref(false);
const detailId = ref<number | null>(null);
/** 详情 / 关联关系按钮共用一个抽屉，进入时定位的标签页不同 */
const detailTab = ref<"data" | "relation">("data");

async function loadModels() {
  ++requestId;
  modelsLoading.value = true;
  currentModel.value = null;
  tree.value = null;
  modelsError.value = "";
  try {
    const [res] = await Promise.all([
      getModels(),
      treeId ? serviceTrees.load() : null
    ]);
    subscribedModels.value = (res.data || []).filter(m => m.subscribed);
    if (treeId) {
      const config = serviceTrees.trees.find(t => String(t.id) === treeId);
      if (serviceTrees.error) throw new Error("服务树加载失败");
      if (
        !config ||
        config.models.some(id => !subscribedModels.value.some(m => m.id === id))
      )
        throw new Error("服务树已停用或未订阅全部关联模型");
      tree.value = config;
      selectPath("");
      return;
    }
    const { code, groupId } = route.redirectedFrom?.params ?? {};
    const model =
      subscribedModels.value.find(m =>
        code ? m.code === code : String(m.group ?? "ungrouped") === groupId
      ) ?? subscribedModels.value[0];
    if (model) selectModel(model);
  } catch (e: any) {
    modelsError.value = e?.message || "模型加载失败";
  } finally {
    modelsLoading.value = false;
  }
}

function selectPath(key: string, modelId?: number) {
  path.value = key;
  if (!modelId) totals.value = [];
  target.value = modelId;
  // 目标模型由后端根据实际关联决定，加载期间不显示旧分支的列和筛选。
  resetTable(null);
}
function selectModel(m: AssetModel) {
  if (currentModel.value?.id === m.id) return;
  resetTable(m);
}
function resetTable(m: AssetModel | null) {
  missing.value = "";
  detailVisible.value = false;
  currentModel.value = m;
  rows.value = [];
  total.value = 0;
  page.value = 1;
  search.value = "";
  filterOpen.value = false;
  filterConditions.value = [];
  appliedSpec.value = null;
  if (m) initSelectedFields(m);
  loadRows();
}

// 快速切换模型或翻页时，只有最后一次请求可以更新当前表格。
let requestId = 0;
async function loadRows() {
  if (!tree.value && !currentModel.value) return;
  const id = ++requestId;
  loading.value = true;
  loadError.value = "";
  try {
    const params = {
      page: page.value,
      page_size: pageSize.value,
      search: search.value || undefined,
      query: appliedSpec.value?.conditions.length
        ? JSON.stringify(appliedSpec.value)
        : undefined
    };
    if (tree.value) {
      const { data } = await treeRows(tree.value, path.value, {
        ...params,
        target: target.value
      });
      if (id !== requestId) return;
      const model = subscribedModels.value.find(m => m.id === data.model_id);
      if (!model) throw new Error("模型已变化，请刷新");
      const filtered = {
        ...model,
        fields: model.fields.filter(f => data.fields.includes(f.id))
      };
      if (
        currentModel.value?.id !== model.id ||
        currentModel.value.fields.length !== filtered.fields.length ||
        currentModel.value.fields.some(
          (field, i) => field.id !== filtered.fields[i].id
        )
      ) {
        currentModel.value = filtered;
        initSelectedFields(filtered);
      }
      totals.value = data.totals;
      missing.value = data.missing;
      rows.value = data.list;
      total.value = data.total;
    } else {
      const res = await getInstances(currentModel.value.code, params);
      if (id !== requestId) return;
      rows.value = res.data.list;
      total.value = res.data.total;
    }
  } catch (e: any) {
    if (id !== requestId) return;
    rows.value = [];
    total.value = 0;
    if (tree.value && [403, 404, 409].includes(e?.response?.status)) {
      message(e.message || "服务树已变化", { type: "warning" });
      if (path.value) return loadModels();
      if (e.response.status !== 409) serviceTrees.load(true);
    }
    loadError.value = e?.message || "加载失败";
  } finally {
    if (id === requestId) loading.value = false;
  }
}

function searchRows() {
  page.value = 1;
  loadRows();
}

function onFilterShow(show: boolean) {
  filterOpen.value = show;
  if (show) {
    filterConditions.value = appliedSpec.value?.conditions.length
      ? appliedSpec.value.conditions.map(c => ({ ...c }))
      : [{ field: "", op: "", value: null, logic: "and" }];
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
  filterOpen.value = false;
  loadRows();
}

function can(action: "add" | "change" | "delete") {
  if (treeId || !currentModel.value) return false;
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
                    "aria-label": "详情",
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
                    "aria-label": "关联关系",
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
                            type: "error",
                            "aria-label": "删除"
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
  <div class="assets-layout">
    <TreeNavigation
      v-if="tree"
      :tree="tree"
      :models="subscribedModels"
      :selected="path"
      @select="selectPath"
      @refresh="loadModels"
    />
    <ModelNavigation
      v-else-if="currentModel"
      :models="subscribedModels"
      :current="currentModel"
      @select="selectModel"
    />
    <section
      v-if="currentModel"
      :key="currentModel.id"
      class="page"
      :aria-label="currentModel.name"
    >
      <n-tabs
        v-if="tree && totals.length > 1 && !missing"
        class="resource-tabs"
        size="small"
        type="line"
        :value="currentModel.id"
        @update:value="selectPath(path, $event)"
      >
        <n-tab
          v-for="item in totals"
          :key="item.model"
          :name="item.model"
          :tab="modelById(item.model)?.name + ' (' + item.count + ')'"
        />
      </n-tabs>
      <div class="toolbar">
        <div class="search-box">
          <n-input
            v-model:value="search"
            placeholder="按名称搜索"
            clearable
            size="small"
            class="search-input"
            @keyup.enter="searchRows"
            @clear="searchRows"
          />
          <n-button
            class="search-btn"
            type="primary"
            size="small"
            @click="searchRows"
          >
            搜索
          </n-button>
          <n-popover
            :show="filterOpen"
            trigger="click"
            placement="bottom-start"
            style="width: min(640px, 92vw)"
            @update:show="onFilterShow"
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
            >
              <template #footer>
                <n-button size="small" @click="clearFilters">清空</n-button>
                <n-button size="small" type="primary" @click="applyFilters">
                  确定
                </n-button>
              </template>
            </QueryBuilder>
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
                  @click="saveSelectedFields(activeFields.map(f => f.code))"
                >
                  全选
                </n-button>
                <n-button
                  text
                  type="primary"
                  size="tiny"
                  @click="saveSelectedFields([])"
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
        v-if="missing && !loadError"
        type="info"
        :bordered="false"
        class="load-error"
        >未关联{{ missing }}，当前显示所选{{ currentModel.name }}。</n-alert
      >
      <n-alert
        v-if="!treeId && serviceTrees.error"
        type="warning"
        class="load-error"
        >服务树菜单加载失败
        <n-button text @click="serviceTrees.load(true)">重试</n-button></n-alert
      >
      <n-alert
        v-if="loadError"
        type="error"
        :bordered="false"
        class="load-error"
      >
        {{ loadError }}
      </n-alert>

      <n-data-table
        flex-height
        :scroll-x="330 + selectedFieldCodes.length * 130"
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
          size="small"
          :page-slot="5"
          :item-count="total"
          :page-sizes="[20, 50, 100]"
          show-size-picker
          @update:page="loadRows"
          @update:page-size="loadRows"
        >
          <template #prefix>共 {{ total }} 条</template>
        </n-pagination>
      </div>
    </section>
    <div v-else class="page models-loading">
      <template v-if="modelsLoading || (tree && loading)">
        <n-spin size="large" />
        <span class="models-loading-text">{{
          treeId ? "服务树加载中…" : "模型加载中…"
        }}</span>
      </template>
      <n-empty
        v-else-if="modelsError || loadError"
        :description="modelsError || loadError"
      >
        <template #extra>
          <n-button size="small" @click="loadModels">重新加载</n-button>
        </template>
      </n-empty>
      <n-empty v-else description="暂无已订阅的模型">
        <template #extra>
          <n-button size="small" @click="$router.push('/cmdb/subscriptions')">
            前往模型订阅
          </n-button>
        </template>
      </n-empty>
    </div>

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
      :readonly="!!treeId"
      :model="currentModel"
      :instance-id="detailId"
      :initial-tab="detailTab"
      @changed="loadRows"
    />
  </div>
</template>

<style scoped>
@media (width > 760px) {
  .assets-layout {
    gap: 16px;
    height: calc(100vh - 88px);
    min-height: 420px;
  }

  .page {
    flex: 1;
  }

  .pager {
    justify-content: safe flex-end;
    padding-right: 48px; /* 避开右下角的助手按钮 */
  }
}

@media (width <= 760px) {
  .assets-layout {
    flex-direction: column;
    gap: 12px;
  }

  .page {
    height: max(460px, calc(100vh - 88px));
  }

  .pager {
    padding-bottom: 48px;
  }
}

.assets-layout {
  display: flex;
}

.page {
  min-width: 0;
  min-height: 0;
  padding: clamp(12px, 3vw - 18px, 20px);
}

.resource-tabs {
  margin-bottom: 12px;
}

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
  flex: 1 1 360px;
  flex-wrap: wrap;
  row-gap: 8px;
  align-items: center;
  min-width: 0;
}

.search-input {
  flex: 1 1 120px;
  min-width: 0;
  max-width: 220px;
}

.search-btn {
  margin-left: 8px;
}

.load-error {
  margin-bottom: 12px;
}

.applied-preview {
  display: inline-flex;
  flex: 1 1 180px;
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

.pager {
  display: flex;
  margin-top: 16px;
  overflow-x: auto;
  white-space: nowrap;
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

.page :deep(.row-actions) {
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
  min-height: 0;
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
