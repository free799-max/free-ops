<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import { NButton, NPopconfirm, NTag } from "naive-ui";
import type { DataTableColumns } from "naive-ui";
import { VueFlow, useVueFlow } from "@vue-flow/core";
import type { Connection, Edge, Node, NodeMouseEvent } from "@vue-flow/core";
import { Background } from "@vue-flow/background";
import { Controls } from "@vue-flow/controls";
import { MiniMap } from "@vue-flow/minimap";
import dayjs from "dayjs";

import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import "@vue-flow/controls/dist/style.css";
import "@vue-flow/minimap/dist/style.css";

import { message } from "@/utils/message";
import { copyText } from "@/utils/copy";
import {
  createPipeline,
  deletePipeline,
  getPipelines,
  savePipelineAsTemplate,
  updatePipeline,
  type Pipeline
} from "@/api/cicd";
import PipelineNode from "./components/PipelineNode.vue";
import VariablesDrawer from "./components/VariablesDrawer.vue";
import {
  DEFAULT_NODE_CONFIG,
  nodeTypeMap,
  nodeTypes,
  type NodeConfig,
  type PipelineNodeData
} from "./nodeTypes";

defineOptions({ name: "CicdPipelineConfig" });

// ---------------- 流水线列表 ----------------

const pipelines = ref<Pipeline[]>([]);
const listLoading = ref(false);

async function loadPipelines() {
  listLoading.value = true;
  try {
    const res = await getPipelines();
    pipelines.value = res.data || [];
  } finally {
    listLoading.value = false;
  }
}

onMounted(loadPipelines);

const fmtTime = (v: string) =>
  v ? dayjs(v).format("YYYY-MM-DD HH:mm:ss") : "-";

// ---------------- 页面模式：列表 / 设计器 ----------------

const mode = ref<"list" | "design">("list");
const current = ref<Pipeline | null>(null);

// ---------------- 新建流水线 ----------------

const createVisible = ref(false);
const createForm = reactive({ name: "", desc: "" });

function openCreate() {
  createForm.name = "";
  createForm.desc = "";
  createVisible.value = true;
}

async function submitCreate() {
  if (!createForm.name.trim()) {
    message("请填写流水线名称", { type: "warning" });
    return;
  }
  const res = await createPipeline({
    name: createForm.name.trim(),
    description: createForm.desc.trim(),
    graph: { nodes: [], edges: [] }
  });
  createVisible.value = false;
  await loadPipelines();
  openDesigner(res.data);
}

async function removePipeline(row: Pipeline) {
  await deletePipeline(row.id);
  message("已删除", { type: "success" });
  await loadPipelines();
}

const columns: DataTableColumns<Pipeline> = [
  { title: "流水线名称", key: "name", minWidth: 180 },
  {
    title: "描述",
    key: "description",
    minWidth: 220,
    ellipsis: { tooltip: true }
  },
  {
    title: "节点数",
    key: "nodes",
    width: 90,
    render: row =>
      h(NTag, { size: "small" }, () => row.graph?.nodes?.length ?? 0)
  },
  { title: "创建人", key: "created_by_name", width: 110 },
  {
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => fmtTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 150,
    render: row =>
      h("div", { class: "flex gap-2" }, [
        h(
          NButton,
          { size: "small", type: "primary", onClick: () => openDesigner(row) },
          () => "设计"
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => removePipeline(row) },
          {
            trigger: () => h(NButton, { size: "small" }, () => "删除"),
            default: () => "确认删除该流水线？"
          }
        )
      ])
  }
];

// ---------------- 设计器 ----------------

const nodes = ref<Node[]>([]);
const edges = ref<Edge[]>([]);

const { onConnect, addEdges, removeNodes, screenToFlowCoordinate, fitView } =
  useVueFlow();

let nodeSeq = 0;

function openDesigner(record: Pipeline) {
  current.value = record;
  nodes.value = JSON.parse(JSON.stringify(record.graph?.nodes ?? []));
  edges.value = JSON.parse(JSON.stringify(record.graph?.edges ?? []));
  mode.value = "design";
  setTimeout(() => fitView({ padding: 0.2 }), 50);
}

function backToList() {
  mode.value = "list";
  current.value = null;
  loadPipelines();
}

async function savePipeline() {
  if (!current.value) return;
  const graph = {
    nodes: JSON.parse(JSON.stringify(nodes.value)),
    edges: JSON.parse(JSON.stringify(edges.value))
  };
  const res = await updatePipeline(current.value.id, { graph });
  current.value = res.data;
  message("流水线已保存", { type: "success" });
}

// ---------------- 参数配置 ----------------

const varsVisible = ref(false);

function onVarsSaved(savedVars: Pipeline["variables"]) {
  if (current.value) current.value.variables = savedVars;
}

// 节点编辑器中可引用的变量（内置 + 流水线参数）
const availableVars = computed(() => [
  { name: "PIPELINE_ID", desc: "内置：流水线 ID" },
  { name: "PIPELINE_NAME", desc: "内置：流水线名称" },
  ...(current.value?.variables ?? []).map(v => ({
    name: v.name,
    desc:
      (v.label ? `${v.label} · ` : "") +
      (v.type === "cmdb"
        ? `CMDB实例，可用 \${${v.name}.字段编码} 点取属性`
        : v.type)
  }))
]);

async function copyVarRef(name: string) {
  const ok = await copyText(`\${${name}}`);
  if (ok) {
    message(`已复制 \${${name}}`, { type: "success", duration: 1200 });
  } else {
    message("复制失败", { type: "warning" });
  }
}

// ---------------- 存为模板 ----------------
const tplVisible = ref(false);
const tplForm = reactive({ name: "", category: "", description: "" });

function openSaveTemplate() {
  if (!current.value) return;
  tplForm.name = current.value.name;
  tplForm.category = "";
  tplForm.description = current.value.description;
  tplVisible.value = true;
}

async function submitSaveTemplate() {
  if (!current.value) return;
  if (!tplForm.name.trim()) {
    message("请填写模板名称", { type: "warning" });
    return;
  }
  await savePipeline();
  await savePipelineAsTemplate(current.value.id, {
    name: tplForm.name.trim(),
    category: tplForm.category.trim(),
    description: tplForm.description.trim()
  });
  tplVisible.value = false;
  message("已保存为应用模板", { type: "success" });
}

// 拖拽放置节点
function onDragStart(e: DragEvent, code: string) {
  e.dataTransfer?.setData("application/vueflow-node-type", code);
  if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
}

function onDrop(e: DragEvent) {
  const code = e.dataTransfer?.getData("application/vueflow-node-type");
  const metaNode = code ? nodeTypeMap[code] : null;
  if (!metaNode) return;
  const position = screenToFlowCoordinate({ x: e.clientX, y: e.clientY });
  nodes.value.push({
    id: `node_${Date.now()}_${nodeSeq++}`,
    type: "pipelineNode",
    position,
    data: {
      ...DEFAULT_NODE_CONFIG,
      ...metaNode.defaults,
      label: metaNode.name,
      nodeType: metaNode.code
    } satisfies PipelineNodeData
  });
}

// 连线校验：禁止自连、重复连线、成环（保持 DAG，可按流程顺序执行）
function hasPath(from: string, to: string): boolean {
  const adj = new Map<string, string[]>();
  for (const e of edges.value) {
    if (!adj.has(e.source)) adj.set(e.source, []);
    adj.get(e.source)!.push(e.target);
  }
  const queue = [from];
  const visited = new Set<string>();
  while (queue.length) {
    const cur = queue.pop()!;
    if (cur === to) return true;
    if (visited.has(cur)) continue;
    visited.add(cur);
    queue.push(...(adj.get(cur) ?? []));
  }
  return false;
}

function isValidConnection(conn: Connection): boolean {
  if (!conn.source || !conn.target) return false;
  if (conn.source === conn.target) return false;
  if (
    edges.value.some(e => e.source === conn.source && e.target === conn.target)
  )
    return false;
  return !hasPath(conn.target, conn.source);
}

onConnect(conn => {
  if (!isValidConnection(conn)) return;
  addEdges({ ...conn, animated: true });
});

// ---------------- 节点编辑抽屉 ----------------

const editorVisible = ref(false);
const editingId = ref<string | null>(null);
const editForm = reactive<NodeConfig & { label: string; nodeType: string }>({
  label: "",
  nodeType: "",
  ...DEFAULT_NODE_CONFIG
});

const editingMeta = computed(() => nodeTypeMap[editForm.nodeType]);

function onNodeClick({ node }: NodeMouseEvent) {
  editingId.value = node.id;
  Object.assign(editForm, {
    label: node.data?.label ?? "",
    nodeType: node.data?.nodeType ?? "custom",
    script: node.data?.script ?? "",
    timeout: node.data?.timeout ?? DEFAULT_NODE_CONFIG.timeout,
    retries: node.data?.retries ?? 0,
    onFailure: node.data?.onFailure ?? "abort"
  });
  editorVisible.value = true;
}

function saveNodeEdit() {
  const node = nodes.value.find(n => n.id === editingId.value);
  if (!node) return;
  node.data = { ...node.data, ...editForm };
  editorVisible.value = false;
}

function removeEditingNode() {
  if (!editingId.value) return;
  removeNodes([editingId.value]);
  editorVisible.value = false;
}

// ---------------- 自动排列（拓扑分层） ----------------

function autoLayout() {
  if (!nodes.value.length) return;
  const indeg = new Map<string, number>(nodes.value.map(n => [n.id, 0]));
  const adj = new Map<string, string[]>();
  for (const e of edges.value) {
    indeg.set(e.target, (indeg.get(e.target) ?? 0) + 1);
    if (!adj.has(e.source)) adj.set(e.source, []);
    adj.get(e.source)!.push(e.target);
  }
  const depth = new Map<string, number>();
  let frontier = nodes.value.filter(n => (indeg.get(n.id) ?? 0) === 0);
  let d = 0;
  const placed = new Set<string>();
  while (frontier.length) {
    const next: Node[] = [];
    for (const n of frontier) {
      depth.set(n.id, d);
      placed.add(n.id);
      for (const t of adj.get(n.id) ?? []) {
        const tn = nodes.value.find(x => x.id === t);
        if (tn && !depth.has(t)) next.push(tn);
      }
    }
    frontier = next;
    d += 1;
  }
  // 未连通的孤立节点放最后一层
  const orphans = nodes.value.filter(n => !placed.has(n.id));
  orphans.forEach(n => depth.set(n.id, d));

  const perDepth = new Map<number, number>();
  nodes.value = nodes.value.map(n => {
    const level = depth.get(n.id) ?? 0;
    const idx = perDepth.get(level) ?? 0;
    perDepth.set(level, idx + 1);
    return { ...n, position: { x: 60 + level * 230, y: 80 + idx * 110 } };
  });
  setTimeout(() => fitView({ padding: 0.2 }), 50);
}

function clearCanvas() {
  nodes.value = [];
  edges.value = [];
}
</script>

<template>
  <div class="page pipeline-config">
    <!-- 列表模式 -->
    <template v-if="mode === 'list'">
      <div class="list-header">
        <h2>流水线配置</h2>
        <n-button type="primary" size="small" @click="openCreate">
          <template #icon>
            <IconifyIconOnline icon="ri:add-line" />
          </template>
          新建流水线
        </n-button>
      </div>
      <n-data-table
        size="small"
        :columns="columns"
        :data="pipelines"
        :loading="listLoading"
        :pagination="{ pageSize: 15 }"
      />
    </template>

    <!-- 设计器模式 -->
    <template v-else>
      <div class="designer">
        <div class="designer-toolbar">
          <n-button quaternary @click="backToList">
            <template #icon>
              <IconifyIconOnline icon="ri:arrow-left-line" />
            </template>
            返回列表
          </n-button>
          <span class="pipeline-name">{{ current?.name }}</span>
          <div class="toolbar-actions">
            <n-button size="small" @click="autoLayout">自动排列</n-button>
            <n-button size="small" @click="varsVisible = true">参数</n-button>
            <n-popconfirm @positive-click="clearCanvas">
              <template #trigger>
                <n-button size="small">清空画布</n-button>
              </template>
              确认清空全部节点？
            </n-popconfirm>
            <n-button size="small" @click="openSaveTemplate">存为模板</n-button>
            <n-button size="small" type="primary" @click="savePipeline">
              保存
            </n-button>
          </div>
        </div>

        <div class="designer-body">
          <!-- 原子节点面板 -->
          <div class="node-palette">
            <div class="palette-title">原子节点</div>
            <div
              v-for="t in nodeTypes"
              :key="t.code"
              class="palette-item"
              draggable="true"
              :title="t.desc"
              @dragstart="onDragStart($event, t.code)"
            >
              <span class="palette-icon" :style="{ background: t.color }">
                <IconifyIconOnline :icon="t.icon" />
              </span>
              {{ t.name }}
            </div>
            <div class="palette-tip">拖拽节点到画布，按流程顺序连线编排</div>
          </div>

          <!-- 画布 -->
          <div class="flow-canvas" @dragover.prevent @drop="onDrop">
            <VueFlow
              v-model:nodes="nodes"
              v-model:edges="edges"
              :is-valid-connection="isValidConnection"
              :default-viewport="{ zoom: 0.9 }"
              :min-zoom="0.2"
              :max-zoom="2"
              fit-view-on-init
              @node-click="onNodeClick"
            >
              <Background pattern-color="#c0c4cc" :gap="16" />
              <Controls />
              <MiniMap />
              <template #node-pipelineNode="props">
                <PipelineNode v-bind="props" />
              </template>
            </VueFlow>
          </div>
        </div>
      </div>

      <!-- 节点编辑抽屉 -->
      <n-drawer v-model:show="editorVisible" :width="420">
        <n-drawer-content closable>
          <template #header>
            <div class="drawer-header">
              <n-tag :color="{ color: editingMeta?.color }" size="small">
                {{ editingMeta?.name }}
              </n-tag>
              编辑节点
            </div>
          </template>
          <n-form label-placement="top" :show-feedback="false">
            <n-form-item label="节点名称">
              <n-input v-model:value="editForm.label" placeholder="节点名称" />
            </n-form-item>
            <n-form-item label="执行脚本">
              <n-input
                v-model:value="editForm.script"
                type="textarea"
                :autosize="{ minRows: 6, maxRows: 14 }"
                placeholder="#!/bin/bash&#10;请输入节点执行脚本"
              />
            </n-form-item>
            <n-form-item label="超时时间（秒，0 为不限制）">
              <n-input-number v-model:value="editForm.timeout" :min="0" />
            </n-form-item>
            <n-form-item label="失败重试次数">
              <n-input-number
                v-model:value="editForm.retries"
                :min="0"
                :max="5"
              />
            </n-form-item>
            <n-form-item label="失败策略">
              <n-radio-group v-model:value="editForm.onFailure">
                <n-radio value="abort">终止流水线</n-radio>
                <n-radio value="continue">继续后续节点</n-radio>
              </n-radio-group>
            </n-form-item>
            <n-form-item label="可用变量（点击复制，粘贴到脚本中）">
              <div class="var-chips">
                <n-tag
                  v-for="v in availableVars"
                  :key="v.name"
                  size="small"
                  class="var-chip"
                  :title="v.desc"
                  @click="copyVarRef(v.name)"
                >
                  ${{ "{" + v.name + "}" }}
                </n-tag>
                <span v-if="!availableVars.length" class="var-empty">
                  暂无参数，点击工具栏「参数」定义
                </span>
              </div>
            </n-form-item>
          </n-form>
          <template #footer>
            <div class="drawer-footer">
              <n-popconfirm @positive-click="removeEditingNode">
                <template #trigger>
                  <n-button tertiary type="error">删除节点</n-button>
                </template>
                确认删除该节点？
              </n-popconfirm>
              <n-button type="primary" @click="saveNodeEdit">确定</n-button>
            </div>
          </template>
        </n-drawer-content>
      </n-drawer>
      <!-- 参数配置抽屉 -->
      <VariablesDrawer
        v-model:show="varsVisible"
        :pipeline="current"
        @saved="onVarsSaved"
      />
    </template>

    <!-- 新建流水线弹窗 -->
    <n-modal
      v-model:show="createVisible"
      preset="card"
      title="新建流水线"
      style="width: 460px"
    >
      <n-form label-placement="top" :show-feedback="false">
        <n-form-item label="流水线名称" required>
          <n-input
            v-model:value="createForm.name"
            placeholder="如：前端服务-生产发布"
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="createForm.desc"
            type="textarea"
            :autosize="{ minRows: 2 }"
            placeholder="流水线用途说明"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="createVisible = false">取消</n-button>
          <n-button type="primary" @click="submitCreate">创建并设计</n-button>
        </div>
      </template>
    </n-modal>

    <!-- 存为模板弹窗 -->
    <n-modal
      v-model:show="tplVisible"
      preset="card"
      title="存为应用模板"
      style="width: 460px"
    >
      <n-form label-placement="top" :show-feedback="false">
        <n-form-item label="模板名称" required>
          <n-input v-model:value="tplForm.name" placeholder="模板名称" />
        </n-form-item>
        <n-form-item label="分类">
          <n-input
            v-model:value="tplForm.category"
            placeholder="如：前端 / 后端 / 数据"
          />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="tplForm.description"
            type="textarea"
            :autosize="{ minRows: 2 }"
            placeholder="模板用途说明"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="tplVisible = false">取消</n-button>
          <n-button type="primary" @click="submitSaveTemplate">
            保存模板
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.list-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.list-header h2 {
  margin: 0;
}

/* 表格与 CMDB 模型数据页一致：small 尺寸 + 12px 字号，撑满卡片到底部 */
.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.page :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}

.designer {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 150px);
}

.designer-toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  padding-bottom: 12px;
}

.pipeline-name {
  font-size: 15px;
  font-weight: 600;
}

.toolbar-actions {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.designer-body {
  display: flex;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  border: 1px solid var(--el-border-color-light, #e4e7ed);
  border-radius: 8px;
}

.node-palette {
  width: 190px;
  padding: 12px;
  overflow-y: auto;
  background: var(--el-bg-color, #fff);
  border-right: 1px solid var(--el-border-color-light, #e4e7ed);
}

.palette-title {
  margin-bottom: 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-secondary, #909399);
}

.palette-item {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 7px 10px;
  margin-bottom: 8px;
  font-size: 13px;
  cursor: grab;
  background: var(--el-fill-color-light, #f5f7fa);
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 6px;
}

.palette-item:active {
  cursor: grabbing;
}

.palette-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  font-size: 13px;
  color: #fff;
  border-radius: 5px;
}

.palette-tip {
  margin-top: 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--el-text-color-secondary, #909399);
}

.flow-canvas {
  flex: 1;
  min-width: 0;
}

.drawer-header {
  display: flex;
  gap: 8px;
  align-items: center;
}

.var-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.var-chip {
  cursor: pointer;
}

.var-empty {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.drawer-footer,
.modal-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

.drawer-footer {
  justify-content: space-between;
}
</style>
