import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };

// ---------------- 类型定义 ----------------

/** 通知渠道类型 */
export type NotifyChannelType =
  | "dingtalk"
  | "wecom"
  | "feishu"
  | "email"
  | "webhook";

/**
 * 渠道配置（按 channel_type 区分）：
 * dingtalk/wecom/feishu: {webhook, secret?}；email: {host, port, use_ssl,
 * username, password, from_addr, to_addrs[]}（读取时 password 为 "***" 掩码，
 * 提交时若仍为 "***" 后端保留原值）；webhook: {url, headers?}
 */
export type NotifyChannelConfig = Record<string, any>;

export interface NotifyChannel {
  id: number;
  name: string;
  channel_type: NotifyChannelType;
  config: NotifyChannelConfig;
  enabled: boolean;
  remark: string;
  created_by_name: string | null;
  created_at: string;
  updated_at: string;
}

export interface NotifyRecord {
  id: number;
  channel: number;
  channel_name: string;
  title: string;
  content: string;
  status: "success" | "failed";
  error: string;
  source: string;
  created_at: string;
}

/** 测试发送结果项 */
export interface NotifyTestResult {
  channel: number;
  success: boolean;
  error: string;
}

const base = "/api/notify";

// ---------------- 通知渠道 ----------------

export const getNotifyChannels = (params?: {
  page?: number;
  page_size?: number;
}) =>
  http.get<R<{ total: number; list: NotifyChannel[] }>, any>(
    `${base}/channels/`,
    { params }
  );

export const createNotifyChannel = (data: Partial<NotifyChannel>) =>
  http.post<R<NotifyChannel>, any>(`${base}/channels/`, { data });

export const updateNotifyChannel = (id: number, data: Partial<NotifyChannel>) =>
  http.request<R<NotifyChannel>>("patch", `${base}/channels/${id}/`, { data });

export const deleteNotifyChannel = (id: number) =>
  http.request<R>("delete", `${base}/channels/${id}/`);

/** 发送测试消息 */
export const testNotifyChannel = (id: number) =>
  http.post<R<NotifyTestResult[]>, any>(`${base}/channels/${id}/test/`);

// ---------------- 发送记录 ----------------

export const getNotifyRecords = (params?: {
  page?: number;
  page_size?: number;
  channel?: number;
  status?: string;
}) =>
  http.get<R<{ total: number; list: NotifyRecord[] }>, any>(
    `${base}/records/`,
    { params }
  );
