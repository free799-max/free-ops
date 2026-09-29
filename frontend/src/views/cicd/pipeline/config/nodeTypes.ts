/** 流水线原子节点类型定义 */

export interface NodeTypeMeta {
  code: string;
  name: string;
  icon: string;
  color: string;
  desc: string;
  /** 节点默认执行配置 */
  defaults: NodeConfig;
}

export interface NodeConfig {
  /** 执行脚本 / 命令 */
  script: string;
  /** 超时时间（秒），0 表示不限制 */
  timeout: number;
  /** 失败重试次数 */
  retries: number;
  /** 失败策略：abort 终止流水线 / continue 继续后续节点 */
  onFailure: "abort" | "continue";
}

export interface PipelineNodeData extends NodeConfig {
  label: string;
  nodeType: string;
  [key: string]: unknown;
}

export const DEFAULT_NODE_CONFIG: NodeConfig = {
  script: "",
  timeout: 600,
  retries: 0,
  onFailure: "abort"
};

export const nodeTypes: NodeTypeMeta[] = [
  {
    code: "git-checkout",
    name: "代码拉取",
    icon: "ri:git-branch-line",
    color: "#3b82f6",
    desc: "从代码仓库拉取指定分支源码",
    defaults: { ...DEFAULT_NODE_CONFIG, script: "git checkout ${BRANCH}" }
  },
  {
    code: "install-deps",
    name: "依赖安装",
    icon: "ri:download-cloud-line",
    color: "#06b6d4",
    desc: "安装项目构建所需依赖",
    defaults: {
      ...DEFAULT_NODE_CONFIG,
      script: "pnpm install --frozen-lockfile"
    }
  },
  {
    code: "unit-test",
    name: "单元测试",
    icon: "ri:flask-line",
    color: "#8b5cf6",
    desc: "执行单元测试与质量检查",
    defaults: { ...DEFAULT_NODE_CONFIG, script: "pnpm test" }
  },
  {
    code: "build",
    name: "构建打包",
    icon: "ri:hammer-line",
    color: "#f97316",
    desc: "编译构建产物",
    defaults: { ...DEFAULT_NODE_CONFIG, script: "pnpm build" }
  },
  {
    code: "image",
    name: "镜像构建",
    icon: "ri:ship-line",
    color: "#14b8a6",
    desc: "构建并推送容器镜像",
    defaults: { ...DEFAULT_NODE_CONFIG, script: "docker build -t ${IMAGE} ." }
  },
  {
    code: "deploy",
    name: "部署发布",
    icon: "ri:rocket-2-line",
    color: "#ef4444",
    desc: "发布到目标环境",
    defaults: {
      ...DEFAULT_NODE_CONFIG,
      script: "kubectl rollout restart deploy/${APP}"
    }
  },
  {
    code: "notify",
    name: "消息通知",
    icon: "ri:notification-3-line",
    color: "#22c55e",
    desc: "发送流水线结果通知",
    defaults: { ...DEFAULT_NODE_CONFIG, onFailure: "continue" }
  },
  {
    code: "custom",
    name: "自定义脚本",
    icon: "ri:terminal-box-line",
    color: "#64748b",
    desc: "执行任意自定义脚本",
    defaults: { ...DEFAULT_NODE_CONFIG }
  }
];

export const nodeTypeMap: Record<string, NodeTypeMeta> = Object.fromEntries(
  nodeTypes.map(t => [t.code, t])
);
