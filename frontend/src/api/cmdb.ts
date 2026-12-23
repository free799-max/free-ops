import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };

// ---------------- 类型定义 ----------------

export interface ModelField {
  id: number;
  model: number;
  group: number | null;
  code: string;
  name: string;
  field_type:
    | "char"
    | "text"
    | "int"
    | "float"
    | "bool"
    | "date"
    | "datetime"
    | "time"
    | "json"
    | "password"
    | "url"
    | "enum"
    | "enum_multi"
    | "ref";
  required: boolean;
  unique_in_model: boolean;
  default: any;
  options: Array<{ label: string; value: string }> | null;
  ref_model: number | null;
  ref_model_code: string | null;
  order: number;
  is_active: boolean;
}

/** 公共字段库模板：与模型无关，新增字段时可选取并复制为模型字段 */
export interface FieldTemplate {
  id: number;
  code: string;
  name: string;
  field_type: ModelField["field_type"];
  required: boolean;
  unique_in_model: boolean;
  default: any;
  options: Array<{ label: string; value: string }> | null;
  ref_model: number | null;
  ref_model_code: string | null;
  description: string;
  order: number;
  created_at: string;
}

export interface ModelGroup {
  id: number;
  code: string;
  name: string;
  order: number;
}

export interface ModelFieldGroup {
  id: number;
  model: number;
  name: string;
  order: number;
}

export interface AssetModel {
  id: number;
  code: string;
  name: string;
  icon: string;
  group: number | null;
  group_name: string | null;
  description: string;
  /** 展示字段：实例对外展示名取该字段的值，未设置时回退为唯一字段 */
  display_field: number | null;
  display_field_code: string | null;
  /** 资产数据列表默认展示的字段编码（有序），为空时展示全部启用字段；
   * 用户在资产数据页的列设置只保存在浏览器，优先级高于此默认值 */
  default_fields: string[];
  order: number;
  instance_count: number;
  subscribed: boolean;
  self_subscribed: boolean;
  /** 是否具备查看资格（可在订阅页订阅）；超管恒为 true */
  view_grant: boolean;
  /** 可见来源：本人订阅 / 角色订阅 / 超管豁免，未订阅为 null */
  subscribe_source: "self" | "role" | "super" | null;
  fields: ModelField[];
  field_groups: ModelFieldGroup[];
}

/** 通用关系类型：纯类型字典，不绑定模型；模型间可用关系见 ModelRelationBinding */
export interface ModelRelation {
  id: number;
  code: string;
  name: string;
  /** 反向名称：从目标视角看的关系名，空则回退为 name */
  inverse_name: string;
  /** 对称关系（如「连接」）：无方向语义 */
  is_symmetric: boolean;
  /** 关系图中该类型边的颜色 */
  color: string;
  description: string;
}

/** 关联基数约束（相对 源 -> 目标） */
export type RelationCardinality =
  | "one_to_one"
  | "one_to_many"
  | "many_to_one"
  | "many_to_many";

export const CARDINALITY_LABELS: Record<RelationCardinality, string> = {
  one_to_one: "一对一",
  one_to_many: "一对多",
  many_to_one: "多对一",
  many_to_many: "多对多"
};

/** 基数简写，用于图谱等紧凑场景 */
export const CARDINALITY_SHORT: Record<RelationCardinality, string> = {
  one_to_one: "1:1",
  one_to_many: "1:N",
  many_to_one: "N:1",
  many_to_many: "M:N"
};

/** 模型关联：关系类型在具体 源模型 -> 目标模型 之间的绑定 */
export interface ModelRelationBinding {
  id: number;
  relation: number;
  relation_code: string;
  relation_name: string;
  relation_inverse_name: string;
  relation_is_symmetric: boolean;
  color: string;
  cardinality: RelationCardinality;
  source_model: number;
  source_model_code: string;
  source_model_name: string;
  target_model: number;
  target_model_code: string;
  target_model_name: string;
}

export interface InstanceRow {
  id: number;
  model: string;
  display_name: string;
  created_at: string;
  updated_at: string;
  /** ref 字段的展示名映射：{ 字段code: 目标实例展示名 } */
  ref_display?: Record<string, string>;
  [key: string]: any;
}

/** 组合查询条件（对应后端 services/query.py 的 spec） */
export interface InstanceFilterCondition {
  field: string;
  op: string;
  value?: any;
  not?: boolean;
  /** 与上一个条件的连接关系，首个条件忽略；缺省用 spec.logic */
  logic?: "and" | "or";
}

export interface InstanceFilterSpec {
  logic: "and" | "or";
  conditions: InstanceFilterCondition[];
}

export interface InstanceRelation {
  id: number;
  relation: number;
  relation_code: string;
  relation_name: string;
  relation_inverse_name: string;
  relation_is_symmetric: boolean;
  color: string;
  source: number;
  source_display: string;
  target: number;
  target_display: string;
  source_model_icon: string | null;
  target_model_icon: string | null;
  source_model_name: string;
  target_model_name: string;
  source_model_code: string;
  target_model_code: string;
  created_at: string;
}

const base = "/api/cmdb";

// ---------------- 模型 ----------------

export const getModels = () =>
  http.get<R<AssetModel[]>, any>(`${base}/models/`);

export const createModel = (data: Partial<AssetModel>) =>
  http.post<R, any>(`${base}/models/`, { data });

export const updateModel = (id: number, data: Partial<AssetModel>) =>
  http.request<R>("patch", `${base}/models/${id}/`, { data });

export const deleteModel = (id: number, force = false) =>
  http.request<R>("delete", `${base}/models/${id}/`, {
    params: force ? { force: "true" } : {}
  });

/** 拖拽落点后批量更新模型的分组与组内排序 */
export const reorderModels = (data: {
  items: Array<{ id: number; group: number | null; order: number }>;
}) => http.post<R, any>(`${base}/models/reorder/`, { data });

// ---------------- 模型分组 ----------------

export const getModelGroups = () =>
  http.get<R<ModelGroup[]>, any>(`${base}/model-groups/`);

export const createModelGroup = (data: Partial<ModelGroup>) =>
  http.post<R, any>(`${base}/model-groups/`, { data });

export const updateModelGroup = (id: number, data: Partial<ModelGroup>) =>
  http.request<R>("patch", `${base}/model-groups/${id}/`, { data });

export const deleteModelGroup = (id: number) =>
  http.request<R>("delete", `${base}/model-groups/${id}/`);

/** 拖拽落点后批量更新模型分组的排序 */
export const reorderModelGroups = (data: {
  items: Array<{ id: number; order: number }>;
}) => http.post<R, any>(`${base}/model-groups/reorder/`, { data });

// ---------------- 字段分组 ----------------

export const createFieldGroup = (data: Partial<ModelFieldGroup>) =>
  http.post<R, any>(`${base}/field-groups/`, { data });

export const updateFieldGroup = (id: number, data: Partial<ModelFieldGroup>) =>
  http.request<R>("patch", `${base}/field-groups/${id}/`, { data });

export const deleteFieldGroup = (id: number) =>
  http.request<R>("delete", `${base}/field-groups/${id}/`);

/** 拖拽落点后批量更新分组的排序 */
export const reorderFieldGroups = (data: {
  model: number;
  items: Array<{ id: number; order: number }>;
}) => http.post<R, any>(`${base}/field-groups/reorder/`, { data });

// ---------------- 字段 ----------------

export const createField = (data: Partial<ModelField>) =>
  http.post<R, any>(`${base}/fields/`, { data });

export const updateField = (id: number, data: Partial<ModelField>) =>
  http.request<R>("patch", `${base}/fields/${id}/`, { data });

export const deleteField = (id: number) =>
  http.request<R>("delete", `${base}/fields/${id}/`);

/** 拖拽落点后批量更新字段的分组与排序 */
export const reorderFields = (data: {
  model: number;
  items: Array<{ id: number; group: number | null; order: number }>;
}) => http.post<R, any>(`${base}/fields/reorder/`, { data });

// ---------------- 公共字段库 ----------------

export const getFieldTemplates = () =>
  http.get<R<FieldTemplate[]>, any>(`${base}/field-templates/`);

export const createFieldTemplate = (data: Partial<FieldTemplate>) =>
  http.post<R, any>(`${base}/field-templates/`, { data });

export const updateFieldTemplate = (id: number, data: Partial<FieldTemplate>) =>
  http.request<R>("patch", `${base}/field-templates/${id}/`, { data });

export const deleteFieldTemplate = (id: number) =>
  http.request<R>("delete", `${base}/field-templates/${id}/`);

// ---------------- 关系定义 ----------------

export const getRelationDefs = (params?: object) =>
  http.get<R<ModelRelation[]>, any>(`${base}/relations/`, { params });

export const createRelationDef = (data: Partial<ModelRelation>) =>
  http.post<R, any>(`${base}/relations/`, { data });

export const updateRelationDef = (id: number, data: Partial<ModelRelation>) =>
  http.request<R>("patch", `${base}/relations/${id}/`, { data });

export const deleteRelationDef = (id: number) =>
  http.request<R>("delete", `${base}/relations/${id}/`);

// ---------------- 模型关联（关系类型绑定） ----------------

export const getRelationBindings = (params?: object) =>
  http.get<R<ModelRelationBinding[]>, any>(`${base}/relation-bindings/`, {
    params
  });

export const createRelationBinding = (data: {
  relation: number;
  source_model: number;
  target_model: number;
  cardinality?: RelationCardinality;
}) => http.post<R, any>(`${base}/relation-bindings/`, { data });

export const deleteRelationBinding = (id: number) =>
  http.request<R>("delete", `${base}/relation-bindings/${id}/`);

// ---------------- 实例 ----------------

export const getInstances = (
  model: string,
  params?: { page?: number; page_size?: number; search?: string } & Record<
    string,
    any
  >
) =>
  http.get<R<{ total: number; list: InstanceRow[] }>, any>(
    `${base}/instances/`,
    {
      params: { model, ...params }
    }
  );

export const getInstance = (id: number) =>
  http.get<R<InstanceRow>, any>(`${base}/instances/${id}/`);

export const createInstance = (data: Record<string, any>) =>
  http.post<R<InstanceRow>, any>(`${base}/instances/`, { data });

export const updateInstance = (id: number, data: Record<string, any>) =>
  http.request<R<InstanceRow>>("patch", `${base}/instances/${id}/`, { data });

export const deleteInstance = (id: number) =>
  http.request<R>("delete", `${base}/instances/${id}/`);

export interface InstanceChangeItem {
  field: string;
  field_name: string;
  old: any;
  new: any;
  old_display?: string | null;
  new_display?: string | null;
}

export interface InstanceChange {
  id: number;
  action: "create" | "update" | "delete" | "rollback";
  changes: InstanceChangeItem[];
  snapshot: Record<string, any>;
  operator: string | null;
  created_at: string;
}

export const getInstanceHistory = (
  id: number,
  params?: { page?: number; page_size?: number }
) =>
  http.get<R<{ total: number; list: InstanceChange[] }>, any>(
    `${base}/instances/${id}/history/`,
    { params }
  );

export const rollbackInstance = (id: number, changeId: number) =>
  http.post<R<InstanceRow>, any>(`${base}/instances/${id}/rollback/`, {
    data: { change_id: changeId }
  });

// ---------------- 实例关系 ----------------

export const getInstanceRelations = (id: number) =>
  http.get<R<InstanceRelation[]>, any>(`${base}/instances/${id}/relations/`);

export const addInstanceRelation = (
  id: number,
  data: { relation: string | number; target: number }
) =>
  http.post<R<InstanceRelation>, any>(`${base}/instances/${id}/relations/`, {
    data
  });

export const removeInstanceRelation = (id: number, relId: number) =>
  http.request<R>("delete", `${base}/instances/${id}/relations/${relId}/`);

// ---------------- 订阅 ----------------

export const getSubscriptions = (params?: object) =>
  http.get<R<any[]>, any>(`${base}/subscriptions/`, { params });

export const createSubscription = (data: {
  model: number;
  user?: number;
  role?: number;
}) => http.post<R, any>(`${base}/subscriptions/`, { data });

export const deleteSubscription = (id: number) =>
  http.request<R>("delete", `${base}/subscriptions/${id}/`);

/** 当前用户自助订阅模型 */
export const subscribeModel = (model: number) =>
  http.post<R, any>(`${base}/subscriptions/subscribe/`, { data: { model } });

/** 当前用户取消本人订阅 */
export const unsubscribeModel = (model: number) =>
  http.post<R, any>(`${base}/subscriptions/unsubscribe/`, { data: { model } });

// ---------------- 权限 ----------------

export const getModelPermissions = (params?: object) =>
  http.get<R<any[]>, any>(`${base}/model-permissions/`, { params });

export const saveModelPermission = (data: {
  id?: number;
  role: number;
  model: number;
  can_view: boolean;
  can_add: boolean;
  can_change: boolean;
  can_delete: boolean;
}) =>
  data.id
    ? http.request<R>("patch", `${base}/model-permissions/${data.id}/`, {
        data
      })
    : http.post<R, any>(`${base}/model-permissions/`, { data });

/** 批量保存某角色对多个模型的权限 */
export const saveModelPermissionsBulk = (data: {
  role: number;
  items: Array<{
    model: number;
    can_view: boolean;
    can_add: boolean;
    can_change: boolean;
    can_delete: boolean;
  }>;
}) => http.post<R<any[]>, any>(`${base}/model-permissions/bulk/`, { data });

export const getFieldPermissions = (params?: object) =>
  http.get<R<any[]>, any>(`${base}/field-permissions/`, { params });

export const saveFieldPermissionsBulk = (data: {
  role: number;
  model: number;
  fields: Array<{ field: number; can_read: boolean; can_write: boolean }>;
}) => http.post<R, any>(`${base}/field-permissions/bulk/`, { data });

// ---------------- 模型触发器 ----------------

export type ModelHookActionType = "http" | "task";
export type ModelHookEvent = "create" | "update" | "delete";
export type ModelHookSource = "manual" | "sync";

export type ModelHookConditionOp =
  | "eq"
  | "ne"
  | "gt"
  | "gte"
  | "lt"
  | "lte"
  | "contains"
  | "in"
  | "empty"
  | "not_empty";

export interface ModelHookCondition {
  field: string;
  op: ModelHookConditionOp;
  value?: any;
}

export interface HookTargetHost {
  resource: "vm" | "physical_machine" | "cloud_vm";
  value: string;
  label?: string;
}

export interface ModelHookActionConfig {
  method?: string;
  url?: string;
  headers?: Record<string, string>;
  body_type?: "json" | "raw";
  body?: string;
  expected_status?: number[];
  verify_ssl?: boolean;
  mode?: "apply" | "plan";
  inputs?: Record<string, any>;
  target_hosts?: HookTargetHost[];
}

export interface ModelHook {
  id: number;
  model: number;
  model_name: string | null;
  name: string;
  action_type: ModelHookActionType;
  events: ModelHookEvent[];
  sources: ModelHookSource[];
  watch_fields: string[];
  conditions: ModelHookCondition[];
  action_config: ModelHookActionConfig;
  template: number | null;
  template_name: string | null;
  project_name: string | null;
  timeout_seconds: number;
  is_active: boolean;
  order: number;
  created_at: string;
  updated_at: string;
}

export type HookExecutionStatus =
  | "queued"
  | "running"
  | "success"
  | "failed"
  | "canceled"
  | "timeout";

export interface HookExecution {
  id: number;
  hook: number | null;
  hook_name: string;
  model: number;
  instance_id: number;
  instance_label: string;
  event: ModelHookEvent;
  action_type: ModelHookActionType;
  source: string;
  status: HookExecutionStatus;
  request_data: Record<string, any>;
  response_status: number | null;
  response_body: string;
  error: string;
  duration_ms: number | null;
  operator: number | null;
  operator_name: string | null;
  task_run: number | null;
  task_run_status: string | null;
  retry_of: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export const getModelHooks = (params?: {
  model?: number | string;
  action_type?: string;
}) => http.get<R<ModelHook[]>, any>(`${base}/hooks/`, { params });

export const createModelHook = (data: Partial<ModelHook>) =>
  http.post<R<ModelHook>, any>(`${base}/hooks/`, { data });

export const updateModelHook = (id: number, data: Partial<ModelHook>) =>
  http.request<R<ModelHook>>("patch", `${base}/hooks/${id}/`, { data });

export const deleteModelHook = (id: number) =>
  http.request<R>("delete", `${base}/hooks/${id}/`);

export const testModelHook = (
  id: number,
  data?: { instance_id?: number | null; event?: ModelHookEvent }
) =>
  http.post<R<HookExecution>, any>(`${base}/hooks/${id}/test/`, {
    data: data || {}
  });

export const getHookExecutions = (params: {
  instance_id?: number;
  model?: number | string;
  hook?: number;
  status?: string;
  event?: string;
  page?: number;
  page_size?: number;
}) =>
  http.get<R<{ total: number; list: HookExecution[] }>, any>(
    `${base}/hook-executions/`,
    { params }
  );

export const retryHookExecution = (id: number) =>
  http.post<R<HookExecution>, any>(`${base}/hook-executions/${id}/retry/`);
