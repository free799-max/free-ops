<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  EditorView,
  keymap,
  lineNumbers,
  placeholder as cmPlaceholder
} from "@codemirror/view";
import { Compartment, EditorState } from "@codemirror/state";
import { defaultKeymap, history, historyKeymap } from "@codemirror/commands";
import {
  HighlightStyle,
  StreamLanguage,
  syntaxHighlighting
} from "@codemirror/language";
import { linter, lintGutter } from "@codemirror/lint";
import { shell } from "@codemirror/legacy-modes/mode/shell";
import { properties } from "@codemirror/legacy-modes/mode/properties";
import { json } from "@codemirror/lang-json";
import { yaml } from "@codemirror/lang-yaml";
import { parseDocument } from "yaml";
import { tags } from "@lezer/highlight";
import { message } from "@/utils/message";
import { copyText } from "@/utils/copy";
import { IconifyIconOnline } from "@/components/ReIcon";

defineOptions({ name: "ShellEditor" });

const props = withDefaults(
  defineProps<{
    modelValue?: string;
    /** 只读：纯展示，无工具栏 */
    readonly?: boolean;
    height?: string;
    /** 语法模式：shell 脚本 / ini 配置（systemd unit、supervisor）/ json / yaml */
    lang?: "shell" | "ini" | "json" | "yaml";
    /** YAML 模式是否启用实时语法校验；Jinja 模板类内容不是合法 YAML，应关闭 */
    lint?: boolean;
    /** 顶部栏标签，默认按 lang 显示 SHELL / INI / JSON / YAML */
    label?: string;
    placeholder?: string;
    /** 示例内容：传入后顶部栏出现「示例」按钮，空文档时点击填入 */
    example?: string;
  }>(),
  {
    modelValue: "",
    readonly: false,
    height: "320px",
    lang: "shell",
    lint: true,
    label: "",
    placeholder: "",
    example: ""
  }
);

const emit = defineEmits<{
  (e: "update:modelValue", v: string): void;
}>();

const containerRef = ref<HTMLDivElement>();
let view: EditorView | null = null;
/** 上次由本组件 emit 的文本，watch 时跳过回声 */
let lastEmitted: string | null = null;

const langCompartment = new Compartment();
const lintCompartment = new Compartment();
const placeholderCompartment = new Compartment();

function langExtension(lang: "shell" | "ini" | "json" | "yaml") {
  if (lang === "json") return json();
  if (lang === "yaml") return yaml();
  return StreamLanguage.define(lang === "ini" ? properties : shell);
}

// YAML 实时语法校验：错误行波浪线 + 行号槽红点
const yamlLinter = linter(view => {
  const doc = parseDocument(view.state.doc.toString());
  return doc.errors.map(e => ({
    from: e.pos?.[0] ?? 0,
    to: e.pos?.[1] ?? (e.pos?.[0] ?? 0) + 1,
    severity: "error" as const,
    message: e.message
  }));
});

function lintExtension(lang: "shell" | "ini" | "json" | "yaml") {
  return lang === "yaml" && props.lint ? [yamlLinter, lintGutter()] : [];
}

const barLabel = computed(
  () =>
    props.label ||
    (props.lang === "ini"
      ? "INI"
      : props.lang === "json"
        ? "JSON"
        : props.lang === "yaml"
          ? "YAML"
          : "SHELL")
);
const barIcon = computed(() =>
  props.lang === "ini"
    ? "ri:file-list-2-line"
    : props.lang === "json"
      ? "ri:braces-line"
      : props.lang === "yaml"
        ? "ri:file-code-line"
        : "ri:terminal-box-line"
);
const placeholderText = computed(
  () => props.placeholder || "可以是一条命令，也可以是多行 Shell 脚本"
);

// 终端风格配色：关键字-紫、命令-亮青、字符串-绿、注释-灰、变量-琥珀、数字-粉
const highlight = HighlightStyle.define([
  { tag: tags.keyword, color: "#c792ea" },
  { tag: tags.atom, color: "#82aaff" },
  { tag: tags.string, color: "#c3e88d" },
  { tag: tags.comment, color: "#676e95", fontStyle: "italic" },
  { tag: tags.variableName, color: "#f78c6c" },
  { tag: tags.number, color: "#ffcb6b" },
  { tag: tags.operator, color: "#89ddff" },
  { tag: tags.punctuation, color: "#8b9cbf" },
  // YAML：键名、纯量值（lezer-yaml 标为 content）、分隔符、锚点/标签
  { tag: tags.propertyName, color: "#82aaff" },
  { tag: tags.content, color: "#c3e88d" },
  { tag: tags.separator, color: "#8b9cbf" },
  { tag: tags.labelName, color: "#f78c6c" },
  { tag: tags.typeName, color: "#c792ea" },
  { tag: tags.meta, color: "#676e95" }
]);

const theme = EditorView.theme({
  "&": {
    height: "100%",
    fontSize: "13px",
    backgroundColor: "#282a36",
    color: "#e2e8f0"
  },
  "&.cm-focused": { outline: "none" },
  ".cm-scroller": {
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
    lineHeight: "1.7"
  },
  ".cm-content": { padding: "10px 0", caretColor: "#f8f8f2" },
  ".cm-gutters": {
    backgroundColor: "#21222c",
    border: "none",
    color: "#6272a4",
    paddingLeft: "6px"
  },
  ".cm-activeLine": { backgroundColor: "rgb(255 255 255 / 4%)" },
  ".cm-activeLineGutter": { backgroundColor: "transparent", color: "#8b9cbf" },
  "&.cm-focused .cm-selectionBackground, .cm-selectionBackground": {
    backgroundColor: "rgb(130 170 255 / 20%)"
  },
  ".cm-cursor": { borderLeftColor: "#f8f8f2" },
  ".cm-tooltip": {
    backgroundColor: "#343746",
    border: "1px solid #44475a",
    borderRadius: "6px"
  }
});

function setDoc(text: string) {
  if (!view) return;
  const cur = view.state.doc.toString();
  if (cur === text) return;
  view.dispatch({ changes: { from: 0, to: cur.length, insert: text } });
}

function fillExample() {
  if (!view || !props.example) return;
  const cur = view.state.doc.toString();
  if (cur.trim()) {
    message("已有内容，请先清空再填入示例", { type: "warning" });
    return;
  }
  view.dispatch({
    changes: { from: 0, to: cur.length, insert: props.example }
  });
  view.focus();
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

onMounted(() => {
  if (!containerRef.value) return;
  const extensions = [
    lineNumbers(),
    history(),
    keymap.of([...defaultKeymap, ...historyKeymap]),
    langCompartment.of(langExtension(props.lang)),
    lintCompartment.of(lintExtension(props.lang)),
    syntaxHighlighting(highlight),
    theme,
    EditorView.updateListener.of(u => {
      if (u.docChanged && !props.readonly) {
        lastEmitted = u.state.doc.toString();
        emit("update:modelValue", lastEmitted);
      }
    })
  ];
  if (props.readonly) {
    extensions.push(
      EditorState.readOnly.of(true),
      EditorView.editable.of(false)
    );
  } else {
    extensions.push(
      placeholderCompartment.of(cmPlaceholder(placeholderText.value))
    );
  }
  view = new EditorView({
    parent: containerRef.value,
    state: EditorState.create({
      doc: props.modelValue || "",
      extensions
    })
  });
});

watch(
  () => props.modelValue,
  v => {
    if (!view) return;
    const text = v || "";
    if (lastEmitted !== null && text === lastEmitted) {
      lastEmitted = null;
      return;
    }
    setDoc(text);
  }
);

watch(
  () => [props.lang, props.lint],
  () => {
    view?.dispatch({
      effects: [
        langCompartment.reconfigure(langExtension(props.lang)),
        lintCompartment.reconfigure(lintExtension(props.lang))
      ]
    });
  }
);

watch(placeholderText, v => {
  if (props.readonly || !view) return;
  view.dispatch({
    effects: placeholderCompartment.reconfigure(cmPlaceholder(v))
  });
});

onBeforeUnmount(() => {
  view?.destroy();
  view = null;
});
</script>

<template>
  <div class="shell-editor" :class="{ readonly }" :style="{ height }">
    <div class="shell-editor-bar">
      <span class="bar-label">
        <IconifyIconOnline :icon="barIcon" />
        {{ barLabel }}
      </span>
      <span class="bar-actions">
        <n-tooltip v-if="example && !readonly" :delay="300">
          <template #trigger>
            <button type="button" class="bar-btn" @click="fillExample">
              <IconifyIconOnline icon="ri:lightbulb-flash-line" />
            </button>
          </template>
          填入示例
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
    <div ref="containerRef" class="shell-editor-body" />
  </div>
</template>

<style scoped>
.shell-editor {
  display: flex;
  flex-direction: column;
  width: 100%;
  overflow: hidden;
  background: #282a36;
  border: 1px solid #44475a;
  border-radius: 8px;
  transition:
    border-color 0.2s,
    box-shadow 0.2s;
}

.shell-editor:focus-within {
  border-color: var(--primary-color, #4f46e5);
  box-shadow: 0 0 0 2px rgb(79 70 229 / 20%);
}

.shell-editor-bar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  height: 30px;
  padding: 0 6px 0 10px;
  background: #21222c;
  border-bottom: 1px solid #343746;
}

.bar-label {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: 11px;
  font-weight: 500;
  color: #6272a4;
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
  color: #6272a4;
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 5px;
  transition:
    color 0.15s,
    background 0.15s;
}

.bar-btn:hover {
  color: #82aaff;
  background: rgb(130 170 255 / 12%);
}

.shell-editor-body {
  flex: 1;
  min-height: 0;
}

.readonly .shell-editor-body {
  opacity: 0.9;
}
</style>
