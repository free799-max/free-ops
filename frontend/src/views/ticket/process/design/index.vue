<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { VueFlow, useVueFlow, MarkerType } from "@vue-flow/core";
import type { Connection, Edge, Node, NodeMouseEvent } from "@vue-flow/core";
import { Background } from "@vue-flow/background";
import { Controls } from "@vue-flow/controls";
import { MiniMap } from "@vue-flow/minimap";

import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import "@vue-flow/controls/dist/style.css";
import "@vue-flow/minimap/dist/style.css";

import { message } from "@/utils/message";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  getProcess,
  updateProcess,
  validateProcess,
  type FormField,
  type TicketProcess
} from "@/api/ticket";
import { getRoles, getUsers } from "@/api/system";
import TicketFlowNode from "./components/TicketFlowNode.vue";

defineOptions({ name: "TicketProcessDesign" });

const route = useRoute();
const router = useRouter();

const processId = Number(route.query.id);

const loading = ref(false);
const process = ref<TicketProcess | null>(null);

// ---------------- 画布 ----------------

const nodes = ref<Node[]>([]);
const edges = ref<Edge[]>([]);

const { onConnect, addEdges, removeNodes, screenToFlowCoordinate, fitView } =
  useVueFlow();

const PALETTE: {
  nodeType: string;
  name: string;
  icon: string;
  cls: string;
}[] = [
  { nodeType: "start", name: "发起", icon: "ri:play-line", cls: "p-start" },
  {
    nodeType: "approval",
    name: "审批",
    icon: "ri:checkbox-circle-line",
    cls: "p-approval"
  },
  { nodeType: "cc", name: "抄送", icon: "ri:mail-send-line", cls: "p-cc" },
  { nodeType: "end", name: "结束", icon: "ri:stop-line", cls: "p-end" }
];

let nodeSeq = 0;

function defaultStructure() {
  nodes.value = [
    {
      id: "start",
      type: "ticketNode",
      position: { x: 260, y: 40 },
      data: { label: "发起", nodeType: "start" }
    },
    {
      id: `approval_${Date.now()}`,
      type: "ticketNode",
      position: { x: 230, y: 160 },
      data: {
        label: "审批",
        nodeType: "approval",
        assigneeType: "user",
        assignees: []
      }
    },
    {
      id: "end",
      type: "ticketNode",
      position: { x: 260, y: 300 },
      data: { label: "结束", nodeType: "end" }
    }
  ];
  edges.value = [];
  // start → approval → end
  const a = nodes.value[1];
  edges.value = [makeEdge("start", a.id), makeEdge(a.id, "end")];
}

function makeEdge(source: string, target: string): Edge {
  return {
    id: `e-${source}-${target}`,
    source,
    target,
    type: "smoothstep",
    markerEnd: MarkerType.ArrowClosed
  };
}

async function load() {
  if (!processId) {
    message("缺少流程 id", { type: "error" });
    router.push("/ticket/process");
    return;
  }
  loading.value = true;
  try {
    const res = await getProcess(processId);
    process.value = res.data;
    const structure = res.data?.structure;
    if (structure?.nodes?.length) {
      nodes.value = structure.nodes.map((n: any) => ({
        type: "ticketNode",
        ...n
      }));
      edges.value = (structure.edges || []).map((e: any) => ({
        type: "smoothstep",
        markerEnd: MarkerType.ArrowClosed,
        ...e
      }));
    } else {
      defaultStructure();
    }
    formFields.value = JSON.parse(JSON.stringify(res.data?.form_fields ?? []));
    setTimeout(() => fitView({ padding: 0.2 }), 50);
  } catch {
    message("加载流程失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

// 拖拽放置节点
function onDragStart(e: DragEvent, nodeType: string) {
  e.dataTransfer?.setData("application/vueflow-node-type", nodeType);
  if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
}

function onDrop(e: DragEvent) {
  const nodeType = e.dataTransfer?.getData("application/vueflow-node-type");
  const meta = PALETTE.find(p => p.nodeType === nodeType);
  if (!meta) return;
  const position = screenToFlowCoordinate({ x: e.clientX, y: e.clientY });
  nodes.value.push({
    id: `${nodeType}_${Date.now()}_${nodeSeq++}`,
    type: "ticketNode",
    position,
    data: {
      label: meta.name,
      nodeType: meta.nodeType,
      ...(meta.nodeType === "approval" || meta.nodeType === "cc"
        ? { assigneeType: "user", assignees: [] }
        : {})
    }
  });
}

// 连线校验：禁止自连、重复连线、成环（保持 DAG）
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
  addEdges({ ...conn, type: "smoothstep", markerEnd: MarkerType.ArrowClosed });
});

// ---------------- 右侧属性面板 ----------------

const selectedId = ref<string | null>(null);

const selectedNode = computed(
  () => nodes.value.find(n => n.id === selectedId.value) ?? null
);

function onNodeClick({ node }: NodeMouseEvent) {
  selectedId.value = node.id;
}

function onPaneClick() {
  selectedId.value = null;
}

function removeSelectedNode() {
  if (!selectedId.value) return;
  removeNodes([selectedId.value]);
  selectedId.value = null;
}

// 审批人 / 抄送人选项
const userOptions = ref<{ label: string; value: number }[]>([]);
const roleOptions = ref<{ label: string; value: number }[]>([]);

async function loadAssigneeOptions() {
  try {
    const [u, r] = await Promise.all([
      getUsers({ page: 1, page_size: 500, is_active: "true" }),
      getRoles({ page: 1, page_size: 500 })
    ]);
    userOptions.value = (u.data?.list || []).map(x => ({
      label: x.nickname ? `${x.nickname}（${x.username}）` : x.username,
      value: x.id
    }));
    roleOptions.value = (r.data?.list || []).map(x => ({
      label: x.name,
      value: x.id
    }));
  } catch {
    // 选项加载失败不阻断
  }
}

// ---------------- 表单字段抽屉 ----------------

const fieldsDrawer = ref(false);
const formFields = ref<FormField[]>([]);

const FIELD_TYPE_OPTIONS = [
  { label: "单行文本", value: "text" },
  { label: "多行文本", value: "textarea" },
  { label: "数字", value: "number" },
  { label: "下拉选择", value: "select" },
  { label: "日期", value: "date" }
];

function addField() {
  formFields.value.push({
    key: `field_${formFields.value.length + 1}`,
    label: "",
    type: "text",
    required: false,
    options: []
  });
}

function removeField(idx: number) {
  formFields.value.splice(idx, 1);
}

function moveField(idx: number, dir: -1 | 1) {
  const target = idx + dir;
  if (target < 0 || target >= formFields.value.length) return;
  const arr = formFields.value;
  [arr[idx], arr[target]] = [arr[target], arr[idx]];
}

function validateFields(): string | null {
  const seen = new Set<string>();
  for (const f of formFields.value) {
    if (!/^[a-zA-Z][a-zA-Z0-9_]*$/.test(f.key || "")) {
      return `字段 key「${f.key}」须为英文标识（字母开头的字母/数字/下划线）`;
    }
    if (seen.has(f.key)) return `字段 key「${f.key}」重复`;
    seen.add(f.key);
    if (!f.label?.trim()) return `字段「${f.key}」缺少名称`;
    if (f.type === "select" && !(f.options || []).length) {
      return `下拉字段「${f.label}」至少需要一个选项`;
    }
  }
  return null;
}

// ---------------- 校验 / 保存 ----------------

const saving = ref(false);
const errorsModal = ref(false);
const validateErrors = ref<string[]>([]);

function collectStructure() {
  return {
    nodes: nodes.value.map(n => ({
      id: n.id,
      type: n.type,
      position: { x: n.position.x, y: n.position.y },
      data: JSON.parse(JSON.stringify(n.data ?? {}))
    })),
    edges: edges.value.map(e => ({
      id: e.id,
      source: e.source,
      target: e.target,
      type: e.type,
      markerEnd: e.markerEnd
    }))
  };
}

async function runValidate(): Promise<boolean> {
  const res = await validateProcess(processId, collectStructure());
  const errors = res.data?.errors || [];
  if (res.data?.valid) {
    return true;
  }
  validateErrors.value = errors.length ? errors : ["流程结构不合法"];
  errorsModal.value = true;
  return false;
}

async function onValidateClick() {
  if (await runValidate()) {
    message("校验通过", { type: "success" });
  }
}

async function save() {
  const fieldErr = validateFields();
  if (fieldErr) {
    message(fieldErr, { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    if (!(await runValidate())) return;
    const res = await updateProcess(processId, {
      structure: collectStructure(),
      form_fields: JSON.parse(JSON.stringify(formFields.value))
    });
    process.value = res.data;
    message(`已保存，新版本 v${res.data?.version ?? ""}`, { type: "success" });
  } finally {
    saving.value = false;
  }
}

function goBack() {
  router.push("/ticket/process");
}

onMounted(() => {
  load();
  loadAssigneeOptions();
});
</script>

<template>
  <div class="page design-page">
    <div class="designer">
      <!-- 顶部工具条 -->
      <div class="designer-toolbar">
        <n-button quaternary size="small" @click="goBack">
          <template #icon>
            <IconifyIconOnline icon="ri:arrow-left-line" />
          </template>
          返回
        </n-button>
        <span class="process-name">{{ process?.name || "流程设计" }}</span>
        <n-tag v-if="process" size="small" :bordered="false">
          v{{ process.version }}
        </n-tag>
        <div class="toolbar-actions">
          <n-button size="small" @click="fieldsDrawer = true"
            >表单字段</n-button
          >
          <n-button size="small" @click="onValidateClick">校验</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </div>

      <div class="designer-body">
        <!-- 左侧节点面板 -->
        <div class="node-palette">
          <div class="palette-title">节点</div>
          <div
            v-for="p in PALETTE"
            :key="p.nodeType"
            class="palette-item"
            draggable="true"
            @dragstart="onDragStart($event, p.nodeType)"
          >
            <span class="palette-icon" :class="p.cls">
              <IconifyIconOnline :icon="p.icon" />
            </span>
            {{ p.name }}
          </div>
          <div class="palette-tip">
            拖拽节点到画布，按流程顺序连线；选中节点或连线后按 Delete 删除
          </div>
        </div>

        <!-- 中间画布 -->
        <div class="flow-canvas" @dragover.prevent @drop="onDrop">
          <VueFlow
            v-model:nodes="nodes"
            v-model:edges="edges"
            :is-valid-connection="isValidConnection"
            :delete-key-code="['Backspace', 'Delete']"
            :default-viewport="{ zoom: 0.9 }"
            :min-zoom="0.2"
            :max-zoom="2"
            fit-view-on-init
            @node-click="onNodeClick"
            @pane-click="onPaneClick"
          >
            <Background pattern-color="#c0c4cc" :gap="16" />
            <Controls />
            <MiniMap />
            <template #node-ticketNode="props">
              <TicketFlowNode v-bind="props" />
            </template>
          </VueFlow>
        </div>

        <!-- 右侧属性面板 -->
        <div class="prop-panel">
          <div class="panel-title">节点属性</div>
          <template v-if="selectedNode">
            <n-form label-placement="top" :show-feedback="false" size="small">
              <n-form-item label="节点名称">
                <n-input
                  v-model:value="selectedNode.data.label"
                  :disabled="
                    selectedNode.data.nodeType === 'start' ||
                    selectedNode.data.nodeType === 'end'
                  "
                />
              </n-form-item>
              <template
                v-if="
                  selectedNode.data.nodeType === 'approval' ||
                  selectedNode.data.nodeType === 'cc'
                "
              >
                <n-form-item
                  :label="
                    selectedNode.data.nodeType === 'approval'
                      ? '审批人类型'
                      : '抄送人类型'
                  "
                >
                  <n-radio-group v-model:value="selectedNode.data.assigneeType">
                    <n-radio value="user">指定用户</n-radio>
                    <n-radio value="role">指定角色</n-radio>
                  </n-radio-group>
                </n-form-item>
                <n-form-item
                  :label="
                    selectedNode.data.nodeType === 'approval'
                      ? '审批人'
                      : '抄送人'
                  "
                >
                  <n-select
                    v-model:value="selectedNode.data.assignees"
                    multiple
                    filterable
                    clearable
                    :options="
                      selectedNode.data.assigneeType === 'role'
                        ? roleOptions
                        : userOptions
                    "
                    :placeholder="
                      selectedNode.data.assigneeType === 'role'
                        ? '选择角色'
                        : '选择用户'
                    "
                  />
                </n-form-item>
              </template>
              <div
                v-if="
                  selectedNode.data.nodeType === 'start' ||
                  selectedNode.data.nodeType === 'end'
                "
                class="panel-tip"
              >
                {{
                  selectedNode.data.nodeType === "start" ? "发起" : "结束"
                }}节点无需配置
              </div>
            </n-form>
            <n-popconfirm @positive-click="removeSelectedNode">
              <template #trigger>
                <n-button tertiary type="error" size="small" block>
                  删除节点
                </n-button>
              </template>
              确认删除该节点及其连线？
            </n-popconfirm>
          </template>
          <n-empty
            v-else
            description="点击画布中的节点进行配置"
            size="small"
            class="panel-empty"
          />
        </div>
      </div>
    </div>

    <!-- 表单字段抽屉 -->
    <n-drawer v-model:show="fieldsDrawer" :width="560">
      <n-drawer-content closable>
        <template #header>表单字段</template>
        <div class="fields-header">
          <span class="fields-tip"> 提交工单时填写的字段，随流程一同保存 </span>
          <n-button size="small" type="primary" @click="addField">
            <template #icon>
              <IconifyIconOnline icon="ri:add-line" />
            </template>
            新增字段
          </n-button>
        </div>
        <div v-if="formFields.length" class="field-list">
          <div v-for="(f, idx) in formFields" :key="idx" class="field-item">
            <div class="field-row">
              <n-input
                v-model:value="f.key"
                size="small"
                placeholder="key（英文标识）"
                class="f-key"
                spellcheck="false"
              />
              <n-input
                v-model:value="f.label"
                size="small"
                placeholder="显示名称"
                class="f-label"
              />
              <n-select
                v-model:value="f.type"
                size="small"
                :options="FIELD_TYPE_OPTIONS"
                class="f-type"
              />
            </div>
            <div class="field-row field-row-sub">
              <span class="field-required">
                必填
                <n-switch v-model:value="f.required" size="small" />
              </span>
              <n-dynamic-tags
                v-if="f.type === 'select'"
                v-model:value="f.options"
                size="small"
                class="f-options"
              />
              <span class="field-ops">
                <n-button
                  quaternary
                  circle
                  size="tiny"
                  :disabled="idx === 0"
                  @click="moveField(idx, -1)"
                >
                  <template #icon>
                    <IconifyIconOnline icon="ri:arrow-up-line" />
                  </template>
                </n-button>
                <n-button
                  quaternary
                  circle
                  size="tiny"
                  :disabled="idx === formFields.length - 1"
                  @click="moveField(idx, 1)"
                >
                  <template #icon>
                    <IconifyIconOnline icon="ri:arrow-down-line" />
                  </template>
                </n-button>
                <n-popconfirm @positive-click="removeField(idx)">
                  <template #trigger>
                    <n-button quaternary circle size="tiny" type="error">
                      <template #icon>
                        <IconifyIconOnline icon="ri:delete-bin-6-line" />
                      </template>
                    </n-button>
                  </template>
                  删除该字段？
                </n-popconfirm>
              </span>
            </div>
          </div>
        </div>
        <n-empty
          v-else
          description="暂无字段，点击右上角新增"
          class="panel-empty"
        />
      </n-drawer-content>
    </n-drawer>

    <!-- 校验错误弹窗 -->
    <n-modal
      v-model:show="errorsModal"
      preset="card"
      title="流程校验未通过"
      style="width: 480px"
    >
      <n-alert type="error" :bordered="false" class="errors-alert">
        请修正以下问题后再保存
      </n-alert>
      <ul class="error-list">
        <li v-for="(err, i) in validateErrors" :key="i">{{ err }}</li>
      </ul>
      <template #footer>
        <div class="modal-footer">
          <n-button type="primary" @click="errorsModal = false">
            知道了
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.designer {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

.designer-toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  padding-bottom: 12px;
}

.process-name {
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
  width: 160px;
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

.p-start {
  background: #18a058;
}

.p-approval {
  background: #f0a020;
}

.p-cc {
  background: #2080f0;
}

.p-end {
  background: #d03050;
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

.prop-panel {
  width: 260px;
  padding: 14px;
  overflow-y: auto;
  background: var(--el-bg-color, #fff);
  border-left: 1px solid var(--el-border-color-light, #e4e7ed);
}

.panel-title {
  margin-bottom: 12px;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-secondary, #909399);
}

.panel-tip {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.panel-empty {
  margin-top: 40px;
}

.fields-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.fields-tip {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.field-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.field-item {
  padding: 10px;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 8px;
}

.field-row {
  display: flex;
  gap: 8px;
  align-items: center;
}

.field-row-sub {
  margin-top: 8px;
}

.f-key {
  width: 160px;
  font-family: "JetBrains Mono", Consolas, monospace;
}

.f-label {
  flex: 1;
}

.f-type {
  width: 120px;
}

.field-required {
  display: flex;
  flex-shrink: 0;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.f-options {
  flex: 1;
  min-width: 0;
}

.field-ops {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  margin-left: auto;
}

.errors-alert {
  margin-bottom: 10px;
}

.error-list {
  padding-left: 18px;
  margin: 0;
  font-size: 13px;
  line-height: 1.9;
  color: var(--el-text-color-primary, #303133);
}

.modal-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
