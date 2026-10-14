<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
  type ComponentPublicInstance
} from "vue";
import { message } from "@/utils/message";
import {
  getAppConfigPipelineNodes,
  updateAppConfig,
  type AppConfig,
  type AppStepHook,
  type PipelineNodeItem
} from "@/api/cicd";
import { getNodeMeta, loadAtomicNodes } from "../../pipeline/config/nodeTypes";
import ShellEditor from "@/components/ShellEditor/index.vue";

defineOptions({ name: "StepHooksPanel" });

const props = defineProps<{
  appConfig: AppConfig;
}>();

const emit = defineEmits<{
  saved: [];
}>();

const METHOD_OPTIONS = ["GET", "POST", "PUT", "DELETE"].map(m => ({
  label: m,
  value: m
}));

function deepCopy<T>(v: T): T {
  return JSON.parse(JSON.stringify(v));
}

// ---------------- 流水线节点（分层泳道视图） ----------------

const nodes = ref<PipelineNodeItem[]>([]);
const edges = ref<Array<{ source: string; target: string }>>([]);
const nodesLoading = ref(false);

async function loadNodes() {
  if (!props.appConfig.pipeline) return;
  nodesLoading.value = true;
  try {
    const r = await getAppConfigPipelineNodes(props.appConfig.id);
    nodes.value = r.data?.nodes || [];
    edges.value = r.data?.edges || [];
  } catch (e: any) {
    message(e?.message || "加载流水线节点失败", { type: "error" });
  } finally {
    nodesLoading.value = false;
  }
}

/** 按 level 分组的列（拓扑深度，0 起），列内保持返回顺序 */
const levels = computed(() => {
  const map = new Map<number, PipelineNodeItem[]>();
  for (const n of nodes.value) {
    const col = map.get(n.level) || [];
    col.push(n);
    map.set(n.level, col);
  }
  return [...map.entries()].sort((a, b) => a[0] - b[0]).map(([, v]) => v);
});

const nodeIds = computed(() => new Set(nodes.value.map(n => n.id)));

function nodeLabel(id: string) {
  return nodes.value.find(n => n.id === id)?.label || id;
}

// ---------------- 连线（SVG 层，量卡片 bbox 后画贝塞尔） ----------------

interface CardRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

const scrollRef = ref<HTMLDivElement>();
const canvasRef = ref<HTMLDivElement>();
const cardEls = new Map<string, HTMLElement>();
const chipEls = new Map<string, HTMLElement>();
const cardRects = ref<Record<string, CardRect>>({});
const chipRects = ref<Record<string, CardRect>>({});
const canvasSize = ref({ w: 0, h: 0 });

function setCardRef(id: string, el: Element | ComponentPublicInstance | null) {
  if (el) cardEls.set(id, el as HTMLElement);
  else cardEls.delete(id);
}

function chipKey(nodeId: string, pos: "pre" | "post", i: number) {
  return `${nodeId}:${pos}:${i}`;
}

function setChipRef(key: string, el: Element | ComponentPublicInstance | null) {
  if (el) chipEls.set(key, el as HTMLElement);
  else chipEls.delete(key);
}

/**
 * 沿 offsetParent 链累加 offsetLeft/offsetTop 直到 canvas。
 * offset* 是布局值，不受 transform（弹窗动画）与滚动影响
 */
function offsetInCanvas(el: HTMLElement, canvas: HTMLElement) {
  let x = 0;
  let y = 0;
  let cur: HTMLElement | null = el;
  while (cur && cur !== canvas) {
    x += cur.offsetLeft;
    y += cur.offsetTop;
    cur = cur.offsetParent as HTMLElement | null;
  }
  return { x, y };
}

async function measure() {
  await nextTick();
  const canvas = canvasRef.value;
  if (!canvas) return;
  const cards: Record<string, CardRect> = {};
  cardEls.forEach((el, id) => {
    const { x, y } = offsetInCanvas(el, canvas);
    cards[id] = { x, y, w: el.offsetWidth, h: el.offsetHeight };
  });
  const chips: Record<string, CardRect> = {};
  chipEls.forEach((el, key) => {
    const { x, y } = offsetInCanvas(el, canvas);
    chips[key] = { x, y, w: el.offsetWidth, h: el.offsetHeight };
  });
  cardRects.value = cards;
  chipRects.value = chips;
  canvasSize.value = { w: canvas.scrollWidth, h: canvas.scrollHeight };
}

let resizeObserver: ResizeObserver | null = null;
let rafId = 0;

function scheduleMeasure() {
  cancelAnimationFrame(rafId);
  rafId = requestAnimationFrame(() => measure());
}

// canvas 是 inline-flex，任何卡片/钩子尺寸变化都会改变它的尺寸
watch(
  canvasRef,
  el => {
    resizeObserver?.disconnect();
    resizeObserver = null;
    if (el) {
      resizeObserver = new ResizeObserver(scheduleMeasure);
      resizeObserver.observe(el);
    }
  },
  { flush: "post" }
);

interface EdgePath {
  d: string;
  arrow: boolean;
}

/** 两个元素（卡片/钩子 chip）右缘中点 → 左缘中点的贝塞尔 */
function segPath(a: CardRect, b: CardRect) {
  const x1 = a.x + a.w;
  const y1 = a.y + a.h / 2;
  const x2 = b.x;
  const y2 = b.y + b.h / 2;
  const dx = Math.max(12, (x2 - x1) / 2);
  return `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
}

/** 一行内按视觉顺序的元素链：前置钩子 → 步骤卡片 → 后置钩子 */
function rowChain(id: string): CardRect[] {
  const chain: CardRect[] = [];
  hooksOf(id, "pre").forEach((_, i) => {
    const r = chipRects.value[chipKey(id, "pre", i)];
    if (r) chain.push(r);
  });
  const card = cardRects.value[id];
  if (card) chain.push(card);
  hooksOf(id, "post").forEach((_, i) => {
    const r = chipRects.value[chipKey(id, "post", i)];
    if (r) chain.push(r);
  });
  return chain;
}

const edgePaths = computed<EdgePath[]>(() => {
  const paths: EdgePath[] = [];
  // 行内短连接：前置钩子 → 卡片 → 后置钩子，端点贴边
  for (const node of nodes.value) {
    const chain = rowChain(node.id);
    for (let i = 0; i + 1 < chain.length; i++) {
      paths.push({ d: segPath(chain[i], chain[i + 1]), arrow: false });
    }
  }
  // 列间连线：source 行末元素（有后置钩子时为其最后一片）→ target 行首元素
  for (const e of edges.value) {
    const sChain = rowChain(e.source);
    const tChain = rowChain(e.target);
    const s = sChain[sChain.length - 1];
    const t = tChain[0];
    if (!s || !t) continue;
    paths.push({ d: segPath(s, t), arrow: true });
  }
  return paths;
});

function onWindowResize() {
  measure();
}

// ---------------- 钩子列表（本地副本，整体持久化） ----------------

const hooks = ref<AppStepHook[]>([]);
const saving = ref(false);

watch(
  () => props.appConfig.step_hooks,
  v => {
    hooks.value = deepCopy(v || []);
  },
  { immediate: true, deep: true }
);

function hooksOf(nodeId: string, position: "pre" | "post") {
  return hooks.value.filter(
    h => h.node_id === nodeId && h.position === position
  );
}

const invalidHooks = computed(() =>
  hooks.value.filter(h => !nodeIds.value.has(h.node_id))
);

// 节点 / 钩子变化后卡片位置会变，渲染完成后重算连线
watch([nodes, hooks], measure, { deep: true, flush: "post" });

async function persist(next: AppStepHook[], okMsg = "已保存") {
  hooks.value = next;
  saving.value = true;
  try {
    await updateAppConfig(props.appConfig.id, { step_hooks: next });
    message(okMsg, { type: "success" });
    emit("saved");
  } catch (e: any) {
    hooks.value = deepCopy(props.appConfig.step_hooks || []);
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

function removeHook(hook: AppStepHook) {
  persist(
    hooks.value.filter(h => h !== hook),
    "已删除"
  );
}

/** 编辑弹窗内删除当前钩子：关弹窗后走统一删除逻辑 */
function removeCurrent() {
  if (!editingHook.value) return;
  const target = editingHook.value;
  show.value = false;
  removeHook(target);
}

// ---------------- 添加 / 编辑弹窗 ----------------

interface HeaderRow {
  key: string;
  value: string;
}

interface HookForm {
  node_id: string;
  position: "pre" | "post";
  name: string;
  type: "shell" | "http";
  script: string;
  method: string;
  url: string;
  headers: HeaderRow[];
  body: string;
  on_failure: "abort" | "continue";
  enabled: boolean;
}

const show = ref(false);
const editingHook = ref<AppStepHook | null>(null);

function emptyForm(): HookForm {
  return {
    node_id: "",
    position: "pre",
    name: "",
    type: "shell",
    script: "",
    method: "POST",
    url: "",
    headers: [],
    body: "",
    on_failure: "abort",
    enabled: true
  };
}

const form = ref<HookForm>(emptyForm());

function openAdd(nodeId: string, position: "pre" | "post") {
  editingHook.value = null;
  form.value = { ...emptyForm(), node_id: nodeId, position };
  show.value = true;
}

function openEdit(hook: AppStepHook) {
  editingHook.value = hook;
  form.value = {
    node_id: hook.node_id,
    position: hook.position,
    name: hook.name,
    type: hook.type,
    script: hook.script || "",
    method: hook.method || "POST",
    url: hook.url || "",
    headers: Object.entries(hook.headers || {}).map(([key, value]) => ({
      key,
      value
    })),
    body: hook.body || "",
    on_failure: hook.on_failure,
    enabled: hook.enabled
  };
  show.value = true;
}

function addHeader() {
  form.value.headers.push({ key: "", value: "" });
}

function removeHeader(i: number) {
  form.value.headers.splice(i, 1);
}

async function save() {
  const f = form.value;
  if (!f.name.trim()) {
    message("请填写钩子名称", { type: "warning" });
    return;
  }
  if (f.type === "shell" && !f.script.trim()) {
    message("请填写 Shell 脚本", { type: "warning" });
    return;
  }
  if (f.type === "http" && !/^https?:\/\//.test(f.url.trim())) {
    message("请填写以 http(s):// 开头的 URL", { type: "warning" });
    return;
  }
  const hook: AppStepHook = {
    node_id: f.node_id,
    position: f.position,
    name: f.name.trim(),
    type: f.type,
    on_failure: f.on_failure,
    enabled: f.enabled
  };
  if (f.type === "shell") {
    hook.script = f.script;
  } else {
    hook.method = f.method;
    hook.url = f.url.trim();
    const headers: Record<string, string> = {};
    for (const row of f.headers) {
      if (row.key.trim()) headers[row.key.trim()] = row.value;
    }
    hook.headers = headers;
    hook.body = f.body;
  }
  const next = hooks.value.slice();
  const idx = editingHook.value ? next.indexOf(editingHook.value) : -1;
  if (idx >= 0) next.splice(idx, 1, hook);
  else next.push(hook);
  show.value = false;
  await persist(next);
}

// ---------------- 生命周期 ----------------

onMounted(() => {
  loadNodes();
  loadAtomicNodes();
  window.addEventListener("resize", onWindowResize);
  // 弹窗打开动画 / 首屏布局稳定后补量一次
  nextTick(() => {
    requestAnimationFrame(() => requestAnimationFrame(measure));
  });
  document.fonts?.ready.then(() => measure());
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", onWindowResize);
  resizeObserver?.disconnect();
  resizeObserver = null;
  cancelAnimationFrame(rafId);
});
</script>

<template>
  <div v-if="!appConfig.pipeline" class="no-pipeline">
    未关联流水线，无法配置步骤钩子
  </div>
  <template v-else>
    <n-spin :show="nodesLoading">
      <n-empty
        v-if="!nodesLoading && !nodes.length"
        description="流水线暂无步骤节点"
        size="small"
      />
      <div v-else ref="scrollRef" class="lane-scroll">
        <div ref="canvasRef" class="lane-canvas">
          <svg
            class="lane-edges"
            :width="canvasSize.w"
            :height="canvasSize.h"
          >
            <defs>
              <marker
                id="lane-edge-arrow"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="7"
                markerHeight="7"
                orient="auto-start-reverse"
              >
                <path d="M 0 1 L 9 5 L 0 9 z" class="edge-arrow" />
              </marker>
            </defs>
            <path
              v-for="(p, i) in edgePaths"
              :key="i"
              :d="p.d"
              class="edge-path"
              :marker-end="p.arrow ? 'url(#lane-edge-arrow)' : undefined"
            />
          </svg>
          <div v-for="(col, li) in levels" :key="li" class="lane-column">
            <div v-for="node in col" :key="node.id" class="lane-row">
              <div class="hook-zone pre">
                <button
                  v-if="!hooksOf(node.id, 'pre').length"
                  class="hook-add"
                  title="添加前置钩子"
                  @click="openAdd(node.id, 'pre')"
                >
                  <IconifyIconOnline icon="ri:add-line" />
                </button>
                <n-tooltip
                  v-for="(h, i) in hooksOf(node.id, 'pre')"
                  :key="i"
                  :delay="200"
                >
                  <template #trigger>
                    <div
                      :ref="el => setChipRef(chipKey(node.id, 'pre', i), el)"
                      class="hook-chip"
                      :class="{ disabled: !h.enabled }"
                      @click="openEdit(h)"
                    >
                      <IconifyIconOnline
                        :icon="
                          h.type === 'shell'
                            ? 'ri:terminal-box-line'
                            : 'ri:global-line'
                        "
                      />
                    </div>
                  </template>
                  <div class="chip-tip">
                    <span>{{ h.name }}</span>
                    <span class="chip-tip-info">
                      {{ h.position === "pre" ? "前置" : "后置" }} ·
                      {{ h.on_failure === "abort" ? "失败中止" : "失败继续" }}
                    </span>
                  </div>
                </n-tooltip>
              </div>
              <div
                :ref="el => setCardRef(node.id, el)"
                class="step-card"
                :style="{ '--node-color': getNodeMeta(node.nodeType).color }"
              >
                <span class="node-icon">
                  <IconifyIconOnline :icon="getNodeMeta(node.nodeType).icon" />
                </span>
                <div class="node-text">
                  <div class="node-label">
                    {{ node.label || getNodeMeta(node.nodeType).name }}
                  </div>
                  <div class="node-type">
                    {{ getNodeMeta(node.nodeType).name }}
                  </div>
                </div>
              </div>
              <div class="hook-zone post">
                <n-tooltip
                  v-for="(h, i) in hooksOf(node.id, 'post')"
                  :key="i"
                  :delay="200"
                >
                  <template #trigger>
                    <div
                      :ref="el => setChipRef(chipKey(node.id, 'post', i), el)"
                      class="hook-chip"
                      :class="{ disabled: !h.enabled }"
                      @click="openEdit(h)"
                    >
                      <IconifyIconOnline
                        :icon="
                          h.type === 'shell'
                            ? 'ri:terminal-box-line'
                            : 'ri:global-line'
                        "
                      />
                    </div>
                  </template>
                  <div class="chip-tip">
                    <span>{{ h.name }}</span>
                    <span class="chip-tip-info">
                      {{ h.position === "pre" ? "前置" : "后置" }} ·
                      {{ h.on_failure === "abort" ? "失败中止" : "失败继续" }}
                    </span>
                  </div>
                </n-tooltip>
                <button
                  v-if="!hooksOf(node.id, 'post').length"
                  class="hook-add"
                  title="添加后置钩子"
                  @click="openAdd(node.id, 'post')"
                >
                  <IconifyIconOnline icon="ri:add-line" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </n-spin>

    <div v-if="invalidHooks.length" class="invalid-hooks">
      <div class="invalid-title">已失效钩子（所属节点已被删除）</div>
      <div class="invalid-list">
        <div v-for="(h, i) in invalidHooks" :key="i" class="invalid-chip">
          <IconifyIconOnline
            :icon="h.type === 'shell' ? 'ri:terminal-box-line' : 'ri:global-line'"
            class="chip-icon"
          />
          <span class="chip-name">{{ h.name }}</span>
          <span class="chip-pos">{{ h.position === "pre" ? "前置" : "后置" }}</span>
          <n-popconfirm @positive-click="removeHook(h)">
            <template #trigger>
              <button class="chip-del">×</button>
            </template>
            确认删除钩子「{{ h.name }}」？
          </n-popconfirm>
        </div>
      </div>
    </div>

    <n-modal
      v-model:show="show"
      preset="card"
      :title="editingHook ? '编辑钩子' : '添加钩子'"
      :bordered="false"
      style="width: 760px; max-width: 94vw"
      :segmented="{ content: true }"
    >
      <n-form
        label-placement="left"
        :label-width="80"
        size="small"
        :show-require-mark="false"
      >
        <n-form-item label="所属步骤">
          <span>{{ nodeLabel(form.node_id) }}</span>
        </n-form-item>
        <n-form-item label="名称" :show-require-mark="true">
          <n-input
            v-model:value="form.name"
            placeholder="如 通知钉钉 / 健康检查"
          />
        </n-form-item>
        <n-form-item label="执行时机">
          <n-radio-group v-model:value="form.position" :disabled="!!editingHook">
            <n-radio-button value="pre">步骤前</n-radio-button>
            <n-radio-button value="post">步骤后</n-radio-button>
          </n-radio-group>
        </n-form-item>
        <n-form-item label="类型">
          <n-radio-group v-model:value="form.type">
            <n-radio-button value="shell">Shell 脚本</n-radio-button>
            <n-radio-button value="http">HTTP 请求</n-radio-button>
          </n-radio-group>
        </n-form-item>
        <n-form-item v-if="form.type === 'shell'" :show-require-mark="true">
          <template #label>
            脚本
            <span class="field-hint">可用 ${VAR} 引用发布参数</span>
          </template>
          <ShellEditor
            v-model="form.script"
            lang="shell"
            height="200px"
            placeholder="如 echo &quot;deploying ${ENV}&quot;"
          />
        </n-form-item>
        <template v-else>
          <n-form-item label="请求" :show-require-mark="true">
            <div class="http-line">
              <n-select
                v-model:value="form.method"
                :options="METHOD_OPTIONS"
                style="width: 120px"
              />
              <n-input
                v-model:value="form.url"
                placeholder="https://example.com/hook"
              />
            </div>
          </n-form-item>
          <n-form-item label="Headers">
            <div class="header-rows">
              <div
                v-for="(row, i) in form.headers"
                :key="i"
                class="header-row"
              >
                <n-input v-model:value="row.key" placeholder="Header 名" />
                <n-input v-model:value="row.value" placeholder="Header 值" />
                <n-button
                  text
                  size="small"
                  type="error"
                  @click="removeHeader(i)"
                >
                  删除
                </n-button>
              </div>
              <n-button size="tiny" dashed @click="addHeader">
                添加 Header
              </n-button>
            </div>
          </n-form-item>
          <n-form-item>
            <template #label>
              Body
              <span class="field-hint">可用 ${VAR} 引用发布参数</span>
            </template>
            <ShellEditor
              v-model="form.body"
              lang="json"
              height="160px"
              placeholder="请求体（JSON），可为空"
            />
          </n-form-item>
        </template>
        <n-form-item label="失败策略">
          <n-radio-group v-model:value="form.on_failure">
            <n-radio-button value="abort">失败中止</n-radio-button>
            <n-radio-button value="continue">失败继续</n-radio-button>
          </n-radio-group>
        </n-form-item>
        <n-form-item label="启用">
          <n-switch v-model:value="form.enabled" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-popconfirm v-if="editingHook" @positive-click="removeCurrent">
            <template #trigger>
              <n-button size="small" type="error" secondary>删除</n-button>
            </template>
            确认删除钩子「{{ editingHook?.name }}」？
          </n-popconfirm>
          <span class="footer-spacer" />
          <n-button size="small" @click="show = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </template>
</template>

<style scoped>
.no-pipeline {
  padding: 12px 0;
  font-size: 13px;
  opacity: 0.6;
}

/* ---------------- 分层泳道布局 ---------------- */

.lane-scroll {
  max-height: 420px;
  overflow: auto;
  border: 1px solid var(--n-border-color, #e0e0e6);
  border-radius: 8px;
}

.lane-canvas {
  position: relative;
  display: inline-flex;
  gap: 40px;
  padding: 16px;
}

.lane-edges {
  position: absolute;
  top: 0;
  left: 0;
  z-index: 0;
  pointer-events: none;
}

.edge-path {
  fill: none;
  stroke: #c5cbd6;
  stroke-width: 1.5;
}

.edge-arrow {
  fill: #c5cbd6;
}

.lane-column {
  display: flex;
  flex-direction: column;
  gap: 20px;
  align-items: flex-start;
}

.lane-row {
  display: flex;
  gap: 12px;
  align-items: center;
}

.hook-zone {
  display: flex;
  flex-shrink: 0;
  flex-direction: row;
  flex-wrap: nowrap;
  gap: 6px;
  align-items: center;
}

.hook-zone.pre {
  justify-content: flex-end;
}

/* 步骤卡片：复刻 PipelineNode 的视觉（去掉 @vue-flow Handle） */
.step-card {
  position: relative;
  z-index: 1;
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
  min-width: 150px;
  padding: 8px 14px 8px 10px;
  background: var(--el-bg-color, #fff);
  border: 1px solid var(--node-color);
  border-left: 4px solid var(--node-color);
  border-radius: 8px;
  box-shadow: 0 1px 4px rgb(0 0 0 / 8%);
}

.node-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  font-size: 16px;
  color: #fff;
  background: var(--node-color);
  border-radius: 6px;
}

.node-text {
  line-height: 1.3;
  text-align: left;
}

.node-label {
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary, #303133);
  white-space: nowrap;
}

.node-type {
  font-size: 11px;
  color: var(--el-text-color-secondary, #909399);
}

/* ---------------- 钩子小卡片（紧凑图标模式） ---------------- */

.hook-chip {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  padding: 0;
  font-size: 15px;
  cursor: pointer;
  background: var(--el-bg-color, #fff);
  border: 1px solid var(--n-border-color, #e0e0e6);
  border-radius: 8px;
  transition: border-color 0.15s;
}

.hook-chip:hover {
  border-color: var(--primary-color, #18a058);
}

.hook-chip.disabled {
  opacity: 0.45;
}

/* tooltip 内的名称 + 概要信息 */
.chip-tip {
  display: flex;
  gap: 8px;
  align-items: baseline;
  font-size: 12px;
}

.chip-tip-info {
  font-size: 11px;
  opacity: 0.6;
}

.chip-icon {
  flex-shrink: 0;
  font-size: 13px;
}

.chip-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.chip-pos {
  flex-shrink: 0;
  font-size: 11px;
  opacity: 0.55;
}

.chip-del {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  padding: 0;
  font-size: 12px;
  line-height: 1;
  color: var(--el-text-color-secondary, #909399);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 50%;
}

.chip-del:hover {
  color: #fff;
  background: var(--n-error-color, #d03050);
}

.hook-add {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  padding: 0;
  font-size: 13px;
  color: var(--el-text-color-secondary, #909399);
  cursor: pointer;
  background: var(--el-bg-color, #fff);
  border: 1px dashed var(--n-border-color, #ccc);
  border-radius: 50%;
  transition:
    color 0.15s,
    border-color 0.15s;
}

.hook-add:hover {
  color: var(--primary-color, #18a058);
  border-color: var(--primary-color, #18a058);
}

/* ---------------- 已失效钩子 ---------------- */

.invalid-hooks {
  margin-top: 16px;
  padding-top: 12px;
  border-top: 1px dashed var(--n-border-color, #e0e0e6);
}

.invalid-title {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--n-error-color, #d03050);
}

.invalid-list {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.invalid-chip {
  display: flex;
  gap: 6px;
  align-items: center;
  max-width: 160px;
  padding: 4px 8px;
  font-size: 12px;
  cursor: default;
  background: var(--el-bg-color, #fff);
  border: 1px solid var(--n-border-color, #e0e0e6);
  border-radius: 6px;
  opacity: 0.55;
}

/* ---------------- 编辑弹窗 ---------------- */

.field-hint {
  margin-left: 6px;
  font-size: 12px;
  font-weight: normal;
  opacity: 0.55;
}

.http-line {
  display: flex;
  flex: 1;
  gap: 8px;
}

.header-rows {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 8px;
}

.header-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: flex-end;
}

.footer-spacer {
  flex: 1;
}
</style>
