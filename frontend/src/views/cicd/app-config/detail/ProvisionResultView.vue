<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { ProvisionResult, ProvisionResultItem } from "@/api/cicd";
import ShellEditor from "@/components/ShellEditor/index.vue";
import { IconifyIconOnline } from "@/components/ReIcon";

defineOptions({ name: "ProvisionResultView" });

const props = defineProps<{ result: ProvisionResult }>();

/** 展开的结果项（target） */
const expanded = ref<Set<string>>(new Set());

const summary = computed(() => props.result.summary);

const statusTag = computed<"success" | "warning" | "error">(() => {
  if (!summary.value.failed) return "success";
  if (!summary.value.success) return "error";
  return "warning";
});

const statusLabel = computed(() => {
  if (!summary.value.failed) return "执行成功";
  if (!summary.value.success) return "执行失败";
  return "部分成功";
});

/** 比对类叫「有差异」，回写/初始化类叫「已变更」 */
const changedLabel = computed(() =>
  props.result.action === "config_compare" ? "有差异" : "已变更"
);

const isKube = computed(() => props.result.release_type === "kube");

const editorLang = computed<"yaml" | "ini">(() =>
  props.result.release_type === "kube" ? "yaml" : "ini"
);

const compareTitle = computed(() => {
  if (props.result.action === "config_compare") {
    return "差异对比（平台配置 vs 线上配置）";
  }
  if (props.result.action === "service_init") {
    return "下发内容（平台配置 vs 实际下发）";
  }
  return "回写内容（平台原配置 vs 线上配置）";
});

/** 右侧编辑器标题：初始化时是下发到集群的对象 */
const rightLabel = computed(() =>
  props.result.action === "service_init" ? "下发内容" : "线上配置"
);

const summaryText = computed(() => {
  const value = summary.value;
  const changed = value.changed
    ? ` · ${changedLabel.value} ${value.changed}`
    : "";
  return `共 ${value.total} 个目标 · 成功 ${value.success} · 失败 ${value.failed}${changed}`;
});

/** 默认展开失败与有变更的项，其余折叠 */
function initExpanded() {
  expanded.value = new Set(
    props.result.results
      .filter(item => item.status === "failed" || item.changed)
      .map(item => item.target)
  );
}

watch(() => props.result, initExpanded, { immediate: true });

function toggle(target: string) {
  const next = new Set(expanded.value);
  if (next.has(target)) {
    next.delete(target);
  } else {
    next.add(target);
  }
  expanded.value = next;
}

/** diff 行级着色：+ 绿、- 红、@@ 青、### 分段标题、!!! 失败原因 */
function lineClass(text: string) {
  if (text.startsWith("### ")) return "diff-file";
  if (text.startsWith("!!! ")) return "diff-error";
  if (text.startsWith("# ")) return "diff-note";
  if (text.startsWith("+++") || text.startsWith("---")) return "diff-head";
  if (text.startsWith("+")) return "diff-add";
  if (text.startsWith("-")) return "diff-del";
  if (text.startsWith("@@")) return "diff-hunk";
  return "diff-ctx";
}

function diffLines(diff: string) {
  return diff
    .split("\n")
    .map(text => ({ text: text || " ", cls: lineClass(text) }));
}

/** 单资源状态，用于合并展示时的分段标题 */
function stateLabel(item: ProvisionResultItem) {
  if (item.status !== "success") return "失败";
  if (props.result.action === "config_compare") {
    return item.changed ? "有差异" : "一致";
  }
  if (props.result.action === "service_init") {
    return item.changed ? "已下发" : "无变化";
  }
  return item.changed ? "已回写" : "无变化";
}

interface KubeSection {
  label: string;
  state: string;
  tagType: "success" | "warning" | "error";
  note: string;
  error: string;
  lines: { text: string; cls: string }[];
  log: string;
}

/** 容器型：所有资源合并成一段，每资源一个分段（标题用组件渲染，不拼 ### 文本） */
const kubeSections = computed<KubeSection[]>(() =>
  props.result.results.map(item => {
    const failed = item.status !== "success";
    const isInit = props.result.action === "service_init";
    return {
      label: item.target_label || item.target,
      state: stateLabel(item),
      tagType: failed ? "error" : item.changed ? "warning" : "success",
      error: failed ? item.message || "执行失败" : "",
      note: !failed && item.diff ? item.message || "" : "",
      lines:
        !failed && item.diff ? diffLines(item.diff.replace(/\n+$/, "")) : [],
      log: !failed && isInit && item.log ? item.log : ""
    };
  })
);

function itemTagType(item: ProvisionResultItem) {
  return item.status === "success" ? "success" : "error";
}
</script>

<template>
  <div class="provision-result">
    <div class="result-header">
      <n-tag size="small" :type="statusTag" :bordered="false">
        {{ statusLabel }}
      </n-tag>
      <span class="result-summary">{{ summaryText }}</span>
    </div>

    <n-empty
      v-if="!result.results.length"
      description="暂无执行结果"
      size="small"
      style="padding: 20px 0"
    />

    <div v-else-if="isKube" class="kube-merged">
      <section v-for="(sec, i) in kubeSections" :key="i" class="kube-part">
        <header class="kube-part-head">
          <span class="kube-section-name" :title="sec.label">
            {{ sec.label }}
          </span>
          <n-tag size="small" :type="sec.tagType" :bordered="false">
            {{ sec.state }}
          </n-tag>
        </header>
        <pre v-if="sec.lines.length" class="diff-view kube-diff"><div
          v-for="(line, j) in sec.lines"
          :key="j"
          :class="line.cls"
        >{{ line.text }}</div></pre>
        <div v-if="sec.error" class="kube-error">{{ sec.error }}</div>
        <div v-if="sec.note" class="kube-note">{{ sec.note }}</div>
        <pre v-if="sec.log" class="log-view kube-log">{{ sec.log }}</pre>
      </section>
    </div>

    <div v-else class="items">
      <div v-for="item in result.results" :key="item.target" class="item-card">
        <div class="item-head" @click="toggle(item.target)">
          <IconifyIconOnline
            class="item-arrow"
            :class="{ open: expanded.has(item.target) }"
            icon="ri:arrow-right-s-line"
          />
          <span class="item-target" :title="item.target">
            {{ item.target_label || item.target }}
          </span>
          <n-tag size="small" :type="itemTagType(item)" :bordered="false">
            {{ item.status === "success" ? "成功" : "失败" }}
          </n-tag>
          <n-tag
            v-if="item.status === 'success' && item.changed"
            size="small"
            type="warning"
            :bordered="false"
          >
            {{ changedLabel }}
          </n-tag>
          <span v-if="item.message" class="item-msg" :title="item.message">
            {{ item.message }}
          </span>
        </div>

        <div v-if="expanded.has(item.target)" class="item-body">
          <n-alert
            v-if="item.status === 'failed' && item.message"
            type="error"
            :bordered="false"
            class="item-error"
          >
            {{ item.message }}
          </n-alert>

          <template v-if="item.diff">
            <div class="sub-title">{{ compareTitle }}</div>
            <pre class="diff-view"><div
              v-for="(line, i) in diffLines(item.diff)"
              :key="i"
              :class="line.cls"
            >{{ line.text }}</div></pre>
          </template>

          <template v-else-if="item.actual">
            <div class="sub-title">{{ compareTitle }}</div>
            <div class="compare-grid">
              <div>
                <div class="sub-title">平台配置</div>
                <ShellEditor
                  :model-value="item.expected"
                  readonly
                  :lang="editorLang"
                  label="平台配置"
                  height="260px"
                />
              </div>
              <div>
                <div class="sub-title">{{ rightLabel }}</div>
                <ShellEditor
                  :model-value="item.actual"
                  readonly
                  :lang="editorLang"
                  :label="rightLabel"
                  height="260px"
                />
              </div>
            </div>
          </template>

          <template v-if="item.log">
            <div class="sub-title">执行日志</div>
            <pre class="log-view">{{ item.log }}</pre>
          </template>

          <n-empty
            v-if="
              !item.diff &&
              !item.expected &&
              !item.actual &&
              !item.log &&
              item.status === 'success'
            "
            description="无差异"
            size="small"
            style="padding: 12px 0"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.result-header {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 10px;
}

.result-summary {
  font-size: 12px;
  color: var(--text-secondary, #606266);
}

.items {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.item-card {
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.item-head {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 7px 12px;
  cursor: pointer;
  background: rgb(250 250 252 / 80%);
  transition: background 0.15s;
}

.item-head:hover {
  background: rgb(243 243 247 / 90%);
}

.item-arrow {
  flex-shrink: 0;
  font-size: 14px;
  color: #999;
  transition: transform 0.2s;
}

.item-arrow.open {
  transform: rotate(90deg);
}

.item-target {
  flex-shrink: 0;
  max-width: 40%;
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-msg {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-size: 12px;
  color: var(--text-muted, #909399);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.item-body {
  padding: 12px;
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.item-error {
  margin-bottom: 10px;
}

.sub-title {
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-secondary, #606266);
}

.compare-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

.diff-view,
.log-view {
  max-height: 320px;
  padding: 10px 12px;
  margin: 0 0 4px;
  overflow: auto;
  font-family:
    "JetBrains Mono", "Fira Code", "Cascadia Mono", Consolas, "Microsoft YaHei",
    "PingFang SC", monospace;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre;
  background: var(--bg-page, #f6f8fa);
  border-radius: 6px;
}

.diff-head {
  color: var(--text-muted, #909399);
}

.diff-add {
  color: #1a7f37;
  background: rgb(46 160 67 / 12%);
}

.diff-del {
  color: #cf222e;
  background: rgb(248 81 73 / 12%);
}

.diff-hunk {
  color: #0969da;
}

/* 容器型合并展示：所有资源一个连续区块，分段标题走正文字体，diff 走等宽 */
.kube-merged {
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.kube-part + .kube-part {
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.kube-part-head {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 10px;
  background: rgb(250 250 252 / 80%);
  border-bottom: 1px solid var(--n-border-color, #efeff5);
}

.kube-section-name {
  font-family:
    -apple-system, BlinkMacSystemFont, "Segoe UI", "Microsoft YaHei",
    "PingFang SC", sans-serif;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary, #1f2225);
  word-break: break-all;
}

.kube-diff,
.kube-log {
  max-height: none;
  margin: 0;
  border: none;
  border-radius: 0;
}

.kube-note {
  padding: 6px 10px;
  font-size: 12px;
  color: var(--text-muted, #909399);
  background: #fff;
}

.kube-error {
  padding: 8px 10px;
  font-size: 12px;
  line-height: 1.6;
  color: #cf222e;
  white-space: pre-wrap;
  background: rgb(248 81 73 / 10%);
}

.diff-file {
  margin-top: 6px;
  font-weight: 600;
  color: var(--text-color, #1f2225);
  background: rgb(15 23 42 / 5%);
}

.diff-note {
  font-size: 11px;
  font-style: italic;
  color: var(--text-muted, #909399);
}

.diff-error {
  color: #cf222e;
  background: rgb(248 81 73 / 10%);
  white-space: pre-wrap;
}
</style>
