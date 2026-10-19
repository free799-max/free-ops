import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };

// ---------------- 类型定义 ----------------

/** 任务类型：配置比对 / 配置回写 / 服务初始化 */
export type TaskType = "config_compare" | "config_writeback" | "service_init";

/** 目标类型：服务器（配置文件）/ 容器（资源清单） */
export type TaskTargetType = "server" | "kube";

/** 任务状态 */
export type TaskStatus =
  | "pending"
  | "running"
  | "success"
  | "failed"
  | "partial";

/** 任务项状态 */
export type TaskItemStatus =
  | "pending"
  | "running"
  | "success"
  | "failed"
  | "skipped";

export const TASK_TYPE_LABELS: Record<TaskType, string> = {
  config_compare: "配置比对",
  config_writeback: "配置回写",
  service_init: "服务初始化"
};

export const TARGET_TYPE_LABELS: Record<TaskTargetType, string> = {
  server: "服务器",
  kube: "容器"
};

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  pending: "排队中",
  running: "执行中",
  success: "成功",
  failed: "失败",
  partial: "部分成功"
};

export const TASK_STATUS_TAG_TYPE: Record<
  TaskStatus,
  "default" | "info" | "success" | "warning" | "error"
> = {
  pending: "info",
  running: "warning",
  success: "success",
  failed: "error",
  partial: "warning"
};

export const TASK_ITEM_STATUS_LABELS: Record<TaskItemStatus, string> = {
  pending: "排队中",
  running: "执行中",
  success: "成功",
  failed: "失败",
  skipped: "跳过"
};

export const TASK_ITEM_STATUS_TAG_TYPE: Record<
  TaskItemStatus,
  "default" | "info" | "success" | "warning" | "error"
> = {
  pending: "default",
  running: "warning",
  success: "success",
  failed: "error",
  skipped: "default"
};

/** 终态：到达后停止轮询 */
export const TERMINAL_TASK_STATUS: TaskStatus[] = [
  "success",
  "failed",
  "partial"
];

/** 结果摘要：比对类 changed=有差异的目标数，init 类 changed=发生变更的目标数 */
export interface TaskSummary {
  total: number;
  success: number;
  failed: number;
  changed: number;
}

/** server 型目标主机（来自 AppDeployConfig.deploy_targets） */
export interface TaskHostTarget {
  resource: string;
  value: string;
  label?: string;
}

/** kube 型目标资源文档 */
export interface TaskDocTarget {
  kind: string;
  name: string;
  namespace?: string;
}

/** 创建任务的目标选择：server=主机+配置文件路径；kube=资源文档列表 */
export type TaskTargets =
  | { hosts: TaskHostTarget[]; config_path: string }
  | { docs: TaskDocTarget[] };

export interface Task {
  id: number;
  task_type: TaskType;
  target_type: TaskTargetType;
  app: number;
  app_name: string;
  deploy_config: number;
  origin: string;
  env: string;
  status: TaskStatus;
  /** 目标选择快照：server={hosts, config_path}；kube={docs} */
  params: Record<string, any>;
  summary: TaskSummary;
  /** 任务级错误（如凭证缺失、目标解析失败） */
  message: string;
  created_by_name: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

/** 每个目标一行：server=每台主机；kube=每个资源文档 */
export interface TaskItem {
  id: number;
  /** 主机标识值 或 kind/name */
  target: string;
  target_label: string;
  status: TaskItemStatus;
  /** 比对类：是否有差异；init 类：是否发生变更 */
  changed: boolean;
  /** 期望值快照（平台配置） */
  expected: string;
  /** 实际值（采集到的线上配置） */
  actual: string;
  /** unified diff 文本 */
  diff: string;
  /** 该项错误信息 */
  message: string;
  /** 执行日志（ansible 摘要 / SDK 操作摘要） */
  log: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface TaskDetail extends Task {
  items: TaskItem[];
}

export interface TaskQuery {
  task_type?: TaskType;
  target_type?: TaskTargetType;
  status?: TaskStatus;
  app?: number;
  origin?: string;
  env?: string;
  deploy_config?: number;
  /** 应用名模糊搜索 */
  search?: string;
  created_at_after?: string;
  created_at_before?: string;
  page?: number;
  page_size?: number;
}

export interface CreateTaskPayload {
  task_type: TaskType;
  deploy_config_id: number;
  targets: TaskTargets;
}

// ---------------- API ----------------

const base = "/api/task";

export const getTasks = (params?: TaskQuery) =>
  http.get<R<{ total: number; list: Task[] }>, any>(`${base}/tasks/`, {
    params
  });

export const getTaskDetail = (id: number) =>
  http.get<R<TaskDetail>, any>(`${base}/tasks/${id}/`);

/** 创建并启动任务；同一发布配置存在进行中任务时后端返回 400 */
export const createTask = (data: CreateTaskPayload) =>
  http.post<R<Task>, any>(`${base}/tasks/`, { data });

/** 仅 pending 状态可取消 */
export const cancelTask = (id: number) =>
  http.post<R<Task>, any>(`${base}/tasks/${id}/cancel/`);
