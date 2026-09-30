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
import {
  getInstanceRelations,
  type AssetModel,
  type InstanceRelation,
  type InstanceRow
} from "@/api/cmdb";
import { modelNodeSvgUri } from "../../models/modelIcons";

defineOptions({ name: "CmdbRelationsPanel" });

const props = defineProps<{
  /** 要展示关系的实例 id */
  instanceId: number | null;
  model: AssetModel | null;
  /** 当前实例（拓扑图中心节点取 display_name） */
  instance: InstanceRow | null;
}>();

const relations = ref<InstanceRelation[]>([]);
const loading = ref(false);

async function loadRelations() {
  if (!props.instanceId) return;
  loading.value = true;
  try {
    const res = await getInstanceRelations(props.instanceId);
    relations.value = res.data || [];
  } catch {
    message("加载关联关系失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

// ---------------- 关联关系分层图 ----------------

interface GraphNode {
  id: number;
  name: string;
  icon: string | null;
  modelName: string;
  /** 列深度：中心实例为 0，入向（左）为负，出向（右）为正 */
  depth: number;
}

interface GraphEdge {
  relId: number;
  source: number;
  target: number;
  name: string;
  color: string;
  symmetric: boolean;
}

/** 关系类型未配置颜色时的兜底调色板 */
const REL_PALETTE = [
  "#f97316",
  "#0ea5e9",
  "#8b5cf6",
  "#10b981",
  "#ec4899",
  "#f59e0b",
  "#6366f1",
  "#14b8a6"
];

const nodes = ref<GraphNode[]>([]);
const edges = ref<GraphEdge[]>([]);
/** 已展开过入向（左）/ 出向（右）的节点 */
const expandedIn = ref<Set<number>>(new Set());
const expandedOut = ref<Set<number>>(new Set());
/** 正在展开中的节点侧，格式 `${id}:${side}` */
const expandingKey = ref<string | null>(null);

const graphCanvasRef = ref<HTMLDivElement>();
const graphContentRef = ref<HTMLDivElement>();
let resizeObserver: ResizeObserver | null = null;

/** 缩放比例与画布/内容尺寸（内容尺寸为未缩放值） */
const scale = ref(1);
/** 用户手动缩放后不再自动适应，点「适应」或展开/刷新后恢复 */
const userZoomed = ref(false);
const canvasSize = ref({ w: 0, h: 0 });
const contentSize = ref({ w: 0, h: 0 });

function measure() {
  const c = graphCanvasRef.value;
  const n = graphContentRef.value;
  if (c) canvasSize.value = { w: c.clientWidth, h: c.clientHeight };
  if (n) contentSize.value = { w: n.offsetWidth, h: n.offsetHeight };
}

/** 视口尺寸：缩放后内容与画布取大者，保证可滚动且能居中 */
const viewportStyle = computed(() => ({
  width: `${Math.max(contentSize.value.w * scale.value, canvasSize.value.w)}px`,
  height: `${Math.max(contentSize.value.h * scale.value, canvasSize.value.h)}px`
}));

const contentStyle = computed(() => {
  const w = contentSize.value.w * scale.value;
  const h = contentSize.value.h * scale.value;
  return {
    transform: `scale(${scale.value})`,
    left: `${(Math.max(w, canvasSize.value.w) - w) / 2}px`,
    top: `${(Math.max(h, canvasSize.value.h) - h) / 2}px`
  };
});

/** 自动适应：把整个图缩放到画布内完整可见 */
function fitView() {
  userZoomed.value = false;
  measure();
  const { w, h } = contentSize.value;
  const { w: cw, h: ch } = canvasSize.value;
  if (!w || !h || !cw || !ch) return;
  scale.value = Math.min(1, (cw - 48) / w, (ch - 48) / h);
}

function zoomBy(factor: number) {
  userZoomed.value = true;
  scale.value = Math.min(2.5, Math.max(0.1, scale.value * factor));
}

/** 滚轮缩放（沿用旧图谱的交互习惯），拖动滚动条平移 */
function onWheel(e: WheelEvent) {
  zoomBy(e.deltaY < 0 ? 1.12 : 1 / 1.12);
}

/** 取关系中对端（非 base 侧）的节点信息 */
function peerInfo(rel: InstanceRelation, peerIsSource: boolean) {
  return peerIsSource
    ? {
        id: rel.source,
        name: rel.source_display,
        icon: rel.source_model_icon,
        modelName: rel.source_model_name
      }
    : {
        id: rel.target,
        name: rel.target_display,
        icon: rel.target_model_icon,
        modelName: rel.target_model_name
      };
}

function addEdge(rel: InstanceRelation) {
  if (edges.value.some(e => e.relId === rel.id)) return;
  edges.value.push({
    relId: rel.id,
    source: rel.source,
    target: rel.target,
    name: rel.relation_name,
    color: rel.color || REL_PALETTE[edges.value.length % REL_PALETTE.length],
    symmetric: rel.relation_is_symmetric
  });
}

/**
 * 把 base 实例的一跳关系并入图。
 * side="out" 只并入出向（含对称），"in" 只并入入向，"both" 全部。
 * 对端已在图中（回边/环）时只补边、不移动节点。
 */
function mergeRelations(
  baseId: number,
  baseDepth: number,
  rels: InstanceRelation[],
  side: "in" | "out" | "both"
) {
  rels.forEach(rel => {
    if (rel.source === rel.target) return; // 自关联不画
    const out = rel.source === baseId || rel.relation_is_symmetric;
    if (side === "out" && !out) return;
    if (side === "in" && out) return;
    const info = peerInfo(rel, rel.target === baseId);
    if (!nodes.value.some(n => n.id === info.id)) {
      nodes.value.push({
        id: info.id,
        name: info.name,
        icon: info.icon,
        modelName: info.modelName,
        depth: baseDepth + (out ? 1 : -1)
      });
    }
    addEdge(rel);
  });
}

function resetGraph() {
  nodes.value = [];
  edges.value = [];
  expandedIn.value = new Set();
  expandedOut.value = new Set();
  if (!props.instance || !props.instanceId) return;
  nodes.value.push({
    id: props.instanceId,
    name: props.instance.display_name,
    icon: props.model?.icon ?? null,
    modelName: props.model?.name ?? "",
    depth: 0
  });
  mergeRelations(props.instanceId, 0, relations.value, "both");
  // 中心实例的一跳关系已随详情加载，两侧标记为已展开
  expandedIn.value = new Set([props.instanceId]);
  expandedOut.value = new Set([props.instanceId]);
  scheduleLayout();
}

/** 点「+」展开某节点一侧的下一层关联 */
async function expand(node: GraphNode, side: "in" | "out") {
  if (expandingKey.value) return;
  expandingKey.value = `${node.id}:${side}`;
  try {
    const res = await getInstanceRelations(node.id);
    mergeRelations(node.id, node.depth, res.data || [], side);
    if (side === "in") {
      expandedIn.value = new Set([...expandedIn.value, node.id]);
    } else {
      expandedOut.value = new Set([...expandedOut.value, node.id]);
    }
    scheduleLayout();
  } catch {
    message("加载下一层关联失败", { type: "error" });
  } finally {
    expandingKey.value = null;
  }
}

/** 按列深度分组（左负右正），模板按列渲染 */
const columns = computed(() => {
  const map = new Map<number, GraphNode[]>();
  nodes.value.forEach(n => {
    const arr = map.get(n.depth) ?? [];
    arr.push(n);
    map.set(n.depth, arr);
  });
  return [...map.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([depth, ns]) => ({ depth, nodes: ns }));
});

const iconCache = new Map<string, string>();
function nodeIcon(n: GraphNode) {
  const key = `${n.icon}|${n.modelName || n.name}`;
  if (!iconCache.has(key)) {
    iconCache.set(key, modelNodeSvgUri(n.icon, n.modelName || n.name));
  }
  return iconCache.get(key)!;
}

// ---- 连线路径 ----

interface EdgeView {
  key: number;
  d: string;
  color: string;
  symmetric: boolean;
  marker: string;
  labelX: number;
  labelY: number;
  name: string;
}

const edgeViews = ref<EdgeView[]>([]);

/** 边用到的颜色集合，为箭头 marker 着色 */
const markerColors = computed(() => [
  ...new Set(edgeViews.value.filter(e => !e.symmetric).map(e => e.color))
]);

async function scheduleLayout() {
  await nextTick(); // 先渲染新节点
  fitView(); // 可能调整缩放比例
  await nextTick(); // 等缩放生效到 DOM
  updateEdges();
}

function updateEdges() {
  const content = graphContentRef.value;
  if (!content) return;
  const cRect = content.getBoundingClientRect();
  // 坐标统一换算回未缩放空间（SVG/标签随内容一起被 transform 缩放）
  const k = scale.value || 1;
  const port = new Map<number, { left: number; right: number; cy: number }>();
  content
    .querySelectorAll<HTMLElement>(".graph-node[data-node-id]")
    .forEach(el => {
      const r = el.getBoundingClientRect();
      port.set(Number(el.dataset.nodeId), {
        left: (r.left - cRect.left) / k,
        right: (r.right - cRect.left) / k,
        cy: (r.top - cRect.top + r.height / 2) / k
      });
    });
  const depthOf = new Map(nodes.value.map(n => [n.id, n.depth]));
  const pairIdx = new Map<string, number>();
  const views: EdgeView[] = [];
  edges.value.forEach(e => {
    const s = port.get(e.source);
    const t = port.get(e.target);
    if (!s || !t) return;
    const sd = depthOf.get(e.source) ?? 0;
    const td = depthOf.get(e.target) ?? 0;
    const sy = s.cy;
    const ey = t.cy;
    let sx: number;
    let ex: number;
    let c1x: number;
    let c2x: number;
    let c1y = sy;
    let c2y = ey;
    if (td > sd) {
      // 目标在右：源右缘 → 目标左缘
      sx = s.right;
      ex = t.left;
      const dx = Math.max(40, (ex - sx) / 2);
      c1x = sx + dx;
      c2x = ex - dx;
    } else {
      // 回边：源左缘 → 目标右缘；同列时向下绕弯
      sx = s.left;
      ex = t.right;
      const dx = Math.max(40, (sx - ex) / 2);
      c1x = sx - dx;
      c2x = ex + dx;
      if (td === sd) {
        c1y = sy + 90;
        c2y = ey + 90;
      }
    }
    const mx = (sx + 3 * c1x + 3 * c2x + ex) / 8;
    let my = (sy + 3 * c1y + 3 * c2y + ey) / 8;
    // 同一对实例间的多条边，标签纵向错开
    const pk = [e.source, e.target].sort().join("-");
    const idx = pairIdx.get(pk) ?? 0;
    pairIdx.set(pk, idx + 1);
    if (idx > 0) my += (idx % 2 === 0 ? 1 : -1) * 16 * Math.ceil(idx / 2);
    views.push({
      key: e.relId,
      d: `M ${sx} ${sy} C ${c1x} ${c1y}, ${c2x} ${c2y}, ${ex} ${ey}`,
      color: e.color,
      symmetric: e.symmetric,
      marker: `arrow-${e.color.replace("#", "")}`,
      labelX: mx,
      labelY: my,
      name: e.name
    });
  });
  edgeViews.value = views;
}

/**
 * 画布尺寸变化回调：抽屉滑入动画期间尺寸逐帧变化，若每帧都 fitView 会导致图反复缩放抖动，
 * 因此动画期间只同步测量值，等尺寸稳定后再整体适应并重算连线
 */
let resizeTimer: ReturnType<typeof setTimeout> | null = null;
function onCanvasResize() {
  measure();
  if (resizeTimer) clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    resizeTimer = null;
    if (!userZoomed.value) fitView();
    nextTick(updateEdges);
  }, 120);
}

onMounted(async () => {
  await loadRelations();
  await nextTick();
  resizeObserver = new ResizeObserver(onCanvasResize);
  if (graphCanvasRef.value) resizeObserver.observe(graphCanvasRef.value);
  if (graphContentRef.value) resizeObserver.observe(graphContentRef.value);
});

watch(relations, resetGraph);
watch(() => props.instance, resetGraph);

watch(
  () => props.instanceId,
  async (id, oldId) => {
    if (!id || id === oldId) return;
    relations.value = [];
    await loadRelations();
  }
);

onBeforeUnmount(() => {
  if (resizeTimer) clearTimeout(resizeTimer);
  resizeObserver?.disconnect();
  resizeObserver = null;
});
</script>

<template>
  <div class="relations-panel">
    <div class="rel-toolbar">
      <span class="rel-stat">
        {{ relations.length }} 条关联
        <span class="rel-hint">
          点节点「+」按方向展开下一层关联，滚轮缩放
        </span>
      </span>
      <div class="rel-actions">
        <n-button size="small" :loading="loading" @click="loadRelations">
          刷新
        </n-button>
      </div>
    </div>
    <div class="graph-wrap">
      <div ref="graphCanvasRef" class="graph-canvas" @wheel.prevent="onWheel">
        <div class="graph-viewport" :style="viewportStyle">
          <div
            ref="graphContentRef"
            class="graph-content"
            :style="contentStyle"
          >
            <svg class="graph-edges">
              <defs>
                <marker
                  v-for="c in markerColors"
                  :id="`arrow-${c.slice(1)}`"
                  :key="c"
                  markerWidth="9"
                  markerHeight="9"
                  refX="8"
                  refY="4.5"
                  orient="auto"
                  markerUnits="userSpaceOnUse"
                >
                  <path d="M0,0 L9,4.5 L0,9 z" :fill="c" />
                </marker>
              </defs>
              <path
                v-for="e in edgeViews"
                :key="e.key"
                :d="e.d"
                fill="none"
                :stroke="e.color"
                stroke-width="1.6"
                stroke-opacity="0.8"
                :marker-end="e.symmetric ? undefined : `url(#${e.marker})`"
              />
            </svg>
            <div
              v-for="e in edgeViews"
              :key="`label-${e.key}`"
              class="edge-label"
              :style="{
                left: `${e.labelX}px`,
                top: `${e.labelY}px`,
                color: e.color,
                borderColor: e.color
              }"
            >
              {{ e.name }}
            </div>
            <div v-for="col in columns" :key="col.depth" class="graph-col">
              <div
                v-for="node in col.nodes"
                :key="node.id"
                class="graph-node"
                :class="{ center: node.id === instanceId }"
                :data-node-id="node.id"
                :title="node.name"
              >
                <button
                  v-if="node.depth <= 0"
                  class="node-expand left"
                  :disabled="expandedIn.has(node.id) || !!expandingKey"
                  title="展开入向关联（谁关联了它）"
                  @click="expand(node, 'in')"
                >
                  <span
                    v-if="expandingKey === `${node.id}:in`"
                    class="expand-spinner"
                  />
                  <template v-else>+</template>
                </button>
                <img class="node-icon" :src="nodeIcon(node)" alt="" />
                <div class="node-text">
                  <div class="node-name">{{ node.name }}</div>
                  <div v-if="node.modelName" class="node-model">
                    {{ node.modelName }}
                  </div>
                </div>
                <button
                  v-if="node.depth >= 0"
                  class="node-expand right"
                  :disabled="expandedOut.has(node.id) || !!expandingKey"
                  title="展开出向关联（它关联了谁）"
                  @click="expand(node, 'out')"
                >
                  <span
                    v-if="expandingKey === `${node.id}:out`"
                    class="expand-spinner"
                  />
                  <template v-else>+</template>
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
      <div class="graph-zoom">
        <button class="zoom-btn" title="放大" @click="zoomBy(1.25)">+</button>
        <button class="zoom-btn" title="缩小" @click="zoomBy(1 / 1.25)">
          −
        </button>
        <button class="zoom-btn fit" title="适应画布" @click="fitView">
          适应
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.rel-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.rel-stat {
  font-size: 12px;
  color: #94a3b8;
}

.rel-hint {
  margin-left: 8px;
  color: #cbd5e1;
}

.rel-actions {
  display: flex;
  gap: 10px;
}

.graph-wrap {
  position: relative;
  height: calc(100vh - 200px);
  min-height: 420px;
  margin-bottom: 16px;
}

.graph-canvas {
  width: 100%;
  height: 100%;
  overflow: auto;
  /* 隐藏滚动条（保留滚动），避免滚动条出现/消失改变 clientWidth 触发重新适应的往复抖动 */
  scrollbar-width: none;
  background-color: #fbfcfe;
  background-image: radial-gradient(circle, #e2e8f0 1px, transparent 1px);
  background-size: 22px 22px;
  border-radius: 8px;
}

.graph-canvas::-webkit-scrollbar {
  display: none;
}

.graph-viewport {
  position: relative;
}

.graph-content {
  position: absolute;
  display: flex;
  gap: 110px;
  align-items: center;
  box-sizing: border-box;
  padding: 30px 60px;
  transform-origin: 0 0;
}

.graph-zoom {
  position: absolute;
  right: 12px;
  bottom: 12px;
  z-index: 3;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.zoom-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  padding: 0;
  font-size: 15px;
  line-height: 1;
  color: #64748b;
  cursor: pointer;
  background: #fff;
  border: 1px solid #cbd5e1;
  border-radius: 6px;
  box-shadow: 0 1px 3px rgb(15 23 42 / 8%);
}

.zoom-btn.fit {
  width: auto;
  padding: 0 7px;
  font-size: 11px;
}

.zoom-btn:hover {
  color: #3b82f6;
  border-color: #3b82f6;
}

.graph-edges {
  position: absolute;
  inset: 0;
  z-index: 0;
  width: 100%;
  height: 100%;
  overflow: visible;
  pointer-events: none;
}

.edge-label {
  position: absolute;
  z-index: 1;
  padding: 1px 7px;
  font-size: 11px;
  white-space: nowrap;
  pointer-events: none;
  background: #fff;
  border: 1px solid;
  border-radius: 10px;
  opacity: 0.95;
  transform: translate(-50%, -50%);
}

.graph-col {
  z-index: 1;
  display: flex;
  flex-direction: column;
  gap: 24px;
}

.graph-node {
  position: relative;
  display: flex;
  gap: 10px;
  align-items: center;
  width: 180px;
  padding: 10px 12px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
  box-shadow: 0 1px 3px rgb(15 23 42 / 6%);
}

.graph-node.center {
  border-color: #3b82f6;
  box-shadow: 0 2px 8px rgb(59 130 246 / 25%);
}

.node-icon {
  flex-shrink: 0;
  width: 34px;
  height: 34px;
}

.node-text {
  flex: 1;
  min-width: 0;
}

.node-name {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  color: #1e293b;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-model {
  overflow: hidden;
  font-size: 11px;
  color: #94a3b8;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.node-expand {
  position: absolute;
  top: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  padding: 0;
  font-size: 14px;
  line-height: 1;
  color: #64748b;
  cursor: pointer;
  background: #fff;
  border: 1px solid #cbd5e1;
  border-radius: 50%;
  transform: translateY(-50%);
}

.node-expand.left {
  left: -10px;
}

.node-expand.right {
  right: -10px;
}

.node-expand:hover:not(:disabled) {
  color: #3b82f6;
  border-color: #3b82f6;
}

.node-expand:disabled {
  cursor: default;
  opacity: 0.35;
}

.expand-spinner {
  width: 10px;
  height: 10px;
  border: 2px solid #cbd5e1;
  border-top-color: #3b82f6;
  border-radius: 50%;
  animation: rel-spin 0.8s linear infinite;
}

@keyframes rel-spin {
  to {
    transform: rotate(360deg);
  }
}
</style>
