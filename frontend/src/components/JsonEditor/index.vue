<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { EditorView, keymap, lineNumbers, placeholder } from "@codemirror/view";
import { EditorState } from "@codemirror/state";
import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import { HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { linter, lintGutter } from "@codemirror/lint";
import { json, jsonParseLinter } from "@codemirror/lang-json";
import { tags } from "@lezer/highlight";
import { message } from "@/utils/message";
import { copyText } from "@/utils/copy";
import { IconifyIconOnline } from "@/components/ReIcon";

defineOptions({ name: "JsonEditor" });

const props = withDefaults(
  defineProps<{
    /** JSON 值（对象/数组/标量），null 表示空 */
    modelValue?: any;
    /** 只读：纯展示，无工具栏 */
    readonly?: boolean;
    height?: string;
  }>(),
  { modelValue: null, readonly: false, height: "200px" }
);

const emit = defineEmits<{
  (e: "update:modelValue", v: any): void;
}>();

const containerRef = ref<HTMLDivElement>();
/** 当前内容的语法错误信息（空串表示合法） */
const errorText = ref("");
let view: EditorView | null = null;
/** 上次由本组件 emit 的值，watch 时跳过回声 */
let lastEmitted: any;
let hasEmitted = false;

// 淡雅的语法配色：键-靛蓝、字符串-青绿、数字-琥珀、布尔/null-紫
const highlight = HighlightStyle.define([
  { tag: tags.propertyName, color: "#4f46e5" },
  { tag: tags.string, color: "#0d9488" },
  { tag: tags.number, color: "#d97706" },
  { tag: tags.bool, color: "#9333ea" },
  { tag: tags.null, color: "#9333ea" },
  { tag: tags.punctuation, color: "#94a3b8" }
]);

const theme = EditorView.theme({
  "&": {
    height: "100%",
    fontSize: "13px",
    backgroundColor: "transparent"
  },
  "&.cm-focused": { outline: "none" },
  ".cm-scroller": {
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
    lineHeight: "1.7"
  },
  ".cm-content": { padding: "8px 0" },
  ".cm-gutters": {
    backgroundColor: "transparent",
    border: "none",
    color: "#cbd5e1",
    paddingLeft: "4px"
  },
  ".cm-activeLine": { backgroundColor: "#f8fafc" },
  ".cm-activeLineGutter": { backgroundColor: "transparent", color: "#94a3b8" },
  "&.cm-focused .cm-selectionBackground, .cm-selectionBackground": {
    backgroundColor: "#e0e7ff"
  },
  ".cm-cursor": { borderLeftColor: "#4f46e5" },
  ".cm-lintRange-error": {
    textDecoration: "underline wavy #ef4444 1px",
    textUnderlineOffset: "3px"
  },
  ".cm-tooltip": {
    border: "1px solid #e2e8f0",
    borderRadius: "6px",
    boxShadow: "0 4px 12px rgb(0 0 0 / 8%)"
  }
});

function serialize(value: any): string {
  if (value === null || value === undefined) return "";
  return JSON.stringify(value, null, 2);
}

/** 文本 → 解析并 emit；不合法时仅记录错误，不向外发值 */
function syncFromText(text: string) {
  const trimmed = text.trim();
  if (!trimmed) {
    errorText.value = "";
    lastEmitted = null;
    hasEmitted = true;
    emit("update:modelValue", null);
    return;
  }
  try {
    const value = JSON.parse(trimmed);
    errorText.value = "";
    lastEmitted = value;
    hasEmitted = true;
    emit("update:modelValue", value);
  } catch (e: any) {
    errorText.value = e?.message || "JSON 格式错误";
  }
}

function setDoc(text: string) {
  if (!view) return;
  const cur = view.state.doc.toString();
  if (cur === text) return;
  view.dispatch({ changes: { from: 0, to: cur.length, insert: text } });
}

/** 格式化（美化缩进）；内容不合法时由 lint 与错误条提示 */
function formatDoc() {
  if (!view) return;
  const text = view.state.doc.toString().trim();
  if (!text) return;
  try {
    setDoc(JSON.stringify(JSON.parse(text), null, 2));
  } catch {
    /* 非法内容已有行内与底部错误提示 */
  }
}

/** 压缩为单行 */
function compactDoc() {
  if (!view) return;
  const text = view.state.doc.toString().trim();
  if (!text) return;
  try {
    setDoc(JSON.stringify(JSON.parse(text)));
  } catch {
    /* 同上 */
  }
}

async function copyDoc() {
  if (!view) return;
  const ok = await copyText(view.state.doc.toString());
  if (ok) {
    message("已复制", { type: "success" });
  } else {
    message("复制失败", { type: "warning" });
  }
}

/** 供表单校验调用：当前内容是否为合法 JSON */
function isValid(): boolean {
  if (!view || props.readonly) return true;
  const text = view.state.doc.toString().trim();
  if (!text) return true;
  try {
    JSON.parse(text);
    return true;
  } catch {
    return false;
  }
}

onMounted(() => {
  if (!containerRef.value) return;
  const extensions = [
    lineNumbers(),
    history(),
    keymap.of([...defaultKeymap, ...historyKeymap]),
    json(),
    syntaxHighlighting(highlight),
    theme,
    EditorView.updateListener.of(u => {
      if (u.docChanged && !props.readonly) syncFromText(u.state.doc.toString());
    })
  ];
  if (props.readonly) {
    extensions.push(
      EditorState.readOnly.of(true),
      EditorView.editable.of(false)
    );
  } else {
    extensions.push(
      placeholder('请输入 JSON，如 {"key": "value"}'),
      linter(jsonParseLinter()),
      lintGutter()
    );
  }
  view = new EditorView({
    parent: containerRef.value,
    state: EditorState.create({
      doc: serialize(props.modelValue),
      extensions
    })
  });
});

watch(
  () => props.modelValue,
  v => {
    if (!view) return;
    if (hasEmitted && v === lastEmitted) {
      hasEmitted = false;
      return;
    }
    errorText.value = "";
    setDoc(serialize(v));
  }
);

onBeforeUnmount(() => {
  view?.destroy();
  view = null;
});

defineExpose({ isValid });
</script>

<template>
  <div class="json-editor" :class="{ readonly }" :style="{ height }">
    <div v-if="!readonly" class="json-editor-bar">
      <span class="bar-label">
        <IconifyIconOnline icon="ri:braces-line" />
        JSON
      </span>
      <span class="bar-actions">
        <n-tooltip :delay="300">
          <template #trigger>
            <button type="button" class="bar-btn" @click="formatDoc">
              <IconifyIconOnline icon="ri:magic-line" />
            </button>
          </template>
          格式化
        </n-tooltip>
        <n-tooltip :delay="300">
          <template #trigger>
            <button type="button" class="bar-btn" @click="compactDoc">
              <IconifyIconOnline icon="ri:contract-left-right-line" />
            </button>
          </template>
          压缩为单行
        </n-tooltip>
        <n-tooltip :delay="300">
          <template #trigger>
            <button type="button" class="bar-btn" @click="copyDoc">
              <IconifyIconOnline icon="ri:file-copy-line" />
            </button>
          </template>
          复制
        </n-tooltip>
      </span>
    </div>
    <div ref="containerRef" class="json-editor-body" />
    <div v-if="errorText" class="json-editor-error">
      {{ errorText }}
    </div>
  </div>
</template>

<style scoped>
.json-editor {
  display: flex;
  flex-direction: column;
  width: 100%;
  overflow: hidden;
  background: #fff;
  border: 1px solid rgb(224 224 230);
  border-radius: 8px;
  transition:
    border-color 0.2s,
    box-shadow 0.2s;
}

.json-editor:focus-within {
  border-color: var(--primary-color, #4f46e5);
  box-shadow: 0 0 0 2px rgb(79 70 229 / 10%);
}

.json-editor-bar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  height: 30px;
  padding: 0 6px 0 10px;
  background: #fafafc;
  border-bottom: 1px solid #f1f1f4;
}

.bar-label {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: 11px;
  font-weight: 500;
  color: #a0a3ad;
  letter-spacing: 0.5px;
}

.bar-actions {
  display: inline-flex;
  gap: 2px;
}

.bar-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  padding: 0;
  font-size: 14px;
  color: #8a8f99;
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 5px;
  transition:
    color 0.15s,
    background 0.15s;
}

.bar-btn:hover {
  color: var(--primary-color, #4f46e5);
  background: rgb(79 70 229 / 8%);
}

.json-editor-body {
  flex: 1;
  min-height: 0;
}

.json-editor-error {
  flex-shrink: 0;
  padding: 3px 10px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: #ef4444;
  white-space: nowrap;
  background: #fef2f2;
  border-top: 1px solid #fee2e2;
}
</style>
