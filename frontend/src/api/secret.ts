import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };

// ---------------- 类型定义 ----------------

/** 密钥类型 */
export type SecretType =
  | "password"
  | "ssh_key"
  | "api_token"
  | "kubeconfig"
  | "custom";

/** 访问日志动作 */
export type SecretAction =
  | "create"
  | "update"
  | "delete"
  | "view"
  | "use"
  | "bind"
  | "unbind"
  | "rebind";

export const SECRET_TYPE_LABELS: Record<SecretType, string> = {
  password: "密码",
  ssh_key: "SSH私钥",
  api_token: "API令牌",
  kubeconfig: "Kubeconfig",
  custom: "自定义"
};

export const SECRET_TYPE_TAG_TYPE: Record<
  SecretType,
  "default" | "info" | "success" | "warning" | "error"
> = {
  password: "info",
  ssh_key: "warning",
  api_token: "success",
  kubeconfig: "error",
  custom: "default"
};

export const ACTION_LABELS: Record<SecretAction, string> = {
  create: "创建",
  update: "更新",
  delete: "删除",
  view: "查看明文",
  use: "使用",
  bind: "绑定",
  unbind: "解绑",
  rebind: "换绑"
};

export const ACTION_TAG_TYPE: Record<
  SecretAction,
  "default" | "info" | "success" | "warning" | "error"
> = {
  create: "success",
  update: "info",
  delete: "error",
  view: "warning",
  use: "default",
  bind: "success",
  unbind: "warning",
  rebind: "info"
};

/** 凭证用途（固定枚举，不依赖 CMDB 字段） */
export type SecretUsage = "password" | "ssh_key" | "api_token" | "kubeconfig";

export const USAGE_LABELS: Record<SecretUsage, string> = {
  password: "登录密码",
  ssh_key: "SSH私钥",
  api_token: "API令牌",
  kubeconfig: "Kubeconfig"
};

export const USAGE_TAG_TYPE: Record<
  SecretUsage,
  "default" | "info" | "success" | "warning" | "error"
> = {
  password: "info",
  ssh_key: "warning",
  api_token: "success",
  kubeconfig: "error"
};

/** 用途 → 建议的密钥类型（同名映射，用于密钥下拉的建议过滤） */
export const USAGE_TYPE_SUGGEST: Record<SecretUsage, SecretType> = {
  password: "password",
  ssh_key: "ssh_key",
  api_token: "api_token",
  kubeconfig: "kubeconfig"
};

/** 全部用途（固定顺序，配置凭证弹窗逐行展示用） */
export const ALL_USAGES: SecretUsage[] = [
  "password",
  "ssh_key",
  "api_token",
  "kubeconfig"
];

export interface Secret {
  id: number;
  name: string;
  secret_type: SecretType;
  secret_type_label: string;
  description: string;
  created_by: number;
  created_by_name: string;
  created_at: string;
  updated_at: string;
  /** 关联该密钥的绑定记录数 */
  binding_count?: number;
}

/** 下拉选项（当前用户可用的密钥） */
export interface SecretOption {
  id: number;
  name: string;
  secret_type: SecretType;
}

export interface SecretAccessLog {
  id: number;
  secret: number;
  secret_name: string;
  action: SecretAction;
  action_label: string;
  operator_name: string;
  source: string;
  detail: string;
  created_at: string;
}

export interface SecretQuery {
  secret_type?: SecretType;
  /** 名称模糊搜索 */
  search?: string;
  /** 管理员传 1 查看全部 */
  all?: number;
  page?: number;
  page_size?: number;
}

export interface CreateSecretPayload {
  name: string;
  secret_type: SecretType;
  value: string;
  description?: string;
}

export interface UpdateSecretPayload {
  name?: string;
  secret_type?: SecretType;
  description?: string;
  /** 不传则不修改 */
  value?: string;
}

export interface AccessLogQuery {
  secret?: number;
  action?: SecretAction;
  page?: number;
  page_size?: number;
}

// ---------------- 资源接入与绑定 ----------------

/** 已接入密钥管理的资源模型 */
export interface SecretResource {
  id: number;
  model: number;
  model_code: string;
  model_name: string;
  /** 模型下 CMDB 实例数 */
  instance_count: number;
  /** 该模型的凭证配置数 */
  binding_count: number;
  created_by: number | null;
  created_by_name: string;
  created_at: string;
}

export interface ResourceQuery {
  page?: number;
  page_size?: number;
}

/** 密钥与已接入资源的凭证绑定记录；instance 为空表示模型级默认绑定 */
export interface SecretBinding {
  id: number;
  scope: "instance" | "default";
  secret: number;
  secret_name: string;
  secret_type: SecretType;
  model: number;
  model_code: string;
  model_name: string;
  /** 实例 id，null 表示模型级默认绑定 */
  instance: number | null;
  instance_display: string | null;
  usage: SecretUsage;
  usage_label: string;
  remark: string;
  created_by: number | null;
  created_by_name: string;
  created_at: string;
  updated_at: string;
}

export interface BindingQuery {
  secret_id?: number;
  model_id?: number;
  instance_id?: number;
  usage?: SecretUsage;
  /** instance=实例级绑定（默认），default=模型级默认绑定 */
  scope?: "instance" | "default";
  page?: number;
  page_size?: number;
}

export interface CreateBindingPayload {
  secret_id: number;
  model_id: number;
  usage: SecretUsage;
  /** 省略表示设置模型级默认绑定 */
  instance_id?: number;
  remark?: string;
}

export interface BatchCreateBindingsPayload {
  secret_id: number;
  model_id: number;
  usage: SecretUsage;
  instance_ids: number[];
}

export interface BatchCreateBindingsResult {
  bound: number;
  rebound: number;
  skipped: Array<{ instance_id: number; reason: string }>;
}

// ---------------- API ----------------

const base = "/api/secret";

export const getSecrets = (params?: SecretQuery) =>
  http.get<R<{ total: number; list: Secret[] }>, any>(`${base}/secrets/`, {
    params
  });

export const getSecretOptions = () =>
  http.get<R<SecretOption[]>, any>(`${base}/secrets/options/`);

export const createSecret = (data: CreateSecretPayload) =>
  http.post<R<Secret>, any>(`${base}/secrets/`, { data });

export const updateSecret = (id: number, data: UpdateSecretPayload) =>
  http.request<R<Secret>>("patch", `${base}/secrets/${id}/`, { data });

export const deleteSecret = (id: number) =>
  http.request<R>("delete", `${base}/secrets/${id}/`);

/** 查看明文（后端记录审计日志） */
export const revealSecret = (id: number) =>
  http.post<R<{ value: string }>, any>(`${base}/secrets/${id}/reveal/`);

export const getSecretAccessLogs = (params?: AccessLogQuery) =>
  http.get<R<{ total: number; list: SecretAccessLog[] }>, any>(
    `${base}/access-logs/`,
    { params }
  );

// ---------------- 资源接入（模型级） ----------------

export const getResources = (params?: ResourceQuery) =>
  http.get<R<{ total: number; list: SecretResource[] }>, any>(
    `${base}/resources/`,
    { params }
  );

/** 接入单个模型（幂等） */
export const createResource = (modelId: number) =>
  http.post<R<SecretResource>, any>(`${base}/resources/`, {
    data: { model_id: modelId }
  });

/** 批量接入：把一批模型纳入密钥管理 */
export const batchCreateResources = (data: { model_ids: number[] }) =>
  http.post<
    R<{
      created: number;
      skipped: Array<{ model_id: number; reason: string }>;
    }>,
    any
  >(`${base}/resources/batch/`, { data });

/** 移出接入；有凭证绑定时后端 409，force=1 一并清除 */
export const deleteResource = (id: number, force = false) =>
  http.request<R>("delete", `${base}/resources/${id}/`, {
    params: force ? { force: 1 } : {}
  });

// ---------------- 凭证绑定 ----------------

export const getBindings = (params?: BindingQuery) =>
  http.get<R<{ total: number; list: SecretBinding[] }>, any>(
    `${base}/bindings/`,
    { params }
  );

/** 单个绑定；instance_id 省略表示设置模型级默认绑定，同键已存在则自动换绑 */
export const createBinding = (data: CreateBindingPayload) =>
  http.post<R<SecretBinding>, any>(`${base}/bindings/`, { data });

/** 批量绑定：同一密钥 + 用途批量关联多个实例 */
export const batchCreateBindings = (data: BatchCreateBindingsPayload) =>
  http.post<R<BatchCreateBindingsResult>, any>(`${base}/bindings/batch/`, {
    data
  });

/** 换绑：更换绑定记录指向的密钥 */
export const updateBinding = (id: number, data: { secret_id: number }) =>
  http.request<R<SecretBinding>>("patch", `${base}/bindings/${id}/`, { data });

/** 解绑 */
export const deleteBinding = (id: number) =>
  http.request<R>("delete", `${base}/bindings/${id}/`);
