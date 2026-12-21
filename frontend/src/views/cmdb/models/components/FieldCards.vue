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
import Sortable from "sortablejs";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  createFieldGroup,
  deleteField,
  deleteFieldGroup,
  reorderFieldGroups,
  reorderFields,
  updateFieldGroup,
  type AssetModel,
  type FieldTemplate,
  type ModelField,
  type ModelFieldGroup
} from "@/api/cmdb";
import { typeColor, typeIcon, typeLabel } from "../fieldTypes";
import FieldFormModal from "./FieldFormModal.vue";
import FieldTemplateLibrary from "./FieldTemplateLibrary.vue";

const props = defineProps<{
  model: AssetModel;
  models: AssetModel[];
}>();

const emit = defineEmits<{
  changed: [];
}>();

// ---------------- 分节 ----------------

interface Section {
  key: string;
  group: ModelFieldGroup | null;
  name: string;
  fields: ModelField[];
}

const sections = computed<Section[]>(() => {
  const byOrder = (a: ModelField, b: ModelField) => a.order - b.order;
  const list: Section[] = (props.model.field_groups || []).map(g => ({
    key: `g-${g.id}`,
    group: g,
    name: g.name,
    fields: props.model.fields.filter(f => f.group === g.id).sort(byOrder)
  }));
  const ungrouped = props.model.fields
    .filter(f => f.group == null)
    .sort(byOrder);
  if (ungrouped.length || !list.length) {
    list.push({
      key: "ungrouped",
      group: null,
      name: "未分组",
      fields: ungrouped
    });
  }
  return list;
});

// ---------------- 拖拽排序 ----------------

const rootEl = ref<HTMLElement | null>(null);
let sortables: Sortable[] = [];

function destroySortable() {
  sortables.forEach(s => s.destroy());
  sortables = [];
}

/** 还原 sortable 的 DOM 改动，统一由 Vue 依据最新数据重渲染 */
function revertDom(evt: Sortable.SortableEvent) {
  const from = evt.from as HTMLElement;
  from.insertBefore(evt.item, from.children[evt.oldIndex!] ?? null);
}

async function onDragEnd(evt: Sortable.SortableEvent) {
  const fromGroup =
    (evt.from as HTMLElement).dataset.group === "null"
      ? null
      : Number((evt.from as HTMLElement).dataset.group);
  const toGroup =
    (evt.to as HTMLElement).dataset.group === "null"
      ? null
      : Number((evt.to as HTMLElement).dataset.group);
  if (fromGroup === toGroup && evt.oldDraggableIndex === evt.newDraggableIndex)
    return;
  revertDom(evt);

  const sameGroup = fromGroup === toGroup;
  const srcFields = props.model.fields.filter(
    f => (f.group ?? null) === fromGroup
  );
  // 网格里还有「添加字段」等不可拖动元素，oldIndex 会把它们计入，
  // 数据数组只含字段卡片，必须使用 oldDraggableIndex/newDraggableIndex
  const [moved] = srcFields.splice(evt.oldDraggableIndex!, 1);
  const dstFields = sameGroup
    ? srcFields
    : props.model.fields.filter(f => (f.group ?? null) === toGroup);
  dstFields.splice(evt.newDraggableIndex!, 0, moved);

  const affected: Array<[number | null, ModelField[]]> = sameGroup
    ? [[toGroup, dstFields]]
    : [
        [fromGroup, srcFields],
        [toGroup, dstFields]
      ];
  const items = affected.flatMap(([group, arr]) =>
    arr.map((f, i) => ({ id: f.id, group, order: i }))
  );
  // 本地先行更新分组与序号，接口后台提交，失败再回滚刷新
  affected.forEach(([group, arr]) =>
    arr.forEach((f, i) => {
      f.group = group;
      f.order = i;
    })
  );
  try {
    await reorderFields({ model: props.model.id, items });
  } catch (e: any) {
    message(e?.message || "排序保存失败", { type: "error" });
    emit("changed");
  }
}

async function onGroupDragEnd(evt: Sortable.SortableEvent) {
  if (evt.oldDraggableIndex === evt.newDraggableIndex) return;
  revertDom(evt);
  // 就地重排字段分组并同步序号，接口后台提交，失败再回滚刷新
  const fgs = props.model.field_groups || [];
  const [moved] = fgs.splice(evt.oldDraggableIndex!, 1);
  fgs.splice(evt.newDraggableIndex!, 0, moved);
  fgs.forEach((g, i) => (g.order = i));
  try {
    await reorderFieldGroups({
      model: props.model.id,
      items: fgs.map((g, i) => ({ id: g.id, order: i }))
    });
  } catch (e: any) {
    message(e?.message || "分组排序保存失败", { type: "error" });
    emit("changed");
  }
}

function initSortable() {
  destroySortable();
  if (!rootEl.value) return;
  rootEl.value.querySelectorAll<HTMLElement>(".field-card-grid").forEach(el => {
    sortables.push(
      Sortable.create(el, {
        group: "model-fields",
        animation: 150,
        handle: ".card-icon",
        draggable: ".field-card",
        onEnd: onDragEnd
      })
    );
  });
  const sectionList = rootEl.value.querySelector<HTMLElement>(".section-list");
  if (sectionList) {
    sortables.push(
      Sortable.create(sectionList, {
        animation: 150,
        handle: ".section-name",
        draggable: ".field-section.group-draggable",
        onEnd: onGroupDragEnd
      })
    );
  }
}

watch(
  () => props.model,
  () => nextTick(initSortable),
  { flush: "post" }
);
onMounted(() => nextTick(initSortable));
onBeforeUnmount(destroySortable);

// ---------------- 字段分组 ----------------

const fgDialog = ref(false);
const fgName = ref("");
const fgEditing = ref<ModelFieldGroup | null>(null);

function openGroupCreate() {
  fgEditing.value = null;
  fgName.value = "";
  fgDialog.value = true;
}

function openGroupEdit(g: ModelFieldGroup) {
  fgEditing.value = g;
  fgName.value = g.name;
  fgDialog.value = true;
}

async function saveGroup() {
  const name = fgName.value.trim();
  if (!name) {
    message("请填写分组名称", { type: "warning" });
    return;
  }
  try {
    if (fgEditing.value) {
      await updateFieldGroup(fgEditing.value.id, { name });
    } else {
      await createFieldGroup({
        model: props.model.id,
        name,
        order: (props.model.field_groups || []).length
      });
    }
    message("已保存", { type: "success" });
    fgDialog.value = false;
    emit("changed");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  }
}

async function removeGroup(g: ModelFieldGroup) {
  try {
    await deleteFieldGroup(g.id);
    message("已删除，组内字段已移至未分组", { type: "success" });
    emit("changed");
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

// ---------------- 字段编辑 ----------------

const fieldModal = ref<InstanceType<typeof FieldFormModal> | null>(null);
const libRef = ref<InstanceType<typeof FieldTemplateLibrary> | null>(null);

function openCreateFromTemplate(t: FieldTemplate) {
  fieldModal.value?.openCreate(null, {
    code: t.code,
    name: t.name,
    field_type: t.field_type,
    required: t.required,
    unique_in_model: t.unique_in_model,
    ref_model: t.ref_model,
    default: t.default ?? null,
    options: t.options
  });
}

function openFieldCreate(groupId: number | null = null) {
  fieldModal.value?.openCreate(groupId);
}

function openFieldEdit(field: ModelField) {
  fieldModal.value?.openEdit(field);
}

async function removeField(f: ModelField) {
  await deleteField(f.id);
  message("已删除", { type: "success" });
  emit("changed");
}

/** 卡片补充信息：仅引用类型展示目标模型，枚举等与其他类型一致只显示类型徽标+编码 */
function fieldMeta(f: ModelField): string {
  if (f.field_type === "ref") return `→ ${f.ref_model_code || "-"}`;
  return "";
}

/** 枚举完整选项，悬浮在类型徽标上时展示 */
function enumFullText(f: ModelField): string {
  if (
    (f.field_type !== "enum" && f.field_type !== "enum_multi") ||
    !f.options?.length
  )
    return "";
  return f.options.map(o => `${o.label}（${o.value}）`).join("、");
}
</script>

<template>
  <div ref="rootEl" class="field-cards">
    <div class="toolbar">
      <n-button size="small" @click="libRef?.open()">
        <template #icon>
          <IconifyIconOnline icon="ri:archive-line" />
        </template>
        公共字段库
      </n-button>
      <n-button size="small" @click="openGroupCreate">
        <template #icon>
          <IconifyIconOnline icon="ri:folder-add-line" />
        </template>
        新增分组
      </n-button>
      <n-button type="primary" size="small" @click="openFieldCreate(null)">
        <template #icon>
          <IconifyIconOnline icon="ri:add-line" />
        </template>
        新增字段
      </n-button>
    </div>

    <div class="section-list">
      <div
        v-for="sec in sections"
        :key="sec.key"
        class="field-section"
        :class="{ 'group-draggable': sec.group }"
      >
        <div class="section-header">
          <IconifyIconOnline
            :icon="sec.group ? 'ri:folder-2-line' : 'ri:inbox-archive-line'"
            class="section-icon"
          />
          <span class="section-name">{{ sec.name }}</span>
          <span class="section-count">{{ sec.fields.length }}</span>
          <span v-if="sec.group" class="section-ops" @click.stop>
            <n-tooltip>
              <template #trigger>
                <n-button
                  text
                  type="primary"
                  size="tiny"
                  @click="openFieldCreate(sec.group!.id)"
                >
                  <IconifyIconOnline icon="ri:add-line" class="op-icon" />
                </n-button>
              </template>
              添加字段
            </n-tooltip>
            <n-tooltip>
              <template #trigger>
                <n-button
                  text
                  type="primary"
                  size="tiny"
                  @click="openGroupEdit(sec.group!)"
                >
                  <IconifyIconOnline icon="ri:edit-line" class="op-icon" />
                </n-button>
              </template>
              重命名分组
            </n-tooltip>
            <n-popconfirm @positive-click="removeGroup(sec.group!)">
              <template #trigger>
                <n-tooltip>
                  <template #trigger>
                    <n-button text type="error" size="tiny" @click.stop>
                      <IconifyIconOnline
                        icon="ri:delete-bin-line"
                        class="op-icon"
                      />
                    </n-button>
                  </template>
                  删除分组
                </n-tooltip>
              </template>
              删除分组后组内字段将移至未分组，确认？
            </n-popconfirm>
          </span>
        </div>
        <div
          class="field-card-grid"
          :data-group="sec.group ? sec.group.id : 'null'"
        >
          <div
            v-for="f in sec.fields"
            :key="f.id"
            class="field-card"
            :data-field-id="f.id"
          >
            <div
              class="card-icon"
              :style="{
                color: typeColor(f.field_type),
                background: typeColor(f.field_type) + '14'
              }"
            >
              <IconifyIconOnline :icon="typeIcon(f.field_type)" />
            </div>
            <div class="card-main">
              <div class="card-title">
                <b class="card-name">{{ f.name }}</b>
                <span v-if="f.required" class="required-mark" title="必填">
                  *
                </span>
                <n-tag v-if="f.unique_in_model" type="warning" size="tiny">
                  唯一
                </n-tag>
                <span class="card-actions" @click.stop>
                  <n-tooltip>
                    <template #trigger>
                      <n-button
                        text
                        type="primary"
                        size="tiny"
                        @click="openFieldEdit(f)"
                      >
                        <IconifyIconOnline
                          icon="ri:edit-line"
                          class="op-icon"
                        />
                      </n-button>
                    </template>
                    编辑
                  </n-tooltip>
                  <n-popconfirm @positive-click="removeField(f)">
                    <template #trigger>
                      <n-tooltip>
                        <template #trigger>
                          <n-button text type="error" size="tiny" @click.stop>
                            <IconifyIconOnline
                              icon="ri:delete-bin-line"
                              class="op-icon"
                            />
                          </n-button>
                        </template>
                        删除
                      </n-tooltip>
                    </template>
                    删除字段将删除所有实例的该字段值，确认？
                  </n-popconfirm>
                </span>
              </div>
              <div class="card-footer">
                <n-tooltip :disabled="!enumFullText(f)">
                  <template #trigger>
                    <span
                      class="type-chip"
                      :style="{
                        color: typeColor(f.field_type),
                        background: typeColor(f.field_type) + '14'
                      }"
                    >
                      {{ typeLabel(f.field_type) }}
                    </span>
                  </template>
                  {{ enumFullText(f) }}
                </n-tooltip>
                <code class="card-code">{{ f.code }}</code>
                <span v-if="fieldMeta(f)" class="card-meta">
                  {{ fieldMeta(f) }}
                </span>
              </div>
            </div>
          </div>
          <div
            class="add-field-card"
            @click="openFieldCreate(sec.group ? sec.group.id : null)"
          >
            <IconifyIconOnline icon="ri:add-line" class="add-icon" />
            <span>添加字段</span>
          </div>
          <div v-if="!sec.fields.length" class="grid-empty">
            <IconifyIconOnline icon="ri:drag-drop-line" />
            <span>拖拽字段卡片到此处</span>
          </div>
        </div>
      </div>
    </div>

    <n-modal
      v-model:show="fgDialog"
      preset="dialog"
      :title="fgEditing ? '重命名分组' : '新增分组'"
      style="width: 400px"
    >
      <n-form label-placement="left" label-width="90px" class="dialog-form">
        <n-form-item label="分组名称" required>
          <n-input
            v-model:value="fgName"
            placeholder="如 基础信息 / 网络配置"
            @keyup.enter="saveGroup"
          />
        </n-form-item>
      </n-form>
      <template #action>
        <n-button @click="fgDialog = false">取消</n-button>
        <n-button type="primary" @click="saveGroup">保存</n-button>
      </template>
    </n-modal>

    <FieldFormModal
      ref="fieldModal"
      :model="model"
      :models="models"
      @saved="emit('changed')"
    />

    <FieldTemplateLibrary
      ref="libRef"
      :models="models"
      @pick="openCreateFromTemplate"
    />
  </div>
</template>

<style scoped>
.field-cards {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.toolbar {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  justify-content: flex-end;
  margin-bottom: 12px;
}

.section-list {
  flex: 1;
  min-height: 0;
  padding-right: 4px;
  overflow-y: auto;
}

.field-section {
  margin-bottom: 16px;
}

.section-header {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 4px 2px;
  margin-bottom: 8px;
  font-weight: 600;
  color: var(--text-primary);
  user-select: none;
}

.section-icon {
  font-size: 16px;
  color: var(--primary);
}

.section-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.group-draggable .section-name {
  cursor: grab;
}

.group-draggable .section-name:active {
  cursor: grabbing;
}

.section-count {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted);
}

.section-ops {
  display: none;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

.section-header:hover .section-ops {
  display: inline-flex;
}

.op-icon {
  font-size: 16px;
}

.field-card-grid {
  display: grid;
  /* 列宽最小 232px，剩余空间均分，不出现右侧空白 */
  grid-template-columns: repeat(auto-fill, minmax(232px, 1fr));
  gap: 10px;
  min-height: 76px;
  padding: 10px;
  background: var(--bg-page);
  border-radius: 12px;
}

.grid-empty {
  display: flex;
  grid-column: 1 / -1;
  gap: 6px;
  align-items: center;
  justify-content: center;
  min-height: 24px;
  font-size: 12px;
  color: var(--text-muted);
  opacity: 0.65;
}

.grid-empty::before,
.grid-empty::after {
  flex: 0 0 48px;
  content: "";
  border-top: 1px dashed #d0d3dd;
}

.add-field-card {
  display: flex;
  gap: 4px;
  align-items: center;
  justify-content: center;
  min-height: 58px;
  font-size: 13px;
  color: var(--text-muted);
  cursor: pointer;
  border: 1px dashed #d0d3dd;
  border-radius: 10px;
  transition:
    color 0.15s,
    border-color 0.15s,
    background 0.15s;
}

.add-field-card:hover {
  color: var(--primary);
  background: var(--primary-light);
  border-color: rgb(79 70 229 / 45%);
}

.add-icon {
  font-size: 15px;
}

.field-card {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  background: var(--bg-card);
  border: 1px solid transparent;
  border-radius: 10px;
  box-shadow: var(--shadow-sm);
  transition:
    box-shadow 0.15s,
    border-color 0.15s,
    transform 0.15s;
}

.field-card:hover {
  border-color: rgb(79 70 229 / 35%);
  box-shadow: var(--shadow-hover);
  transform: translateY(-1px);
}

.card-icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  font-size: 19px;
  cursor: grab;
  border-radius: 9px;
}

.card-icon:active {
  cursor: grabbing;
}

.card-main {
  flex: 1;
  min-width: 0;
}

.card-title {
  display: flex;
  gap: 4px;
  align-items: center;
  font-size: 13px;
  color: var(--text-primary);
}

.card-name {
  margin-left: 4px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.required-mark {
  flex-shrink: 0;
  font-size: 14px;
  font-weight: 700;
  line-height: 1;
  color: #d03050;
}

.card-footer {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 6px;
  overflow: hidden;
}

.type-chip {
  display: inline-flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  padding: 1px 8px;
  font-size: 12px;
  line-height: 18px;
  border-radius: 999px;
}

.card-code {
  flex-shrink: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
}

.card-meta {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
}

.card-actions {
  display: flex;
  flex-shrink: 0;
  gap: 2px;
  align-items: center;
  margin-left: auto;
  opacity: 0;
  transition: opacity 0.15s;
}

.field-card:hover .card-actions {
  opacity: 1;
}

.dialog-form {
  margin-top: 24px;
}
</style>

<style>
/* 拖拽中的卡片样式（sortablejs 附加到 body 的 ghost） */
.field-card.sortable-ghost {
  opacity: 0.4;
}

.field-card.sortable-chosen {
  box-shadow: 0 4px 16px rgb(0 0 0 / 12%);
}
</style>
