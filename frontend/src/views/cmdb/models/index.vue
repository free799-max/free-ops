<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch
} from "vue";
import { message } from "@/utils/message";
import { IconifyIconOnline } from "@/components/ReIcon";
import Sortable from "sortablejs";
import {
  createModel,
  createModelGroup,
  deleteModel,
  deleteModelGroup,
  getModelGroups,
  getModels,
  reorderModelGroups,
  reorderModels,
  updateModel,
  updateModelGroup,
  type AssetModel,
  type ModelGroup
} from "@/api/cmdb";
import {
  MODEL_ICON_GROUPS,
  modelIconColor,
  modelIconLabel,
  type ModelIconItem
} from "./modelIcons";
import FieldCards from "./components/FieldCards.vue";
import RelationDefs from "./components/RelationDefs.vue";
import HookPanel from "./components/HookPanel.vue";

defineOptions({ name: "CmdbModels" });

/** 右侧面板当前 tab：模型字段 / 模型关联 / 触发器 */
const activeTab = ref("fields");

/** 图标选择器弹层开关与搜索关键字 */
const iconPickerShow = ref(false);
const iconKeyword = ref("");

/** 按关键字过滤后的图标分组，空分组隐藏 */
const filteredIconGroups = computed(() => {
  const kw = iconKeyword.value.trim().toLowerCase();
  if (!kw) return MODEL_ICON_GROUPS;
  return MODEL_ICON_GROUPS.map(g => ({
    name: g.name,
    icons: g.icons.filter(
      i =>
        i.label.toLowerCase().includes(kw) || i.icon.toLowerCase().includes(kw)
    )
  })).filter(g => g.icons.length);
});

function pickIcon(item: ModelIconItem) {
  modelForm.value.icon = item.icon;
  iconPickerShow.value = false;
}

function clearIcon() {
  modelForm.value.icon = "";
  iconPickerShow.value = false;
}

const groups = ref<ModelGroup[]>([]);
const models = ref<AssetModel[]>([]);
const current = ref<AssetModel | null>(null);
/** 模型搜索关键字，匹配名称或编码 */
const searchKeyword = ref("");

// 分组编辑
const groupDialog = ref(false);
const groupForm = ref<Partial<ModelGroup>>({});
const groupEditing = ref<ModelGroup | null>(null);

// 模型编辑
const modelDialog = ref(false);
const modelForm = ref<Partial<AssetModel>>({});
const modelEditing = ref<AssetModel | null>(null);

const sections = computed(() => {
  const kw = searchKeyword.value.trim().toLowerCase();
  const visible = kw
    ? models.value.filter(
        m =>
          m.name.toLowerCase().includes(kw) || m.code.toLowerCase().includes(kw)
      )
    : models.value;
  const list = groups.value.map(g => ({
    key: `g-${g.id}`,
    group: g as ModelGroup | null,
    name: g.name,
    models: visible.filter(m => m.group === g.id)
  }));
  const ungrouped = visible.filter(m => !m.group);
  if (ungrouped.length || !groups.value.length) {
    list.push({
      key: "ungrouped",
      group: null,
      name: "未分组",
      models: ungrouped
    });
  }
  return kw ? list.filter(s => s.models.length) : list;
});

// ---------------- 分组拖拽排序 ----------------

const listEl = ref<HTMLElement | null>(null);
let groupSortable: Sortable | null = null;
let itemSortables: Sortable[] = [];

/** 还原 sortable 的 DOM 改动，统一由 Vue 依据最新数据重渲染 */
function revertDom(evt: Sortable.SortableEvent) {
  const from = evt.from as HTMLElement;
  from.insertBefore(evt.item, from.children[evt.oldIndex!] ?? null);
}

async function onGroupDragEnd(evt: Sortable.SortableEvent) {
  // oldIndex/newIndex 会把不可拖动的子元素（分组标题等）也计入，
  // 数据数组只含可拖动项，必须使用 oldDraggableIndex/newDraggableIndex
  if (evt.oldDraggableIndex === evt.newDraggableIndex) return;
  revertDom(evt);
  const ordered = [...groups.value];
  const [moved] = ordered.splice(evt.oldDraggableIndex!, 1);
  ordered.splice(evt.newDraggableIndex!, 0, moved);
  ordered.forEach((g, i) => (g.order = i));
  // 本地先行更新，接口后台提交，失败再整体回滚刷新
  groups.value = ordered;
  try {
    await reorderModelGroups({
      items: ordered.map((g, i) => ({ id: g.id, order: i }))
    });
    message("分组排序已保存", { type: "success" });
  } catch (e: any) {
    message(e?.message || "分组排序保存失败", { type: "error" });
    load();
  }
}

/** 按当前数据构建 分组 -> 模型列表 结构（未搜索时与左侧展示一致） */
function buildSectionData() {
  const list = groups.value.map(g => ({
    groupId: g.id as number | null,
    models: models.value.filter(m => m.group === g.id)
  }));
  const ungrouped = models.value.filter(m => !m.group);
  if (ungrouped.length || !groups.value.length) {
    list.push({ groupId: null, models: ungrouped });
  }
  return list;
}

async function onModelDragEnd(evt: Sortable.SortableEvent) {
  // 同上：分组标题占据了 oldIndex/newIndex 的第 0 位，这里用 draggable 索引
  if (evt.from === evt.to && evt.oldDraggableIndex === evt.newDraggableIndex)
    return;
  revertDom(evt);
  const secs = buildSectionData();
  const fromIdx = Number((evt.from as HTMLElement).dataset.secIndex);
  const toIdx = Number((evt.to as HTMLElement).dataset.secIndex);
  const [moved] = secs[fromIdx].models.splice(evt.oldDraggableIndex!, 1);
  secs[toIdx].models.splice(evt.newDraggableIndex!, 0, moved);
  const items = secs.flatMap(s =>
    s.models.map((m, i) => ({ id: m.id, group: s.groupId, order: i }))
  );
  // 本地先行更新，接口后台提交，失败再整体回滚刷新
  models.value = secs.flatMap(s =>
    s.models.map((m, i) => {
      m.group = s.groupId;
      m.order = i;
      return m;
    })
  );
  try {
    await reorderModels({ items });
    message("模型排序已保存", { type: "success" });
  } catch (e: any) {
    message(e?.message || "模型排序保存失败", { type: "error" });
    load();
  }
}

function destroyItemSortable() {
  itemSortables.forEach(s => s.destroy());
  itemSortables = [];
}

function initItemSortable() {
  destroyItemSortable();
  if (!listEl.value) return;
  const disabled = !!searchKeyword.value.trim();
  listEl.value.querySelectorAll<HTMLElement>(".group-block").forEach(el => {
    itemSortables.push(
      Sortable.create(el, {
        group: "asset-models",
        animation: 150,
        handle: ".model-icon-box",
        draggable: ".model-item",
        disabled,
        onEnd: onModelDragEnd
      })
    );
  });
}

// 搜索过滤时索引与分组顺序不对应，禁用拖拽
watch(searchKeyword, kw => {
  const disabled = !!kw.trim();
  groupSortable?.option("disabled", disabled);
  itemSortables.forEach(s => s.option("disabled", disabled));
});

async function load() {
  const [gRes, mRes] = await Promise.all([getModelGroups(), getModels()]);
  groups.value = gRes.data || [];
  models.value = mRes.data || [];
  if (current.value) {
    current.value = models.value.find(m => m.id === current.value!.id) || null;
  }
  if (!current.value && models.value.length) current.value = models.value[0];
  nextTick(initItemSortable);
}

// ---------------- 分组 ----------------

const moreOptions = [
  { label: "新建分组", key: "group" },
  { label: "新建模型", key: "model" }
];

function onMoreSelect(key: string) {
  if (key === "group") openGroupCreate();
  else if (key === "model") openModelCreate();
}

function openGroupCreate() {
  groupEditing.value = null;
  groupForm.value = { order: groups.value.length };
  groupDialog.value = true;
}

function openGroupEdit(g: ModelGroup) {
  groupEditing.value = g;
  groupForm.value = { code: g.code, name: g.name, order: g.order };
  groupDialog.value = true;
}

async function saveGroup() {
  try {
    if (groupEditing.value) {
      await updateModelGroup(groupEditing.value.id, groupForm.value);
    } else {
      await createModelGroup(groupForm.value);
    }
    message("已保存", { type: "success" });
    groupDialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  }
}

async function removeGroup(g: ModelGroup) {
  await deleteModelGroup(g.id);
  message("已删除，组内模型已移至未分组", { type: "success" });
  load();
}

// ---------------- 模型 ----------------

function openModelCreate(groupId: number | null = null) {
  modelEditing.value = null;
  modelForm.value = { group: groupId };
  modelDialog.value = true;
}

function openModelEdit(m: AssetModel) {
  modelEditing.value = m;
  modelForm.value = {
    code: m.code,
    name: m.name,
    icon: m.icon,
    group: m.group,
    description: m.description,
    display_field: m.display_field
  };
  modelDialog.value = true;
}

async function saveModel() {
  try {
    if (modelEditing.value) {
      await updateModel(modelEditing.value.id, modelForm.value);
    } else {
      await createModel(modelForm.value);
    }
    message("已保存", { type: "success" });
    modelDialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  }
}

async function removeModel(m: AssetModel, force = false) {
  try {
    await deleteModel(m.id, force);
    message("已删除", { type: "success" });
    if (current.value?.id === m.id) current.value = null;
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

/** 模型行悬停显示的操作菜单 */
const modelRowOptions = [
  { label: "编辑", key: "edit" },
  { label: "删除", key: "delete" }
];

const delConfirm = ref(false);
const delTarget = ref<AssetModel | null>(null);
/** 有字段/实例时需输入模型编码确认 */
const delCodeInput = ref("");

/** 目标模型是否包含字段或实例 */
const delHasContent = computed(
  () =>
    !!delTarget.value &&
    (delTarget.value.fields.length > 0 ||
      (delTarget.value.instance_count ?? 0) > 0)
);

function onModelRowSelect(key: string, m: AssetModel) {
  if (key === "edit") {
    openModelEdit(m);
  } else if (key === "delete") {
    delTarget.value = m;
    delCodeInput.value = "";
    delConfirm.value = true;
  }
}

async function confirmRemoveModel() {
  if (!delTarget.value) return;
  await removeModel(delTarget.value, delHasContent.value);
  delConfirm.value = false;
  delTarget.value = null;
}

onMounted(() => {
  load();
  nextTick(() => {
    if (!listEl.value) return;
    groupSortable = Sortable.create(listEl.value, {
      animation: 150,
      handle: ".group-drag-handle",
      draggable: ".group-block.group-draggable",
      onEnd: onGroupDragEnd
    });
  });
});
onBeforeUnmount(() => {
  groupSortable?.destroy();
  groupSortable = null;
  destroyItemSortable();
});
</script>

<template>
  <div class="models-layout">
    <div class="panel model-panel">
      <div class="panel-header">
        <b>资产模型</b>
        <div class="header-actions">
          <n-input
            v-model:value="searchKeyword"
            size="small"
            clearable
            placeholder="搜索模型"
            class="model-search"
          >
            <template #prefix>
              <IconifyIconOnline icon="ri:search-line" />
            </template>
          </n-input>
          <n-dropdown
            trigger="hover"
            :options="moreOptions"
            @select="onMoreSelect"
          >
            <n-button text size="small">
              <IconifyIconOnline icon="ri:more-fill" class="group-more-icon" />
            </n-button>
          </n-dropdown>
        </div>
      </div>
      <div ref="listEl" class="model-list">
        <div
          v-for="(sec, secIdx) in sections"
          :key="sec.key"
          class="group-block"
          :class="{ 'group-draggable': sec.group }"
          :data-sec-index="secIdx"
        >
          <div class="group-header">
            <IconifyIconOnline
              v-if="sec.group"
              icon="ri:draggable"
              class="group-drag-handle"
              @click.stop
            />
            <span>{{ sec.name }}</span>
            <span class="group-count">{{ sec.models.length }}</span>
            <span v-if="sec.group" class="group-ops" @click.stop>
              <n-tooltip>
                <template #trigger>
                  <n-button
                    text
                    type="primary"
                    size="tiny"
                    @click="openModelCreate(sec.group!.id)"
                  >
                    <IconifyIconOnline
                      icon="ri:add-line"
                      class="group-op-icon"
                    />
                  </n-button>
                </template>
                添加模型
              </n-tooltip>
              <n-tooltip>
                <template #trigger>
                  <n-button
                    text
                    type="primary"
                    size="tiny"
                    @click="openGroupEdit(sec.group!)"
                  >
                    <IconifyIconOnline
                      icon="ri:edit-line"
                      class="group-op-icon"
                    />
                  </n-button>
                </template>
                编辑分组
              </n-tooltip>
              <n-popconfirm @positive-click="removeGroup(sec.group!)">
                <template #trigger>
                  <n-tooltip>
                    <template #trigger>
                      <n-button text type="error" size="tiny" @click.stop>
                        <IconifyIconOnline
                          icon="ri:delete-bin-line"
                          class="group-op-icon"
                        />
                      </n-button>
                    </template>
                    删除分组
                  </n-tooltip>
                </template>
                删除分组后模型将移至未分组，确认？
              </n-popconfirm>
            </span>
          </div>
          <div
            v-for="m in sec.models"
            :key="m.id"
            class="model-item"
            :class="{ active: current?.id === m.id }"
            @click="current = m"
          >
            <div class="model-icon-box">
              <IconifyIconOnline
                :icon="m.icon || 'ri:database-2-line'"
                class="model-icon"
                :style="{ color: modelIconColor(m.icon) }"
              />
            </div>
            <div class="model-info">
              <div>
                <b>{{ m.name }}</b>
              </div>
              <div class="model-meta">
                {{ m.code }} · {{ m.fields.length }} 字段
              </div>
            </div>
            <div class="model-actions" @click.stop>
              <n-dropdown
                trigger="click"
                :options="modelRowOptions"
                @select="key => onModelRowSelect(key, m)"
              >
                <n-button text size="small" class="row-more-btn">
                  <IconifyIconOnline
                    icon="ri:more-fill"
                    class="group-more-icon"
                  />
                </n-button>
              </n-dropdown>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="panel field-panel">
      <n-tabs
        v-if="current"
        v-model:value="activeTab"
        type="line"
        class="model-tabs"
        animated
      >
        <n-tab-pane name="fields" tab="模型字段">
          <FieldCards :model="current" :models="models" @changed="load" />
        </n-tab-pane>
        <n-tab-pane name="relations" tab="模型关联">
          <RelationDefs :model="current" :models="models" />
        </n-tab-pane>
        <n-tab-pane name="hooks" tab="触发器">
          <HookPanel :model="current" :models="models" />
        </n-tab-pane>
      </n-tabs>
      <n-empty v-else description="请选择左侧模型" class="empty" />
    </div>

    <n-modal
      v-model:show="groupDialog"
      preset="dialog"
      :title="groupEditing ? '编辑分组' : '新建分组'"
      style="width: 440px"
    >
      <n-form label-placement="left" label-width="90px" class="dialog-form">
        <n-form-item label="编码" required>
          <n-input
            v-model:value="groupForm.code"
            :disabled="!!groupEditing"
            placeholder="小写字母/数字/中划线，如 cloud-resource"
            spellcheck="false"
          />
        </n-form-item>
        <n-form-item label="名称" required>
          <n-input v-model:value="groupForm.name" />
        </n-form-item>
        <n-form-item label="排序">
          <n-input-number v-model:value="groupForm.order" :min="0" />
        </n-form-item>
      </n-form>
      <template #action>
        <n-button @click="groupDialog = false">取消</n-button>
        <n-button type="primary" @click="saveGroup">保存</n-button>
      </template>
    </n-modal>

    <n-modal
      v-model:show="modelDialog"
      preset="dialog"
      :title="modelEditing ? '编辑模型' : '新建模型'"
      :show-icon="false"
      class="model-dialog"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px" class="dialog-form">
        <n-form-item label="编码" required>
          <n-input
            v-model:value="modelForm.code"
            :disabled="!!modelEditing"
            placeholder="小写字母/数字/中划线，如 network_device"
            spellcheck="false"
          />
        </n-form-item>
        <n-form-item label="名称" required>
          <n-input v-model:value="modelForm.name" />
        </n-form-item>
        <n-form-item label="图标">
          <n-popover
            v-model:show="iconPickerShow"
            trigger="click"
            placement="bottom-start"
            :show-arrow="false"
            style="width: 560px; padding: 12px"
          >
            <template #trigger>
              <div class="icon-trigger">
                <div class="icon-box">
                  <IconifyIconOnline
                    v-if="modelForm.icon"
                    :icon="modelForm.icon"
                    class="icon-box-icon"
                    :style="{ color: modelIconColor(modelForm.icon) }"
                  />
                  <IconifyIconOnline
                    v-else
                    icon="ri:image-add-line"
                    class="icon-box-plus"
                  />
                </div>
                <span
                  :class="modelForm.icon ? 'icon-name' : 'icon-placeholder'"
                >
                  {{
                    modelForm.icon
                      ? modelIconLabel(modelForm.icon) || modelForm.icon
                      : "选择图标"
                  }}
                </span>
              </div>
            </template>
            <div class="icon-picker">
              <n-input
                v-model:value="iconKeyword"
                size="small"
                clearable
                placeholder="搜索图标"
              >
                <template #prefix>
                  <IconifyIconOnline icon="ri:search-line" />
                </template>
              </n-input>
              <div class="icon-picker-body">
                <template v-if="filteredIconGroups.length">
                  <div
                    v-for="cat in filteredIconGroups"
                    :key="cat.name"
                    class="icon-cat"
                  >
                    <div class="icon-cat-title">{{ cat.name }}</div>
                    <div class="icon-grid">
                      <div
                        v-for="item in cat.icons"
                        :key="item.icon"
                        class="icon-cell"
                        :class="{ selected: modelForm.icon === item.icon }"
                        @click="pickIcon(item)"
                      >
                        <IconifyIconOnline
                          :icon="item.icon"
                          class="cell-icon"
                          :style="{ color: item.color }"
                        />
                        <div class="cell-label">{{ item.label }}</div>
                      </div>
                    </div>
                  </div>
                </template>
                <div v-else class="icon-empty">无匹配图标</div>
              </div>
              <div class="icon-picker-footer">
                <n-button text size="tiny" @click="clearIcon">
                  清除图标
                </n-button>
              </div>
            </div>
          </n-popover>
        </n-form-item>
        <n-form-item label="分组">
          <n-select
            v-model:value="modelForm.group"
            clearable
            placeholder="未分组"
            :options="[
              { label: '未分组', value: null },
              ...groups.map(g => ({ label: g.name, value: g.id }))
            ]"
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input v-model:value="modelForm.description" />
        </n-form-item>
        <n-form-item v-if="modelEditing" label="展示字段">
          <n-select
            v-model:value="modelForm.display_field"
            clearable
            filterable
            placeholder="默认取唯一字段的值"
            :options="
              modelEditing.fields
                .filter(f => f.is_active)
                .map(f => ({
                  label: `${f.name}（${f.code}）`,
                  value: f.id
                }))
            "
          />
        </n-form-item>
        <div v-if="modelEditing" class="display-field-tip">
          引用、关系图等场景用该字段的值作为实例展示名；不设置则回退为唯一字段
        </div>
      </n-form>
      <template #action>
        <n-button @click="modelDialog = false">取消</n-button>
        <n-button type="primary" @click="saveModel">保存</n-button>
      </template>
    </n-modal>

    <n-modal
      v-model:show="delConfirm"
      preset="dialog"
      title="删除模型"
      style="width: 440px"
    >
      <template v-if="delHasContent">
        <div class="del-warn">
          模型 <b>{{ delTarget?.name }}</b> 包含
          {{ delTarget?.fields.length }} 个字段、
          {{ delTarget?.instance_count ?? 0 }} 个实例，删除后将无法恢复。
        </div>
        <div class="del-tip">
          请输入模型编码 <b>{{ delTarget?.code }}</b> 确认删除：
        </div>
        <n-input
          v-model:value="delCodeInput"
          :placeholder="delTarget?.code"
          spellcheck="false"
        />
      </template>
      <template v-else>
        删除模型 <b>{{ delTarget?.name }}</b
        >，确认？
      </template>
      <template #action>
        <n-button @click="delConfirm = false">取消</n-button>
        <n-button
          type="error"
          :disabled="delHasContent && delCodeInput !== delTarget?.code"
          @click="confirmRemoveModel"
        >
          删除
        </n-button>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.models-layout {
  display: flex;
  gap: 16px;
  /* 60px 导航栏 + 内容区上下 padding，底部留出 16px 空间 */
  height: calc(100vh - 60px - 28px);
}

.panel {
  display: flex;
  flex-direction: column;
  padding: 20px;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.model-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.model-tabs {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

.display-field-tip {
  margin: -12px 0 12px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-secondary, #888);
}

.model-tabs :deep(.n-tab-pane) {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
  padding-top: 4px;
}

.model-tabs :deep(.n-tabs-pane-wrapper) {
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.model-panel {
  flex-shrink: 0;
  width: 340px;
  /* 右 padding 收窄，让滚动条贴近面板右缘 */
  padding-right: 6px;
}

.field-panel {
  flex: 1;
  min-width: 0;
  /* 右 padding 收窄，让滚动条贴近面板右缘 */
  padding-right: 6px;
}

.panel-header {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
  color: var(--text-primary);
}

.header-actions {
  display: flex;
  gap: 8px;
  align-items: center;
}

.model-search {
  width: 140px;
}

.group-more-icon {
  font-size: 18px;
}

.group-block {
  margin-bottom: 4px;
}

.group-header {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 6px 8px;
  font-weight: 600;
  color: var(--text-primary);
  user-select: none;
  border-radius: 6px;
}

.group-header:hover {
  background: var(--primary-light);
}

.group-drag-handle {
  flex-shrink: 0;
  font-size: 14px;
  color: var(--text-muted);
  cursor: grab;
  opacity: 0;
  transition: opacity 0.15s;
}

.group-header:hover .group-drag-handle {
  opacity: 1;
}

.group-drag-handle:active {
  cursor: grabbing;
}

.group-count {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted);
}

.group-ops {
  display: none;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

.group-op-icon {
  font-size: 18px;
}

.group-header:hover .group-ops {
  display: inline-flex;
}

.model-item {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 6px 12px;
  margin-bottom: 2px;
  /* 相对组名缩进一档，体现层级 */
  margin-left: 28px;
  cursor: pointer;
  border-radius: 8px;
  transition: background 0.15s;
}

.model-item:hover {
  background: var(--primary-light);
}

.model-item.active {
  background: var(--primary-mid);
}

.model-icon-box {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  cursor: grab;
  background: #f4f5f9;
  border-radius: 8px;
}

.model-icon-box:active {
  cursor: grabbing;
}

.model-icon {
  width: 20px;
  height: 20px;
  font-size: 20px;
}

.icon-trigger {
  display: inline-flex;
  gap: 10px;
  align-items: center;
  cursor: pointer;
}

.icon-box {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  background: #fafafc;
  border: 1px dashed #d0d0d8;
  border-radius: 8px;
  transition: border-color 0.15s;
}

.icon-trigger:hover .icon-box {
  border-color: #18a058;
}

.icon-box-icon {
  width: 26px;
  height: 26px;
  font-size: 26px;
}

.icon-box-plus {
  font-size: 22px;
  color: #b5b5bd;
}

.icon-name {
  color: #333;
}

.icon-placeholder {
  color: #c2c2c2;
}

.model-info {
  flex: 1;
  min-width: 0;
}

.model-meta {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
}

.model-actions {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  pointer-events: none;
  opacity: 0;
  transition: opacity 0.15s;
}

.model-item:hover .model-actions,
.model-actions:focus-within {
  pointer-events: auto;
  opacity: 1;
}

.empty {
  padding: 60px 0;
}

.del-warn {
  margin-bottom: 10px;
  color: #d03050;
}

.del-tip {
  margin-bottom: 8px;
  color: #666;
}

.dialog-form {
  margin-top: 24px;
}
</style>

<!-- 图标选择器弹层渲染在 body 下，需要全局样式 -->
<style>
.icon-picker-body {
  max-height: 420px;
  margin-top: 10px;
  overflow-y: auto;
}

.icon-cat {
  margin-bottom: 12px;
}

.icon-cat-title {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #333;
}

.icon-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, 66px);
  gap: 4px;
}

.icon-cell {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: center;
  padding: 8px 2px 6px;
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: 6px;
}

.icon-cell:hover {
  background: #f3f3f5;
}

.icon-cell.selected {
  background: #f0faf5;
  border-color: #18a058;
}

.cell-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 26px;
  font-size: 24px;
}

/* 横版文字 logo 限宽，避免撑破格子 */
.cell-icon svg {
  width: auto;
  max-width: 56px;
  height: auto;
  max-height: 24px;
}

.cell-label {
  width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: #666;
  text-align: center;
  white-space: nowrap;
}

.icon-empty {
  padding: 32px 0;
  color: #999;
  text-align: center;
}

.icon-picker-footer {
  margin-top: 8px;
  text-align: right;
}

/* 新建/编辑模型弹窗标题瘦身 */
.model-dialog .n-dialog__title {
  font-size: 15px;
  font-weight: 600;
}
</style>

<style>
/* 拖拽中的占位样式（sortablejs 在拖拽元素上附加的类） */
.group-block.sortable-ghost {
  opacity: 0.4;
}

.model-item.sortable-ghost {
  opacity: 0.4;
}
</style>
