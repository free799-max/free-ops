<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { onClickOutside } from "@vueuse/core";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import JsonEditor from "@/components/JsonEditor/index.vue";
import { IconifyIconOnline } from "@/components/ReIcon";
import { getInstances, updateInstance, type ModelField } from "@/api/cmdb";
import { fmtCell } from "../fieldFormat";

defineOptions({ name: "CmdbInlineEditCell" });

const props = defineProps<{
  field: ModelField;
  /** 当前值（展示态的格式化也基于它） */
  value: any;
  /** ref 字段的目标实例展示名（来自行的 ref_display） */
  refLabel?: string | null;
  instanceId: number;
  /** 有模型 change 权限时才出现悬停编辑入口 */
  canEdit: boolean;
}>();

const emit = defineEmits<{
  (e: "saved", value: any): void;
}>();

/** password 字段不再存值（在密钥管理维护），禁止行内编辑 */
const editable = computed(
  () => props.canEdit && props.field.field_type !== "password"
);

const editing = ref(false);
const saving = ref(false);
const draft = ref<any>(null);
/** ref 字段的候选实例，进入编辑态时才加载 */
const refOptions = ref<Array<{ id: number; label: string }>>([]);
const jsonEditorRef = ref<{ isValid: () => boolean } | null>(null);

function cloneValue(v: any) {
  if (v === null || v === undefined) return v;
  if (Array.isArray(v)) return [...v];
  if (typeof v === "object") return JSON.parse(JSON.stringify(v));
  return v;
}

/**
 * 把接口原始值归一化为编辑控件需要的格式。
 * 后端 date/datetime 存的是 aware datetime（回显为 ISO 带 Z，如 2024-07-30T16:00:00Z），
 * 而控件按 value-format 解析（yyyy-MM-dd / yyyy-MM-dd'T'HH:mm:ss），
 * 不归一化会让 n-date-picker 解析失败抛错；时区上 ISO 转本地与展示保持一致。
 */
function normalizeForEdit(v: any) {
  const t = props.field.field_type;
  if (v === null || v === undefined || v === "")
    return t === "enum_multi" ? [] : null;
  if (t === "date") return dayjs(v).format("YYYY-MM-DD");
  if (t === "datetime") return dayjs(v).format("YYYY-MM-DDTHH:mm:ss");
  if (t === "time") {
    const s = String(v);
    return /^\d{2}:\d{2}(:\d{2})?$/.test(s) ? s : dayjs(v).format("HH:mm:ss");
  }
  if (t === "enum_multi") return Array.isArray(v) ? [...v] : [];
  return cloneValue(v);
}

/** 归一化后的原值副本，作为「是否改动」的比较基准（与草稿同格式） */
const originalDraft = ref<any>(null);

async function startEdit() {
  if (!editable.value) return;
  draft.value = normalizeForEdit(props.value);
  originalDraft.value = cloneValue(draft.value);
  editing.value = true;
  if (props.field.field_type === "ref" && props.field.ref_model_code) {
    try {
      const res = await getInstances(props.field.ref_model_code, {
        page_size: 500
      });
      refOptions.value = (res.data.list || []).map(i => ({
        id: i.id,
        label: i.display_name
      }));
    } catch {
      refOptions.value = [];
    }
  }
}

function cancelEdit() {
  editing.value = false;
  draft.value = null;
  originalDraft.value = null;
}

/** 草稿与归一化原值是否一致：空串与 null 视为相同；数组忽略顺序；对象按内容比较 */
function isUnchanged() {
  const norm = (v: any) => (v === "" ? null : v);
  const a = norm(draft.value);
  const b = norm(originalDraft.value);
  if (a === b) return true;
  if (a === null || a === undefined || b === null || b === undefined)
    return false;
  if (Array.isArray(a) && Array.isArray(b)) {
    return JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());
  }
  if (typeof a === "object" && typeof b === "object") {
    return JSON.stringify(a) === JSON.stringify(b);
  }
  return false;
}

const rootRef = ref<HTMLElement>();

/** 多行编辑控件（textarea / JSON 编辑器）高度大于单元格，改为在文档流中占位而非绝对定位覆盖 */
const isBlockEditor = computed(
  () => props.field.field_type === "text" || props.field.field_type === "json"
);

/**
 * 点击单元格以外自动保存；值未变化则静默退出编辑。
 * naive-ui 的下拉/日期面板 teleport 到 body（.v-binder-follower-content），
 * 在其中点选不算「点击别处」，否则选个日期就会触发保存。
 */
onClickOutside(
  rootRef,
  () => {
    if (!editing.value || saving.value) return;
    if (isUnchanged()) {
      cancelEdit();
      return;
    }
    save();
  },
  { ignore: [".v-binder-follower-content"] }
);

/** 抽屉切换到另一个实例时退出未完成的编辑 */
watch(
  () => props.instanceId,
  () => cancelEdit()
);

async function save() {
  if (
    props.field.field_type === "json" &&
    jsonEditorRef.value &&
    !jsonEditorRef.value.isValid()
  ) {
    message("JSON 格式不正确", { type: "warning" });
    return;
  }
  const v = draft.value;
  if (
    props.field.required &&
    (v === null ||
      v === undefined ||
      v === "" ||
      (Array.isArray(v) && !v.length))
  ) {
    message(`请输入${props.field.name}`, { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    await updateInstance(props.instanceId, { [props.field.code]: v });
    emit("saved", v);
    editing.value = false;
    message("已保存", { type: "success" });
  } catch (e: any) {
    const detail = e?.response?.data?.data;
    const extra =
      detail && typeof detail === "object"
        ? Object.entries(detail)
            .map(([k, val]) => `${k}: ${val}`)
            .join("; ")
        : "";
    message((e?.message || "保存失败") + (extra ? `（${extra}）` : ""), {
      type: "error"
    });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div ref="rootRef" class="inline-cell">
    <!-- 展示态始终渲染：编辑时仅隐藏（visibility）以保留占位，
         避免 table 因内容变化重算列宽导致整行移位 -->
    <div
      class="cell"
      :class="{
        editable: editable,
        'is-json': field.field_type === 'json',
        hidden: editing && !isBlockEditor,
        gone: editing && isBlockEditor
      }"
    >
      <div
        class="cell-display"
        :title="
          field.field_type === 'password'
            ? '认证密钥请在「密钥管理 - 资源关联」中维护'
            : undefined
        "
      >
        <JsonEditor
          v-if="
            field.field_type === 'json' && value !== null && value !== undefined
          "
          :model-value="value"
          readonly
          height="180px"
        />
        <template v-else>{{ fmtCell(field, value, refLabel) }}</template>
      </div>
      <n-button
        v-if="editable"
        quaternary
        circle
        size="tiny"
        class="edit-btn"
        @click="startEdit"
      >
        <template #icon>
          <n-icon><IconifyIconOnline icon="ri:edit-line" /></n-icon>
        </template>
      </n-button>
    </div>

    <!-- 编辑态：单行控件绝对定位覆盖在展示文本之上（不改变文档流）；
         多行控件（textarea/JSON）在文档流中正常占位 -->
    <div
      v-if="editing"
      class="edit-box"
      :class="{ block: isBlockEditor }"
      @keydown.esc="cancelEdit"
    >
      <div class="edit-control">
        <n-input
          v-if="field.field_type === 'char'"
          v-model:value="draft"
          size="small"
          :placeholder="`请输入${field.name}`"
          @keyup.enter="save"
        />
        <n-input
          v-else-if="field.field_type === 'url'"
          v-model:value="draft"
          size="small"
          placeholder="https://"
          @keyup.enter="save"
        />
        <n-input
          v-else-if="field.field_type === 'text'"
          v-model:value="draft"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 10 }"
          size="small"
          :placeholder="`请输入${field.name}`"
        />
        <n-input-number
          v-else-if="field.field_type === 'int'"
          v-model:value="draft"
          size="small"
          style="width: 100%"
        />
        <n-input-number
          v-else-if="field.field_type === 'float'"
          v-model:value="draft"
          :precision="2"
          size="small"
          style="width: 100%"
        />
        <n-switch
          v-else-if="field.field_type === 'bool'"
          v-model:value="draft"
        />
        <n-date-picker
          v-else-if="field.field_type === 'date'"
          v-model:formatted-value="draft"
          type="date"
          value-format="yyyy-MM-dd"
          size="small"
          style="width: 100%"
        />
        <n-date-picker
          v-else-if="field.field_type === 'datetime'"
          v-model:formatted-value="draft"
          type="datetime"
          value-format="yyyy-MM-dd'T'HH:mm:ss"
          size="small"
          style="width: 100%"
        />
        <n-time-picker
          v-else-if="field.field_type === 'time'"
          v-model:formatted-value="draft"
          value-format="HH:mm:ss"
          size="small"
          style="width: 100%"
        />
        <n-select
          v-else-if="field.field_type === 'enum'"
          v-model:value="draft"
          clearable
          size="small"
          style="width: 100%"
          :options="field.options || []"
        />
        <n-select
          v-else-if="field.field_type === 'enum_multi'"
          v-model:value="draft"
          multiple
          size="small"
          style="width: 100%"
          :options="field.options || []"
        />
        <n-select
          v-else-if="field.field_type === 'ref'"
          v-model:value="draft"
          clearable
          filterable
          size="small"
          style="width: 100%"
          :placeholder="`选择${field.ref_model_code || ''}实例`"
          :options="refOptions.map(o => ({ label: o.label, value: o.id }))"
        />
        <JsonEditor
          v-else-if="field.field_type === 'json'"
          ref="jsonEditorRef"
          v-model="draft"
          height="180px"
        />
      </div>
    </div>
  </div>
</template>

<style scoped>
.inline-cell {
  position: relative;
  width: 100%;
}

.cell {
  display: flex;
  align-items: center;
  /* 与 small 尺寸控件同高，空值时也给覆盖层一个稳定的锚点 */
  min-height: 28px;
}

.cell.is-json {
  align-items: flex-start;
}

/* 编辑时展示内容保留占位但不可见，表格布局完全不参与重算 */
.cell.hidden {
  visibility: hidden;
}

/* 多行编辑控件接管单元格：展示内容整体移除，避免与编辑框叠加占位 */
.cell.gone {
  display: none;
}

.cell-display {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

/* json 编辑器需要完整展示，不做省略 */
.cell.is-json .cell-display {
  overflow: visible;
}

.edit-btn {
  flex-shrink: 0;
  margin-left: 6px;
  opacity: 0;
  transition: opacity 0.15s;
}

.cell.editable:hover .edit-btn {
  opacity: 1;
}

/* 覆盖层：相对单元格定位并垂直居中，宽度严格等于展示文本所占宽度 */
.edit-box {
  position: absolute;
  top: 50%;
  right: 0;
  left: 0;
  z-index: 2;
  display: flex;
  align-items: center;
  transform: translateY(-50%);
}

.edit-control {
  flex: 1;
  min-width: 0;
}

/* 多行控件（textarea/JSON）：不覆盖、不居中，直接在文档流中撑开单元格 */
.edit-box.block {
  position: static;
  transform: none;
}

/* 所有编辑控件都撑满单元格，与展示态同宽，避免切换时长度变化 */
.edit-control :deep(.n-input),
.edit-control :deep(.n-input-number),
.edit-control :deep(.n-select),
.edit-control :deep(.n-date-picker),
.edit-control :deep(.n-time-picker) {
  width: 100%;
}
</style>
