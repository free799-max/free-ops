<script setup lang="ts">
import { computed } from "vue";
import type { LogLine } from "@/api/monitor";

const props = withDefaults(
  defineProps<{ lines: LogLine[]; height?: number; keyword?: string }>(),
  { height: 420, keyword: "" }
);

type LineLevel = "error" | "warn" | "info" | "debug" | "normal";

const LEVEL_RE: Array<[LineLevel, RegExp]> = [
  ["error", /(error|fatal|exception|panic|fail(ed|ure)?)/i],
  ["warn", /\bwarn(ing)?\b/i],
  ["debug", /\b(debug|trace)\b/i],
  ["info", /\b(info|notice)\b/i]
];

function levelOf(text: string): LineLevel {
  for (const [level, pattern] of LEVEL_RE) {
    if (pattern.test(text)) return level;
  }
  return "normal";
}

function clockOf(ts: number): string {
  const date = new Date(ts * 1000);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(
    date.getSeconds()
  )}`;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

function render(line: string): string {
  const escaped = escapeHtml(line);
  const keyword = props.keyword.trim();
  if (!keyword) return escaped;
  const pattern = new RegExp(
    `(${keyword.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`,
    "gi"
  );
  return escaped.replace(pattern, '<mark class="kw">$1</mark>');
}

const rows = computed(() =>
  props.lines.map((line, index) => ({
    key: `${line.ts}-${index}`,
    index: index + 1,
    time: clockOf(line.ts),
    level: levelOf(line.line),
    html: render(line.line)
  }))
);
</script>

<template>
  <div class="log-viewer" :style="{ height: `${height}px` }">
    <div v-if="!rows.length" class="log-empty">暂无日志</div>
    <div
      v-for="row in rows"
      :key="row.key"
      class="log-line"
      :class="`lv-${row.level}`"
    >
      <span class="log-no">{{ row.index }}</span>
      <span class="log-ts">{{ row.time }}</span>
      <!-- eslint-disable-next-line vue/no-v-html -->
      <span class="log-text" v-html="row.html" />
    </div>
  </div>
</template>

<style scoped>
.log-viewer {
  overflow: auto;
  background: #1e1e1e;
  border-radius: 10px;
  padding: 10px 12px;
  font-family: Consolas, "JetBrains Mono", Menlo, monospace;
  font-size: 12.5px;
  line-height: 1.65;
  color: #e8e8e8;
}
.log-line {
  display: flex;
  gap: 10px;
  white-space: pre-wrap;
  word-break: break-all;
  border-left: 2px solid transparent;
  padding-left: 6px;
}
.log-line + .log-line {
  margin-top: 1px;
}
.log-no {
  flex: 0 0 42px;
  text-align: right;
  color: #6b6b6b;
  user-select: none;
}
.log-ts {
  flex: 0 0 64px;
  color: #9a9a9a;
  user-select: none;
}
.log-text {
  flex: 1;
  min-width: 0;
}
.lv-error {
  color: #f07178;
  border-left-color: #f07178;
  background: rgba(240, 113, 120, 0.06);
}
.lv-warn {
  color: #e6c07b;
}
.lv-info {
  color: #b8c7d9;
}
.lv-debug {
  color: #7f8c9b;
}
.log-empty {
  color: #8a8a8a;
  text-align: center;
  padding-top: 80px;
}
:deep(mark.kw) {
  background: rgba(240, 160, 32, 0.35);
  color: #ffe3a3;
  border-radius: 2px;
  padding: 0 1px;
}
</style>
