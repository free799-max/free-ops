import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };

// ---------------- 类型定义 ----------------

/** Vue Flow 画布序列化结构 */
export interface PipelineGraph {
  nodes: any[];
  edges: any[];
}

/** 流水线参数定义；type=cmdb 时值为 CMDB 实例 ID，执行时解析为实例属性 */
export interface PipelineVariable {
  /** 变量名，脚本中以 ${NAME} 引用 */
  name: string;
  /** 展示名 */
  label?: string;
  type: "string" | "text" | "number" | "bool" | "choice" | "secret" | "cmdb";
  default?: any;
  required?: boolean;
  /** type=choice 时的可选项 */
  choices?: string[];
  /** type=cmdb 时引用的 CMDB 模型编码，如 project / k8s_cluster */
  model_code?: string;
  description?: string;
}

export interface Pipeline {
  id: number;
  name: string;
  description: string;
  /** 接入平台（Jenkins 实例），在基本设置中维护 */
  jenkins_instance: number | null;
  jenkins_instance_name: string | null;
  /** 应用配置同步 Jenkins Job 使用的模板，须属于接入平台 */
  job_template: number | null;
  job_template_name: string | null;
  graph: PipelineGraph;
  variables: PipelineVariable[];
  is_active: boolean;
  /** 关联该流水线的应用配置数（列表接口注解统计） */
  apps_count: number;
  /** 任一节点失败导致流水线终止时发送通知 */
  notify_on_failure: boolean;
  /** 流水线全部成功时发送通知 */
  notify_on_success: boolean;
  /** 通知渠道 ID 列表（系统管理-通知管理中维护） */
  notify_channels: number[];
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

/** 流水线原子节点类型：设计器左侧面板可拖拽的节点定义（纯编排元数据） */
export interface PipelineAtomicNode {
  id: number;
  code: string;
  name: string;
  /** Iconify 图标名 */
  icon: string;
  color: string;
  description: string;
  sort: number;
  is_active: boolean;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

const base = "/api/cicd";

// ---------------- 流水线 ----------------

export const getPipelines = () =>
  http.get<R<Pipeline[]>, any>(`${base}/pipelines/`);

export const createPipeline = (data: Partial<Pipeline>) =>
  http.post<R<Pipeline>, any>(`${base}/pipelines/`, { data });

export const updatePipeline = (id: number, data: Partial<Pipeline>) =>
  http.request<R<Pipeline>>("patch", `${base}/pipelines/${id}/`, { data });

export const deletePipeline = (id: number) =>
  http.request<R>("delete", `${base}/pipelines/${id}/`);

/** 解析执行上下文（参数调试用，与执行引擎同一入口） */
export const resolvePipelineContext = (
  id: number,
  values: Record<string, any>
) =>
  http.post<R<Record<string, any>>, any>(
    `${base}/pipelines/${id}/resolve-context/`,
    { data: { values } }
  );

// ---------------- 原子节点 ----------------

export const getAtomicNodes = (params?: Record<string, any>) =>
  http.get<R<PipelineAtomicNode[]>, any>(`${base}/atomic-nodes/`, { params });

export const createAtomicNode = (data: Partial<PipelineAtomicNode>) =>
  http.post<R<PipelineAtomicNode>, any>(`${base}/atomic-nodes/`, { data });

export const updateAtomicNode = (
  id: number,
  data: Partial<PipelineAtomicNode>
) =>
  http.request<R<PipelineAtomicNode>>("patch", `${base}/atomic-nodes/${id}/`, {
    data
  });

export const deleteAtomicNode = (id: number) =>
  http.request<R>("delete", `${base}/atomic-nodes/${id}/`);

// ---------------- 应用模板 ----------------

/** 应用模板参数定义（流水线参数的子集） */
export interface AppTemplateVariable {
  /** 变量名，配置文本中以 ${NAME} 引用 */
  name: string;
  label?: string;
  type: "string" | "text" | "number" | "bool" | "choice";
  default?: any;
  required?: boolean;
  /** type=choice 时的可选项 */
  choices?: string[];
  /** type=choice 时的选项数据源（CMDB 资源类型 key）；设置后忽略手动 choices */
  resource_key?: string;
  description?: string;
  /** 适用范围：all 通用 / server 仅服务器发布 / kube 仅容器发布，缺省 all */
  scope?: "all" | "server" | "kube";
}

/** kube_config.resources 的资源种类 */
export type KubeResourceKind =
  | "deployment"
  | "service"
  | "ingress"
  | "statefulset"
  | "configmap"
  | "secret";

/** 单个 K8s 资源条目：enabled 开关 + 自定义模板文本（空串 = 用后端内置默认模板） */
export interface KubeResourceConfig {
  enabled: boolean;
  template: string;
}

/** AppTemplate.kube_config.resources：6 种资源按需组合 */
export type KubeResourcesConfig = Record<KubeResourceKind, KubeResourceConfig>;

/**
 * 应用模板：按开发语言预置 服务器/容器 两套构建发布配置，
 * 文本字段支持 ${VAR} 占位符（内置变量 PROJECT/SYSTEM/APP_NAME/GIT_URL/
 * RELEASE_TYPE/DEV_LANGUAGE/DEV_STAGE/GRAY_TYPE/BUILD_REGION/REGION_CODE/
 * BUILD_VERSION/RUNTIME_CODE/ORIGIN/ENV + variables 定义的参数）。
 */
export interface AppTemplate {
  id: number;
  name: string;
  dev_language: "java" | "node" | "python" | "go" | "rust";
  description: string;
  /** 适用区域（CMDB 区域标识），空 = 不限区域 */
  origin: string;
  /** 适用环境（dev/test/staging/prod 等），空 = 不限环境 */
  env: string;
  variables: AppTemplateVariable[];
  /** 键对齐 AppDeployConfig 的 server 型字段 */
  server_config: Record<string, any>;
  /**
   * 键对齐 AppDeployConfig 的 kube 型字段：标量键（base_image/
   * image_registry/kube_cluster/replicas/ports/build_command/dockerfile）+
   * resources（6 种资源开关与模板）+ containers（附加容器模板名列表）
   */
  kube_config: Record<string, any>;
  is_builtin: boolean;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export const getAppTemplates = (params?: { dev_language?: string }) =>
  http.get<R<AppTemplate[]>, any>(`${base}/app-templates/`, { params });

export const getAppTemplate = (id: number) =>
  http.get<R<AppTemplate>, any>(`${base}/app-templates/${id}/`);

export const createAppTemplate = (data: Partial<AppTemplate>) =>
  http.post<R<AppTemplate>, any>(`${base}/app-templates/`, { data });

export const updateAppTemplate = (id: number, data: Partial<AppTemplate>) =>
  http.request<R<AppTemplate>>("patch", `${base}/app-templates/${id}/`, {
    data
  });

export const deleteAppTemplate = (id: number) =>
  http.request<R>("delete", `${base}/app-templates/${id}/`);

/** preview 返回：release_type=kube 时的资源清单产物 */
export interface AppTemplatePreviewKubeResult {
  /** 渲染后的标量配置 */
  config: Record<string, any>;
  /** 拼装好的 multi-doc YAML */
  manifest_yaml: string;
  /** 产物中的资源文档列表 */
  documents: Array<{ kind: string; name: string }>;
}

/** 渲染调试：{release_type, params?, context?} → server 返回渲染后的扁平配置 dict；kube 返回 {config, manifest_yaml, documents} */
export const previewAppTemplate = (
  id: number,
  data: {
    release_type: "server" | "kube";
    params?: Record<string, any>;
    context?: Record<string, any>;
  }
) =>
  http.post<R<Record<string, any> | AppTemplatePreviewKubeResult>, any>(
    `${base}/app-templates/${id}/preview/`,
    { data }
  );

/** 内置默认资源模板：{kind: 模板文本}，供查看、复制修改 */
export const getKubeResourceDefaults = () =>
  http.get<R<Record<KubeResourceKind, string>>, any>(
    `${base}/app-templates/kube-resource-defaults/`
  );

/** Jinja 模板语法校验：error 为 null 表示合法 */
export const validateJinjaTemplate = (template: string) =>
  http.post<R<{ error: string | null }>, any>(
    `${base}/app-templates/validate-template/`,
    { data: { template } }
  );

// ---------------- 容器模板 ----------------

/**
 * 容器模板：可复用的附加容器库（初始化容器 / 边车容器），应用模板
 * kube_config.containers 按 name 引用，渲染进 Deployment/StatefulSet 的 Pod
 */
export interface AppContainerTemplate {
  id: number;
  name: string;
  /** init 初始化容器 / sidecar 边车容器 */
  category: "init" | "sidecar";
  description: string;
  /** YAML + Jinja 模板文本：一个容器 spec 列表项 */
  template: string;
  is_builtin: boolean;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

/** 列表无分页，data 为数组 */
export const getContainerTemplates = () =>
  http.get<R<AppContainerTemplate[]>, any>(`${base}/container-templates/`);

export const createContainerTemplate = (data: Partial<AppContainerTemplate>) =>
  http.post<R<AppContainerTemplate>, any>(`${base}/container-templates/`, {
    data
  });

export const updateContainerTemplate = (
  id: number,
  data: Partial<AppContainerTemplate>
) =>
  http.request<R<AppContainerTemplate>>(
    "patch",
    `${base}/container-templates/${id}/`,
    { data }
  );

export const deleteContainerTemplate = (id: number) =>
  http.request<R>("delete", `${base}/container-templates/${id}/`);

// ---------------- 资源模板 ----------------

/**
 * 资源模板：6 种 K8s 资源的平台级默认模板维护。渲染优先级：
 * 应用模板自定义（resources.<kind>.template）> 平台级自定义 > 内置默认
 */
export interface AppResourceTemplate {
  id: number | null;
  kind: KubeResourceKind;
  kind_label: string;
  /** 有效模板文本（is_custom 时为平台级自定义，否则为内置默认模板） */
  template: string;
  /** 是否平台级自定义 */
  is_custom: boolean;
  updated_by: number | null;
  updated_by_name: string | null;
  created_at: string | null;
  updated_at: string | null;
}

/** 列表无分页，固定返回 6 种资源 */
export const getResourceTemplates = () =>
  http.get<R<AppResourceTemplate[]>, any>(`${base}/resource-templates/`);

/** 保存平台级自定义模板（按 kind 创建或更新） */
export const saveResourceTemplate = (
  kind: KubeResourceKind,
  template: string
) =>
  http.request<R<AppResourceTemplate>>(
    "put",
    `${base}/resource-templates/${kind}/`,
    { data: { template } }
  );

/** 恢复内置默认模板（删除平台级自定义） */
export const resetResourceTemplate = (kind: KubeResourceKind) =>
  http.request<R>("delete", `${base}/resource-templates/${kind}/`);

// ---------------- 应用配置 ----------------

/** 流水线步骤钩子：挂在画布节点上的前置/后置动作（shell 脚本或 HTTP 请求） */
export interface AppStepHook {
  /** 流水线画布节点 id */
  node_id: string;
  /** pre=步骤前 / post=步骤后 */
  position: "pre" | "post";
  name: string;
  type: "shell" | "http";
  /** type=shell 时的脚本内容，可用 ${VAR} 引用发布参数 */
  script?: string;
  /** type=http 时的请求方法，GET/POST/PUT/DELETE，默认 POST */
  method?: string;
  url?: string;
  headers?: Record<string, string>;
  body?: string;
  on_failure: "abort" | "continue";
  enabled: boolean;
}

/** 流水线画布节点（步骤）；level 为拓扑深度（0 起） */
export interface PipelineNodeItem {
  id: string;
  nodeType: string;
  label: string;
  actions?: string[];
  level: number;
}

/** 分层泳道视图：nodes 按画布顺序，edges 只含两端都在 nodes 内的边 */
export interface PipelineLaneView {
  nodes: PipelineNodeItem[];
  edges: Array<{ source: string; target: string }>;
}

export interface AppConfig {
  id: number;
  name: string;
  project: string;
  system: string;
  git_url: string;
  release_type: "server" | "kube";
  dev_language: "java" | "node" | "python" | "go" | "rust";
  dev_stage: "TEST" | "PROD";
  gray_type: "none" | "canary" | "blue_green" | "rolling";
  is_offline: boolean;
  build_region: string;
  build_version: string;
  pipeline: number | null;
  pipeline_name: string | null;
  /** 流水线步骤钩子列表 */
  step_hooks: AppStepHook[];
  /** Jenkins Job 同步状态（关联流水线的接入平台是 Jenkins 时自动同步） */
  sync_status: "never" | "success" | "failed";
  sync_status_label: string;
  sync_message: string;
  synced_at: string | null;
  description: string;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface AppDeployConfig {
  id: number;
  app: number;
  origin: string;
  env: string;
  // server 型
  deploy_targets: Array<{ resource: string; value: string; label?: string }>;
  build_command: string;
  packet_path: string;
  release_path: string;
  restart_command: string;
  manage_type: "systemd" | "supervisor";
  manage_config: string;
  /** 服务名称（systemd unit / supervisor program，空则自动推导） */
  service_name: string;
  /** 目标机上的远程配置文件路径（空则按管理方式推导） */
  config_path: string;
  // kube 型
  image_registry: string;
  base_image: string;
  kube_cluster: string;
  replicas: number;
  ports: number[];
  /** apply-template 渲染产出的 K8s 资源文档列表，每个资源独立展示与编辑 */
  manifest_docs: AppManifestDoc[];
  // 通用
  dockerfile: string;
}

/** 资源清单中的单个 K8s 资源文档 */
export interface AppManifestDoc {
  kind: string;
  name: string;
  yaml: string;
}

export interface AppEnvVar {
  id: number;
  app: number;
  origin: string;
  env: string;
  env_key: string;
  env_value: string;
  var_type: "text" | "radio" | "checkbox";
  var_options: Array<{ label: string; value: string }>;
}

export interface AppConfigDetail extends AppConfig {
  deploy_configs: AppDeployConfig[];
  env_vars: AppEnvVar[];
}

export const getAppConfigs = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  release_type?: string;
  dev_language?: string;
  dev_stage?: string;
  is_offline?: boolean | string;
}) =>
  http.get<R<{ total: number; list: AppConfig[] }>, any>(
    `${base}/app-configs/`,
    { params }
  );

export const createAppConfig = (data: Partial<AppConfig>) =>
  http.post<R<AppConfig>, any>(`${base}/app-configs/`, { data });

export const updateAppConfig = (id: number, data: Partial<AppConfig>) =>
  http.request<R<AppConfig>>("patch", `${base}/app-configs/${id}/`, { data });

export const deleteAppConfig = (id: number) =>
  http.request<R>("delete", `${base}/app-configs/${id}/`);

/** 手动重新同步 Jenkins Job（同步失败时重试） */
export const syncAppConfigJenkins = (id: number) =>
  http.post<R<AppConfig>, any>(`${base}/app-configs/${id}/sync-jenkins/`);

/** 应用配置聚合详情（含 deploy_configs 与 env_vars，不分页） */
export const getAppConfigDetail = (id: number) =>
  http.get<R<AppConfigDetail>, any>(`${base}/app-configs/${id}/detail-config/`);

/** 关联流水线的画布节点分层视图（含 level 与边），用于步骤钩子配置 */
export const getAppConfigPipelineNodes = (id: number) =>
  http.get<R<PipelineLaneView>, any>(
    `${base}/app-configs/${id}/pipeline-nodes/`
  );

/** 从模板创建/重渲染指定 (origin, env) 的部署配置；preview=true 只返回渲染结果不落库 */
export interface AppTemplateApplyPreview {
  config: Record<string, any>;
  manifest_docs?: AppManifestDoc[];
  documents?: Array<{ kind: string; name: string }>;
}

export const applyAppConfigTemplate = (
  id: number,
  data: {
    template_id: number;
    origin: string;
    env: string;
    params?: Record<string, any>;
    preview?: boolean;
    /** true = 按模板重新渲染已有配置（deploy_targets 保留） */
    overwrite?: boolean;
  }
) =>
  http.post<R<AppDeployConfig | AppTemplateApplyPreview>, any>(
    `${base}/app-configs/${id}/apply-template/`,
    { data }
  );

// ---------------- 环境部署配置 ----------------

export const createDeployConfig = (data: Partial<AppDeployConfig>) =>
  http.post<R<AppDeployConfig>, any>(`${base}/deploy-configs/`, { data });

export const updateDeployConfig = (
  id: number,
  data: Partial<AppDeployConfig>
) =>
  http.request<R<AppDeployConfig>>("patch", `${base}/deploy-configs/${id}/`, {
    data
  });

export const deleteDeployConfig = (id: number) =>
  http.request<R>("delete", `${base}/deploy-configs/${id}/`);

// ---------------- 应用初始化（配置比对 / 配置回写 / 服务初始化） ----------------

/** 初始化动作 */
export type ProvisionAction =
  | "config_compare"
  | "config_writeback"
  | "service_init";

export const PROVISION_ACTIONS: Array<{
  key: ProvisionAction;
  label: string;
}> = [
  { key: "config_compare", label: "配置比对" },
  { key: "config_writeback", label: "配置回写" },
  { key: "service_init", label: "服务初始化" }
];

/** server 型目标主机（按 CMDB 系统关联推导） */
export interface ProvisionHostTarget {
  resource: string;
  value: string;
  label?: string;
}

/** kube 型目标资源文档 */
export interface ProvisionDocTarget {
  kind: string;
  name: string;
  namespace?: string;
}

/** 同 应用+区域+环境 的正式发布计划（生产环境版本约束用） */
export interface ProvisionPlan {
  id: number;
  name: string;
  tag_branch: string;
  status: string;
}

/** 已构建成功的发布版本（build 成功的发布记录） */
export interface ProvisionVersion {
  record_id: number;
  plan_id: number;
  plan_name: string;
  tag_branch: string;
  build_number: number | null;
  build_url: string;
  triggered_at: string;
}

/** 初始化弹窗上下文：默认服务名/路径与目标列表 */
export interface ProvisionContext {
  can_view_history: boolean;
  app: number;
  app_name: string;
  project: string;
  system: string;
  release_type: "server" | "kube";
  origin: string;
  env: string;
  manage_type: "systemd" | "supervisor";
  /** 默认服务名（systemd unit / supervisor program，可覆盖） */
  service_name: string;
  /** 默认远程配置文件路径（可覆盖） */
  config_path: string;
  /** 平台是否已有可下发的配置（server=配置文件，kube=资源清单） */
  has_config: boolean;
  targets: ProvisionHostTarget[];
  docs: ProvisionDocTarget[];
  kube_cluster: string;
  /** 同 应用+区域+环境 的正式发布计划（生产环境版本约束用） */
  plans: ProvisionPlan[];
  /** 已构建成功的发布版本（服务初始化必选） */
  versions: ProvisionVersion[];
}

export type ProvisionItemStatus = "success" | "failed";

/** 单目标执行结果：server=每台主机，kube=每个资源文档 */
export interface ProvisionResultItem {
  /** 主机标识值 或 kind/name */
  target: string;
  target_label: string;
  status: ProvisionItemStatus;
  /** 比对类：是否有差异；初始化类：是否发生变更 */
  changed: boolean;
  /** 平台配置（回写时为被覆盖前的旧值） */
  expected: string;
  /** 线上配置（Secret 值已打码） */
  actual: string;
  /** unified diff 文本，无差异为空 */
  diff: string;
  message: string;
  log: string;
}

export interface ProvisionSummary {
  total: number;
  success: number;
  failed: number;
  /** 比对类=有差异目标数；初始化类=发生变更目标数 */
  changed: number;
}

export interface ProvisionResult {
  record_id?: number;
  action: ProvisionAction;
  action_label: string;
  release_type: "server" | "kube";
  summary: ProvisionSummary;
  message: string;
  /** 配置回写是否写入了数据库 */
  saved: boolean;
  results: ProvisionResultItem[];
}

export const getProvisionContext = (deployConfigId: number) =>
  http.get<R<ProvisionContext>, any>(
    `${base}/deploy-configs/${deployConfigId}/provision-context/`
  );

export interface ProvisionRecord {
  id: number;
  action: ProvisionAction;
  operator: string;
  started_at: string;
  finished_at: string | null;
  status: "building" | "built" | "running" | "success" | "partial" | "failed";
  status_label: string;
  version: string;
  message: string;
  build_id: number | null;
}

export interface ProvisionRecordDetail extends ProvisionRecord {
  build_log: string;
  result: ProvisionResult | null;
}

export const getProvisionHistory = (
  id: number,
  action: ProvisionAction,
  page: number,
  page_size: number
) =>
  http.get<R<{ total: number; list: ProvisionRecord[] }>, any>(
    `${base}/deploy-configs/${id}/provision-history/`,
    { params: { action, page, page_size } }
  );

export const getProvisionRecord = (id: number, recordId: number) =>
  http.get<R<ProvisionRecordDetail>, any>(
    `${base}/deploy-configs/${id}/provision-history/${recordId}/`
  );

/** 执行初始化动作：默认对全部目标执行（hosts / docs 不传即全量）
 *
 * server 型需带 service_name / config_path；service_init 需带 tag_branch
 * （已构建成功的发布版本），build_version 为构建产物版本号
 * （{分支或tag}_{commit 前八位}，kube 型下发前替换业务容器镜像 tag，
 * 缺省用 tag_branch）。多台主机依次通过 ansible 采集/下发，耗时可能
 * 超过默认 10s，这里单独放宽到 180s（后端 ansible 总超时为 120s）。
 */
export const runProvision = (
  deployConfigId: number,
  data: {
    action: ProvisionAction;
    hosts?: ProvisionHostTarget[];
    docs?: ProvisionDocTarget[];
    service_name?: string;
    config_path?: string;
    tag_branch?: string;
    build_version?: string;
    build_record_id?: number;
  }
) =>
  http.post<R<ProvisionResult>, any>(
    `${base}/deploy-configs/${deployConfigId}/provision/`,
    { data },
    { timeout: 180000 }
  );

/**
 * 服务初始化打包：按所选标签/分支触发构建，无需预先创建发布计划
 * （同 应用+区域+环境 没有计划时后端自动创建内部计划）。
 * 返回发布记录，前端据此拉取构建日志；失败时 400 带中文 message
 */
export const buildProvisionVersion = (
  deployConfigId: number,
  tag_branch: string,
  build_version?: string
) =>
  http.post<R<ReleaseRecord>, any>(
    `${base}/deploy-configs/${deployConfigId}/build/`,
    { data: { tag_branch, build_version } }
  );

// ---------------- 构建区域 ----------------

export interface BuildRegion {
  id: number;
  name: string;
  code: string;
  description: string;
  is_active: boolean;
  node_count: number;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export const getBuildRegions = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: BuildRegion[] }>, any>(
    `${base}/build-regions/`,
    { params }
  );

export const createBuildRegion = (data: Partial<BuildRegion>) =>
  http.post<R<BuildRegion>, any>(`${base}/build-regions/`, { data });

export const updateBuildRegion = (id: number, data: Partial<BuildRegion>) =>
  http.request<R<BuildRegion>>("patch", `${base}/build-regions/${id}/`, {
    data
  });

export const deleteBuildRegion = (id: number) =>
  http.request<R>("delete", `${base}/build-regions/${id}/`);

// ---------------- Jenkins 实例 ----------------

export interface JenkinsInstance {
  id: number;
  name: string;
  base_url: string;
  username: string;
  api_token: string;
  description: string;
  is_default: boolean;
  is_active: boolean;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export const getJenkinsInstances = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  is_default?: boolean | string;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: JenkinsInstance[] }>, any>(
    `${base}/jenkins-instances/`,
    { params }
  );

export const createJenkinsInstance = (data: Partial<JenkinsInstance>) =>
  http.post<R<JenkinsInstance>, any>(`${base}/jenkins-instances/`, { data });

export const updateJenkinsInstance = (
  id: number,
  data: Partial<JenkinsInstance>
) =>
  http.request<R<JenkinsInstance>>(
    "patch",
    `${base}/jenkins-instances/${id}/`,
    {
      data
    }
  );

export const deleteJenkinsInstance = (id: number) =>
  http.request<R>("delete", `${base}/jenkins-instances/${id}/`);

/** 测试 Jenkins 实例连通性；失败时 HTTP 400，错误原因在 message */
export const testJenkinsConnection = (id: number) =>
  http.post<R<{ version: string }>, any>(
    `${base}/jenkins-instances/${id}/test-connection/`
  );

// ---------------- Jenkins 平台扩展配置 ----------------

export type JenkinsSyncStatus = "never" | "success" | "failed";

/** 同步状态字段（Cloud / 节点 / Job 模板共用） */
export interface JenkinsSyncFields {
  sync_status: JenkinsSyncStatus;
  sync_status_label: string;
  sync_message: string;
  synced_at: string | null;
}

interface JenkinsAuditFields {
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface JenkinsCloud extends JenkinsSyncFields, JenkinsAuditFields {
  id: number;
  instance: number;
  instance_name: string;
  name: string;
  build_region: number | null;
  build_region_name: string | null;
  server_url: string;
  /** CMDB 集群标识（资源映射 k8s_cluster）；设置后同步时自动解析 API 地址/TLS/凭证 */
  cluster_value?: string;
  namespace: string;
  jenkins_url: string;
  credentials_id: string;
  credential_type: "" | "kubeconfig" | "token";
  /** 只写：kubeconfig 文件内容或 Token，接口不回显；支持 secret://<id> 引用 */
  credential_content?: string;
  /** 只读：credential_content 为 secret:// 引用时返回密钥 id */
  credential_secret_id?: number | null;
  container_cap: number;
  skip_tls_verify: boolean;
  pod_retention: "Default" | "Always" | "Never" | "OnFailure";
  websocket: boolean;
  direct_connection: boolean;
  description: string;
  is_active: boolean;
}

export const getJenkinsClouds = (params?: {
  page?: number;
  page_size?: number;
  instance?: number;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: JenkinsCloud[] }>, any>(
    `${base}/jenkins-clouds/`,
    { params }
  );

export const createJenkinsCloud = (data: Partial<JenkinsCloud>) =>
  http.post<R<JenkinsCloud>, any>(`${base}/jenkins-clouds/`, { data });

export const updateJenkinsCloud = (id: number, data: Partial<JenkinsCloud>) =>
  http.request<R<JenkinsCloud>>("patch", `${base}/jenkins-clouds/${id}/`, {
    data
  });

export const deleteJenkinsCloud = (id: number) =>
  http.request<R>("delete", `${base}/jenkins-clouds/${id}/`);

/** 同步到 Jenkins；失败时 HTTP 400 但 data 带更新后的对象 */
export const syncJenkinsCloud = (id: number) =>
  http.post<R<JenkinsCloud>, any>(`${base}/jenkins-clouds/${id}/sync/`);

export interface JenkinsAgent extends JenkinsSyncFields, JenkinsAuditFields {
  id: number;
  instance: number;
  instance_name: string;
  name: string;
  remote_fs: string;
  num_executors: number;
  /** 空格分隔的标签串 */
  labels: string;
  mode: "NORMAL" | "EXCLUSIVE";
  mode_label: string;
  description: string;
  is_active: boolean;
}

export const getJenkinsAgents = (params?: {
  page?: number;
  page_size?: number;
  instance?: number;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: JenkinsAgent[] }>, any>(
    `${base}/jenkins-agents/`,
    { params }
  );

export const createJenkinsAgent = (data: Partial<JenkinsAgent>) =>
  http.post<R<JenkinsAgent>, any>(`${base}/jenkins-agents/`, { data });

export const updateJenkinsAgent = (id: number, data: Partial<JenkinsAgent>) =>
  http.request<R<JenkinsAgent>>("patch", `${base}/jenkins-agents/${id}/`, {
    data
  });

export const deleteJenkinsAgent = (id: number) =>
  http.request<R>("delete", `${base}/jenkins-agents/${id}/`);

export const syncJenkinsAgent = (id: number) =>
  http.post<R<JenkinsAgent>, any>(`${base}/jenkins-agents/${id}/sync/`);

/** Job 模板变量定义：模板只维护定义，取值在创建 Jenkins Job 时确定 */
export interface JenkinsJobTemplateVariable {
  /** 占位符名，对应 config.xml 中的 {{name}} */
  name: string;
  /** 变量用途说明，创建 Job 的表单中展示 */
  label: string;
  /** 默认值，创建时未提供则使用 */
  default: string;
  /** 无默认值时创建 Job 必须提供 */
  required: boolean;
}

export interface JenkinsJobTemplate
  extends JenkinsSyncFields,
    JenkinsAuditFields {
  id: number;
  instance: number;
  instance_name: string;
  name: string;
  variables: JenkinsJobTemplateVariable[];
  /** 触发构建时传给 Jenkins 的参数定义，发布时取值 */
  trigger_variables: JenkinsJobTemplateVariable[];
  config_xml: string;
  description: string;
  is_active: boolean;
}

export const getJenkinsJobTemplates = (params?: {
  page?: number;
  page_size?: number;
  instance?: number;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: JenkinsJobTemplate[] }>, any>(
    `${base}/jenkins-job-templates/`,
    { params }
  );

export const createJenkinsJobTemplate = (data: Partial<JenkinsJobTemplate>) =>
  http.post<R<JenkinsJobTemplate>, any>(`${base}/jenkins-job-templates/`, {
    data
  });

export const updateJenkinsJobTemplate = (
  id: number,
  data: Partial<JenkinsJobTemplate>
) =>
  http.request<R<JenkinsJobTemplate>>(
    "patch",
    `${base}/jenkins-job-templates/${id}/`,
    { data }
  );

export const deleteJenkinsJobTemplate = (id: number) =>
  http.request<R>("delete", `${base}/jenkins-job-templates/${id}/`);

export const syncJenkinsJobTemplate = (id: number) =>
  http.post<R<JenkinsJobTemplate>, any>(
    `${base}/jenkins-job-templates/${id}/sync/`
  );

// ---------------- Jenkins 公共 Pod 模板 ----------------

export type JenkinsPodTemplateCategory =
  | "java"
  | "node"
  | "go"
  | "python"
  | "custom";

/** 同步时按构建环境渲染的逐项结果 */
export interface JenkinsPodTemplateResult {
  runtime: string;
  template: string;
  status: "success" | "failed";
  message: string;
}

export interface JenkinsPodTemplateContainer {
  name: string;
  image: string;
  always_pull_image: boolean;
  working_dir: string;
  command: string;
  args: string;
}

export interface JenkinsPodTemplateVolume {
  host_path: string;
  mount_path: string;
  read_only: boolean;
}

/** 公共 Pod 模板的结构化配置；渲染时递归替换字符串中的 {{变量}} 占位 */
export interface JenkinsPodTemplateConfig {
  namespace: string;
  /** 空格分隔的 Pod 模板 label */
  labels: string;
  usage: "NORMAL" | "EXCLUSIVE";
  retention: "Always" | "OnFailure" | "Never";
  idle_minutes: number | null;
  instance_cap: number | null;
  /** 秒 */
  connect_timeout: number | null;
  service_account: string;
  scheduler_name: string;
  node_selector: string;
  inherit_from: string;
  run_as_user: string;
  run_as_group: string;
  workspace_host_path: string;
  image_pull_secrets: string[];
  containers: JenkinsPodTemplateContainer[];
  volumes: JenkinsPodTemplateVolume[];
  /** 高级：追加的 Pod spec YAML，留空不启用 */
  raw_yaml: string;
}

export interface JenkinsPodTemplate
  extends JenkinsSyncFields,
    JenkinsAuditFields {
  id: number;
  /** 所属 Cloud id */
  cloud: number;
  cloud_name: string;
  /** 所属 Cloud 的 Jenkins 实例 id（只读，前端按此过滤） */
  instance: number;
  instance_name: string;
  name: string;
  /** 结构化模板配置，含 {{变量}} 占位 */
  config: JenkinsPodTemplateConfig;
  /** Cloud 级常量变量（自定义占位符取值） */
  variables: Record<string, string>;
  /** 适用的构建环境类型，空 = 全部 */
  categories: JenkinsPodTemplateCategory[];
  description: string;
  is_active: boolean;
  last_results: JenkinsPodTemplateResult[];
}

export const getJenkinsPodTemplates = (params?: {
  page?: number;
  page_size?: number;
  cloud?: number;
  is_active?: boolean | string;
  sync_status?: string;
}) =>
  http.get<R<{ total: number; list: JenkinsPodTemplate[] }>, any>(
    `${base}/jenkins-pod-templates/`,
    { params }
  );

/** 写操作返回 serializer 数据本身（非 {code,data} 包裹） */
export const createJenkinsPodTemplate = (data: Partial<JenkinsPodTemplate>) =>
  http.post<JenkinsPodTemplate, any>(`${base}/jenkins-pod-templates/`, {
    data
  });

export const updateJenkinsPodTemplate = (
  id: number,
  data: Partial<JenkinsPodTemplate>
) =>
  http.request<JenkinsPodTemplate>(
    "patch",
    `${base}/jenkins-pod-templates/${id}/`,
    { data }
  );

export const deleteJenkinsPodTemplate = (id: number) =>
  http.request("delete", `${base}/jenkins-pod-templates/${id}/`);

/** 同步到 Jenkins；成功/失败都返回 {code,message,data: 完整对象（含 last_results）} */
export const syncJenkinsPodTemplate = (id: number) =>
  http.post<R<JenkinsPodTemplate>, any>(
    `${base}/jenkins-pod-templates/${id}/sync/`
  );

// ---------------- Git 配置 ----------------

export interface GitConfig {
  id: number;
  name: string;
  provider: "gitlab" | "github" | "gitee" | "other";
  base_url: string;
  auth_type: "token" | "password" | "ssh_key";
  username: string;
  /** 只写：创建或更换认证凭据时提交 secret://<id> */
  credential?: string;
  credential_secret_id: number | null;
  has_credential: boolean;
  description: string;
  is_default: boolean;
  is_active: boolean;
  webhook_enabled: boolean;
  webhook_secret: string;
  webhook_events: string[];
  callback_url: string | null;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export const getGitConfigs = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  provider?: string;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: GitConfig[] }>, any>(
    `${base}/git-configs/`,
    { params }
  );

export const getGitConfig = (id: number) =>
  http.get<R<GitConfig>, any>(`${base}/git-configs/${id}/`);

export const createGitConfig = (data: Partial<GitConfig>) =>
  http.post<R<GitConfig>, any>(`${base}/git-configs/`, { data });

export const updateGitConfig = (id: number, data: Partial<GitConfig>) =>
  http.request<R<GitConfig>>("patch", `${base}/git-configs/${id}/`, {
    data
  });

export const deleteGitConfig = (id: number) =>
  http.request<R>("delete", `${base}/git-configs/${id}/`);

// ---------------- 构建节点 ----------------

export interface BuildNode {
  id: number;
  name: string;
  region: number;
  region_name: string | null;
  host: string;
  ssh_port: number;
  auth_type: "password" | "key";
  ssh_user: string;
  credential: string;
  labels: string[];
  max_concurrent: number;
  description: string;
  is_active: boolean;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export const getBuildNodes = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  region?: number;
  auth_type?: string;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: BuildNode[] }>, any>(
    `${base}/build-nodes/`,
    { params }
  );

export const createBuildNode = (data: Partial<BuildNode>) =>
  http.post<R<BuildNode>, any>(`${base}/build-nodes/`, { data });

export const updateBuildNode = (id: number, data: Partial<BuildNode>) =>
  http.request<R<BuildNode>>("patch", `${base}/build-nodes/${id}/`, { data });

export const deleteBuildNode = (id: number) =>
  http.request<R>("delete", `${base}/build-nodes/${id}/`);

// ---------------- 构建环境（运行时） ----------------

export interface BuildRuntime {
  id: number;
  name: string;
  category: "java" | "node" | "go" | "python" | "custom";
  version: string;
  image: string;
  /** 缓存宿主机目录（选填，用于 Pod 模板缓存卷） */
  cache_host_path: string;
  /** 缓存容器挂载点（选填，如 /root/.m2） */
  cache_mount_path: string;
  description: string;
  is_default: boolean;
  is_active: boolean;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export const getBuildRuntimes = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  category?: string;
  is_default?: boolean | string;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: BuildRuntime[] }>, any>(
    `${base}/build-runtimes/`,
    { params }
  );

export const createBuildRuntime = (data: Partial<BuildRuntime>) =>
  http.post<R<BuildRuntime>, any>(`${base}/build-runtimes/`, { data });

export const updateBuildRuntime = (id: number, data: Partial<BuildRuntime>) =>
  http.request<R<BuildRuntime>>("patch", `${base}/build-runtimes/${id}/`, {
    data
  });

export const deleteBuildRuntime = (id: number) =>
  http.request<R>("delete", `${base}/build-runtimes/${id}/`);

// ---------------- 基础镜像（应用打包 FROM） ----------------

export interface BuildBaseImage {
  id: number;
  name: string;
  category: "java" | "node" | "go" | "python" | "custom";
  image: string;
  description: string;
  is_active: boolean;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export const getBaseImages = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  category?: string;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: BuildBaseImage[] }>, any>(
    `${base}/base-images/`,
    { params }
  );

export const createBaseImage = (data: Partial<BuildBaseImage>) =>
  http.post<R<BuildBaseImage>, any>(`${base}/base-images/`, { data });

export const updateBaseImage = (id: number, data: Partial<BuildBaseImage>) =>
  http.request<R<BuildBaseImage>>("patch", `${base}/base-images/${id}/`, {
    data
  });

export const deleteBaseImage = (id: number) =>
  http.request<R>("delete", `${base}/base-images/${id}/`);

// ---------------- 环境变量 ----------------

export const createEnvVar = (data: Partial<AppEnvVar>) =>
  http.post<R<AppEnvVar>, any>(`${base}/env-vars/`, { data });

export const updateEnvVar = (id: number, data: Partial<AppEnvVar>) =>
  http.request<R<AppEnvVar>>("patch", `${base}/env-vars/${id}/`, { data });

export const deleteEnvVar = (id: number) =>
  http.request<R>("delete", `${base}/env-vars/${id}/`);

// ---------------- CMDB 资源映射 ----------------

/** 资源类型 -> CMDB 模型映射；未配置时后端按「模型编码 == key」兜底 */
export interface CmdbResourceMapping {
  id: number | null;
  key: string;
  /** 显示名：自定义 label 优先，否则默认中文名 */
  key_label: string;
  /** 默认中文名 */
  default_label: string;
  /** 自定义中文显示名，空串表示用默认名 */
  label: string;
  /** 分组编码：business / container / server */
  group: string;
  group_label: string;
  model: number | null;
  model_code: string | null;
  model_name: string | null;
  /** 标识字段：存库取值所用字段，空则取模型唯一字段 */
  value_field: number | null;
  value_field_code: string | null;
  value_field_name: string | null;
  /** 名称字段：展示/识别所用字段，空则取模型展示字段 */
  name_field: number | null;
  name_field_code: string | null;
  name_field_name: string | null;
  created_at: string | null;
  updated_at: string | null;
}

/** 资源实例选项：value 为标识字段值，label 为名称字段值 */
export interface ResourceOption {
  id: number;
  value: string;
  label: string;
}

export const getResourceMappings = () =>
  http.get<R<CmdbResourceMapping[]>, any>(`${base}/resource-mappings/`);

export const saveResourceMapping = (
  key: string,
  data: {
    model: number | null;
    value_field: number | null;
    name_field: number | null;
    label: string;
  }
) =>
  http.request<R<CmdbResourceMapping>>(
    "patch",
    `${base}/resource-mappings/${key}/`,
    { data }
  );

export const getResourceOptions = (
  key: string,
  search?: string,
  extra?: Record<string, string>
) =>
  http.get<R<ResourceOption[]>, any>(
    `${base}/resource-mappings/${key}/options/`,
    { params: { ...(search ? { search } : {}), ...(extra || {}) } }
  );

/** 应用按 CMDB 系统关联推导出的主机分组（server 型部署配置展示用） */
export interface AppServerGroup {
  resource: string;
  resource_label: string;
  columns: Array<{ code: string; name: string }>;
  rows: Array<{
    id: number;
    value: string;
    label: string;
    values: Record<string, string>;
  }>;
}

export const getAppServers = (id: number) =>
  http.get<R<AppServerGroup[]>, any>(`${base}/app-configs/${id}/servers/`);

// ---------------- 应用发布 ----------------

export type ReleasePlanStatus = "draft" | "ready" | "released";

/** 发布动作：build=打包（生产先打包）/ release=发布 / back=回退 */
export type ReleaseRecordAction = "build" | "release" | "back";

export type ReleaseRecordStatus =
  | "pending"
  | "running"
  | "success"
  | "failed"
  | "unknown";

/** 发布计划列表行内嵌的最新一条发布记录摘要 */
export interface ReleaseRecordBrief {
  action: ReleaseRecordAction;
  status: ReleaseRecordStatus;
  build_url: string | null;
  build_number: number | null;
}

/** 部署机器快照项（发布计划与发布记录共用） */
export interface DeployHost {
  resource: string;
  value: string;
  label?: string;
}

export interface ReleasePlan {
  id: number;
  name: string;
  app: number;
  app_name: string;
  project: string;
  system: string;
  origin: string;
  env: string;
  /** 标签 / 分支，即部署版本（发布时以 TAG_BRANCH 并入 Jenkins 触发参数） */
  tag_branch: string;
  /** 发布使用的流水线快照，默认取应用配置的关联流水线 */
  pipeline: number | null;
  pipeline_name: string | null;
  /** 触发参数取值快照（按 Job 模板 trigger_variables 定义填写） */
  variables: Record<string, any>;
  /**
   * 部署机器快照（虚拟机类型发布时选择），空 = 部署配置的全部机器；
   * 作为每次发布的默认选定机器，发布时以逗号拼接的 DEPLOY_HOSTS
   * 固定参数传给 Jenkins
   */
  deploy_hosts: DeployHost[];
  description: string;
  status: ReleasePlanStatus;
  latest_record: ReleaseRecordBrief | null;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface ReleaseRecord {
  id: number;
  plan: number;
  plan_name: string;
  /** 项目标识值（计划关联应用） */
  project: string;
  /** 系统标识值（计划关联应用） */
  system: string;
  /** 部署区域（计划快照） */
  origin: string;
  /** 环境（计划快照） */
  env: string;
  /** 动作：build=打包 / release=发布 / back=回退 */
  action: ReleaseRecordAction;
  action_label: string;
  /** 本次动作实际使用的标签/分支（回退时为回退到的历史版本） */
  tag_branch: string;
  /** 本次动作实际部署的机器快照，空 = 部署配置的全部机器 */
  deploy_hosts: DeployHost[];
  status: ReleaseRecordStatus;
  jenkins_queue_url: string | null;
  jenkins_build_url: string | null;
  jenkins_build_number: number | null;
  /** 控制台日志已完整存入数据库 */
  log_complete: boolean;
  log_unavailable: string;
  /** 实际传给 Jenkins 的参数快照 */
  params: Record<string, any>;
  message: string;
  /** 触发人用户 ID */
  triggered_by: number | null;
  /** 触发人用户名 */
  triggered_by_name: string | null;
  triggered_at: string;
  finished_at: string | null;
  /** 耗时秒数（finished_at - triggered_at），未结束为 null */
  duration: number | null;
}

/** 部署记录全局列表查询参数（均可选） */
export interface ReleaseRecordQuery {
  plan?: number;
  plan__app?: number;
  /** 项目标识值精确过滤 */
  plan__app__project?: string;
  /** 系统标识值精确过滤 */
  plan__app__system?: string;
  plan__origin?: string;
  plan__env?: string;
  action?: ReleaseRecordAction;
  status?: ReleaseRecordStatus;
  triggered_by?: number;
  /** 版本标签/分支模糊搜索 */
  tag_branch?: string;
  triggered_at_after?: string;
  triggered_at_before?: string;
  page?: number;
  page_size?: number;
}

export const getReleaseRecords = (params: ReleaseRecordQuery) =>
  http.get<R<{ total: number; list: ReleaseRecord[] }>, any>(
    `${base}/release-records/`,
    { params }
  );

/** 历史版本时间线：同 应用+区域+环境 下当前记录前后各 10 条 */
export interface ReleaseRecordHistory {
  current_id: number;
  /** 早于当前记录（新的在前） */
  before: ReleaseRecord[];
  /** 晚于当前记录（新的在后） */
  after: ReleaseRecord[];
}

export const getReleaseRecordHistory = (id: number) =>
  http.get<R<ReleaseRecordHistory>, any>(
    `${base}/release-records/${id}/history/`
  );

export const getReleasePlans = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  status?: string;
  app?: number;
  origin?: string;
  env?: string;
}) =>
  http.get<R<{ total: number; list: ReleasePlan[] }>, any>(
    `${base}/release-plans/`,
    { params }
  );

export const createReleasePlan = (data: Partial<ReleasePlan>) =>
  http.post<R<ReleasePlan>, any>(`${base}/release-plans/`, { data });

export const updateReleasePlan = (id: number, data: Partial<ReleasePlan>) =>
  http.request<R<ReleasePlan>>("patch", `${base}/release-plans/${id}/`, {
    data
  });

export const deleteReleasePlan = (id: number) =>
  http.request<R>("delete", `${base}/release-plans/${id}/`);

/**
 * 执行发布动作：build=打包 / release=发布（生产需先打包成功）/
 * back=回退（需先发布成功并传 tag_branch 历史版本）；
 * 生产环境打包/发布固定为发布单版本，非生产可用 tag_branch 任选版本；
 * deploy_hosts 为本次动作选定的机器（未传沿用发布计划的选定机器）；
 * 按 Job 模板触发参数调用 Jenkins 并创建发布记录，失败时 400 带中文 message
 */
export const executeReleasePlan = (
  id: number,
  data: {
    action: ReleaseRecordAction;
    tag_branch?: string;
    deploy_hosts?: DeployHost[];
  }
) =>
  http.post<R<ReleaseRecord>, any>(`${base}/release-plans/${id}/execute/`, {
    data
  });

/** 回查 Jenkins，更新记录的构建状态 */
export const refreshReleaseRecord = (id: number) =>
  http.post<R<ReleaseRecord>, any>(`${base}/release-records/${id}/refresh/`);

/** 取消排队中/执行中的发布（撤下 Jenkins 队列项或终止构建） */
export const cancelReleaseRecord = (id: number) =>
  http.post<R<ReleaseRecord>, any>(`${base}/release-records/${id}/cancel/`);

/** 发布记录日志，归档完成后直接从数据库读取 */
export interface ReleaseRecordLog {
  /** 本次新增的日志文本 */
  text: string;
  /** 下次轮询应传的 start 偏移 */
  size: number;
  /** 日志是否仍在增长（构建未结束） */
  more: boolean;
  /** 回查后的记录状态 */
  status: ReleaseRecordStatus;
  /** 仅能读取部分归档时的提示 */
  warning?: string;
}

/**
 * 增量拉取发布日志，start 传上次响应的 size。
 */
export const getReleaseRecordLog = (id: number, start = 0) =>
  http.get<R<ReleaseRecordLog>, any>(`${base}/release-records/${id}/log/`, {
    params: { start }
  });

/** 拉取应用 Git 仓库的分支与标签列表；失败时 400 带中文 message */
export const getAppGitRefs = (id: number) =>
  http.get<
    R<{ branches: string[]; tags: string[]; commits: Record<string, string> }>,
    any
  >(`${base}/app-configs/${id}/git-refs/`);

// ---------------- 对象存储 ----------------

export interface ObjectStorage {
  id: number;
  name: string;
  /** 存储类型，目前只有 minio */
  storage_type: string;
  endpoint: string;
  /** 发布用 endpoint，为空则与 endpoint 相同 */
  release_endpoint: string | null;
  access_key: string;
  /** write-only，响应不回显 */
  secret_key?: string;
  bucket: string;
  origin: string;
  env: string;
  /** 是否使用 https */
  secure: boolean;
  is_active: boolean;
  description: string;
  created_at: string;
  updated_at: string;
}

export const getObjectStorages = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: ObjectStorage[] }>, any>(
    `${base}/object-storages/`,
    { params }
  );

export const createObjectStorage = (data: Partial<ObjectStorage>) =>
  http.post<R<ObjectStorage>, any>(`${base}/object-storages/`, { data });

export const updateObjectStorage = (id: number, data: Partial<ObjectStorage>) =>
  http.request<R<ObjectStorage>>("patch", `${base}/object-storages/${id}/`, {
    data
  });

export const deleteObjectStorage = (id: number) =>
  http.request<R>("delete", `${base}/object-storages/${id}/`);
