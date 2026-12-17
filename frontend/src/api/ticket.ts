import { http } from "@/utils/http";
import type { FormSchema, IdLabelOption, UserOption } from "@/api/workflow";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };
type Paged<T> = { total: number; list: T[] };

const base = "/api/ticket";

export type TicketPriority = "urgent" | "high" | "medium" | "low";
export type TicketStatus =
  | "pending_approval"
  | "open"
  | "in_progress"
  | "pending"
  | "resolved"
  | "closed"
  | "canceled"
  | "rejected";

export type TicketCategory =
  | "incident"
  | "problem"
  | "change"
  | "release"
  | "service_request"
  | "access"
  | "other";

export const PRIORITY_LABELS: Record<string, string> = {
  urgent: "紧急",
  high: "高",
  medium: "中",
  low: "低"
};

export const STATUS_LABELS: Record<string, string> = {
  pending_approval: "审批中",
  open: "待处理",
  in_progress: "处理中",
  pending: "挂起",
  resolved: "已解决",
  closed: "已关闭",
  canceled: "已取消",
  rejected: "已驳回"
};

export const STATUS_TAG_TYPE: Record<string, "default" | "info" | "success" | "warning" | "error"> = {
  pending_approval: "warning",
  open: "info",
  in_progress: "info",
  pending: "warning",
  resolved: "success",
  closed: "default",
  canceled: "default",
  rejected: "error"
};

export const PRIORITY_TAG_TYPE: Record<string, "default" | "info" | "success" | "warning" | "error"> = {
  urgent: "error",
  high: "warning",
  medium: "info",
  low: "default"
};

export const CATEGORY_LABELS: Record<string, string> = {
  incident: "故障",
  problem: "问题",
  change: "变更",
  release: "发布",
  service_request: "服务请求",
  access: "权限申请",
  other: "其他"
};

export interface BusinessCalendar {
  id: number;
  name: string;
  timezone: string;
  workdays: number[];
  work_hours: string[][];
  holidays: string[];
  enabled: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface SLAPolicy {
  id: number;
  name: string;
  description?: string;
  calendar?: number | null;
  calendar_name?: string;
  response_rules: Record<string, number>;
  resolve_rules: Record<string, number>;
  pause_statuses?: string[];
  escalation_rules?: any[];
  enabled: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface TicketType {
  id: number;
  code: string;
  name: string;
  category: TicketCategory;
  category_label?: string;
  description?: string;
  icon?: string;
  workflow_definition?: number | null;
  workflow_name?: string;
  workflow_version?: number | null;
  workflow_status?: string;
  form?: number | null;
  form_name?: string;
  sla_policy?: number | null;
  sla_name?: string;
  default_priority: TicketPriority;
  priority_label?: string;
  assignment_config?: Record<string, any>;
  assignee_group_name?: string;
  assignee_name?: string;
  handler_role_codes?: string[];
  notify_channels?: number[];
  notify_channel_names?: string[];
  is_active: boolean;
  sort: number;
  form_schema?: FormSchema;
  start_select_nodes?: Array<{ id: string; name: string }>;
  created_at?: string;
  updated_at?: string;
}

export interface TicketAssignmentRule {
  id: number;
  name: string;
  sort: number;
  conditions: Record<string, any>;
  assignee?: number | null;
  assignee_name?: string;
  assignee_group?: number | null;
  assignee_group_name?: string;
  enabled: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface Ticket {
  id: number;
  ticket_no: string;
  type: number;
  type_name?: string;
  type_category?: string;
  title: string;
  status: TicketStatus;
  status_label?: string;
  priority: TicketPriority;
  priority_label?: string;
  impact?: string;
  urgency?: string;
  source?: string;
  reporter?: number | null;
  reporter_name?: string;
  assignee?: number | null;
  assignee_name?: string;
  assignee_group?: number | null;
  assignee_group_name?: string;
  project?: number | null;
  project_name?: string;
  alert?: number | null;
  workflow_instance?: number | null;
  workflow_instance_status?: string;
  workflow_status?: string;
  sla_policy?: number | null;
  response_due_at?: string | null;
  resolve_due_at?: string | null;
  first_response_at?: string | null;
  resolved_at?: string | null;
  closed_at?: string | null;
  response_breached?: boolean;
  resolve_breached?: boolean;
  sla_breached?: boolean;
  is_overdue?: boolean;
  description?: string;
  form_data?: Record<string, any>;
  form_schema_snapshot?: FormSchema;
  source_key?: string;
  source_payload?: Record<string, any>;
  pending_reason?: string;
  pending_note?: string;
  sla_paused_at?: string | null;
  sla_paused_seconds?: number;
  reopen_count?: number;
  satisfaction_score?: number | null;
  satisfaction_comment?: string;
  closed_by_name?: string;
  timeline?: TicketTimelineItem[];
  comments?: TicketComment[];
  attachments?: TicketAttachment[];
  links?: TicketLink[];
  ticket_assets?: TicketAsset[];
  allowed_actions?: Record<string, boolean>;
  created_at?: string;
  updated_at?: string;
}

export interface TicketTimelineItem {
  id: number;
  actor_name?: string;
  event_type: string;
  summary: string;
  detail?: Record<string, any>;
  created_at?: string;
}

export interface TicketAttachment {
  id: number;
  ticket: number;
  comment?: number | null;
  uploader?: number | null;
  uploader_name?: string;
  original_name: string;
  content_type?: string;
  size?: number;
  download_url: string;
  created_at?: string;
}

export interface TicketComment {
  id: number;
  ticket: number;
  author?: number | null;
  author_name?: string;
  content: string;
  is_internal: boolean;
  attachments?: TicketAttachment[];
  created_at?: string;
  updated_at?: string;
}

export interface TicketLink {
  id: number;
  from_ticket: number;
  from_ticket_no?: string;
  to_ticket: number;
  to_ticket_no?: string;
  to_ticket_title?: string;
  to_ticket_status?: string;
  link_type: string;
  created_by_name?: string;
  created_at?: string;
}

export interface TicketAsset {
  id: number;
  ticket: number;
  asset: number;
  asset_name?: string;
  model_code?: string;
  relation: string;
  created_at?: string;
}

export const TICKET_STATUS_OPTIONS = [
  { label: "审批中", value: "pending_approval" },
  { label: "待处理", value: "open" },
  { label: "处理中", value: "in_progress" },
  { label: "挂起", value: "pending" },
  { label: "已解决", value: "resolved" },
  { label: "已关闭", value: "closed" },
  { label: "已取消", value: "canceled" },
  { label: "已驳回", value: "rejected" }
];

export interface TicketNotification {
  id: number;
  title: string;
  content: string;
  type: string;
  ticket?: number | null;
  ticket_no?: string;
  task_id?: number | null;
  is_read: boolean;
  created_at?: string;
}

export interface TicketStats {
  total: number;
  active: number;
  overdue: number;
  my_assigned: number;
  my_reported: number;
  unassigned: number;
  recent_created: number;
  recent_resolved: number;
  by_status: Array<{ status: string; count: number }>;
  by_priority: Array<{ priority: string; count: number }>;
  by_type: Array<{ type_id: number; name: string; category: string; count: number }>;
}

export interface ListQuery {
  page?: number;
  page_size?: number;
  search?: string;
  ordering?: string;
  [key: string]: any;
}

function crud<T>(path: string) {
  return {
    list: (params?: ListQuery) =>
      http.get<R<Paged<T>>, any>(`${base}/${path}/`, { params }),
    get: (id: number) => http.get<R<T>, any>(`${base}/${path}/${id}/`),
    create: (data: Partial<T>) =>
      http.post<R<T>, any>(`${base}/${path}/`, { data }),
    update: (id: number, data: Partial<T>) =>
      http.request<R<T>>("patch", `${base}/${path}/${id}/`, { data }),
    remove: (id: number) =>
      http.request<R>("delete", `${base}/${path}/${id}/`)
  };
}

export const ticketCalendars = crud<BusinessCalendar>("calendars");
export const ticketSlaPolicies = crud<SLAPolicy>("sla-policies");
export const ticketTypes = crud<TicketType>("types");
export const ticketAssignmentRules = crud<TicketAssignmentRule>("assignment-rules");

export const ticketApi = {
  list: (params?: ListQuery) =>
    http.get<R<Paged<Ticket>>, any>(`${base}/tickets/`, { params }),
  get: (id: number) => http.get<R<Ticket>, any>(`${base}/tickets/${id}/`),
  create: (data: Record<string, any>) =>
    http.post<R<Ticket>, any>(`${base}/tickets/`, { data }),
  update: (id: number, data: Record<string, any>) =>
    http.request<R<Ticket>>("patch", `${base}/tickets/${id}/`, { data }),
  claim: (id: number) =>
    http.post<R<Ticket>, any>(`${base}/tickets/${id}/claim/`),
  assign: (
    id: number,
    data: { assignee_id?: number | null; group_id?: number | null; comment?: string }
  ) => http.post<R<Ticket>, any>(`${base}/tickets/${id}/assign/`, { data }),
  pending: (id: number, data: { reason?: string; note?: string }) =>
    http.post<R<Ticket>, any>(`${base}/tickets/${id}/pending/`, { data }),
  resume: (id: number) =>
    http.post<R<Ticket>, any>(`${base}/tickets/${id}/resume/`),
  resolve: (id: number, note = "") =>
    http.post<R<Ticket>, any>(`${base}/tickets/${id}/resolve/`, {
      data: { note }
    }),
  close: (id: number, comment = "") =>
    http.post<R<Ticket>, any>(`${base}/tickets/${id}/close/`, {
      data: { comment }
    }),
  reopen: (id: number, reason = "") =>
    http.post<R<Ticket>, any>(`${base}/tickets/${id}/reopen/`, {
      data: { reason }
    }),
  cancel: (id: number, reason = "") =>
    http.post<R<Ticket>, any>(`${base}/tickets/${id}/cancel/`, {
      data: { reason }
    }),
  comments: {
    list: (id: number) =>
      http.get<R<TicketComment[]>, any>(`${base}/tickets/${id}/comments/`),
    create: (id: number, data: { content: string; is_internal?: boolean }) =>
      http.post<R<TicketComment>, any>(`${base}/tickets/${id}/comments/`, { data })
  },
  attachments: {
    list: (id: number) =>
      http.get<R<TicketAttachment[]>, any>(`${base}/tickets/${id}/attachments/`),
    upload: (id: number, file: File, commentId?: number | null) => {
      const formData = new FormData();
      formData.append("file", file);
      if (commentId) formData.append("comment_id", String(commentId));
      return http.post<R<TicketAttachment>, any>(
        `${base}/tickets/${id}/attachments/`,
        {
          data: formData,
          headers: { "Content-Type": "multipart/form-data" }
        }
      );
    }
  },
  timeline: (id: number) =>
    http.get<R<TicketTimelineItem[]>, any>(`${base}/tickets/${id}/timeline/`),
  links: {
    list: (id: number) =>
      http.get<R<TicketLink[]>, any>(`${base}/tickets/${id}/links/`),
    create: (id: number, data: { to_ticket: number; link_type?: string }) =>
      http.post<R<TicketLink>, any>(`${base}/tickets/${id}/links/`, { data })
  },
  assets: {
    list: (id: number) =>
      http.get<R<TicketAsset[]>, any>(`${base}/tickets/${id}/assets/`),
    add: (id: number, data: { asset_id: number; relation?: string }) =>
      http.post<R<TicketAsset>, any>(`${base}/tickets/${id}/assets/`, { data }),
    remove: (id: number, assetId: number, relation = "affected") =>
      http.request<R>("delete", `${base}/tickets/${id}/assets/`, {
        data: { asset_id: assetId, relation }
      })
  },
  stats: () => http.get<R<TicketStats>, any>(`${base}/stats/overview/`),
  intakeAlert: (data: Record<string, any>) =>
    http.post<R<{ created: boolean; ticket: Ticket }>, any>(`${base}/intake/alert/`, {
      data
    }),
  downloadAttachment: (attachmentId: number) =>
    http.request<Blob>("get", `${base}/attachments/${attachmentId}/download/`, {
      responseType: "blob"
    })
};

export const getNotifications = (params?: ListQuery) =>
  http.get<R<Paged<TicketNotification>>, any>("/api/ticket/notifications/", {
    params
  });

export const getUnreadCount = () =>
  http.get<R<{ count: number }>, any>("/api/ticket/notifications/unread_count/");

export const readNotification = (id: number) =>
  http.post<R<TicketNotification>, any>(`/api/ticket/notifications/${id}/read/`);

export const readAllNotifications = () =>
  http.post<R<{ ok: boolean }>, any>("/api/ticket/notifications/read_all/");

export const getNotifyChannels = () =>
  http.get<R<Paged<{ id: number; name: string; channel_type: string; enabled: boolean }>>, any>(
    "/api/notify/channels/",
    { params: { page_size: 200 } }
  );

export type { IdLabelOption, UserOption };
