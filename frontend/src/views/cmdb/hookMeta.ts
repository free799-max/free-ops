import type {
  HookExecution,
  ModelHookConditionOp,
  ModelHookEvent,
  ModelHookSource
} from "@/api/cmdb";

export const HOOK_EVENT_LABELS: Record<ModelHookEvent, string> = {
  create: "新增",
  update: "更新",
  delete: "删除"
};

export const HOOK_EVENT_TAG_TYPE: Record<
  ModelHookEvent,
  "success" | "info" | "error"
> = {
  create: "success",
  update: "info",
  delete: "error"
};

export const HOOK_EVENT_OPTIONS = (
  Object.keys(HOOK_EVENT_LABELS) as ModelHookEvent[]
).map(value => ({ label: HOOK_EVENT_LABELS[value], value }));

export const HOOK_SOURCE_LABELS: Record<ModelHookSource, string> = {
  manual: "手动/API",
  sync: "资产同步"
};

export const HOOK_SOURCE_OPTIONS = (
  Object.keys(HOOK_SOURCE_LABELS) as ModelHookSource[]
).map(value => ({ label: HOOK_SOURCE_LABELS[value], value }));

export const EXEC_SOURCE_LABELS: Record<string, string> = {
  ...HOOK_SOURCE_LABELS,
  test: "测试",
  retry: "重试"
};

export const CONDITION_OP_OPTIONS: Array<{
  label: string;
  value: ModelHookConditionOp;
}> = [
  { label: "等于", value: "eq" },
  { label: "不等于", value: "ne" },
  { label: "大于", value: "gt" },
  { label: "大于等于", value: "gte" },
  { label: "小于", value: "lt" },
  { label: "小于等于", value: "lte" },
  { label: "包含", value: "contains" },
  { label: "属于（逗号分隔）", value: "in" },
  { label: "为空", value: "empty" },
  { label: "非空", value: "not_empty" }
];

export const EXEC_STATUS_OPTIONS: Array<{
  label: string;
  value: HookExecution["status"];
}> = [
  { label: "排队中", value: "queued" },
  { label: "执行中", value: "running" },
  { label: "成功", value: "success" },
  { label: "失败", value: "failed" },
  { label: "已取消", value: "canceled" },
  { label: "超时", value: "timeout" }
];

export const HTTP_METHOD_OPTIONS = [
  { label: "GET", value: "GET" },
  { label: "POST", value: "POST" },
  { label: "PUT", value: "PUT" },
  { label: "PATCH", value: "PATCH" },
  { label: "DELETE", value: "DELETE" }
];
