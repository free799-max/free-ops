import type {
  MonitorAlertStatus,
  MonitorScope,
  MonitorSeverity,
  ResourceStatus
} from "@/api/monitor";

export const SCOPE_LABELS: Record<MonitorScope, string> = {
  infra: "基础监控",
  middleware: "中间件监控",
  log: "日志监控",
  application: "应用监控"
};

export const SCOPE_OPTIONS = (Object.keys(SCOPE_LABELS) as MonitorScope[]).map(
  value => ({ label: SCOPE_LABELS[value], value })
);

export const KIND_LABELS: Record<string, string> = {
  host: "主机",
  mysql: "MySQL",
  postgresql: "PostgreSQL",
  redis: "Redis",
  mongodb: "MongoDB",
  nginx: "Nginx",
  kafka: "Kafka",
  rabbitmq: "RabbitMQ",
  elasticsearch: "Elasticsearch",
  kubernetes: "Kubernetes",
  app: "应用",
  log_source: "日志源"
};

export const MIDDLEWARE_KINDS = [
  "mysql",
  "postgresql",
  "redis",
  "mongodb",
  "nginx",
  "kafka",
  "rabbitmq",
  "elasticsearch",
  "kubernetes"
];

export const SEVERITY_LABELS: Record<MonitorSeverity, string> = {
  critical: "严重",
  warning: "警告",
  info: "提示"
};

export const SEVERITY_TAG_TYPE: Record<
  MonitorSeverity,
  "error" | "warning" | "info"
> = {
  critical: "error",
  warning: "warning",
  info: "info"
};

export const SEVERITY_COLORS: Record<MonitorSeverity, string> = {
  critical: "#d03050",
  warning: "#f0a020",
  info: "#2080f0"
};

export const STATUS_LABELS: Record<ResourceStatus, string> = {
  up: "正常",
  down: "异常",
  unknown: "未知"
};

export const STATUS_TAG_TYPE: Record<
  ResourceStatus,
  "success" | "error" | "default"
> = {
  up: "success",
  down: "error",
  unknown: "default"
};

export const ALERT_STATUS_LABELS: Record<MonitorAlertStatus, string> = {
  pending: "待触发",
  firing: "告警中",
  acknowledged: "已确认",
  resolved: "已恢复"
};

export const ALERT_STATUS_TAG_TYPE: Record<
  MonitorAlertStatus,
  "warning" | "error" | "info" | "success"
> = {
  pending: "warning",
  firing: "error",
  acknowledged: "info",
  resolved: "success"
};

export const OPERATOR_LABELS: Record<string, string> = {
  gt: "大于",
  gte: "大于等于",
  lt: "小于",
  lte: "小于等于",
  eq: "等于",
  ne: "不等于"
};

export const RANGE_OPTIONS = [
  { label: "最近 15 分钟", value: "15m" },
  { label: "最近 1 小时", value: "1h" },
  { label: "最近 6 小时", value: "6h" },
  { label: "最近 24 小时", value: "24h" },
  { label: "最近 7 天", value: "7d" }
];

export const DATASOURCE_KIND_OPTIONS = [
  { label: "Prometheus", value: "prometheus" },
  { label: "Loki", value: "loki" }
];

export const AUTH_OPTIONS = [
  { label: "无认证", value: "none" },
  { label: "Basic 认证", value: "basic" },
  { label: "Bearer Token", value: "bearer" }
];

export const PALETTE = [
  "#2080f0",
  "#18a058",
  "#f0a020",
  "#d03050",
  "#8b5cf6",
  "#14b8a6"
];

export const DETAIL_LABELS: Record<string, string> = {
  cpu: "CPU",
  memory: "内存",
  disk: "磁盘",
  net: "网络",
  load: "负载",
  conn: "连接数",
  clients: "连接数",
  qps: "QPS",
  slow: "慢查询",
  buffer: "Buffer Pool",
  mem: "内存",
  hit: "命中率",
  active: "活跃连接",
  requests: "请求",
  "5xx": "5xx 比例",
  lag: "消费积压",
  partitions: "分区",
  produce: "写入",
  ready: "待消费",
  consumers: "消费者",
  publish: "投递",
  status: "集群状态",
  docs: "文档数",
  search: "查询",
  heap: "堆内存",
  nodes: "节点",
  pods: "Pod",
  restarts: "重启",
  errors: "错误率",
  p99: "P99 延迟",
  probe: "探活",
  tps: "TPS",
  locks: "锁",
  ops: "操作"
};

export function detailLabel(key: string): string {
  return DETAIL_LABELS[key] || key;
}

export function formatNumber(
  value: number | null | undefined,
  digits = 1
): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "-";
  if (Math.abs(value) >= 1000) return value.toFixed(0);
  return Number(value.toFixed(digits)).toString();
}

export function formatMetric(
  value: number | null | undefined,
  unit = ""
): string {
  if (value === null || value === undefined) return "-";
  if (unit === "B/s") {
    const abs = Math.abs(value);
    if (abs >= 1024 * 1024) return `${formatNumber(value / 1024 / 1024)} MB/s`;
    if (abs >= 1024) return `${formatNumber(value / 1024)} KB/s`;
    return `${formatNumber(value)} B/s`;
  }
  return `${formatNumber(value)}${unit}`;
}

export function formatTime(value?: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate()
  )} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(
    date.getSeconds()
  )}`;
}

export function formatShortTime(value?: string | null): string {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
    date.getHours()
  )}:${pad(date.getMinutes())}`;
}

export function formatDuration(seconds: number): string {
  if (seconds === null || seconds === undefined) return "-";
  if (seconds < 60) return `${Math.round(seconds)}s`;
  if (seconds < 3600) return `${Math.round(seconds / 60)}m`;
  if (seconds < 86400)
    return `${Math.floor(seconds / 3600)}h${Math.round(
      (seconds % 3600) / 60
    )}m`;
  return `${Math.floor(seconds / 86400)}d`;
}

export function labelsText(labels: Record<string, string> = {}): string {
  return Object.entries(labels)
    .filter(([key]) => key !== "__name__")
    .map(([key, value]) => `${key}=${value}`)
    .join(", ");
}
