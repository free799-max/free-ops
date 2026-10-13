/** 流水线原子节点类型：由后端维护（/api/cicd/atomic-nodes/），这里做前端共享缓存 */

import { computed, ref } from "vue";

import { getAtomicNodes, type PipelineAtomicNode } from "@/api/cicd";

export type ReleaseAction = "build" | "release" | "back";

/** 全部发布动作：新节点默认全勾；都不勾 = 所有动作都跳过该节点 */
export const ALL_RELEASE_ACTIONS: ReleaseAction[] = [
  "build",
  "release",
  "back"
];

export interface NodeConfig {
  /** 超时时间（秒），0 表示不限制 */
  timeout: number;
  /** 失败重试次数 */
  retries: number;
  /** 失败策略：abort 终止流水线 / continue 继续流水线 */
  onFailure: "abort" | "continue";
  /** 归属的发布动作：勾中的动作才执行该节点，空数组 = 所有动作都跳过 */
  actions: ReleaseAction[];
}

export interface PipelineNodeData extends NodeConfig {
  label: string;
  nodeType: string;
  [key: string]: unknown;
}

export const DEFAULT_NODE_CONFIG: NodeConfig = {
  timeout: 600,
  retries: 0,
  onFailure: "abort",
  actions: [...ALL_RELEASE_ACTIONS]
};

/** 发布动作选项（节点编辑勾选） */
export const RELEASE_ACTION_OPTIONS: { value: ReleaseAction; label: string }[] =
  [
    { value: "build", label: "打包" },
    { value: "release", label: "发布" },
    { value: "back", label: "回退" }
  ];

/** 全部原子节点（含停用） */
export const atomicNodes = ref<PipelineAtomicNode[]>([]);
const loaded = ref(false);

export async function loadAtomicNodes(force = false) {
  if (loaded.value && !force) return;
  const res = await getAtomicNodes();
  atomicNodes.value = res.data || [];
  loaded.value = true;
}

/** 设计器面板可拖拽的节点：仅启用 */
export const activeNodeTypes = computed(() =>
  atomicNodes.value.filter(n => n.is_active)
);

/** 编码未匹配到节点定义时的兜底展示（如历史编排里的旧类型） */
const FALLBACK_META = {
  code: "",
  name: "未知节点",
  icon: "ri:terminal-box-line",
  color: "#64748b",
  description: ""
};

export function getNodeMeta(
  code: string
): Pick<
  PipelineAtomicNode,
  "code" | "name" | "icon" | "color" | "description"
> {
  return atomicNodes.value.find(n => n.code === code) ?? FALLBACK_META;
}
