import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };
type Paged<T> = { total: number; list: T[] };

const base = "/api/monitor";

// ---------------- 类型定义 ----------------

export type MonitorScope = "infra" | "middleware" | "log" | "application";
export type MonitorSeverity = "critical" | "warning" | "info";
export type MonitorAlertStatus =
  | "pending"
  | "firing"
  | "acknowledged"
  | "resolved";
export type DatasourceKind = "prometheus" | "loki" | "elasticsearch";
export type DatasourceAuth = "none" | "basic" | "bearer";
export type ResourceStatus = "up" | "down" | "unknown";

export interface MonitorDatasource {
  id: number;
  name: string;
  kind: DatasourceKind;
  kind_label: string;
  base_url: string;
  auth_type: DatasourceAuth;
  auth_label: string;
  username: string;
  secret_ref: string;
  verify_ssl: boolean;
  timeout: number;
  is_default: boolean;
  enabled: boolean;
  remark: string;
  created_at: string;
  updated_at: string;
}

export interface MonitorResource {
  id: number;
  name: string;
  scope: MonitorScope;
  scope_label: string;
  kind: string;
  kind_label: string;
  datasource: number | null;
  datasource_name: string | null;
  labels: Record<string, string>;
  log_selector: string;
  group: string;
  description: string;
  order: number;
  enabled: boolean;
  last_status: ResourceStatus;
  status_label: string;
  last_checked_at: string | null;
  last_detail: Record<string, number>;
  created_at: string;
  updated_at: string;
}

export interface DiscoveredResource {
  name: string;
  kind: string;
  labels: Record<string, string>;
  log_selector?: string;
  status: string;
  exists: boolean;
}

export interface MonitorAlertRule {
  id: number;
  name: string;
  scope: MonitorScope;
  scope_label: string;
  kind: "metric" | "log";
  kind_label: string;
  datasource: number | null;
  datasource_name: string | null;
  expr: string;
  operator: "gt" | "gte" | "lt" | "lte" | "eq" | "ne";
  operator_label: string;
  threshold: number;
  for_seconds: number;
  severity: MonitorSeverity;
  severity_label: string;
  summary: string;
  description: string;
  labels: Record<string, string>;
  channels: number[];
  channel_names: string[];
  enabled: boolean;
  notify_resolved: boolean;
  last_eval_at: string | null;
  last_state: string;
  last_error: string;
  last_value: number | null;
  created_at: string;
  updated_at: string;
}

export interface MonitorAlertLog {
  id: number;
  action: string;
  action_label: string;
  detail: string;
  operator_name: string | null;
  created_at: string;
}

export interface MonitorAlert {
  id: number;
  rule: number | null;
  rule_name: string | null;
  source: "rule" | "alertmanager";
  source_label: string;
  fingerprint: string;
  scope: MonitorScope;
  scope_label: string;
  severity: MonitorSeverity;
  severity_label: string;
  status: MonitorAlertStatus;
  status_label: string;
  labels: Record<string, string>;
  annotations: Record<string, string>;
  value: number | null;
  summary: string;
  description: string;
  started_at: string;
  last_seen_at: string;
  resolved_at: string | null;
  acked_by: number | null;
  acked_by_name: string | null;
  acked_at: string | null;
  note: string;
  timeline?: MonitorAlertLog[];
}

export interface MonitorSilenceMatcher {
  label: string;
  value: string;
  regex: boolean;
}

export interface MonitorSilence {
  id: number;
  name: string;
  scope: MonitorScope | "";
  scope_label: string;
  matchers: MonitorSilenceMatcher[];
  starts_at: string;
  ends_at: string | null;
  reason: string;
  enabled: boolean;
  active: boolean;
  created_by_name: string | null;
  created_at: string;
}

export interface OverviewCard {
  key: string;
  label: string;
  value: number | null;
  unit: string;
  status?: "up" | "down" | null;
}

export interface OverviewSeries {
  name: string;
  points: [number, number][];
}

export interface OverviewChart {
  key: string;
  title: string;
  unit: string;
  kind: "line" | "bar";
  description?: string;
  series: OverviewSeries[];
}

export interface OverviewAlert {
  id: number;
  summary: string;
  severity: MonitorSeverity;
  status: MonitorAlertStatus;
  labels: Record<string, string>;
  value: number | null;
  started_at: string;
  rule_name: string;
}

export interface DatasourceHealth {
  id: number;
  name: string;
  kind: DatasourceKind;
  base_url: string;
  ok: boolean;
  error: string;
  version: string;
  latency_ms: number | null;
}

export interface MonitorOverview {
  scope: MonitorScope;
  range: string;
  datasource: DatasourceHealth | null;
  cards: OverviewCard[];
  charts: OverviewChart[];
  alerts: OverviewAlert[];
  errors: string[];
  updated_at: string;
}

export interface ResourceMetrics {
  charts: OverviewChart[];
  errors: string[];
}

export interface RuleTemplate {
  name: string;
  scope: MonitorScope;
  kind: "metric" | "log";
  expr: string;
  operator: string;
  threshold: number;
  for_seconds: number;
  severity: MonitorSeverity;
  summary: string;
  description: string;
}

export interface RuleTemplatesPayload {
  templates: RuleTemplate[];
  scopes: Record<string, string>;
  kinds: Record<string, string>;
  severities: Record<string, string>;
  ranges: string[];
}

export interface PreviewItem {
  labels: Record<string, string>;
  value: number | null;
  breaching: boolean;
}

export interface LogLine {
  ts: number;
  labels: Record<string, string>;
  line: string;
}

export interface LogQueryResult {
  selector: string;
  query: string;
  count: number;
  lines: LogLine[];
}

export interface AlertStats {
  active: number;
  critical: number;
  warning: number;
  pending: number;
  firing: number;
  acknowledged: number;
  today_resolved: number;
}

// ---------------- CRUD 封装 ----------------

function crud<T>(path: string) {
  return {
    list: (params?: Record<string, any>) =>
      http.get<R<Paged<T>>, any>(`${base}/${path}/`, { params }),
    get: (id: number) => http.get<R<T>, any>(`${base}/${path}/${id}/`),
    create: (data: Partial<T>) =>
      http.post<R<T>, any>(`${base}/${path}/`, { data }),
    update: (id: number, data: Partial<T>) =>
      http.request<R<T>>("patch", `${base}/${path}/${id}/`, { data }),
    remove: (id: number) => http.request<R>("delete", `${base}/${path}/${id}/`)
  };
}

// ---------------- 数据源 ----------------

export const monitorDatasources = {
  ...crud<MonitorDatasource>("datasources"),
  test: (id: number) =>
    http.post<R<{ ok: boolean; version: string; latency_ms: number }>, any>(
      `${base}/datasources/${id}/test/`
    )
};

// ---------------- 监控对象 ----------------

export const monitorResources = {
  ...crud<MonitorResource>("resources"),
  discover: (params: { scope: string; datasource?: number }) =>
    http.get<R<{ items: DiscoveredResource[]; total: number }>, any>(
      `${base}/resources/discover/`,
      { params }
    ),
  importItems: (data: {
    scope: string;
    datasource?: number | null;
    items: Array<{
      name: string;
      kind: string;
      labels: Record<string, string>;
      log_selector?: string;
    }>;
  }) =>
    http.post<R<{ created: number; total: number }>, any>(
      `${base}/resources/import/`,
      { data }
    ),
  importApps: (data: { datasource?: number | null }) =>
    http.post<R<{ created: number; total: number }>, any>(
      `${base}/resources/import-apps/`,
      { data }
    ),
  refresh: (data: { scope?: string } = {}) =>
    http.post<R<{ refreshed: number }>, any>(`${base}/resources/refresh/`, {
      data
    }),
  metrics: (id: number, params?: { range?: string }) =>
    http.get<R<ResourceMetrics>, any>(`${base}/resources/${id}/metrics/`, {
      params
    })
};

// ---------------- 告警规则 ----------------

export const monitorAlertRules = {
  ...crud<MonitorAlertRule>("alert-rules"),
  templates: () =>
    http.get<R<RuleTemplatesPayload>, any>(`${base}/alert-rules/templates/`),
  preview: (data: {
    expr: string;
    kind: string;
    datasource?: number | null;
    operator: string;
    threshold: number;
  }) =>
    http.post<R<{ items: PreviewItem[]; total: number }>, any>(
      `${base}/alert-rules/preview/`,
      { data }
    ),
  test: (id: number) =>
    http.post<R<{ results: any[] }>, any>(`${base}/alert-rules/${id}/test/`)
};

// ---------------- 告警事件 ----------------

export const monitorAlerts = {
  list: (params?: Record<string, any>) =>
    http.get<R<Paged<MonitorAlert>>, any>(`${base}/alerts/`, { params }),
  get: (id: number) => http.get<R<MonitorAlert>, any>(`${base}/alerts/${id}/`),
  ack: (id: number, data: { note?: string } = {}) =>
    http.post<R<MonitorAlert>, any>(`${base}/alerts/${id}/ack/`, { data }),
  bulkAck: (data: { ids: number[]; note?: string }) =>
    http.post<R<{ updated: number }>, any>(`${base}/alerts/bulk-ack/`, {
      data
    }),
  resolve: (id: number) =>
    http.post<R<MonitorAlert>, any>(`${base}/alerts/${id}/resolve/`),
  stats: () => http.get<R<AlertStats>, any>(`${base}/alerts/stats/`)
};

// ---------------- 静默 ----------------

export const monitorSilences = crud<MonitorSilence>("silences");

// ---------------- 聚合与日志 ----------------

export const getMonitorOverview = (params: {
  scope: MonitorScope;
  range?: string;
  datasource?: number;
  charts?: number;
}) => http.get<R<MonitorOverview>, any>(`${base}/overview/`, { params });

export const queryMonitorLogs = (params: {
  resource: number;
  keyword?: string;
  range?: string;
  limit?: number;
}) => http.get<R<LogQueryResult>, any>(`${base}/logs/query/`, { params });

export const getMonitorLogStats = (params: {
  resource: number;
  range?: string;
}) =>
  http.get<R<{ charts: OverviewChart[]; errors: string[] }>, any>(
    `${base}/logs/stats/`,
    { params }
  );
