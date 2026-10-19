import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };

const base = "/api/ticket";

// ---------------- 类型定义 ----------------

export type TicketPriority = "low" | "normal" | "high" | "urgent";
export type TicketStatus = "running" | "completed" | "rejected" | "canceled";
export type TicketRecordAction =
  | "submit"
  | "approve"
  | "reject"
  | "transfer"
  | "urge"
  | "cancel"
  | "comment"
  | "cc";

export const PRIORITY_OPTIONS: { label: string; value: TicketPriority }[] = [
  { label: "低", value: "low" },
  { label: "中", value: "normal" },
  { label: "高", value: "high" },
  { label: "紧急", value: "urgent" }
];

export const PRIORITY_TAG_TYPE: Record<string, any> = {
  low: "default",
  normal: "info",
  high: "warning",
  urgent: "error"
};

export const STATUS_OPTIONS: { label: string; value: TicketStatus }[] = [
  { label: "审批中", value: "running" },
  { label: "已完成", value: "completed" },
  { label: "已拒绝", value: "rejected" },
  { label: "已撤销", value: "canceled" }
];

export const STATUS_TAG_TYPE: Record<string, any> = {
  running: "info",
  completed: "success",
  rejected: "error",
  canceled: "default"
};

export interface TicketCategory {
  id: number;
  code: string;
  name: string;
  icon: string;
  order: number;
  description: string;
  enabled: boolean;
}

export interface FormField {
  /** 英文字段标识 */
  key: string;
  label: string;
  type: "text" | "textarea" | "number" | "select" | "date";
  required: boolean;
  /** select 类型的选项 */
  options?: string[];
}

export interface FlowNodeData {
  label?: string;
  nodeType?: "start" | "approval" | "cc" | "end" | string;
  /** 审批人类型：指定用户 / 指定角色 */
  assigneeType?: "user" | "role";
  /** 审批人 / 抄送人 id 列表 */
  assignees?: number[];
  [key: string]: unknown;
}

export interface FlowNode {
  id: string;
  type?: string;
  position: { x: number; y: number };
  data: FlowNodeData;
  [key: string]: unknown;
}

export interface FlowEdge {
  id: string;
  source: string;
  target: string;
  [key: string]: unknown;
}

export interface FlowStructure {
  nodes: FlowNode[];
  edges: FlowEdge[];
}

export interface TicketProcess {
  id: number;
  name: string;
  category: number;
  category_name: string;
  description: string;
  form_fields: FormField[];
  structure: FlowStructure;
  version: number;
  is_active: boolean;
  notify_channels: number[];
  created_by_name: string;
  updated_at: string;
}

export interface TicketListItem {
  id: number;
  sn: string;
  title: string;
  category: number;
  category_name: string;
  process_name: string;
  process_version: number;
  priority: TicketPriority;
  priority_label: string;
  status: TicketStatus;
  status_label: string;
  current_node_name: string;
  current_assignee_names: string[];
  creator: number;
  creator_name: string;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
}

export interface TicketRecord {
  id: number;
  node_name: string;
  action: TicketRecordAction;
  action_label: string;
  operator_name: string;
  comment: string;
  created_at: string;
}

export interface TicketDetail extends TicketListItem {
  form_schema: FormField[];
  form_data: Record<string, any>;
  flow_snapshot: FlowStructure;
  records: TicketRecord[];
  /** 当前用户可执行的动作，如 approve / reject / transfer / cancel / urge / comment */
  my_actions: string[];
}

export interface TicketListQuery {
  scope?: "mine" | "done" | "cc" | "manage";
  status?: TicketStatus | "";
  category?: number | null;
  priority?: TicketPriority | "";
  search?: string;
  created_after?: string;
  created_before?: string;
  page?: number;
  page_size?: number;
}

export interface TicketNotification {
  id: number;
  ticket: number;
  type: string;
  title: string;
  content: string;
  is_read: boolean;
  created_at: string;
}

export interface TicketStatsOverview {
  total: number;
  running: number;
  completed: number;
  rejected: number;
  canceled: number;
  today_created: number;
  avg_hours: number;
  by_status: { status: string; label: string; count: number }[];
  by_category: { name: string; count: number }[];
  by_priority: { priority: string; label: string; count: number }[];
  trend: { date: string; created: number; completed: number }[];
  top_handlers: { name: string; count: number }[];
}

// ---------------- 分类 ----------------

/** 分类列表（不分页，返回数组） */
export const getCategories = () =>
  http.get<R<TicketCategory[]>, any>(`${base}/categories/`);

export const createCategory = (data: Partial<TicketCategory>) =>
  http.post<R<TicketCategory>, any>(`${base}/categories/`, { data });

export const updateCategory = (id: number, data: Partial<TicketCategory>) =>
  http.request<R<TicketCategory>>("patch", `${base}/categories/${id}/`, {
    data
  });

export const deleteCategory = (id: number) =>
  http.request<R>("delete", `${base}/categories/${id}/`);

// ---------------- 流程 ----------------

export const getProcesses = (params?: {
  category?: number | null;
  is_active?: boolean | string;
  search?: string;
  page?: number;
  page_size?: number;
}) =>
  http.get<R<{ total: number; list: TicketProcess[] }>, any>(
    `${base}/processes/`,
    { params }
  );

export const getProcess = (id: number) =>
  http.get<R<TicketProcess>, any>(`${base}/processes/${id}/`);

export const createProcess = (data: {
  name: string;
  category: number;
  description?: string;
}) => http.post<R<TicketProcess>, any>(`${base}/processes/`, { data });

export const updateProcess = (id: number, data: Partial<TicketProcess>) =>
  http.request<R<TicketProcess>>("patch", `${base}/processes/${id}/`, {
    data
  });

export const deleteProcess = (id: number) =>
  http.request<R>("delete", `${base}/processes/${id}/`);

export const validateProcess = (id: number, structure?: FlowStructure) =>
  http.post<R<{ valid: boolean; errors: string[] }>, any>(
    `${base}/processes/${id}/validate/`,
    { data: structure ? { structure } : {} }
  );

// ---------------- 工单 ----------------

export const getTickets = (params: TicketListQuery) =>
  http.get<R<{ total: number; list: TicketListItem[] }>, any>(
    `${base}/tickets/`,
    { params }
  );

export const createTicket = (data: {
  process: number;
  title: string;
  priority: TicketPriority;
  form_data: Record<string, any>;
}) => http.post<R<TicketDetail>, any>(`${base}/tickets/`, { data });

export const getTicket = (id: number) =>
  http.get<R<TicketDetail>, any>(`${base}/tickets/${id}/`);

export const approveTicket = (id: number, comment = "") =>
  http.post<R, any>(`${base}/tickets/${id}/approve/`, { data: { comment } });

export const rejectTicket = (id: number, comment: string) =>
  http.post<R, any>(`${base}/tickets/${id}/reject/`, { data: { comment } });

export const transferTicket = (id: number, targetUser: number, comment = "") =>
  http.post<R, any>(`${base}/tickets/${id}/transfer/`, {
    data: { target_user: targetUser, comment }
  });

export const cancelTicket = (id: number) =>
  http.post<R, any>(`${base}/tickets/${id}/cancel/`);

export const urgeTicket = (id: number) =>
  http.post<R, any>(`${base}/tickets/${id}/urge/`);

export const commentTicket = (id: number, comment: string) =>
  http.post<R, any>(`${base}/tickets/${id}/comment/`, { data: { comment } });

// ---------------- 审批 ----------------

export const getTodoApprovals = (params?: {
  page?: number;
  page_size?: number;
}) =>
  http.get<R<{ total: number; list: TicketListItem[] }>, any>(
    `${base}/approvals/todo/`,
    { params }
  );

export const getDoneApprovals = (params?: {
  page?: number;
  page_size?: number;
}) =>
  http.get<R<{ total: number; list: TicketListItem[] }>, any>(
    `${base}/approvals/done/`,
    { params }
  );

// ---------------- 通知 ----------------

export const getNotifications = (params?: {
  is_read?: boolean | string;
  page?: number;
  page_size?: number;
}) =>
  http.get<R<{ total: number; list: TicketNotification[] }>, any>(
    `${base}/notifications/`,
    { params }
  );

export const getUnreadCount = () =>
  http.get<R<{ count: number }>, any>(`${base}/notifications/unread-count/`);

export const readNotification = (id: number) =>
  http.post<R, any>(`${base}/notifications/${id}/read/`);

export const readAllNotifications = () =>
  http.post<R, any>(`${base}/notifications/read-all/`);

// ---------------- 统计 ----------------

export const getTicketStats = () =>
  http.get<R<TicketStatsOverview>, any>(`${base}/stats/overview/`);
