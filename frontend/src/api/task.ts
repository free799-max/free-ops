import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };
type Paged<T> = { total: number; list: T[] };

// ---------------- 枚举与展示映射 ----------------

export type TaskEngine = "ansible" | "terraform" | "internal";
export type TaskRunStatus =
  | "queued"
  | "preparing"
  | "running"
  | "success"
  | "failed"
  | "canceled"
  | "timeout";
export type TaskRunMode = "apply" | "plan";
export type TaskTriggerType =
  | "manual"
  | "schedule"
  | "webhook"
  | "api"
  | "hook";
export type TaskRefPolicy = "branch" | "tag" | "commit";
export type TaskInventoryType = "static" | "dynamic" | "cmdb";

export const ENGINE_LABELS: Record<TaskEngine, string> = {
  ansible: "Ansible",
  terraform: "Terraform",
  internal: "内部任务"
};

export const ENGINE_TAG_TYPE: Record<
  TaskEngine,
  "default" | "info" | "success" | "warning" | "error"
> = {
  ansible: "success",
  terraform: "info",
  internal: "warning"
};

export const RUN_STATUS_LABELS: Record<TaskRunStatus, string> = {
  queued: "排队中",
  preparing: "准备中",
  running: "执行中",
  success: "成功",
  failed: "失败",
  canceled: "已取消",
  timeout: "超时"
};

export const RUN_STATUS_TAG_TYPE: Record<
  TaskRunStatus,
  "default" | "info" | "success" | "warning" | "error"
> = {
  queued: "warning",
  preparing: "info",
  running: "info",
  success: "success",
  failed: "error",
  canceled: "default",
  timeout: "error"
};

export const RUN_MODE_LABELS: Record<TaskRunMode, string> = {
  apply: "执行",
  plan: "预检/计划"
};

export const TRIGGER_LABELS: Record<TaskTriggerType, string> = {
  manual: "手动",
  schedule: "定时",
  webhook: "Git Webhook",
  api: "API",
  hook: "CMDB 触发器"
};

export const REF_POLICY_LABELS: Record<TaskRefPolicy, string> = {
  branch: "分支",
  tag: "Tag",
  commit: "固定 Commit"
};

export const INVENTORY_TYPE_LABELS: Record<TaskInventoryType, string> = {
  static: "静态清单",
  dynamic: "动态脚本",
  cmdb: "CMDB"
};

/** 运行中状态（用于轮询） */
export const ACTIVE_RUN_STATUSES: TaskRunStatus[] = [
  "queued",
  "preparing",
  "running"
];

// ---------------- 类型定义 ----------------

/** 任务变量定义（variable_schema 数组元素） */
export interface TaskVariableDef {
  name: string;
  label?: string;
  type: "string" | "text" | "number" | "bool" | "choice" | "secret";
  default?: any;
  required?: boolean;
  choices?: string[];
  description?: string;
}

/** 删除空值字段后的任意引擎参数 */
export type TaskEngineOptions = Record<string, any>;

export interface TaskProject {
  id: number;
  name: string;
  description: string;
  created_by: number | null;
  created_at: string;
  updated_at: string;
}

export interface TaskRepository {
  id: number;
  project: number;
  project_name: string;
  name: string;
  description: string;
  git_url: string;
  provider: "gitee" | "github" | "gitlab" | "other";
  credential: number | null;
  default_branch: string;
  subdir: string;
  sparse_paths: string[];
  created_at: string;
  updated_at: string;
}

export interface TaskEnvironment {
  id: number;
  project: number;
  project_name: string;
  name: string;
  description: string;
  variables: Record<string, any>;
  created_at: string;
  updated_at: string;
}

export interface TaskInventory {
  id: number;
  project: number;
  project_name: string;
  name: string;
  inventory_type: TaskInventoryType;
  content: string;
  cmdb_query: Record<string, any>;
  created_at: string;
  updated_at: string;
}

export interface TaskHostTarget {
  resource: "vm" | "physical_machine" | "cloud_vm";
  value: string;
  label: string;
}

export type TaskHostOption = TaskHostTarget;

export interface TaskHostPage {
  resource: TaskHostTarget["resource"] | "all";
  offset: number;
  limit: number;
  total: number;
  items: TaskHostOption[];
}

export interface InternalAction {
  module: string;
  action: string;
  label: string;
  fields: Array<{ name: string; label: string; type: string }>;
}

export const assetSyncInputs = (sourceId: number) => ({
  module: "CMDB",
  action: "sync",
  source_id: sourceId
});

export interface TaskTemplate {
  id: number;
  project: number;
  project_name: string;
  name: string;
  engine: TaskEngine;
  internal_actions: InternalAction[];
  repository: number | null;
  repository_name: string;
  ref_policy: TaskRefPolicy;
  ref: string;
  entrypoint: string;
  workdir: string;
  environment: number | null;
  environment_name: string;
  variable_schema: TaskVariableDef[];
  engine_options: TaskEngineOptions;
  timeout_seconds: number;
  concurrency_key: string;
  enabled: boolean;
  created_by: number | null;
  created_at: string;
  updated_at: string;
}

export interface TaskStep {
  id: number;
  phase: "prepare" | "plan" | "apply" | "cleanup";
  status: "running" | "success" | "failed" | "skipped";
  exit_code: number | null;
  meta: Record<string, any>;
  error: string;
  started_at: string;
  finished_at: string | null;
}

export interface TaskArtifact {
  id: number;
  kind: string;
  path: string;
  size: number;
  sha256: string;
  expires_at: string | null;
  created_at: string;
}

export const RUN_ENGINES = {
  ...ENGINE_LABELS,
  monitor_check: "监控告警",
  jenkins_logs: "发布日志",
  cmdb_hook: "CMDB 触发器"
};
export type RunEngine = keyof typeof RUN_ENGINES;
export const POOL_LABELS: Record<string, string> = {
  default: "自动化执行",
  cmdb: "资产同步",
  monitor: "监控告警",
  jenkins: "发布日志",
  hook: "CMDB 触发器"
};
export interface WorkerNode {
  worker_id: string;
  hostname: string;
  started_at: string;
  heartbeat_at: string;
  stopped_at: string | null;
  online: boolean;
  run_id: number | null;
  run_ids: number[];
  concurrency: number;
}
export interface WorkPool {
  name: string;
  title: string;
  paused: boolean;
  concurrency_limit: number;
  queued: number;
  running: number;
  workers: WorkerNode[];
}

export interface TaskRun {
  pool: string;
  retry_of: number | null;
  sync_run_id: number | null;
  id: number;
  project: number | null;
  template: number | null;
  template_name: string;
  engine: RunEngine | "";
  mode: TaskRunMode;
  status: TaskRunStatus;
  trigger_type: TaskTriggerType;
  triggered_by: number | null;
  ref: string;
  commit_sha: string;
  inputs: Record<string, any>;
  input_snapshot: Record<string, any>;
  target_hosts: TaskHostTarget[];
  worker_id: string;
  cancel_requested: boolean;
  debug: boolean;
  exit_code: number | null;
  summary: Record<string, any>;
  error: string;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface TaskRunDetail extends TaskRun {
  steps: TaskStep[];
  artifacts: TaskArtifact[];
}

export interface TaskLogItem {
  seq: number;
  stream: "stdout" | "stderr" | "system";
  content: string;
  created_at: string;
}

export interface TaskLogPage {
  items: TaskLogItem[];
  next: number;
  status: TaskRunStatus;
  finished: boolean;
}

export interface TaskRunPayload {
  rows?: unknown;
  mode: TaskRunMode;
  inputs?: Record<string, any>;
  ref?: string;
  target_hosts?: TaskHostTarget[];
  debug?: boolean;
}

/** 执行对话框预填参数（重试时复用上次运行的配置） */
export interface TaskRunPrefill {
  mode?: TaskRunMode;
  inputs?: Record<string, any> | null;
  targetHosts?: TaskHostTarget[] | null;
  ref?: string | null;
  debug?: boolean;
}

export interface TaskSchedule {
  id: number;
  template: number;
  template_name: string;
  name: string;
  cron: string;
  timezone: string;
  enabled: boolean;
  input_overrides: Record<string, any>;
  target_hosts: TaskHostTarget[];
  overlap_policy: "skip" | "queue" | "cancel_previous";
  next_run_at: string | null;
  last_run_at: string | null;
  created_by: number | null;
  created_at: string;
  updated_at: string;
}

export interface TaskListQuery {
  page?: number;
  page_size?: number;
  search?: string;
  ordering?: string;
  [key: string]: any;
}

const base = "/api/task";

function crud<T>(path: string) {
  return {
    list: (params?: TaskListQuery) =>
      http.get<R<Paged<T>>, any>(`${base}/${path}/`, { params }),
    get: (id: number) => http.get<R<T>, any>(`${base}/${path}/${id}/`),
    create: (data: Partial<T>) =>
      http.post<R<T>, any>(`${base}/${path}/`, { data }),
    update: (id: number, data: Partial<T>) =>
      http.request<R<T>>("patch", `${base}/${path}/${id}/`, { data }),
    remove: (id: number) => http.request<R>("delete", `${base}/${path}/${id}/`)
  };
}

// ---------------- 项目 ----------------

export const taskProjects = crud<TaskProject>("projects");

// ---------------- 任务仓库 ----------------

export const taskRepositories = crud<TaskRepository>("repositories");

// ---------------- 环境变量集 ----------------

export const taskEnvironments = crud<TaskEnvironment>("environments");

// ---------------- 主机清单 ----------------

export const taskInventories = crud<TaskInventory>("inventories");

// ---------------- 任务模板 ----------------

export const taskTemplates = crud<TaskTemplate>("templates");

export const getTaskHostOptions = (params: {
  resource: TaskHostTarget["resource"];
  search?: string;
  offset?: number;
  limit?: number;
}) =>
  http.get<R<TaskHostPage>, any>(`${base}/templates/host_options/`, {
    params: {
      resource: params.resource,
      search: params.search || undefined,
      offset: params.offset || undefined,
      limit: params.limit
    }
  });

/** 触发一次执行（入队，由 task_worker 领取） */
export const runTaskTemplate = (id: number, data: TaskRunPayload) =>
  http.post<R<TaskRun>, any>(`${base}/templates/${id}/run/`, { data });

// ---------------- 执行记录 ----------------

export const taskRuns = crud<TaskRun>("runs");

export const getTaskRunDetail = (id: number) =>
  http.get<R<TaskRunDetail>, any>(`${base}/runs/${id}/`);

/** 增量拉取日志：after 为已拉取的最大 seq */
export const getTaskRunLogs = (id: number, after = 0, limit = 500) =>
  http.get<R<TaskLogPage>, any>(`${base}/runs/${id}/logs/`, {
    params: { after, limit }
  });

export const cancelTaskRun = (id: number) =>
  http.post<R<TaskRun>, any>(`${base}/runs/${id}/cancel/`);

export const retryTaskRun = (id: number, rows?: unknown) =>
  http.post<R<TaskRun>, any>(`${base}/runs/${id}/retry/`, { data: { rows } });

export const getWorkPools = () =>
  http.get<R<WorkPool[]>, any>(`${base}/pools/`);
export const configurePool = (
  name: string,
  data: { paused?: boolean; concurrency_limit?: number }
) => http.post<R, any>(`${base}/pools/${name}/configure/`, { data });

// ---------------- 定时任务 ----------------

export const taskSchedules = crud<TaskSchedule>("schedules");

export const runTaskScheduleNow = (id: number) =>
  http.post<R<TaskRun>, any>(`${base}/schedules/${id}/run_now/`);
