<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import { NButton, NPopconfirm, NSwitch, NTag, NTooltip } from "naive-ui";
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
import { IconifyIconOnline } from "@/components/ReIcon";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createAtomicNode,
  createPipeline,
  deleteAtomicNode,
  deletePipeline,
  getJenkinsInstances,
  getJenkinsJobTemplates,
  getPipelines,
  updateAtomicNode,
  updatePipeline,
  type JenkinsInstance,
  type Pipeline,
  type PipelineAtomicNode
} from "@/api/cicd";
import { getNotifyChannels } from "@/api/notify";
import PipelineNode from "./components/PipelineNode.vue";
import PipelineEdge from "./components/PipelineEdge.vue";
import VariablesDrawer from "./components/VariablesDrawer.vue";
import {
  activeNodeTypes,
  ALL_RELEASE_ACTIONS,
  atomicNodes,
  DEFAULT_NODE_CONFIG,
  getNodeMeta,
  loadAtomicNodes,
  RELEASE_ACTION_OPTIONS,
  type NodeConfig,
  type PipelineNodeData,
  type ReleaseAction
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
onMounted(() => loadAtomicNodes());

const fmtTime = (v: string) =>
  v ? dayjs(v).format("YYYY-MM-DD HH:mm:ss") : "-";

// ---------------- 页面模式：列表 / 设计器 ----------------

const mode = ref<"list" | "design">("list");
const current = ref<Pipeline | null>(null);

// ---------------- 新建流水线 ----------------

// 接入平台选项：基本设置中启用的 Jenkins 实例
const platformOptions = ref<{ label: string; value: number }[]>([]);

async function loadPlatforms() {
  const res = await getJenkinsInstances({
    is_active: "true",
    page_size: 200
  });
  platformOptions.value = (res.data?.list ?? []).map(
    (item: JenkinsInstance) => ({
      label: item.is_default ? `${item.name}（默认）` : item.name,
      value: item.id
    })
  );
}

onMounted(loadPlatforms);

// Job 模板选项：当前接入平台下启用的模板（应用配置同步 Jenkins Job 用）
const jobTemplateOptions = ref<{ label: string; value: number }[]>([]);

async function loadJobTemplates(instanceId: number | null) {
  if (!instanceId) {
    jobTemplateOptions.value = [];
    return;
  }
  const res = await getJenkinsJobTemplates({
    instance: instanceId,
    is_active: "true",
    page_size: 200
  });
  jobTemplateOptions.value = (res.data?.list ?? []).map(item => ({
    label: item.name,
    value: item.id
  }));
}

const createVisible = ref(false);
const createForm = reactive({
  name: "",
  desc: "",
  jenkins_instance: null as number | null,
  job_template: null as number | null
});

function openCreate() {
  createForm.name = "";
  createForm.desc = "";
  createForm.jenkins_instance = null;
  createForm.job_template = null;
  jobTemplateOptions.value = [];
  createVisible.value = true;
}

function onCreatePlatformChange(value: number | null) {
  createForm.jenkins_instance = value;
  createForm.job_template = null;
  loadJobTemplates(value);
}

async function submitCreate() {
  if (!createForm.name.trim()) {
    message("请填写流水线名称", { type: "warning" });
    return;
  }
  if (!createForm.jenkins_instance) {
    message("请选择接入平台", { type: "warning" });
    return;
  }
  const res = await createPipeline({
    name: createForm.name.trim(),
    description: createForm.desc.trim(),
    jenkins_instance: createForm.jenkins_instance,
    job_template: createForm.job_template,
    graph: { nodes: [], edges: [] }
  });
  createVisible.value = false;
  await loadPipelines();
  openDesigner(res.data);
}

async function changePlatform(value: number | null) {
  if (!current.value) return;
  const res = await updatePipeline(current.value.id, {
    jenkins_instance: value,
    // 接入平台变更后原 Job 模板不再属于该平台，一并清空
    job_template: null
  });
  current.value = res.data;
  loadJobTemplates(value);
  message("接入平台已更新", { type: "success" });
}

async function changeJobTemplate(value: number | null) {
  if (!current.value) return;
  const res = await updatePipeline(current.value.id, {
    job_template: value
  });
  current.value = res.data;
  message("Job 模板已更新", { type: "success" });
}

async function removePipeline(row: Pipeline) {
  await deletePipeline(row.id);
  message("已删除", { type: "success" });
  await loadPipelines();
}

const EditIcon = useRenderIcon("ri:edit-line");
const DesignIcon = useRenderIcon("ri:flow-chart");
const CopyIcon = useRenderIcon("ri:file-copy-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

// ---------------- 编辑基本信息 ----------------

const editInfoVisible = ref(false);
const editInfoForm = reactive({ id: 0, name: "", description: "" });

function openEditInfo(row: Pipeline) {
  editInfoForm.id = row.id;
  editInfoForm.name = row.name;
  editInfoForm.description = row.description || "";
  editInfoVisible.value = true;
}

async function submitEditInfo() {
  if (!editInfoForm.name.trim()) {
    message("请填写流水线名称", { type: "warning" });
    return;
  }
  await updatePipeline(editInfoForm.id, {
    name: editInfoForm.name.trim(),
    description: editInfoForm.description.trim()
  });
  editInfoVisible.value = false;
  message("已保存", { type: "success" });
  await loadPipelines();
}

// 复制流水线：弹窗确认，可改名称和描述，编排图、参数定义、通知配置一并拷贝
const copyVisible = ref(false);
const copyForm = reactive({ name: "", description: "" });
let copySource: Pipeline | null = null;

function openCopy(row: Pipeline) {
  copySource = row;
  copyForm.name = `${row.name}-副本`;
  copyForm.description = row.description || "";
  copyVisible.value = true;
}

async function submitCopy() {
  if (!copySource) return;
  if (!copyForm.name.trim()) {
    message("请填写流水线名称", { type: "warning" });
    return;
  }
  await createPipeline({
    name: copyForm.name.trim(),
    description: copyForm.description.trim(),
    jenkins_instance: copySource.jenkins_instance,
    job_template: copySource.job_template,
    graph: copySource.graph,
    variables: copySource.variables,
    is_active: copySource.is_active,
    notify_on_failure: copySource.notify_on_failure,
    notify_on_success: copySource.notify_on_success,
    notify_channels: copySource.notify_channels
  });
  copyVisible.value = false;
  message("已复制", { type: "success" });
  await loadPipelines();
}

const columns: DataTableColumns<Pipeline> = [
  {
    title: "流水线名称",
    key: "name",
    width: 180,
    ellipsis: { tooltip: true }
  },
  {
    title: "描述",
    key: "description",
    minWidth: 200,
    ellipsis: { tooltip: true },
    render: row => row.description || "-"
  },
  {
    title: "接入平台",
    key: "jenkins_instance_name",
    width: 130,
    align: "center",
    render: row =>
      row.jenkins_instance_name
        ? h(
            NTag,
            { size: "small", type: "info" },
            {
              default: () => row.jenkins_instance_name
            }
          )
        : "-"
  },
  {
    title: "Job 模板",
    key: "job_template_name",
    width: 150,
    align: "center",
    ellipsis: { tooltip: true },
    render: row => row.job_template_name || "-"
  },
  {
    title: "节点数",
    key: "nodes",
    width: 70,
    align: "center",
    render: row => row.graph?.nodes?.length ?? 0
  },
  {
    title: "关联应用",
    key: "apps_count",
    width: 80,
    align: "center",
    render: row => row.apps_count ?? 0
  },
  {
    title: "状态",
    key: "is_active",
    width: 80,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.is_active ? "success" : "default",
          bordered: false
        },
        { default: () => (row.is_active ? "启用" : "停用") }
      )
  },
  { title: "创建人", key: "created_by_name", width: 100, align: "center" },
  {
    title: "更新时间",
    key: "updated_at",
    width: 165,
    render: row => fmtTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 150,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "编辑",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => openEditInfo(row)
                },
                { icon: () => h(EditIcon) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "设计",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => openDesigner(row)
                },
                { icon: () => h(DesignIcon) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "复制",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => openCopy(row)
                },
                { icon: () => h(CopyIcon) }
              )
          }
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => removePipeline(row) },
          {
            default: () => "确认删除该流水线？",
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => "删除",
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "error"
                      },
                      { icon: () => h(DeleteIcon) }
                    )
                }
              )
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
  // 老节点未设置过 actions：归一化为全勾（所有动作都执行），保存后落库
  nodes.value = JSON.parse(JSON.stringify(record.graph?.nodes ?? [])).map(
    (n: { data?: Record<string, unknown> }) => {
      if (n.data && !Array.isArray(n.data.actions)) {
        n.data.actions = [...ALL_RELEASE_ACTIONS];
      }
      return n;
    }
  );
  edges.value = JSON.parse(JSON.stringify(record.graph?.edges ?? [])).map(
    (e: Edge) => ({ type: "custom", ...e })
  );
  mode.value = "design";
  loadJobTemplates(record.jenkins_instance);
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

// ---------------- 通知设置 ----------------

const notifyVisible = ref(false);
const notifySaving = ref(false);
const notifyChannelOptions = ref<Array<{ label: string; value: number }>>([]);
const notifyForm = reactive({
  notify_on_failure: true,
  notify_on_success: false,
  notify_channels: [] as number[]
});

async function openNotify() {
  if (!current.value) return;
  notifyForm.notify_on_failure = current.value.notify_on_failure;
  notifyForm.notify_on_success = current.value.notify_on_success;
  notifyForm.notify_channels = [...(current.value.notify_channels ?? [])];
  try {
    const r = await getNotifyChannels({ page_size: 500 });
    notifyChannelOptions.value = (r.data?.list || []).map(x => ({
      label: x.name,
      value: x.id
    }));
  } catch {
    message("加载通知渠道失败", { type: "error" });
  }
  notifyVisible.value = true;
}

async function saveNotify() {
  if (!current.value) return;
  notifySaving.value = true;
  try {
    const res = await updatePipeline(current.value.id, {
      notify_on_failure: notifyForm.notify_on_failure,
      notify_on_success: notifyForm.notify_on_success,
      notify_channels: notifyForm.notify_channels
    });
    current.value = res.data;
    notifyVisible.value = false;
    message("通知设置已保存", { type: "success" });
  } finally {
    notifySaving.value = false;
  }
}

// ---------------- 原子节点维护 ----------------

const nodeManageVisible = ref(false);
const nodeEditVisible = ref(false);
const nodeSaving = ref(false);
const iconPickerVisible = ref(false);

const iconOptions = [
  { icon: "ri:git-branch-line", color: "#f05033" },
  { icon: "ri:download-2-line", color: "#2080f0" },
  { icon: "ri:test-tube-line", color: "#18a058" },
  { icon: "ri:tools-line", color: "#f0a020" },
  { icon: "ri:package-line", color: "#8b5cf6" },
  { icon: "ri:rocket-line", color: "#d03050" },
  { icon: "ri:notification-3-line", color: "#0891b2" },
  { icon: "ri:terminal-box-line", color: "#334155" },
  { icon: "ri:file-code-line", color: "#0d9488" },
  { icon: "ri:code-box-line", color: "#6366f1" },
  { icon: "ri:bug-line", color: "#dc2626" },
  { icon: "ri:shield-check-line", color: "#16a34a" },
  { icon: "ri:search-eye-line", color: "#7c3aed" },
  { icon: "ri:database-2-line", color: "#2563eb" },
  { icon: "ri:server-line", color: "#475569" },
  { icon: "ri:cloud-line", color: "#0284c7" },
  { icon: "ri:archive-line", color: "#b45309" },
  { icon: "ri:settings-3-line", color: "#64748b" },
  { icon: "ri:cpu-line", color: "#9333ea" },
  { icon: "ri:stack-line", color: "#0891b2" },
  { icon: "ri:puzzle-line", color: "#db2777" },
  { icon: "ri:global-line", color: "#059669" },
  { icon: "ri:lock-line", color: "#ca8a04" },
  { icon: "ri:mail-send-line", color: "#e11d48" }
];

const colorSwatches = [
  "#64748b",
  "#18a058",
  "#2080f0",
  "#f0a020",
  "#d03050",
  "#7c3aed",
  "#0891b2",
  "#c2410c"
];
const nodeEditForm = reactive({
  id: null as number | null,
  code: "",
  name: "",
  icon: "ri:terminal-box-line",
  color: "#64748b",
  description: "",
  sort: 0,
  is_active: true
});

function openNodeCreate() {
  Object.assign(nodeEditForm, {
    id: null,
    code: "",
    name: "",
    icon: "ri:terminal-box-line",
    color: "#64748b",
    description: "",
    sort: (atomicNodes.value.at(-1)?.sort ?? 0) + 10,
    is_active: true
  });
  nodeEditVisible.value = true;
}

function openNodeEdit(row: PipelineAtomicNode) {
  Object.assign(nodeEditForm, {
    id: row.id,
    code: row.code,
    name: row.name,
    icon: row.icon,
    color: row.color,
    description: row.description,
    sort: row.sort,
    is_active: row.is_active
  });
  nodeEditVisible.value = true;
}

async function submitNodeEdit() {
  if (!nodeEditForm.code.trim()) {
    message("请填写节点编码", { type: "warning" });
    return;
  }
  if (!nodeEditForm.name.trim()) {
    message("请填写节点名称", { type: "warning" });
    return;
  }
  nodeSaving.value = true;
  try {
    const data = {
      code: nodeEditForm.code.trim(),
      name: nodeEditForm.name.trim(),
      icon: nodeEditForm.icon.trim() || "ri:terminal-box-line",
      color: nodeEditForm.color,
      description: nodeEditForm.description.trim(),
      sort: nodeEditForm.sort,
      is_active: nodeEditForm.is_active
    };
    if (nodeEditForm.id) {
      await updateAtomicNode(nodeEditForm.id, data);
    } else {
      await createAtomicNode(data);
    }
    nodeEditVisible.value = false;
    await loadAtomicNodes(true);
    message("已保存", { type: "success" });
  } finally {
    nodeSaving.value = false;
  }
}

async function removeAtomicNode(row: PipelineAtomicNode) {
  await deleteAtomicNode(row.id);
  await loadAtomicNodes(true);
  message("已删除", { type: "success" });
}

async function toggleNodeActive(row: PipelineAtomicNode, value: boolean) {
  await updateAtomicNode(row.id, { is_active: value });
  await loadAtomicNodes(true);
}

const nodeManageColumns: DataTableColumns<PipelineAtomicNode> = [
  {
    title: "节点",
    key: "name",
    minWidth: 150,
    render: row =>
      h("div", { class: "flex items-center gap-2" }, [
        h(
          "span",
          {
            class: "palette-icon",
            style: { background: row.color }
          },
          [h(IconifyIconOnline, { icon: row.icon })]
        ),
        h("span", null, row.name)
      ])
  },
  { title: "编码", key: "code", width: 120 },
  { title: "排序", key: "sort", width: 60 },
  {
    title: "启用",
    key: "is_active",
    width: 70,
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.is_active,
        "onUpdate:value": (v: boolean) => toggleNodeActive(row, v)
      })
  },
  {
    title: "操作",
    key: "actions",
    width: 120,
    render: row =>
      h("div", { class: "flex gap-2" }, [
        h(
          NButton,
          { size: "small", onClick: () => openNodeEdit(row) },
          () => "编辑"
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => removeAtomicNode(row) },
          {
            trigger: () => h(NButton, { size: "small" }, () => "删除"),
            default: () => "确认删除该原子节点？"
          }
        )
      ])
  }
];

// 拖拽放置节点
function onDragStart(e: DragEvent, code: string) {
  e.dataTransfer?.setData("application/vueflow-node-type", code);
  if (e.dataTransfer) e.dataTransfer.effectAllowed = "move";
}

function onDrop(e: DragEvent) {
  const code = e.dataTransfer?.getData("application/vueflow-node-type");
  const metaNode = code
    ? activeNodeTypes.value.find(t => t.code === code)
    : null;
  if (!metaNode) return;
  const position = screenToFlowCoordinate({ x: e.clientX, y: e.clientY });
  nodes.value.push({
    id: `node_${Date.now()}_${nodeSeq++}`,
    type: "pipelineNode",
    position,
    data: {
      ...DEFAULT_NODE_CONFIG,
      actions: [...ALL_RELEASE_ACTIONS],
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
  addEdges({ ...conn, animated: true, type: "custom" });
});

// ---------------- 节点编辑抽屉 ----------------

const editorVisible = ref(false);
const editingId = ref<string | null>(null);
const editForm = reactive<NodeConfig & { label: string; nodeType: string }>({
  label: "",
  nodeType: "",
  ...DEFAULT_NODE_CONFIG,
  actions: [...ALL_RELEASE_ACTIONS]
});

const editingMeta = computed(() => getNodeMeta(editForm.nodeType));

function onNodeClick({ node }: NodeMouseEvent) {
  editingId.value = node.id;
  // 老节点未设置过 actions：按全勾展示，保存后落为显式列表
  const actions = Array.isArray(node.data?.actions)
    ? [...(node.data.actions as ReleaseAction[])]
    : [...ALL_RELEASE_ACTIONS];
  Object.assign(editForm, {
    label: node.data?.label ?? "",
    nodeType: node.data?.nodeType ?? "",
    timeout: node.data?.timeout ?? DEFAULT_NODE_CONFIG.timeout,
    retries: node.data?.retries ?? 0,
    onFailure: node.data?.onFailure ?? "abort",
    actions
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
        :bordered="false"
        :scroll-x="1300"
        striped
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
          <n-select
            :value="current?.jenkins_instance ?? null"
            :options="platformOptions"
            placeholder="接入平台"
            size="small"
            clearable
            style="width: 200px"
            @update:value="changePlatform"
          />
          <n-select
            :value="current?.job_template ?? null"
            :options="jobTemplateOptions"
            placeholder="Job 模板（应用配置同步用）"
            size="small"
            clearable
            :disabled="!current?.jenkins_instance"
            style="width: 200px"
            @update:value="changeJobTemplate"
          />
          <div class="toolbar-actions">
            <n-button size="small" @click="autoLayout">自动排列</n-button>
            <n-button size="small" @click="varsVisible = true">参数</n-button>
            <n-button size="small" @click="openNotify">通知</n-button>
            <n-popconfirm @positive-click="clearCanvas">
              <template #trigger>
                <n-button size="small">清空画布</n-button>
              </template>
              确认清空全部节点？
            </n-popconfirm>
            <n-button size="small" type="primary" @click="savePipeline">
              保存
            </n-button>
          </div>
        </div>

        <div class="designer-body">
          <!-- 原子节点面板 -->
          <div class="node-palette">
            <div class="palette-title">
              <span>原子节点</span>
              <n-button
                quaternary
                size="tiny"
                title="维护原子节点"
                @click="nodeManageVisible = true"
              >
                <template #icon>
                  <IconifyIconOnline icon="ri:settings-3-line" />
                </template>
              </n-button>
            </div>
            <div
              v-for="t in activeNodeTypes"
              :key="t.code"
              class="palette-item"
              draggable="true"
              :title="t.description"
              @dragstart="onDragStart($event, t.code)"
            >
              <span class="palette-icon" :style="{ background: t.color }">
                <IconifyIconOnline :icon="t.icon" />
              </span>
              {{ t.name }}
            </div>
            <n-empty
              v-if="!activeNodeTypes.length"
              description="暂无启用的原子节点"
              size="small"
              style="margin-top: 24px"
            />
            <div class="palette-tip">
              拖拽节点到画布，按流程顺序连线编排；点连线中点的 × 断开连接，
              选中连线或节点后按 Delete 也可删除
            </div>
          </div>

          <!-- 画布 -->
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
            >
              <Background pattern-color="#c0c4cc" :gap="16" />
              <Controls />
              <MiniMap />
              <template #node-pipelineNode="props">
                <PipelineNode v-bind="props" />
              </template>
              <template #edge-custom="edgeProps">
                <PipelineEdge v-bind="edgeProps" />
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
          <n-form
            label-placement="top"
            :show-feedback="false"
            class="node-form"
          >
            <n-form-item label="节点名称">
              <n-input v-model:value="editForm.label" placeholder="节点名称" />
            </n-form-item>
            <n-grid :cols="2" :x-gap="12">
              <n-form-item-gi label="超时时间（秒）">
                <n-input-number
                  v-model:value="editForm.timeout"
                  :min="0"
                  placeholder="0 为不限制"
                />
              </n-form-item-gi>
              <n-form-item-gi label="失败重试（次）">
                <n-input-number
                  v-model:value="editForm.retries"
                  :min="0"
                  :max="5"
                />
              </n-form-item-gi>
            </n-grid>
            <n-form-item label="失败策略" class="failure-policy">
              <n-radio-group v-model:value="editForm.onFailure">
                <n-radio-button value="abort">终止流水线</n-radio-button>
                <n-radio-button value="continue">继续流水线</n-radio-button>
              </n-radio-group>
            </n-form-item>
            <n-form-item>
              <template #label>
                发布动作
                <n-tooltip trigger="hover">
                  <template #trigger>
                    <IconifyIconOnline
                      icon="ri:question-line"
                      class="action-label-icon"
                    />
                  </template>
                  勾中的动作才会执行该节点，都不勾则所有动作都跳过
                </n-tooltip>
              </template>
              <div class="action-select">
                <n-checkbox-group v-model:value="editForm.actions">
                  <n-space>
                    <n-checkbox
                      v-for="opt in RELEASE_ACTION_OPTIONS"
                      :key="opt.value"
                      :value="opt.value"
                    >
                      {{ opt.label }}
                    </n-checkbox>
                  </n-space>
                </n-checkbox-group>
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
      <!-- 通知设置弹窗 -->
      <n-modal
        v-model:show="notifyVisible"
        preset="card"
        class="pipeline-notify-dialog"
        title="通知设置"
        style="width: 560px"
      >
        <n-form
          label-placement="left"
          label-width="90px"
          :show-feedback="false"
        >
          <n-form-item label="失败时通知">
            <n-switch v-model:value="notifyForm.notify_on_failure" />
            <span class="notify-tip">任一节点失败导致流水线终止时发送</span>
          </n-form-item>
          <n-form-item label="成功时通知">
            <n-switch v-model:value="notifyForm.notify_on_success" />
          </n-form-item>
          <n-form-item label="通知渠道">
            <n-select
              v-model:value="notifyForm.notify_channels"
              multiple
              clearable
              filterable
              :options="notifyChannelOptions"
              placeholder="选择通知渠道（系统管理-通知管理中维护）"
            />
          </n-form-item>
        </n-form>
        <template #footer>
          <div class="modal-footer">
            <n-button @click="notifyVisible = false">取消</n-button>
            <n-button
              type="primary"
              :loading="notifySaving"
              @click="saveNotify"
            >
              保存
            </n-button>
          </div>
        </template>
      </n-modal>
    </template>

    <!-- 新建流水线弹窗 -->
    <n-modal
      v-model:show="createVisible"
      preset="card"
      class="pipeline-create-dialog"
      title="新建流水线"
      style="width: 520px"
    >
      <n-form label-placement="left" label-width="90px" :show-feedback="false">
        <n-form-item label="流水线名称" required>
          <n-input
            v-model:value="createForm.name"
            placeholder="如：前端服务-生产发布"
          />
        </n-form-item>
        <n-form-item label="接入平台" required>
          <n-select
            :value="createForm.jenkins_instance"
            :options="platformOptions"
            placeholder="选择基本设置中接入的 Jenkins 平台"
            clearable
            @update:value="onCreatePlatformChange"
          />
        </n-form-item>
        <n-form-item label="Job 模板">
          <n-select
            v-model:value="createForm.job_template"
            :options="jobTemplateOptions"
            placeholder="应用配置同步 Jenkins Job 使用的模板"
            clearable
            :disabled="!createForm.jenkins_instance"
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

    <!-- 编辑基本信息弹窗 -->
    <n-modal
      v-model:show="editInfoVisible"
      preset="card"
      class="pipeline-create-dialog"
      title="编辑流水线"
      style="width: 520px"
    >
      <n-form label-placement="left" label-width="90px" :show-feedback="false">
        <n-form-item label="流水线名称" required>
          <n-input v-model:value="editInfoForm.name" />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="editInfoForm.description"
            type="textarea"
            :autosize="{ minRows: 2 }"
            placeholder="流水线用途说明"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="editInfoVisible = false">取消</n-button>
          <n-button type="primary" @click="submitEditInfo">保存</n-button>
        </div>
      </template>
    </n-modal>

    <!-- 复制流水线弹窗 -->
    <n-modal
      v-model:show="copyVisible"
      preset="card"
      class="pipeline-create-dialog"
      title="复制流水线"
      style="width: 520px"
    >
      <n-form label-placement="left" label-width="90px" :show-feedback="false">
        <n-form-item label="流水线名称" required>
          <n-input v-model:value="copyForm.name" />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="copyForm.description"
            type="textarea"
            :autosize="{ minRows: 2 }"
            placeholder="流水线用途说明"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="copyVisible = false">取消</n-button>
          <n-button type="primary" @click="submitCopy">复制</n-button>
        </div>
      </template>
    </n-modal>

    <!-- 原子节点维护弹窗 -->
    <n-modal
      v-model:show="nodeManageVisible"
      preset="card"
      title="原子节点维护"
      style="width: 640px"
    >
      <div class="node-manage-header">
        <span class="node-manage-tip">
          原子节点为编排元数据，停用后不再出现在左侧拖拽面板
        </span>
        <n-button type="primary" size="small" @click="openNodeCreate">
          <template #icon>
            <IconifyIconOnline icon="ri:add-line" />
          </template>
          新增节点
        </n-button>
      </div>
      <n-data-table
        size="small"
        :columns="nodeManageColumns"
        :data="atomicNodes"
        :pagination="{ pageSize: 10 }"
      />
    </n-modal>

    <!-- 原子节点编辑弹窗 -->
    <n-modal
      v-model:show="nodeEditVisible"
      preset="card"
      :title="nodeEditForm.id ? '编辑原子节点' : '新增原子节点'"
      style="width: 520px"
      class="node-edit-dialog"
    >
      <n-form label-placement="left" :label-width="84" :show-feedback="false">
        <n-form-item label="节点编码" required>
          <n-input
            v-model:value="nodeEditForm.code"
            placeholder="唯一标识，如 git-checkout"
            :disabled="!!nodeEditForm.id"
          />
        </n-form-item>
        <n-form-item label="节点名称" required>
          <n-input
            v-model:value="nodeEditForm.name"
            placeholder="如：代码拉取"
          />
        </n-form-item>
        <n-form-item label="图标">
          <n-popover
            v-model:show="iconPickerVisible"
            trigger="click"
            placement="bottom-start"
            :width="316"
          >
            <template #trigger>
              <div class="icon-select-trigger">
                <span
                  class="palette-icon"
                  :style="{ background: nodeEditForm.color }"
                >
                  <IconifyIconOnline :icon="nodeEditForm.icon" />
                </span>
                <span class="icon-select-name">{{ nodeEditForm.icon }}</span>
                <IconifyIconOnline
                  icon="ri:arrow-down-s-line"
                  class="icon-select-arrow"
                />
              </div>
            </template>
            <div class="icon-grid">
              <span
                v-for="opt in iconOptions"
                :key="opt.icon"
                class="icon-grid-item"
                :class="{ active: nodeEditForm.icon === opt.icon }"
                :style="{
                  color: opt.color,
                  background: opt.color + '1a',
                  borderColor:
                    nodeEditForm.icon === opt.icon ? opt.color : 'transparent'
                }"
                :title="opt.icon"
                @click="
                  nodeEditForm.icon = opt.icon;
                  iconPickerVisible = false;
                "
              >
                <IconifyIconOnline :icon="opt.icon" />
              </span>
            </div>
            <n-input
              v-model:value="nodeEditForm.icon"
              size="small"
              placeholder="自定义 Iconify 图标名"
              class="icon-custom-input"
            />
          </n-popover>
        </n-form-item>
        <n-form-item label="颜色">
          <n-color-picker
            v-model:value="nodeEditForm.color"
            :swatches="colorSwatches"
          />
        </n-form-item>
        <n-form-item label="排序">
          <n-input-number v-model:value="nodeEditForm.sort" :min="0" />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="nodeEditForm.description"
            placeholder="节点用途说明"
          />
        </n-form-item>
        <n-form-item label="启用">
          <n-switch v-model:value="nodeEditForm.is_active" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="nodeEditVisible = false">取消</n-button>
          <n-button
            type="primary"
            :loading="nodeSaving"
            @click="submitNodeEdit"
          >
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
/* 撑满视口剩余高度，让表格紧贴底部（60px 顶栏 + 12/16px 内容 padding） */
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.list-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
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
  display: flex;
  align-items: center;
  justify-content: space-between;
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

.node-manage-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.node-manage-tip {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.icon-select-trigger {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
  padding: 4px 10px;
  font-size: 12px;
  cursor: pointer;
  border: 1px solid var(--el-border-color-lighter, #e0e0e6);
  border-radius: 3px;
  transition: border-color 0.3s;
}

.icon-select-trigger:hover {
  border-color: var(--el-color-primary, #18a058);
}

.icon-select-name {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--el-text-color-secondary, #909399);
  white-space: nowrap;
}

.icon-select-arrow {
  flex-shrink: 0;
  color: var(--el-text-color-secondary, #909399);
}

.icon-grid {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 8px;
}

.icon-grid-item {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 40px;
  font-size: 19px;
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: 8px;
  transition:
    transform 0.15s,
    box-shadow 0.15s;
}

.icon-grid-item:hover {
  box-shadow: 0 2px 8px rgb(0 0 0 / 12%);
  transform: translateY(-1px);
}

.icon-custom-input {
  margin-top: 10px;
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

.notify-tip {
  margin-left: 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.pipeline-create-dialog .n-form-item-label {
  white-space: nowrap;
}

.pipeline-create-dialog .n-form-item + .n-form-item {
  margin-top: 12px;
}

.node-edit-dialog .n-form-item {
  margin-bottom: 16px;
}

.node-edit-dialog .n-form-item-label {
  padding-right: 12px;
  white-space: nowrap;
}

/* 节点编辑抽屉表单：拉开间距，数字输入框占满，两项并排 */
.node-form .n-form-item {
  margin-bottom: 20px;
}

.node-form .n-form-item:last-child {
  margin-bottom: 0;
}

.node-form .n-form-item-label {
  padding-bottom: 8px;
  font-weight: 500;
}

.node-form .n-input-number {
  width: 100%;
}

/* 失败策略：与上一行拉开间距，按钮组按内容自适应宽度 */
.node-form .failure-policy {
  margin-top: 20px;
}

/* 发布动作：label 上的问号提示图标 */
.node-form .action-label-icon {
  margin-left: 4px;
  font-size: 14px;
  color: var(--el-text-color-secondary, #909399);
  vertical-align: -2px;
  cursor: help;
}

/* 失败策略按钮组：与应用配置一致的主题色填充选中态，去掉光晕 */
.node-form .n-radio-group {
  display: inline-flex;
  width: auto;
}

.node-form .n-radio-group .n-radio-button {
  padding: 0 16px;
  transition:
    color 0.2s ease,
    background-color 0.2s ease,
    border-color 0.2s ease;
}

.node-form .n-radio-button.n-radio-button--checked {
  background: var(--primary);
  border-color: var(--primary);
  box-shadow: none;
}

/* 光晕画在 state-border 上，需压过 naive :not(:active) 规则的优先级 */
.node-form
  .n-radio-button.n-radio-button--checked
  .n-radio-button__state-border,
.node-form
  .n-radio-button.n-radio-button--focus:not(:active)
  .n-radio-button__state-border {
  box-shadow: none;
}

.node-form .n-radio-button.n-radio-button--checked .n-radio__label {
  font-weight: 500;
  color: #fff;
}

.node-form .n-radio-button:not(.n-radio-button--checked):hover {
  color: var(--primary);
}
</style>
