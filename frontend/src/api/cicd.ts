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
  graph: PipelineGraph;
  variables: PipelineVariable[];
  is_active: boolean;
  created_by: number | null;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface PipelineTemplate {
  id: number;
  name: string;
  category: string;
  description: string;
  graph: PipelineGraph;
  is_builtin: boolean;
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

/** 把流水线编排保存为应用模板 */
export const savePipelineAsTemplate = (
  id: number,
  data: { name: string; category?: string; description?: string }
) =>
  http.post<R<PipelineTemplate>, any>(
    `${base}/pipelines/${id}/save-as-template/`,
    { data }
  );

// ---------------- 应用模板 ----------------

export const getPipelineTemplates = () =>
  http.get<R<PipelineTemplate[]>, any>(`${base}/templates/`);

export const deletePipelineTemplate = (id: number) =>
  http.request<R>("delete", `${base}/templates/${id}/`);

/** 用模板创建流水线 */
export const applyPipelineTemplate = (id: number, data: { name?: string }) =>
  http.post<R<Pipeline>, any>(`${base}/templates/${id}/apply/`, { data });

// ---------------- 应用配置 ----------------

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
  template: number | null;
  template_name: string | null;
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
  deploy_targets: Array<{ resource: string; value: string }>;
  build_command: string;
  packet_path: string;
  release_path: string;
  restart_command: string;
  // kube 型
  image_registry: string;
  base_image: string;
  mirror_name: string;
  entrypoint: string;
  kube_cluster: string;
  kube_namespace: string;
  replicas: number;
  ports: number[];
  container: Record<string, any>;
  deployment: Record<string, any> | null;
  service_yaml: Record<string, any> | null;
  ingress: Record<string, any> | null;
  // 通用
  build_script: string;
  dockerfile: string;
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

/** 应用配置聚合详情（含 deploy_configs 与 env_vars，不分页） */
export const getAppConfigDetail = (id: number) =>
  http.get<R<AppConfigDetail>, any>(`${base}/app-configs/${id}/detail-config/`);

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

// ---------------- 构建区域 ----------------

export interface BuildRegion {
  id: number;
  name: string;
  code: string;
  description: string;
  is_active: boolean;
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
  server_url: string;
  namespace: string;
  jenkins_url: string;
  credentials_id: string;
  credential_type: "" | "kubeconfig" | "token";
  /** 只写：kubeconfig 文件内容或 Token，接口不回显 */
  credential_content?: string;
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

export interface JenkinsJobTemplate
  extends JenkinsSyncFields,
    JenkinsAuditFields {
  id: number;
  instance: number;
  instance_name: string;
  name: string;
  /** Jenkins 上实际 job 名，留空用模板名 */
  job_name: string;
  variables: Record<string, string>;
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
  credential: string;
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
  key_label: string;
  model: number | null;
  model_code: string | null;
  model_name: string | null;
  /** 标识字段：存库取值所用字段，空则取模型唯一字段 */
  value_field: number | null;
  value_field_code: string | null;
  value_field_name: string | null;
  created_at: string | null;
  updated_at: string | null;
}

/** 资源实例选项：value 为标识字段值，label 为实例展示名 */
export interface ResourceOption {
  id: number;
  value: string;
  label: string;
}

export const getResourceMappings = () =>
  http.get<R<CmdbResourceMapping[]>, any>(`${base}/resource-mappings/`);

export const saveResourceMapping = (
  key: string,
  data: { model: number | null; value_field: number | null }
) =>
  http.request<R<CmdbResourceMapping>>(
    "patch",
    `${base}/resource-mappings/${key}/`,
    { data }
  );

export const getResourceOptions = (key: string, search?: string) =>
  http.get<R<ResourceOption[]>, any>(
    `${base}/resource-mappings/${key}/options/`,
    { params: search ? { search } : {} }
  );
