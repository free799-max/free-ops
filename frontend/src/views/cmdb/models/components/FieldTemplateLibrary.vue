<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { message } from "@/utils/message";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  createFieldTemplate,
  deleteFieldTemplate,
  getFieldTemplates,
  updateFieldTemplate,
  type AssetModel,
  type FieldTemplate
} from "@/api/cmdb";
import {
  SELECTABLE_FIELD_TYPES,
  typeColor,
  typeIcon,
  typeLabel,
  type EnumOption
} from "../fieldTypes";
import EnumOptionsEditor from "./EnumOptionsEditor.vue";

const props = defineProps<{
  models: AssetModel[];
}>();

const emit = defineEmits<{
  /** 选用模板：关闭库弹窗，由父组件打开新增字段并填充模板内容 */
  pick: [template: FieldTemplate];
}>();

const show = ref(false);
const templates = ref<FieldTemplate[]>([]);
const loading = ref(false);

function pick(t: FieldTemplate) {
  show.value = false;
  emit("pick", t);
}

async function load() {
  loading.value = true;
  try {
    const res = await getFieldTemplates();
    templates.value = res.data || [];
  } finally {
    loading.value = false;
  }
}

function open() {
  show.value = true;
  keyword.value = "";
  page.value = 1;
  load();
}

defineExpose({ open });

// ---------------- 搜索与分页 ----------------

const keyword = ref("");
const page = ref(1);
const pageSize = 9;

const filtered = computed(() => {
  const kw = keyword.value.trim().toLowerCase();
  if (!kw) return templates.value;
  return templates.value.filter(
    t =>
      t.code.toLowerCase().includes(kw) ||
      t.name.toLowerCase().includes(kw) ||
      (t.description || "").toLowerCase().includes(kw)
  );
});

const paged = computed(() => {
  const start = (page.value - 1) * pageSize;
  return filtered.value.slice(start, start + pageSize);
});

watch(keyword, () => {
  page.value = 1;
});

watch(filtered, list => {
  const maxPage = Math.max(1, Math.ceil(list.length / pageSize));
  if (page.value > maxPage) page.value = maxPage;
});

// ---------------- 模板编辑 ----------------

const editDialog = ref(false);
const editing = ref<FieldTemplate | null>(null);
const form = ref<Partial<FieldTemplate>>({});
/** 枚举选项行式编辑器数据 */
const enumOptions = ref<EnumOption[]>([]);

function openCreate() {
  editing.value = null;
  form.value = {
    field_type: "char",
    required: false,
    unique_in_model: false,
    order: templates.value.length
  };
  enumOptions.value = [];
  editDialog.value = true;
}

function openEdit(t: FieldTemplate) {
  editing.value = t;
  form.value = { ...t };
  enumOptions.value = (t.options || []).map(o => ({
    label: o.label,
    value: o.value
  }));
  editDialog.value = true;
}

/** 从行式编辑器构建枚举选项：过滤空行、label 默认同 value；不合法时提示并返回 null */
function buildEnumOptions(): Array<{ label: string; value: string }> | null {
  const list = enumOptions.value
    .map(o => ({ value: o.value.trim(), label: o.label.trim() }))
    .filter(o => o.value);
  if (!list.length) {
    message("请至少填写一个枚举值", { type: "warning" });
    return null;
  }
  if (new Set(list.map(o => o.value)).size !== list.length) {
    message("枚举值不能重复", { type: "warning" });
    return null;
  }
  return list.map(o => ({ value: o.value, label: o.label || o.value }));
}

async function save() {
  const payload = { ...form.value };
  if (!payload.code?.trim() || !payload.name?.trim()) {
    message("请填写编码和名称", { type: "warning" });
    return;
  }
  if (payload.field_type === "enum" || payload.field_type === "enum_multi") {
    payload.options = buildEnumOptions();
    if (!payload.options) return;
  } else {
    payload.options = null;
  }
  if (payload.field_type !== "ref") {
    payload.ref_model = null;
  } else if (!payload.ref_model) {
    message("请选择引用模型", { type: "warning" });
    return;
  }
  try {
    if (editing.value) {
      await updateFieldTemplate(editing.value.id, payload);
    } else {
      await createFieldTemplate(payload);
    }
    message("已保存", { type: "success" });
    editDialog.value = false;
    await load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  }
}

async function remove(t: FieldTemplate) {
  try {
    await deleteFieldTemplate(t.id);
    message("已删除", { type: "success" });
    await load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

/** 卡片补充信息：枚举选项数 / 引用目标模型 */
function templateMeta(t: FieldTemplate): string {
  if (t.field_type === "ref") return `→ ${t.ref_model_code || "-"}`;
  if (t.field_type === "enum" || t.field_type === "enum_multi") {
    return t.options?.length ? `${t.options.length} 个选项` : "未配置选项";
  }
  return "";
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="card"
    title="公共字段库"
    style="width: 900px"
  >
    <div class="lib-toolbar">
      <n-input
        v-model:value="keyword"
        class="lib-search"
        size="small"
        clearable
        placeholder="搜索编码 / 名称 / 说明"
      >
        <template #prefix>
          <IconifyIconOnline icon="ri:search-line" />
        </template>
      </n-input>
      <span class="lib-tip">模板与模型无关，选用后复制为模型的普通字段</span>
      <n-button type="primary" size="small" @click="openCreate">
        <template #icon>
          <IconifyIconOnline icon="ri:add-line" />
        </template>
        新增模板
      </n-button>
    </div>

    <n-spin :show="loading">
      <div v-if="paged.length" class="tpl-card-grid">
        <div v-for="t in paged" :key="t.id" class="tpl-card">
          <div
            class="card-icon"
            :style="{
              color: typeColor(t.field_type),
              background: typeColor(t.field_type) + '14'
            }"
          >
            <IconifyIconOnline :icon="typeIcon(t.field_type)" />
          </div>
          <div class="card-main">
            <div class="card-title">
              <b class="card-name" :title="t.description">{{ t.name }}</b>
              <span v-if="t.required" class="required-mark" title="必填">
                *
              </span>
              <n-tag v-if="t.unique_in_model" type="warning" size="tiny">
                唯一
              </n-tag>
              <span class="card-actions" @click.stop>
                <n-tooltip>
                  <template #trigger>
                    <n-button
                      text
                      type="primary"
                      size="tiny"
                      @click="openEdit(t)"
                    >
                      <IconifyIconOnline icon="ri:edit-line" class="op-icon" />
                    </n-button>
                  </template>
                  编辑
                </n-tooltip>
                <n-popconfirm @positive-click="remove(t)">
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
                  删除模板不影响已创建的字段，确认？
                </n-popconfirm>
                <n-tooltip>
                  <template #trigger>
                    <n-button
                      text
                      type="primary"
                      size="tiny"
                      class="pick-btn"
                      @click="pick(t)"
                    >
                      <IconifyIconOnline
                        icon="ri:import-line"
                        class="op-icon"
                      />
                    </n-button>
                  </template>
                  选用：复制为模型的新字段
                </n-tooltip>
              </span>
            </div>
            <div class="card-footer">
              <span
                class="type-chip"
                :style="{
                  color: typeColor(t.field_type),
                  background: typeColor(t.field_type) + '14'
                }"
              >
                {{ typeLabel(t.field_type) }}
              </span>
              <code class="card-code">{{ t.code }}</code>
              <span v-if="templateMeta(t)" class="card-meta">
                {{ templateMeta(t) }}
              </span>
            </div>
          </div>
        </div>
      </div>
      <n-empty
        v-else
        :description="keyword ? '没有匹配的模板' : '暂无模板'"
        class="lib-empty"
      />
    </n-spin>

    <div v-if="filtered.length > pageSize" class="lib-pager">
      <n-pagination
        v-model:page="page"
        :item-count="filtered.length"
        :page-size="pageSize"
        size="small"
      />
    </div>

    <n-modal
      v-model:show="editDialog"
      preset="dialog"
      :title="editing ? `编辑模板 ${editing.code}` : '新增模板'"
      style="width: 520px"
    >
      <n-form label-placement="left" label-width="90px" class="dialog-form">
        <n-form-item label="编码" required>
          <n-input
            v-model:value="form.code"
            :disabled="!!editing"
            placeholder="小写字母/数字/下划线"
            spellcheck="false"
          />
        </n-form-item>
        <n-form-item label="名称" required>
          <n-input v-model:value="form.name" placeholder="字段展示名称" />
        </n-form-item>
        <n-form-item label="类型" required>
          <n-select
            v-model:value="form.field_type"
            :disabled="!!editing"
            :options="
              SELECTABLE_FIELD_TYPES.map(t => ({
                label: t.label,
                value: t.value
              }))
            "
          />
        </n-form-item>
        <n-form-item
          v-if="form.field_type === 'enum' || form.field_type === 'enum_multi'"
          label="枚举选项"
          class="enum-form-item"
          required
        >
          <EnumOptionsEditor v-model="enumOptions" />
        </n-form-item>
        <n-form-item v-if="form.field_type === 'ref'" label="引用模型" required>
          <n-select
            v-model:value="form.ref_model"
            :options="models.map(m => ({ label: m.name, value: m.id }))"
          />
        </n-form-item>
        <n-form-item label="约束">
          <div class="flag-switches">
            <span class="flag-item">
              <n-switch v-model:value="form.required" size="small" />
              必填
            </span>
            <span class="flag-item">
              <n-switch v-model:value="form.unique_in_model" size="small" />
              模型内唯一
            </span>
          </div>
        </n-form-item>
        <n-form-item label="说明">
          <n-input
            v-model:value="form.description"
            placeholder="用途说明（可选）"
          />
        </n-form-item>
      </n-form>
      <template #action>
        <n-button @click="editDialog = false">取消</n-button>
        <n-button type="primary" @click="save">保存</n-button>
      </template>
    </n-modal>
  </n-modal>
</template>

<style scoped>
.lib-toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 14px;
}

.lib-search {
  flex-shrink: 0;
  width: 240px;
}

.lib-tip {
  flex: 1;
  font-size: 12px;
  color: var(--text-muted);
}

.tpl-card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
  gap: 12px;
  min-height: 260px;
  padding: 12px;
  background: var(--bg-page);
  border-radius: 12px;
}

.tpl-card {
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

.tpl-card:hover {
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
  border-radius: 9px;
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
  overflow: hidden;
  text-overflow: ellipsis;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
}

.card-meta {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-muted);
}

.card-actions {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  margin-left: auto;
  opacity: 0;
  transition: opacity 0.15s;
}

.tpl-card:hover .card-actions {
  opacity: 1;
}

.op-icon {
  font-size: 16px;
}

.lib-empty {
  padding: 60px 0;
}

.lib-pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}

.dialog-form {
  margin-top: 24px;
}

/* 枚举选项编辑器较高，标签与必填星号一起顶部对齐（label 为 grid 布局，须用 start） */
.enum-form-item :deep(.n-form-item-label) {
  align-content: start;
  align-items: start;
  padding-top: 4px;
}

/* naive 默认 .n-form-item--left-labelled .n-form-item-label .n-form-item-label__asterisk{align-self:end}，需更高优先级覆盖 */
.enum-form-item :deep(.n-form-item-label .n-form-item-label__asterisk) {
  align-self: start;
}

.flag-switches {
  display: flex;
  gap: 16px;
  align-items: center;
}

.flag-item {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: 13px;
  color: var(--text-secondary);
  white-space: nowrap;
}
</style>
