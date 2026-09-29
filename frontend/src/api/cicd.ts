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
  build_command: string;
  packet_path: string;
  release_path: string;
  restart_command: string;
  // kube 型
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
