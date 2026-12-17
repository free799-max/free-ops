import dayjs from "dayjs";

export function formatTime(value?: string | null) {
  return value ? dayjs(value).format("YYYY-MM-DD HH:mm:ss") : "-";
}

export function formatDate(value?: string | null) {
  return value ? dayjs(value).format("YYYY-MM-DD") : "-";
}

export function formatSize(size?: number) {
  if (!size) return "0 B";
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

export function userLabel(user: any) {
  return user?.nickname || user?.username || user?.label || "";
}

export const PRIORITY_OPTIONS = [
  { label: "紧急", value: "urgent" },
  { label: "高", value: "high" },
  { label: "中", value: "medium" },
  { label: "低", value: "low" }
];

export const CATEGORY_OPTIONS = [
  { label: "故障", value: "incident" },
  { label: "问题", value: "problem" },
  { label: "变更", value: "change" },
  { label: "发布", value: "release" },
  { label: "服务请求", value: "service_request" },
  { label: "权限申请", value: "access" },
  { label: "其他", value: "other" }
];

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
