<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { VueFlow, useVueFlow } from "@vue-flow/core";
import type { Connection, Edge, Node } from "@vue-flow/core";
import { Background } from "@vue-flow/background";
import { Controls } from "@vue-flow/controls";
import { MiniMap } from "@vue-flow/minimap";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import "@vue-flow/controls/dist/style.css";
import "@vue-flow/minimap/dist/style.css";

import { useUserStoreHook } from "@/store/modules/user";
import { message } from "@/utils/message";
import JsonEditor from "@/components/JsonEditor/index.vue";
import VariableSchemaEditor from "../../components/VariableSchemaEditor.vue";
import CmdbHostSelect from "../../components/CmdbHostSelect.vue";
import RunFlowDialog from "../components/RunFlowDialog.vue";
import FlowRunDetailDrawer from "../components/FlowRunDetailDrawer.vue";
import FlowGraphCanvas from "../components/FlowGraphCanvas.vue";
import FlowCanvasNode from "../components/FlowCanvasNode.vue";
import FlowCanvasEdge from "../components/FlowCanvasEdge.vue";
import BindingValueInput from "../components/BindingValueInput.vue";
import {
  OVERLAP_POLICY_LABELS,
  taskFlows,
  taskTemplates,
  getTaskFlowVersions,
  publishTaskFlow,
  restoreTaskFlowVersion,
  validateTaskFlow,
  type FlowGraph,
  type FlowNodeType,
  type FlowValidationIssue,
  type TaskFlow,
  type TaskFlowOverlapPolicy,
  type TaskFlowVersion,
  type TaskHostTarget,
  type TaskTemplate,
  type TaskVariableDef
} from "@/api/task";
import { formatTime } from "../../helpers";
import { loadTaskProjectOptions, taskProjectOptions } from "../../options";

defineOptions({ name: "TaskFlowDesign" });

const route = useRoute();
const router = useRouter();
const flowId = Number(route.params.id);
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const {
  onConnect,
  screenToFlowCoordinate,
  fitView
} = useVueFlow();

const flow = ref<TaskFlow | null>(null);
const loading = ref(true);
const saving = ref(false);
const publishing = ref(false);
const dirty = ref(false);
let ready = false;

const nodes = ref<Node[]>([]);
const edges = ref<Edge[]>([]);
const templates = ref<TaskTemplate[]>([]);
const meta = reactive({
  name: "",
  code: "",
  description: "",
  enabled: true,
  overlap_policy: "parallel" as TaskFlowOverlapPolicy,
  overlap_key: "",
  max_parallel_nodes: 10,
  timeout_seconds: 3600,
  cancel_running_on_failure: false
});
const inputSchema = ref<TaskVariableDef[]>([]);
const outputMapping = ref<Record<string, any>>({});

const selectedNodeId = ref<string | null>(null);
const selectedEdgeId = ref<string | null>(null);
const paletteKeyword = ref("");
const paletteProject = ref<number | null>(null);
const newParamName = ref("");

const selectedNode = computed(
  () => nodes.value.find(item => item.id === selectedNodeId.value) || null
);
const selectedEdge = computed(
  () => edges.value.find(item => item.id === selectedEdgeId.value) || null
);
const templateMap = computed(() => {
  const map = new Map<number, TaskTemplate>();
  for (const item of templates.value) map.set(item.id, item);
  return map;
});
const selectedTemplate = computed(() => {
  if (!selectedNode.value) return null;
  return (
    templateMap.value.get(Number(selectedNode.value.data?.template_id)) || null
  );
});

const filteredPaletteTemplates = computed(() => {
  const keyword = paletteKeyword.value.trim().toLowerCase();
  return templates.value.filter(item => {
    if (paletteProject.value && item.project !== paletteProject.value)
      return false;
    if (!keyword) return true;
    return (
      item.name.toLowerCase().includes(keyword) ||
      item.project_name.toLowerCase().includes(keyword) ||
      item.entrypoint.toLowerCase().includes(keyword)
    );
  });
});

const internalModules = computed(() => {
  const actions = selectedTemplate.value?.internal_actions || [];
  return [...new Set(actions.map(item => item.module))].map(value => ({
    label: value,
    value
  }));
});
const selectedInternalModule = computed(() => {
  const inputs = selectedNode.value?.data?.inputs || {};
  return inputs.module?.literal || inputs.module || "";
});
const selectedInternalActionName = computed(() => {
  const inputs = selectedNode.value?.data?.inputs || {};
  return inputs.action?.literal || inputs.action || "";
});
const internalActionOptions = computed(() =>
  (selectedTemplate.value?.internal_actions || [])
    .filter(item => item.module === selectedInternalModule.value)
    .map(item => ({ label: item.label || item.action, value: item.action }))
);
const selectedInternalAction = computed(() =>
  (selectedTemplate.value?.internal_actions || []).find(
    item =>
      item.module === selectedInternalModule.value &&
      item.action === selectedInternalActionName.value
  )
);

const taskInputRows = computed(() => {
  if (!selectedNode.value || selectedNode.value.data?.flowType !== "task")
    return [];
  const data = selectedNode.value.data;
  if (data.inputs?.module && selectedTemplate.value?.engine === "internal") {
    return (selectedInternalAction.value?.fields || []).map(field => ({
      name: field.name,
      label: field.label || field.name,
      type: field.type,
      required: true
    }));
  }
  const schema = selectedTemplate.value?.variable_schema || [];
  const map = new Map<string, { name: string; label: string; type: string; required: boolean }>();
  for (const item of schema) {
    if (!item.name) continue;
    map.set(item.name, {
      name: item.name,
      label: item.label || item.name,
      type: item.type,
      required: !!item.required
    });
  }
  for (const key of Object.keys(data.inputs || {})) {
    if (!map.has(key))
      map.set(key, { name: key, label: key, type: "string", required: false });
  }
  return [...map.values()];
});

const upstreamNodesForSelected = computed(() => {
  const current = selectedNode.value;
  if (!current) return [];
  const incomingMap = new Map<string, string[]>();
  for (const edge of edges.value) {
    const list = incomingMap.get(edge.target) || [];
    list.push(edge.source);
    incomingMap.set(edge.target, list);
  }
  const found = new Set<string>();
  const stack = [...(incomingMap.get(current.id) || [])];
  while (stack.length) {
    const id = stack.pop()!;
    if (found.has(id)) continue;
    found.add(id);
    stack.push(...(incomingMap.get(id) || []));
  }
  const result: Array<{
    id: string;
    label: string;
    outputs: Array<{ name: string; type?: string }>;
  }> = [];
  for (const id of found) {
    const node = nodes.value.find(item => item.id === id);
    if (!node) continue;
    const type = String(node.data?.flowType || node.type);
    if (type === "condition") {
      result.push({
        id,
        label: String(node.data?.label || id),
        outputs: [{ name: "selected", type: "string" }]
      });
    } else if (type === "task") {
      const tpl = templateMap.value.get(Number(node.data?.template_id));
      result.push({
        id,
        label: String(node.data?.label || tpl?.name || id),
        outputs: (tpl?.output_schema || []).map(item => ({
          name: item.name,
          type: item.type
        }))
      });
    }
  }
  return result;
});

const targetMode = computed(() =>
  Array.isArray(selectedNode.value?.data?.target_hosts) ? "static" : "binding"
);
const staticTargets = computed<TaskHostTarget[]>(() =>
  Array.isArray(selectedNode.value?.data?.target_hosts)
    ? selectedNode.value.data.target_hosts
    : []
);
const targetFromPath = computed(() => {
  if (
    targetMode.value === "binding" &&
    selectedNode.value?.data?.target_hosts &&
    typeof selectedNode.value.data.target_hosts === "object"
  ) {
    return selectedNode.value.data.target_hosts.from || "";
  }
  return "";
});

const branchRows = computed<any[]>(() =>
  Array.isArray(selectedNode.value?.data?.branches)
    ? selectedNode.value!.data.branches
    : []
);

const CONDITION_OP_OPTIONS = [
  { label: "等于 eq", value: "eq" },
  { label: "不等于 ne", value: "ne" },
  { label: "大于 gt", value: "gt" },
  { label: "大于等于 gte", value: "gte" },
  { label: "小于 lt", value: "lt" },
  { label: "小于等于 lte", value: "lte" },
  { label: "包含 contains", value: "contains" },
  { label: "属于 in", value: "in" }
];

function nd(key: string, fallback?: any) {
  const value = selectedNode.value?.data?.[key];
  return value === undefined ? fallback : value;
}

function setNd(key: string, value: any) {
  const node = selectedNode.value;
  if (!node) return;
  node.data = { ...node.data, [key]: value };
  nodes.value = [...nodes.value];
}

function hasPath(from: string, to: string) {
  const adj = new Map<string, string[]>();
  for (const edge of edges.value) {
    const list = adj.get(edge.source) || [];
    list.push(edge.target);
    adj.set(edge.source, list);
  }
  const queue = [from];
  const visited = new Set<string>();
  while (queue.length) {
    const current = queue.pop()!;
    if (current === to) return true;
    if (visited.has(current)) continue;
    visited.add(current);
    queue.push(...(adj.get(current) || []));
  }
  return false;
}

function isValidConnection(conn: Connection) {
  if (!conn.source || !conn.target || conn.source === conn.target)
    return false;
  const source = nodes.value.find(item => item.id === conn.source);
  const target = nodes.value.find(item => item.id === conn.target);
  if (!source || !target) return false;
  if ((target.data?.flowType || target.type) === "start") return false;
  if ((source.data?.flowType || source.type) === "end") return false;
  if (
    edges.value.some(
      item => item.source === conn.source && item.target === conn.target
    )
  )
    return false;
  return !hasPath(conn.target, conn.source);
}

let idCounter = 0;
function uniqueId(prefix: string) {
  idCounter += 1;
  return `${prefix}_${Date.now().toString(36)}_${idCounter}`;
}

function defaultTaskInputs(template: TaskTemplate) {
  const inputs: Record<string, any> = {};
  if (template.engine === "internal") {
    const first = template.internal_actions?.[0];
    if (first) {
      inputs.module = { literal: first.module };
      inputs.action = { literal: first.action };
    }
    return inputs;
  }
  for (const item of template.variable_schema || []) {
    if (item.default !== undefined && item.default !== null) {
      inputs[item.name] = { literal: item.default };
    }
  }
  return inputs;
}

function addFlowNode(
  type: FlowNodeType,
  position?: { x: number; y: number },
  template?: TaskTemplate
) {
  if (type === "start" || type === "end") return;
  if (!isAdmin.value) return;
  const id = uniqueId("n");
  let data: Record<string, any> = { label: "", flowType: type };
  if (type === "task" && template) {
    data = {
      ...data,
      label: template.name,
      template_id: template.id,
      template_name: template.name,
      mode: "apply",
      ref: "",
      inputs: defaultTaskInputs(template),
      target_hosts: [],
      timeout_seconds: null,
      concurrency_key: "",
      retry: { max_attempts: 1, interval_seconds: 30 },
      on_failure: "stop"
    };
  } else if (type === "condition") {
    data = { ...data, label: "条件分支", branches: [] };
  } else if (type === "delay") {
    data = { ...data, label: "延迟", seconds: 60 };
  } else {
    data.label = "任务节点";
  }

  let pos = position || { x: 120 + (nodes.value.length % 4) * 230, y: 120 };
  const prevSelected = selectedNode.value;
  const newNode: Node = {
    id,
    type,
    position: pos,
    data
  };
  nodes.value = [...nodes.value, newNode];

  if (prevSelected && prevSelected.id !== id && prevSelected.data?.flowType !== "end") {
    const parentIndex = nodes.value.filter(
      item => item.data?.flowType === "task" && item.id !== id
    ).length;
    pos = {
      x: prevSelected.position.x + 240,
      y: prevSelected.position.y + (parentIndex % 2) * 20
    };
    nodes.value = nodes.value.map(item =>
      item.id === id ? { ...item, position: pos } : item
    );
    connectPair(prevSelected.id, id);
  } else if (!prevSelected) {
    const incomingEnd = edges.value.find(item => item.target === "end");
    if (incomingEnd) {
      const pred = nodes.value.find(item => item.id === incomingEnd.source);
      if (pred && isValidConnection({ source: pred.id, target: id } as Connection)) {
        edges.value = edges.value.filter(item => item.id !== incomingEnd.id);
        connectPair(pred.id, id);
        connectPair(id, "end");
        pos = {
          x: pred.position.x + 230,
          y: pred.position.y
        };
        nodes.value = nodes.value.map(item =>
          item.id === id
            ? { ...item, position: pos }
            : item.id === "end"
              ? { ...item, position: { x: pred.position.x + 460, y: pred.position.y } }
              : item
        );
      }
    }
  }

  selectedNodeId.value = id;
  selectedEdgeId.value = null;
  nextTick(() => fitView({ padding: 0.2, duration: 200 }));
}

function connectPair(source: string, target: string) {
  if (!isValidConnection({ source, target } as Connection)) return;
  edges.value = [
    ...edges.value,
    {
      id: uniqueId("e"),
      type: "custom",
      source,
      target,
      data: {}
    }
  ];
}

onConnect(conn => {
  if (!isAdmin.value) return;
  if (!isValidConnection(conn)) {
    message("连线无效：不能自连、重复连线或形成循环", { type: "warning" });
    return;
  }
  if (conn.source && conn.target) connectPair(conn.source, conn.target);
});

function onNodeClick({ node }: { node: { id: string } }) {
  selectedNodeId.value = node.id;
  selectedEdgeId.value = null;
}

function onEdgeClick({ edge }: { edge: { id: string } }) {
  selectedEdgeId.value = edge.id;
  selectedNodeId.value = null;
}

function clearSelection() {
  selectedNodeId.value = null;
  selectedEdgeId.value = null;
}

function onPaletteDragStart(event: DragEvent, payload: Record<string, any>) {
  if (!isAdmin.value) return;
  event.dataTransfer?.setData("application/json", JSON.stringify(payload));
  if (event.dataTransfer) event.dataTransfer.effectAllowed = "move";
}

function onDrop(event: DragEvent) {
  if (!isAdmin.value) return;
  try {
    const raw = JSON.parse(
      event.dataTransfer?.getData("application/json") || "{}"
    );
    const pos = screenToFlowCoordinate({ x: event.clientX, y: event.clientY });
    if (raw.kind === "template" && raw.templateId) {
      const tpl = templateMap.value.get(Number(raw.templateId));
      if (tpl) addFlowNode("task", pos, tpl);
    } else if (raw.kind === "node") {
      addFlowNode(raw.nodeType as FlowNodeType, pos);
    }
  } catch {
    message("拖放数据无效", { type: "warning" });
  }
}

function removeSelected() {
  if (!isAdmin.value) return;
  if (selectedEdgeId.value) {
    edges.value = edges.value.filter(item => item.id !== selectedEdgeId.value);
    selectedEdgeId.value = null;
    return;
  }
  const current = selectedNode.value;
  if (!current) return;
  const type = current.data?.flowType || current.type;
  if (type === "start" || type === "end") {
    message("开始和结束节点不可删除", { type: "warning" });
    return;
  }
  nodes.value = nodes.value.filter(item => item.id !== current.id);
  edges.value = edges.value.filter(
    item => item.source !== current.id && item.target !== current.id
  );
  selectedNodeId.value = null;
}

function autoLayout() {
  const indegree = new Map<string, number>();
  const adj = new Map<string, string[]>();
  for (const item of nodes.value) {
    indegree.set(item.id, 0);
    adj.set(item.id, []);
  }
  for (const edge of edges.value) {
    if (!indegree.has(edge.source) || !indegree.has(edge.target)) continue;
    adj.get(edge.source)!.push(edge.target);
    indegree.set(edge.target, (indegree.get(edge.target) || 0) + 1);
  }
  let frontier = nodes.value
    .filter(item => indegree.get(item.id) === 0)
    .map(item => item.id);
  const depth = new Map<string, number>();
  let level = 0;
  while (frontier.length) {
    const next: string[] = [];
    for (const id of frontier) {
      depth.set(id, level);
      for (const child of adj.get(id) || []) {
        indegree.set(child, (indegree.get(child) || 0) - 1);
        if (indegree.get(child) === 0 && !depth.has(child)) next.push(child);
      }
    }
    frontier = next;
    level += 1;
  }
  const counters = new Map<number, number>();
  nodes.value = nodes.value.map(item => {
    const d = depth.get(item.id) ?? level;
    const index = counters.get(d) || 0;
    counters.set(d, index + 1);
    return { ...item, position: { x: 70 + d * 245, y: 60 + index * 115 } };
  });
  setTimeout(() => fitView({ padding: 0.18, duration: 200 }), 50);
}

function nodeLabel(id: string) {
  const node = nodes.value.find(item => item.id === id);
  return String(node?.data?.label || id);
}

function branchesForNode(node: { id: string; data?: Record<string, any> }, currentEdges: Edge[]) {
  const outTargets: string[] = [];
  for (const edge of currentEdges) {
    if (edge.source === node.id && !outTargets.includes(edge.target))
      outTargets.push(edge.target);
  }
  const oldBranches = Array.isArray(node.data?.branches)
    ? node.data.branches
    : [];
  const oldMap = new Map<string, any>(
    oldBranches.map((item: any) => [item.target, item])
  );
  const branches = outTargets.map(target => {
    const existing = oldMap.get(target);
    return existing
      ? { ...existing }
      : {
          target,
          label: "",
          when: { field: "inputs.env", op: "eq", value: "" }
        };
  });
  if (branches.length) {
    const defaultBranch =
      branches.find(item => item.default) || branches[branches.length - 1];
    for (const item of branches)
      item.default = item.target === defaultBranch.target;
  }
  return branches;
}

watch(
  () => edges.value.map(item => `${item.source}>${item.target}`).join("|"),
  () => {
    const nextNodes = nodes.value.map(node => {
      if ((node.data?.flowType || node.type) !== "condition") return node;
      return {
        ...node,
        data: { ...node.data, branches: branchesForNode(node, edges.value) }
      };
    });
    nodes.value = nextNodes;
    for (const node of nextNodes) {
      if ((node.data?.flowType || node.type) !== "condition") continue;
      for (const branch of node.data?.branches || []) {
        const edge = edges.value.find(
          item => item.source === node.id && item.target === branch.target
        );
        if (!edge) continue;
        const text = branch.default ? "默认" : branch.label || "条件";
        if (edge.data?.label !== text)
          edge.data = { ...(edge.data || {}), label: text };
      }
    }
  }
);

function setParamBinding(name: string, binding: any) {
  const node = selectedNode.value;
  if (!node) return;
  setNd("inputs", { ...(node.data.inputs || {}), [name]: binding });
}

function addCustomParam() {
  const key = newParamName.value.trim();
  if (!key) return;
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(key)) {
    message("参数名需为合法变量名", { type: "warning" });
    return;
  }
  setParamBinding(key, { literal: "" });
  newParamName.value = "";
}

function removeCustomParam(name: string) {
  const node = selectedNode.value;
  if (!node) return;
  const inputs = { ...(node.data.inputs || {}) };
  delete inputs[name];
  setNd("inputs", inputs);
}

function onTemplateSelect(templateId: number | null) {
  const tpl = templateId ? templateMap.value.get(templateId) : null;
  const node = selectedNode.value;
  if (!node) return;
  node.data = {
    ...node.data,
    template_id: tpl?.id || null,
    template_name: tpl?.name || "",
    label:
      node.data.label && node.data.label !== node.data.template_name
        ? node.data.label
        : tpl?.name || node.data.label,
    inputs: tpl ? defaultTaskInputs(tpl) : {},
    target_hosts: [],
    mode: tpl?.engine === "internal" ? "apply" : node.data.mode || "apply"
  };
  nodes.value = [...nodes.value];
}

function onInternalModuleChange(module: string) {
  const actions = (selectedTemplate.value?.internal_actions || []).filter(
    item => item.module === module
  );
  const action = actions[0]?.action || "";
  setNd("inputs", {
    module: { literal: module },
    action: { literal: action }
  });
}

function onInternalActionChange(action: string) {
  const node = selectedNode.value;
  if (!node) return;
  setNd("inputs", {
    module: { literal: selectedInternalModule.value },
    action: { literal: action }
  });
}

function onTargetModeChange(mode: string) {
  if (mode === "static") setNd("target_hosts", []);
  else
    setNd("target_hosts", {
      from: upstreamNodesForSelected.value[0]
        ? `nodes.${upstreamNodesForSelected.value[0].id}.outputs.targets`
        : ""
    });
}

function setTargetFromPath(path: string | null) {
  setNd("target_hosts", { from: path || "" });
}

function parseConditionValue(text: string) {
  const trimmed = text.trim();
  if (!trimmed) return "";
  if (trimmed === "true") return true;
  if (trimmed === "false") return false;
  if (trimmed === "null") return null;
  if (/^-?\d+(\.\d+)?$/.test(trimmed)) return Number(trimmed);
  if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
    try {
      return JSON.parse(trimmed);
    } catch {
      return text;
    }
  }
  return text;
}

function setBranchWhen(target: string, patch: Record<string, any>) {
  const node = selectedNode.value;
  if (!node) return;
  const branches = (node.data.branches || []).map((item: any) => {
    if (item.target !== target) return item;
    const when = { ...(item.when || {}), ...patch };
    return { ...item, when };
  });
  setNd("branches", branches);
}

function setBranchDefault(target: string, value: boolean) {
  const node = selectedNode.value;
  if (!node || !value) return;
  const branches = (node.data.branches || []).map((item: any) => ({
    ...item,
    default: item.target === target,
    when: item.target === target ? item.when || {} : item.when
  }));
  setNd("branches", branches);
}

const edgeCondField = ref("");
const edgeCondOp = ref("eq");
const edgeCondValue = ref("");

watch(selectedEdgeId, () => {
  const cond = selectedEdge.value?.data?.condition;
  edgeCondField.value = cond?.field || "";
  edgeCondOp.value = cond?.op || "eq";
  edgeCondValue.value =
    cond?.value === undefined
      ? ""
      : typeof cond.value === "string"
        ? cond.value
        : JSON.stringify(cond.value);
});

function applyEdgeCondition() {
  const edge = selectedEdge.value;
  if (!edge || !edgeCondField.value.trim()) return;
  edge.data = {
    ...(edge.data || {}),
    condition: {
      field: edgeCondField.value.trim(),
      op: edgeCondOp.value,
      value: parseConditionValue(edgeCondValue.value)
    }
  };
  edges.value = [...edges.value];
  message("连线条件已应用", { type: "success" });
}

function setEdgeLabel(value: string) {
  const edge = selectedEdge.value;
  if (!edge) return;
  edge.data = { ...(edge.data || {}), label: value };
  edges.value = [...edges.value];
}

function clearEdgeCondition() {
  const edge = selectedEdge.value;
  if (!edge) return;
  edge.data = { ...(edge.data || {}) };
  delete edge.data.condition;
  edgeCondField.value = "";
  edgeCondValue.value = "";
  edges.value = [...edges.value];
}

function cleanGraphForSave(): FlowGraph {
  return {
    nodes: nodes.value.map(item => {
      const type = (item.data?.flowType || item.type) as FlowNodeType;
      const data = { ...item.data };
      if (type === "condition")
        data.branches = branchesForNode(item, edges.value);
      delete data.flowType;
      return {
        id: item.id,
        type,
        position: {
          x: Math.round(item.position.x * 100) / 100,
          y: Math.round(item.position.y * 100) / 100
        },
        data
      };
    }),
    edges: edges.value.map(item => {
      const clean: any = {
        id: item.id,
        type: "custom",
        source: item.source,
        target: item.target,
        data: { ...(item.data || {}) }
      };
      if (item.sourceHandle) clean.sourceHandle = item.sourceHandle;
      if (item.targetHandle) clean.targetHandle = item.targetHandle;
      return clean;
    })
  };
}

function applyFlowData(data: TaskFlow, preserveSelection = false) {
  const previousNodeId = selectedNodeId.value;
  const previousEdgeId = selectedEdgeId.value;
  flow.value = data;
  meta.name = data.name;
  meta.code = data.code;
  meta.description = data.description || "";
  meta.enabled = data.enabled;
  meta.overlap_policy = data.overlap_policy;
  meta.overlap_key = data.overlap_key || "";
  meta.max_parallel_nodes = data.max_parallel_nodes || 10;
  meta.timeout_seconds = data.timeout_seconds ?? 3600;
  meta.cancel_running_on_failure = !!data.cancel_running_on_failure;
  inputSchema.value = (data.input_schema || []).map(item => ({ ...item }));
  outputMapping.value = JSON.parse(JSON.stringify(data.output_schema || {}));
  nodes.value = (data.graph?.nodes || []).map((raw, index) => ({
    id: raw.id,
    type: raw.type,
    position: raw.position || { x: 100 + index * 220, y: 120 },
    data: { ...raw.data, flowType: raw.type }
  }));
  edges.value = (data.graph?.edges || []).map(raw => ({
    id: raw.id,
    type: "custom",
    source: raw.source,
    target: raw.target,
    sourceHandle: raw.sourceHandle,
    targetHandle: raw.targetHandle,
    data: { ...(raw.data || {}) }
  }));
  selectedNodeId.value =
    preserveSelection && previousNodeId && nodes.value.some(item => item.id === previousNodeId)
      ? previousNodeId
      : null;
  selectedEdgeId.value =
    preserveSelection && previousEdgeId && edges.value.some(item => item.id === previousEdgeId)
      ? previousEdgeId
      : null;
  nextTick(() => {
    dirty.value = false;
    setTimeout(() => {
      ready = true;
      fitView({ padding: 0.2 });
    }, 80);
  });
}

watch(
  [nodes, edges, meta, inputSchema, outputMapping],
  () => {
    if (ready) dirty.value = true;
  },
  { deep: true }
);

function buildDraftPayload(): Partial<TaskFlow> {
  return {
    ...meta,
    graph: cleanGraphForSave(),
    input_schema: inputSchema.value,
    output_schema: outputMapping.value
  };
}

async function saveDraft(silent = false) {
  if (!isAdmin.value || !flow.value) return false;
  saving.value = true;
  try {
    const res = await taskFlows.update(flow.value.id, buildDraftPayload());
    applyFlowData(res.data, true);
    if (!silent) message("草稿已保存", { type: "success" });
    return true;
  } catch (e: any) {
    message(e?.message || "保存草稿失败", { type: "error" });
    return false;
  } finally {
    saving.value = false;
  }
}

const issues = ref<FlowValidationIssue[]>([]);
const warnings = ref<FlowValidationIssue[]>([]);
const validateVisible = ref(false);

async function runValidate() {
  if (!flow.value) return;
  try {
    const res = await validateTaskFlow(flow.value.id, buildDraftPayload() as any);
    issues.value = res.data?.errors || [];
    warnings.value = res.data?.warnings || [];
    validateVisible.value = true;
    if (res.data?.valid)
      message("校验通过，可以发布", { type: "success" });
  } catch (e: any) {
    message(e?.message || "校验失败", { type: "error" });
  }
}

const publishVisible = ref(false);
const publishNote = ref("");

function openPublish() {
  publishNote.value = "";
  publishVisible.value = true;
}

async function doPublish() {
  if (!flow.value || !isAdmin.value) return;
  publishing.value = true;
  try {
    const saved = await saveDraft(true);
    if (!saved) return;
    await publishTaskFlow(flow.value.id, publishNote.value.trim());
    const fresh = await taskFlows.get(flow.value.id);
    applyFlowData(fresh.data);
    publishVisible.value = false;
    message(`已发布 v${fresh.data.published_version_number}`, {
      type: "success"
    });
  } catch (e: any) {
    const data = e?.response?.data?.data;
    if (data?.errors?.length) {
      issues.value = data.errors;
      warnings.value = data.warnings || [];
      validateVisible.value = true;
    }
    message(e?.message || "发布失败，请查看校验结果", { type: "error" });
  } finally {
    publishing.value = false;
  }
}

const versionsVisible = ref(false);
const versionsLoading = ref(false);
const versions = ref<TaskFlowVersion[]>([]);
const previewVisible = ref(false);
const previewGraph = ref<FlowGraph>({ nodes: [], edges: [] });
const previewTitle = ref("");

async function openVersions() {
  if (!flow.value) return;
  versionsVisible.value = true;
  versionsLoading.value = true;
  try {
    const res = await getTaskFlowVersions(flow.value.id);
    versions.value = res.data || [];
  } catch (e: any) {
    message(e?.message || "加载版本失败", { type: "error" });
  } finally {
    versionsLoading.value = false;
  }
}

function previewRow(row: TaskFlowVersion) {
  previewGraph.value = row.graph;
  previewTitle.value = `v${row.version} · ${row.description || "无版本说明"}`;
  previewVisible.value = true;
}

async function restoreRow(row: TaskFlowVersion) {
  if (!flow.value) return;
  try {
    const res = await restoreTaskFlowVersion(flow.value.id, row.id);
    applyFlowData(res.data);
    versionsVisible.value = false;
    message(`已将 v${row.version} 复制到草稿（不影响当前已发布版本）`, {
      type: "success"
    });
  } catch (e: any) {
    message(e?.message || "恢复版本失败", { type: "error" });
  }
}

function focusIssue(issue: FlowValidationIssue) {
  if (!issue.node_id) return;
  selectedNodeId.value = issue.node_id;
  selectedEdgeId.value = null;
  validateVisible.value = false;
}

const inputModalVisible = ref(false);
const outputModalVisible = ref(false);
const outputJson = ref<Record<string, any>>({});

function openOutputModal() {
  outputJson.value = JSON.parse(JSON.stringify(outputMapping.value || {}));
  outputModalVisible.value = true;
}

function saveOutputModal() {
  outputMapping.value = JSON.parse(JSON.stringify(outputJson.value || {}));
  outputModalVisible.value = false;
}

const runVisible = ref(false);
const detailVisible = ref(false);
const detailRunId = ref<number | null>(null);

function openRun() {
  if (!flow.value?.published_version) {
    message("请先发布任务流再执行", { type: "warning" });
    return;
  }
  runVisible.value = true;
}

function onRunCreated(run: any) {
  detailRunId.value = run.id;
  detailVisible.value = true;
}

async function loadAll() {
  loading.value = true;
  ready = false;
  try {
    const [flowRes] = await Promise.all([
      taskFlows.get(flowId),
      loadTaskProjectOptions(),
      loadTemplates()
    ]);
    applyFlowData(flowRes.data);
    paletteProject.value = null;
    const presetTemplate = Number(route.query.template) || null;
    if (presetTemplate) {
      const tpl = templateMap.value.get(presetTemplate);
      if (tpl) {
        addFlowNode("task", undefined, tpl);
        dirty.value = true;
        router.replace({
          query: { ...route.query, template: undefined }
        });
      } else {
        message("指定的任务模板不可见或不存在，已跳过预置", { type: "warning" });
      }
    }
  } catch (e: any) {
    message(e?.message || "加载任务流失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadTemplates() {
  try {
    const res = await taskTemplates.list({
      page_size: 500,
      ordering: "project_id,name"
    });
    templates.value = res.data?.list || [];
  } catch {
    templates.value = [];
  }
}

onMounted(loadAll);
</script>

<template>
  <div class="designer-page">
    <header class="designer-header">
      <div class="header-left">
        <n-button size="small" quaternary @click="router.push('/task/flows')">
          ← 返回
        </n-button>
        <div class="flow-title-box">
          <div class="flow-title-line">
            <strong>{{ meta.name || "任务流设计" }}</strong>
            <n-tag size="small" :bordered="false" :type="flow?.published_version ? 'success' : 'warning'">
              {{
                flow?.published_version_number
                  ? `发布 v${flow.published_version_number}`
                  : "未发布"
              }}
            </n-tag>
            <n-tag v-if="dirty" size="small" :bordered="false" type="warning">
              未保存修改
            </n-tag>
            <n-tag v-if="!isAdmin" size="small" :bordered="false">
              只读预览
            </n-tag>
          </div>
          <span class="flow-subtitle">{{ meta.code }} · 当前草稿可编辑，执行始终按已发布版本</span>
        </div>
      </div>
      <div class="header-actions">
        <n-button size="small" @click="inputModalVisible = true">
          输入变量（{{ inputSchema.length }}）
        </n-button>
        <n-button size="small" @click="openOutputModal">
          流程输出
        </n-button>
        <n-button size="small" @click="autoLayout">自动排列</n-button>
        <n-button size="small" @click="openVersions">版本历史</n-button>
        <n-button size="small" @click="runValidate">校验</n-button>
        <n-button
          v-if="isAdmin && selectedNodeId"
          size="small"
          type="error"
          secondary
          @click="removeSelected"
        >
          删除所选
        </n-button>
        <template v-if="isAdmin">
          <n-button size="small" :loading="saving" @click="saveDraft()">
            保存草稿
          </n-button>
          <n-button
            size="small"
            type="primary"
            secondary
            :disabled="!flow?.published_version"
            @click="openRun"
          >
            执行
          </n-button>
          <n-button size="small" type="primary" @click="openPublish">
            发布
          </n-button>
        </template>
      </div>
    </header>

    <div v-if="loading" class="loading-banner">正在加载任务流设计器…</div>
    <div class="designer-body">
      <aside class="palette">
        <div class="palette-section">
          <div class="palette-title">逻辑控制</div>
          <div class="palette-tip-small">
            选中节点后点击模板可自动向后连线；点击空白处后添加会插入开始→结束主干。
          </div>
          <div
            v-for="item in [
              { type: 'condition' as FlowNodeType, name: '条件分支', desc: '按顺序匹配条件，含默认分支' },
              { type: 'delay' as FlowNodeType, name: '延迟节点', desc: '等待指定秒数后继续' }
            ]"
            :key="item.type"
            class="palette-card control-card"
            :class="{ disabled: !isAdmin }"
            draggable="true"
            @dragstart="onPaletteDragStart($event, { kind: 'node', nodeType: item.type })"
            @click="addFlowNode(item.type)"
          >
            <div class="palette-card-name">{{ item.name }}</div>
            <div class="palette-card-desc">{{ item.desc }}</div>
          </div>
        </div>

        <div class="palette-section templates-section">
          <div class="palette-title">任务模板（点击或拖入画布）</div>
          <n-input
            v-model:value="paletteKeyword"
            size="tiny"
            clearable
            placeholder="搜索模板名称 / 项目"
            class="mb-2"
          />
          <n-select
            v-model:value="paletteProject"
            size="tiny"
            clearable
            placeholder="全部项目"
            :options="taskProjectOptions"
            class="mb-2"
          />
          <div class="template-cards">
            <div
              v-for="tpl in filteredPaletteTemplates"
              :key="tpl.id"
              class="palette-card template-card"
              :class="{ disabled: !isAdmin }"
              draggable="true"
              @dragstart="onPaletteDragStart($event, { kind: 'template', templateId: tpl.id })"
              @click="addFlowNode('task', undefined, tpl)"
            >
              <div class="palette-card-name">{{ tpl.name }}</div>
              <div class="palette-card-desc">
                {{ tpl.project_name }} · {{ tpl.engine }}
              </div>
              <div v-if="tpl.output_schema?.length" class="output-count">
                输出：{{ tpl.output_schema.map(o => o.name).join(', ') }}
              </div>
            </div>
            <div v-if="!filteredPaletteTemplates.length" class="empty-small">
              无匹配任务模板
            </div>
          </div>
        </div>
      </aside>

      <main class="canvas-area" @dragover.prevent @drop="onDrop" @click.self="clearSelection">
        <VueFlow
          v-model:nodes="nodes"
          v-model:edges="edges"
          :is-valid-connection="isValidConnection"
          :nodes-draggable="isAdmin"
          :nodes-connectable="isAdmin"
          :elements-selectable="true"
          :delete-key-code="null"
          :min-zoom="0.2"
          :max-zoom="2"
          fit-view-on-init
          @node-click="onNodeClick"
          @edge-click="onEdgeClick"
          @pane-click="clearSelection"
        >
          <Background pattern-color="#cbd5e1" :gap="18" />
          <Controls />
          <MiniMap />

          <template #node-start="slotProps">
            <FlowCanvasNode v-bind="slotProps" />
          </template>
          <template #node-task="slotProps">
            <FlowCanvasNode v-bind="slotProps" />
          </template>
          <template #node-condition="slotProps">
            <FlowCanvasNode v-bind="slotProps" />
          </template>
          <template #node-delay="slotProps">
            <FlowCanvasNode v-bind="slotProps" />
          </template>
          <template #node-end="slotProps">
            <FlowCanvasNode v-bind="slotProps" />
          </template>
          <template #edge-custom="slotProps">
            <FlowCanvasEdge v-bind="slotProps" />
          </template>
        </VueFlow>
      </main>

      <aside class="inspector">
        <n-scrollbar class="inspector-scroll">
          <div v-if="selectedNode" class="inspector-content">
            <div class="inspector-head">
              <strong>节点配置</strong>
              <n-tag size="tiny" :bordered="false">{{ selectedNode.data?.flowType }}</n-tag>
            </div>
            <n-form label-placement="top" size="small" :disabled="!isAdmin">
              <n-form-item label="节点名称">
                <n-input
                  :value="nd('label')"
                  @update:value="v => setNd('label', v)"
                />
              </n-form-item>

              <template v-if="nd('flowType') === 'task'">
                <n-form-item label="任务模板" required>
                  <n-select
                    :value="nd('template_id')"
                    filterable
                    clearable
                    placeholder="选择任务模块中的任务模板"
                    :options="
                      templates.map(item => ({
                        label: `${item.project_name} / ${item.name}（${item.engine}）`,
                        value: item.id
                      }))
                    "
                    @update:value="onTemplateSelect"
                  />
                </n-form-item>

                <template v-if="selectedTemplate">
                  <div v-if="selectedTemplate.engine !== 'internal'" class="two-cols">
                    <n-form-item label="执行模式">
                      <n-select
                        :value="nd('mode', 'apply')"
                        :options="[
                          { label: '执行 apply', value: 'apply' },
                          { label: '预检 plan', value: 'plan' }
                        ]"
                        @update:value="v => setNd('mode', v)"
                      />
                    </n-form-item>
                    <n-form-item label="版本覆盖（可选）">
                      <n-input
                        :value="nd('ref', '')"
                        placeholder="默认模板版本"
                        @update:value="v => setNd('ref', v)"
                      />
                    </n-form-item>
                  </div>

                  <n-form-item
                    v-if="selectedTemplate.engine === 'internal'"
                    label="内部模块 / 操作"
                  >
                    <div class="stack-inputs">
                      <n-select
                        :value="selectedInternalModule || null"
                        :options="internalModules"
                        placeholder="选择模块"
                        @update:value="onInternalModuleChange"
                      />
                      <n-select
                        :value="selectedInternalActionName || null"
                        :options="internalActionOptions"
                        placeholder="选择操作"
                        @update:value="onInternalActionChange"
                      />
                    </div>
                  </n-form-item>

                  <div class="subsection-title">
                    输入参数映射（固定值 / 流程输入 / 上游输出）
                  </div>
                  <div v-if="!taskInputRows.length" class="inspector-hint">
                    该模板无声明变量，可在下方添加自定义参数。
                  </div>
                  <div
                    v-for="row in taskInputRows"
                    :key="row.name"
                    class="param-binding-card"
                  >
                    <div class="param-binding-head">
                      <span>
                        {{ row.label }}
                        <span v-if="row.required" class="required-star">*</span>
                      </span>
                      <n-button
                        v-if="!selectedTemplate.variable_schema?.some(s => s.name === row.name)"
                        size="tiny"
                        text
                        type="error"
                        @click="removeCustomParam(row.name)"
                      >
                        移除
                      </n-button>
                    </div>
                    <div class="param-name-hint">{{ row.name }} · {{ row.type }}</div>
                    <BindingValueInput
                      :model-value="nd('inputs', {})[row.name]"
                      :upstream-nodes="upstreamNodesForSelected"
                      :input-schema="inputSchema"
                      :literal-type="row.type"
                      allow-optional
                      @update:model-value="v => setParamBinding(row.name, v)"
                    />
                  </div>
                  <div class="custom-param-add">
                    <n-input
                      v-model:value="newParamName"
                      size="tiny"
                      placeholder="额外变量名"
                    />
                    <n-button size="tiny" @click="addCustomParam">添加</n-button>
                  </div>

                  <template v-if="selectedTemplate.engine === 'ansible'">
                    <div class="subsection-title">执行目标主机</div>
                    <n-radio-group
                      :value="targetMode"
                      size="small"
                      class="mb-2"
                      @update:value="onTargetModeChange"
                    >
                      <n-radio-button value="static">静态选择</n-radio-button>
                      <n-radio-button value="binding">引用上游目标</n-radio-button>
                    </n-radio-group>
                    <CmdbHostSelect
                      v-if="targetMode === 'static'"
                      :value="staticTargets"
                      @update:value="v => setNd('target_hosts', v)"
                    />
                    <template v-else>
                      <n-select
                        filterable
                        tag
                        size="small"
                        :value="targetFromPath || null"
                        placeholder="如 nodes.register.outputs.targets"
                        :options="
                          upstreamNodesForSelected.map(item => ({
                            label: `${item.label} 的目标数组（需输出 targets）`,
                            value: `nodes.${item.id}.outputs.targets`
                          }))
                        "
                        @update:value="setTargetFromPath"
                      />
                      <div class="inspector-hint mt-1">
                        上游模板输出 targets 数组元素需为 {resource, value, label} 且已通过 CMDB 校验。
                      </div>
                    </template>
                  </template>

                  <div v-if="selectedTemplate.output_schema?.length" class="output-tags">
                    <span class="param-name-hint">本模板声明输出：</span>
                    <n-tag
                      v-for="item in selectedTemplate.output_schema"
                      :key="item.name"
                      size="tiny"
                      :bordered="false"
                      class="mr-1 mt-1"
                    >
                      {{ item.name }}
                    </n-tag>
                  </div>
                </template>
              </template>

              <template v-if="nd('flowType') === 'condition'">
                <div class="inspector-hint mb-2">
                  分支与出线一一对应。按顺序求值非默认分支，未命中时走默认分支。出线可在画布连线后自动同步到下方。
                </div>
                <div
                  v-for="(branch, index) in branchRows"
                  :key="branch.target"
                  class="branch-card"
                >
                  <div class="branch-head">
                    <span>分支 {{ index + 1 }} → {{ nodeLabel(branch.target) }}</span>
                    <n-switch
                      :value="!!branch.default"
                      size="small"
                      :checked-value="true"
                      :unchecked-value="false"
                      @update:value="v => setBranchDefault(branch.target, v)"
                    />
                    <span class="default-label">默认</span>
                  </div>
                  <template v-if="!branch.default">
                    <n-input
                      size="small"
                      placeholder="字段路径，如 inputs.env"
                      :value="branch.when?.field || ''"
                      class="mb-1 mt-2"
                      @update:value="v => setBranchWhen(branch.target, { field: v })"
                    />
                    <div class="cond-row">
                      <n-select
                        size="small"
                        :value="branch.when?.op || 'eq'"
                        :options="CONDITION_OP_OPTIONS"
                        @update:value="v => setBranchWhen(branch.target, { op: v })"
                      />
                      <n-input
                        size="small"
                        placeholder="比较值（数字/布尔自动识别）"
                        :value="branch.when?.value === undefined ? '' : String(branch.when.value)"
                        @update:value="v => setBranchWhen(branch.target, { value: parseConditionValue(v) })"
                      />
                    </div>
                  </template>
                  <div v-else class="inspector-hint mt-1">其他分支均未命中时执行此分支</div>
                </div>
                <div v-if="!branchRows.length" class="inspector-hint">
                  请先从该条件节点右侧拉线连接到至少两个下游节点。
                </div>
              </template>

              <template v-if="nd('flowType') === 'delay'">
                <n-form-item label="延迟秒数">
                  <n-input-number
                    :value="nd('seconds', 60)"
                    :min="1"
                    :max="86400"
                    style="width: 100%"
                    @update:value="v => setNd('seconds', v)"
                  />
                </n-form-item>
              </template>

              <template v-if="nd('flowType') === 'start' || nd('flowType') === 'end'">
                <div class="inspector-hint">
                  {{ nd('flowType') === 'start' ? '流程入口节点，从右侧拉线到第一个步骤。' : '唯一结束节点，所有分支最终汇聚到这里后流程才算成功。' }}
                </div>
              </template>

              <template v-if="nd('flowType') === 'task'">
                <n-divider />
                <div class="subsection-title">节点运行策略</div>
                <n-form-item label="失败后策略">
                  <n-select
                    :value="nd('on_failure', 'stop')"
                    :options="[
                      { label: '终止后续派发（默认）', value: 'stop' },
                      { label: '记录失败并继续（部分成功）', value: 'continue' }
                    ]"
                    @update:value="v => setNd('on_failure', v)"
                  />
                </n-form-item>
                <div class="two-cols">
                  <n-form-item label="最大尝试次数（含首次）">
                    <n-input-number
                      :value="nd('retry', {}).max_attempts ?? 1"
                      :min="1"
                      :max="10"
                      style="width: 100%"
                      @update:value="v => setNd('retry', { ...nd('retry', {}), max_attempts: v || 1 })"
                    />
                  </n-form-item>
                  <n-form-item label="重试间隔（秒）">
                    <n-input-number
                      :value="nd('retry', {}).interval_seconds ?? 30"
                      :min="0"
                      :max="3600"
                      style="width: 100%"
                      @update:value="v => setNd('retry', { ...nd('retry', {}), interval_seconds: v || 0 })"
                    />
                  </n-form-item>
                </div>
                <n-form-item label="节点超时覆盖（秒，可选）">
                  <n-input-number
                    :value="nd('timeout_seconds')"
                    :min="1"
                    clearable
                    placeholder="默认继承模板超时"
                    style="width: 100%"
                    @update:value="v => setNd('timeout_seconds', v)"
                  />
                </n-form-item>
                <n-form-item label="并发键覆盖（留空跟随模板）">
                  <n-input
                    :value="nd('concurrency_key', '')"
                    placeholder="如 tfstate:{{ inputs.env }}"
                    @update:value="v => setNd('concurrency_key', v)"
                  />
                </n-form-item>
                <div class="concurrency-presets">
                  <n-button size="tiny" @click="setNd('concurrency_key', '')">
                    跟随模板
                  </n-button>
                  <n-button
                    size="tiny"
                    @click="setNd('concurrency_key', `flow-node:{{ flow_run.id }}:${selectedNode.id}`)"
                  >
                    每次流程独立并行
                  </n-button>
                </div>
                <div class="inspector-hint mt-1">
                  模板默认并发键按模板+环境串行；需要同模板跨分支/跨实例并行时选择「每次流程独立并行」。
                </div>
              </template>
            </n-form>
          </div>

          <div v-else-if="selectedEdge" class="inspector-content">
            <div class="inspector-head">
              <strong>连线配置</strong>
            </div>
            <p class="edge-path-text">
              {{ nodeLabel(selectedEdge.source) }} → {{ nodeLabel(selectedEdge.target) }}
            </p>
            <n-form label-placement="top" size="small" :disabled="!isAdmin">
              <n-form-item label="连线说明">
                <n-input
                  :value="selectedEdge.data?.label || ''"
                  placeholder="可选"
                  @update:value="setEdgeLabel"
                />
              </n-form-item>
              <n-divider />
              <div class="subsection-title">附加条件（可选）</div>
              <n-input
                v-model:value="edgeCondField"
                size="small"
                placeholder="字段路径，如 nodes.a.outputs.ok"
                class="mb-2"
              />
              <n-select
                v-model:value="edgeCondOp"
                size="small"
                :options="CONDITION_OP_OPTIONS"
                class="mb-2"
              />
              <n-input
                v-model:value="edgeCondValue"
                size="small"
                placeholder="比较值"
                class="mb-2"
              />
              <div class="concurrency-presets">
                <n-button size="small" @click="applyEdgeCondition">应用条件</n-button>
                <n-button size="small" @click="clearEdgeCondition">清除条件</n-button>
              </div>
              <div class="inspector-hint mt-2">
                普通任务节点成功后按此条件决定下游是否进入；不满足的连线不会阻塞其他有效分支汇聚。
              </div>
            </n-form>
          </div>

          <div v-else class="inspector-content">
            <div class="inspector-head"><strong>流程设置</strong></div>
            <n-form label-placement="top" size="small" :disabled="!isAdmin">
              <n-form-item label="名称">
                <n-input v-model:value="meta.name" />
              </n-form-item>
              <n-form-item label="编码">
                <n-input v-model:value="meta.code" />
              </n-form-item>
              <n-form-item label="描述">
                <n-input v-model:value="meta.description" type="textarea" :rows="2" />
              </n-form-item>
              <n-form-item label="启用">
                <n-switch v-model:value="meta.enabled" />
              </n-form-item>
              <n-form-item label="实例重叠策略">
                <n-select
                  v-model:value="meta.overlap_policy"
                  :options="
                    Object.entries(OVERLAP_POLICY_LABELS).map(([value, label]) => ({ value, label }))
                  "
                />
              </n-form-item>
              <n-form-item label="重叠分组键模板（可选）">
                <n-input
                  v-model:value="meta.overlap_key"
                  placeholder="默认按任务流 ID 分组，可引用 inputs 字段"
                />
              </n-form-item>
              <div class="two-cols">
                <n-form-item label="单实例最大并行数">
                  <n-input-number
                    v-model:value="meta.max_parallel_nodes"
                    :min="1"
                    :max="50"
                    style="width: 100%"
                  />
                </n-form-item>
                <n-form-item label="流程超时（秒，0不限）">
                  <n-input-number
                    v-model:value="meta.timeout_seconds"
                    :min="0"
                    style="width: 100%"
                  />
                </n-form-item>
              </div>
              <n-form-item label="失败停止时同时取消在途子任务">
                <n-switch v-model:value="meta.cancel_running_on_failure" />
              </n-form-item>
            </n-form>
            <div class="inspector-hint">
              点击画布空白处显示此面板。连线技巧：从节点右侧圆点拖到下游左侧圆点；未选中节点时添加模板会自动串接到主干末端。
            </div>
          </div>
        </n-scrollbar>
      </aside>
    </div>

    <n-modal
      v-model:show="inputModalVisible"
      preset="card"
      title="流程输入变量定义"
      style="width: 1080px; max-width: 96vw"
    >
      <p class="modal-tip">
        定义启动流程时由调用者填写的参数，节点参数中通过「流程输入 inputs.变量名」引用。
      </p>
      <VariableSchemaEditor v-model="inputSchema" />
      <template #footer>
        <div class="modal-footer">
          <n-button type="primary" @click="inputModalVisible = false">完成</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="outputModalVisible"
      preset="card"
      title="流程最终输出映射（可选）"
      style="width: 820px; max-width: 94vw"
    >
      <p class="modal-tip">
        键为输出变量名，值为绑定对象（literal / from / template），例如把某个上游节点的输出映射为整个流程的输出。
      </p>
      <JsonEditor v-model="outputJson" height="260px" />
      <template #footer>
        <div class="modal-footer">
          <n-button @click="outputModalVisible = false">取消</n-button>
          <n-button type="primary" @click="saveOutputModal">保存映射</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="validateVisible"
      preset="card"
      title="发布校验结果"
      style="width: 680px; max-width: 94vw"
    >
      <div v-if="!issues.length && !warnings.length" class="validate-ok">
        校验通过，没有错误或警告。
      </div>
      <div v-else>
        <n-alert v-if="issues.length" type="error" :bordered="false" title="错误（需修复后才能发布）" class="mb-2" />
        <div
          v-for="(item, index) in issues"
          :key="'err' + index"
          class="issue-row error"
          @click="focusIssue(item)"
        >
          <span class="issue-code">{{ item.code }}</span>
          <span>{{ item.message }}</span>
        </div>
        <n-alert v-if="warnings.length" type="warning" :bordered="false" title="提示" class="mt-3 mb-2" />
        <div
          v-for="(item, index) in warnings"
          :key="'warn' + index"
          class="issue-row"
          @click="focusIssue(item)"
        >
          <span class="issue-code">{{ item.code }}</span>
          <span>{{ item.message }}</span>
        </div>
      </div>
    </n-modal>

    <n-modal
      v-model:show="publishVisible"
      preset="card"
      title="发布任务流版本"
      style="width: 480px; max-width: 92vw"
    >
      <p class="modal-tip">发布会冻结当前已保存草稿为不可变版本，后续新执行默认使用最新发布版本。</p>
      <n-input
        v-model:value="publishNote"
        type="textarea"
        :rows="3"
        placeholder="版本说明（可选），如：接入监控模板和通知模板"
      />
      <template #footer>
        <div class="modal-footer">
          <n-button @click="publishVisible = false">取消</n-button>
          <n-button type="primary" :loading="publishing" @click="doPublish">
            确认发布
          </n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="versionsVisible"
      preset="card"
      title="发布版本历史"
      style="width: 820px; max-width: 95vw"
    >
      <n-spin :show="versionsLoading">
        <div v-if="!versions.length" class="validate-ok">还没有已发布版本</div>
        <div v-for="row in versions" :key="row.id" class="version-row">
          <div>
            <strong>v{{ row.version }}</strong>
            <n-tag
              v-if="row.id === flow?.published_version"
              size="tiny"
              type="success"
              :bordered="false"
              class="ml-2"
            >
              当前执行版本
            </n-tag>
            <div class="version-desc">{{ row.description || "无版本说明" }}</div>
          </div>
          <div class="version-meta">
            <span>{{ formatTime(row.published_at) }} · {{ row.graph?.nodes?.length || 0 }} 节点</span>
            <n-button size="tiny" @click="previewRow(row)">预览</n-button>
            <n-popconfirm
              v-if="isAdmin"
              @positive-click="restoreRow(row)"
            >
              <template #trigger>
                <n-button size="tiny" type="primary" secondary>复制到草稿</n-button>
              </template>
              用 v{{ row.version }} 覆盖当前编辑草稿？不影响当前已发布版本。
            </n-popconfirm>
          </div>
        </div>
      </n-spin>
    </n-modal>

    <n-modal
      v-model:show="previewVisible"
      preset="card"
      :title="previewTitle"
      style="width: 1080px; max-width: 95vw"
    >
      <FlowGraphCanvas :graph="previewGraph" height="480px" />
    </n-modal>

    <run-flow-dialog
      v-model:show="runVisible"
      :flow="flow"
      @created="onRunCreated"
    />
    <flow-run-detail-drawer
      v-model:show="detailVisible"
      :run-id="detailRunId"
      @open-run="id => (detailRunId = id)"
    />
  </div>
</template>

<style scoped>
.designer-page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 24px);
  min-height: 560px;
}

.designer-header {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  margin-bottom: 10px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
}

.header-left {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.flow-title-line {
  display: flex;
  gap: 6px;
  align-items: center;
}

.flow-title-line strong {
  font-size: 14px;
}

.flow-subtitle {
  font-size: 11px;
  color: var(--text-secondary);
}

.header-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.loading-banner {
  padding: 4px 10px;
  font-size: 12px;
  color: var(--text-secondary);
}

.designer-body {
  display: grid;
  grid-template-columns: 250px minmax(0, 1fr) 370px;
  flex: 1;
  min-height: 0;
  overflow: hidden;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
}

.palette {
  display: flex;
  flex-direction: column;
  min-height: 0;
  border-right: 1px solid var(--db-border-light);
}

.palette-section {
  padding: 10px;
}

.templates-section {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  border-top: 1px solid var(--db-border-light);
}

.template-cards {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.palette-title {
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 600;
}

.palette-tip-small {
  margin-bottom: 8px;
  font-size: 11px;
  line-height: 1.5;
  color: var(--text-secondary);
}

.palette-card {
  padding: 8px 9px;
  margin-bottom: 6px;
  cursor: grab;
  background: var(--bg-inset, #f8fafc);
  border: 1px solid var(--db-border-light);
  border-radius: 7px;
  transition: border-color 0.15s;
}

.palette-card:hover {
  border-color: var(--primary);
}

.palette-card.disabled {
  cursor: default;
  opacity: 0.7;
}

.palette-card-name {
  font-size: 12px;
  font-weight: 600;
}

.palette-card-desc {
  margin-top: 2px;
  font-size: 11px;
  color: var(--text-secondary);
}

.output-count {
  margin-top: 3px;
  overflow: hidden;
  font-size: 10px;
  color: var(--primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.canvas-area {
  position: relative;
  min-width: 0;
  min-height: 0;
  background: #f8fafc;
}

.inspector {
  min-height: 0;
  border-left: 1px solid var(--db-border-light);
}

.inspector-scroll {
  height: 100%;
}

.inspector-content {
  padding: 12px 14px 20px;
}

.inspector-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
  font-size: 13px;
}

.two-cols {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.stack-inputs {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
}

.subsection-title {
  margin: 12px 0 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary);
}

.param-binding-card,
.branch-card {
  padding: 9px;
  margin-bottom: 8px;
  background: var(--bg-inset, #f8fafc);
  border: 1px solid var(--db-border-light);
  border-radius: 7px;
}

.param-binding-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 600;
}

.param-name-hint {
  margin-top: 2px;
  font-size: 11px;
  color: var(--text-secondary);
}

.required-star {
  color: #d03050;
}

.custom-param-add {
  display: flex;
  gap: 6px;
  margin-bottom: 8px;
}

.branch-head {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 12px;
}

.branch-head > span:first-child {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.default-label {
  font-size: 11px;
  color: var(--text-secondary);
}

.cond-row {
  display: grid;
  grid-template-columns: 118px minmax(0, 1fr);
  gap: 6px;
}

.inspector-hint {
  font-size: 11px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.concurrency-presets {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.edge-path-text {
  font-size: 12px;
  color: var(--text-secondary);
}

.modal-tip {
  margin-top: 0;
  font-size: 12px;
  color: var(--text-secondary);
}

.modal-footer {
  display: flex;
  justify-content: flex-end;
}

.issue-row {
  display: flex;
  gap: 8px;
  padding: 7px 9px;
  margin-bottom: 4px;
  font-size: 12px;
  cursor: pointer;
  background: var(--bg-inset, #f8fafc);
  border-radius: 6px;
}

.issue-row.error {
  color: #d03050;
}

.issue-code {
  flex-shrink: 0;
  font-family: ui-monospace, monospace;
  font-size: 11px;
}

.validate-ok {
  padding: 20px;
  text-align: center;
  color: var(--text-secondary);
}

.version-row {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 6px;
  border-bottom: 1px solid var(--db-border-light);
}

.version-desc {
  margin-top: 3px;
  font-size: 12px;
  color: var(--text-secondary);
}

.version-meta {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 11px;
  color: var(--text-secondary);
}

.empty-small {
  padding: 20px 0;
  font-size: 12px;
  text-align: center;
  color: var(--text-secondary);
}

.mb-2 {
  margin-bottom: 8px;
}

.mb-1 {
  margin-bottom: 4px;
}

.mt-1 {
  margin-top: 4px;
}

.mt-2 {
  margin-top: 8px;
}

.mt-3 {
  margin-top: 12px;
}

.ml-2 {
  margin-left: 8px;
}
</style>
