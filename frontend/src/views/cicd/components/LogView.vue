<script setup lang="ts">
import { computed } from "vue";

defineOptions({ name: "LogView" });

const props = withDefaults(
  defineProps<{
    /** 原始日志全文（Jenkins 控制台输出或平台执行日志） */
    text: string;
    emptyText?: string;
  }>(),
  { emptyText: "暂无日志" }
);

const lines = computed(() =>
  cleanLogText(props.text)
    .split("\n")
    .map(raw => {
      const { ts, text: line } = splitTimestamp(raw);
      return { text: line, ts, type: detect(line) };
    })
);

/** 清洗 Jenkins 控制台日志：剥离 Pipeline 步骤的隐藏超链接注解
 * （\x1b[8mha:////…base64…\x1b[0m，Jenkins UI 用来做步骤跳转）和
 * ANSI 颜色/控制码。对累积全文清洗，注解跨轮询分片也能完整剥离。 */
function cleanLogText(raw: string): string {
  return raw
    .replace(/(?:\x1b)?\[8mha:\/\/\/\/[A-Za-z0-9+/=]+(?:\x1b)?\[0m/g, "")
    .replace(/\x1b\[[0-9;]*m/g, "");
}

/** 行首 ISO 时间戳（timestamps 插件，UTC）拆出来转本地时间，单独淡化展示。
 * 只吃掉分隔用的一个空格，保留内容自身的缩进（如 YAML 输出）。 */
const TS_RE = /^\[(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})\.\d+Z\] ?/;

function splitTimestamp(line: string): { ts: string; text: string } {
  const m = line.match(TS_RE);
  if (!m) return { ts: "", text: line };
  const d = new Date(`${m[1]}Z`);
  const ts = Number.isNaN(d.getTime())
    ? m[1].split("T")[1]
    : d.toLocaleTimeString("zh-CN", { hour12: false });
  return { ts, text: line.slice(m[0].length) };
}

/** 参考 veops 日志着色：阶段标题青、流水线步骤灰、命令蓝、INFO 绿、WARN 黄、ERROR 红；
 * 同时识别 Ansible 原生输出格式（PLAY / TASK / ok / changed / skipping / fatal / RECAP）。 */
function detect(line: string) {
  if (/\[Pipeline\] (stage|\{ \()/.test(line) || line.startsWith("[STAGE]"))
    return "stage";
  if (line.includes("[Pipeline]")) return "pipe";

  // Ansible 控制台输出
  if (line.startsWith("PLAY RECAP")) return "recap";
  if (line.startsWith("PLAY [")) return "play";
  if (line.startsWith("TASK [")) return "task";
  if (/^\s*ok: /.test(line)) return "success";
  if (/^\s*changed: /.test(line)) return "changed";
  if (/^\s*skipping: /.test(line)) return "skip";
  if (/^\s*fatal: /.test(line)) return "error";
  if (/^\s*included: /.test(line)) return "info";
  if (/^[^\s:]+ : ok=\d+/.test(line)) return "recap";

  if (line.includes("ERROR") || line.startsWith("ERROR")) return "error";
  if (line.includes("WARN") || line.includes("Warning")) return "warning";
  if (line.startsWith("[CHANGED]")) return "info";
  if (line.startsWith("[OK]")) return "success";
  if (line.startsWith("+") || line.includes("> git") || line.includes("+ git"))
    return "info";
  if (line.startsWith("$ ")) return "info";
  if (line.includes("INFO") || line.includes("started")) return "success";
  return "normal";
}
</script>

<template>
  <table v-if="lines.length > 1 || lines[0]?.text" class="log-table">
    <tbody>
      <tr
        v-for="(line, i) in lines"
        :key="i"
        :class="`log-line log-line-${line.type}`"
      >
        <td class="line-number">{{ i + 1 }}</td>
        <td class="line-content">
          <span v-if="line.ts" class="line-ts">{{ line.ts }}</span
          >{{ line.text }}
        </td>
      </tr>
    </tbody>
  </table>
  <div v-else class="log-empty">{{ emptyText }}</div>
</template>

<style scoped>
.log-table {
  width: 100%;
  border-collapse: collapse;
}

.log-line {
  word-break: break-all;
  white-space: pre-wrap;
}

.line-number {
  width: 48px;
  padding: 0 8px 0 10px;
  color: #5c5c5c;
  text-align: right;
  user-select: none;
  border-right: 1px solid #333;
}

.line-content {
  padding-left: 10px;
}

.line-ts {
  display: inline-block;
  width: 62px;
  margin-right: 10px;
  color: #787878;
  text-align: right;
  user-select: none;
}

.log-line-pipe {
  color: #8c8c8c;
}

.log-line-stage {
  color: #4ec9b0;
  font-weight: 600;
}

.log-line-info {
  color: #569cd6;
}

.log-line-play,
.log-line-task {
  color: #e8e8e8;
  font-weight: 600;
}

.log-line-recap {
  color: #4ec9b0;
  font-weight: 600;
}

.log-line-success {
  color: #75c451;
}

.log-line-changed {
  color: #d7ba7d;
}

.log-line-skip {
  color: #56b6c2;
}

.log-line-warning {
  color: #cca700;
}

.log-line-error {
  color: #f48771;
  background-color: rgba(244, 135, 113, 0.1);
}

.log-empty {
  padding: 40px 0;
  color: #888;
  text-align: center;
}
</style>
