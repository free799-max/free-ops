import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };
type Paged<T> = { total: number; list: T[] };

const base = "/api/workflow";

export interface WorkflowCategory {
  id: number;
  code: string;
  name: string;
  sort: number;
  enabled: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface FormField {
  key: string;
  type: string;
  label: string;
  required?: boolean;
  options?: Array<{ label: string; value: any }> | any[];
  default?: any;
  placeholder?: string;
  validation?: Record<string, any>;
  permission?: "edit" | "read" | "hidden";
  [key: string]: any;
}

export interface FormSchema {
  fields: FormField[];
  [key: string]: any;
}

export interface FormDefinition {
  id: number;
  name: string;
  code?: string | null;
  description?: string;
  schema: FormSchema;
  settings?: Record<string, any>;
  version: number;
  is_active: boolean;
  field_count?: number;
  created_at?: string;
  updated_at?: string;
}

export interface WorkflowDefinition {
  id: number;
  key: string;
  name: string;
  category?: number | null;
  category_name?: string;
  description?: string;
  icon?: string;
  version: number;
  status: "draft" | "published" | "disabled" | "archived";
  form?: number | null;
  form_name?: string;
  form_schema_snapshot?: FormSchema;
  flow_model: { nodes: any[]; [key: string]: any };
  settings?: Record<string, any>;
  allow_cancel: boolean;
  allow_withdraw: boolean;
  published_at?: string | null;
  created_by?: number | null;
  created_by_name?: string;
  created_at?: string;
  updated_at?: string;
}

export interface UserGroup {
  id: number;
  name: string;
  code: string;
  description?: string;
  enabled: boolean;
  members?: Array<{
    user_id: number;
    username?: string;
    nickname?: string;
    label?: string;
    is_leader: boolean;
  }>;
  created_at?: string;
  updated_at?: string;
}

export interface ProcessInstance {
  id: number;
  definition: number;
  definition_name?: string;
  definition_key: string;
  definition_version: number;
  business_type: string;
  business_id: number | null;
  business_key: string;
  title: string;
  summary?: string;
  status: "running" | "approved" | "rejected" | "canceled" | "terminated";
  result?: string;
  start_user?: number | null;
  start_user_name?: string;
  started_at?: string;
  ended_at?: string | null;
  created_at?: string;
  updated_at?: string;
  form_data?: Record<string, any>;
  form_schema?: FormSchema;
  flow_model?: { nodes: any[] };
  logs?: OperationLog[];
  tasks?: TaskAssigneeTask[];
  active_nodes?: Array<{
    node_id: string;
    node_name: string;
    node_type: string;
    status: string;
  }>;
}

export interface TaskAssigneeTask {
  id: number;
  node_id: string;
  node_name: string;
  approval_mode: string;
  status: string;
  result?: string;
  due_at?: string | null;
  created_at?: string;
  completed_at?: string | null;
  assignees?: TaskAssignee[];
}

export interface TaskAssignee {
  id: number;
  user: number;
  username?: string;
  nickname?: string;
  label?: string;
  order: number;
  status: string;
  kind: string;
  action?: string;
  comment?: string;
  acted_at?: string | null;
  delegated_to?: number | null;
  delegated_to_name?: string;
  source?: number | null;
  created_at?: string;
}

export interface WorkflowTask {
  id: number;
  instance: number;
  instance_title?: string;
  instance_status?: string;
  definition_key?: string;
  business_type?: string;
  business_id?: number | null;
  business_key?: string;
  start_user_name?: string;
  started_at?: string;
  node_id: string;
  node_name: string;
  approval_mode: string;
  status: string;
  result?: string;
  candidate_strategy?: string;
  form_permissions?: Record<string, string>;
  due_at?: string | null;
  remind_at?: string | null;
  timeout_action?: string;
  created_at?: string;
  completed_at?: string | null;
  assignees?: TaskAssignee[];
  my_assignee_status?: string;
  my_assignee_id?: number | null;
}

export interface WorkflowTaskDetail extends Omit<WorkflowTask, "instance"> {
  instance: ProcessInstance;
  form_context: {
    schema: FormSchema;
    permissions: Record<string, string>;
    form_data: Record<string, any>;
  };
  my_assignees?: Array<{
    id: number;
    status: string;
    kind: string;
    order: number;
  }>;
}

export interface OperationLog {
  id: number;
  instance: number;
  task?: number | null;
  node_id?: string;
  node_name?: string;
  operator?: number | null;
  operator_name?: string;
  action: string;
  comment?: string;
  detail?: Record<string, any>;
  created_at?: string;
}

export interface WorkflowCc {
  id: number;
  instance: number;
  instance_title?: string;
  business_type?: string;
  business_id?: number | null;
  business_key?: string;
  node_id: string;
  node_name?: string;
  user: number;
  read_at?: string | null;
  created_at?: string;
  start_user_name?: string;
}

export interface CandidateStrategyMeta {
  code: string;
  label: string;
  description: string;
  requires_param: boolean;
}

export interface UserOption {
  id: number;
  username: string;
  nickname: string;
  label: string;
}

export interface RoleOption {
  id: number;
  code: string;
  name: string;
}

export interface GroupOption {
  id: number;
  code: string;
  name: string;
  members?: Array<{ user_id: number; label: string; is_leader: boolean }>;
}

export interface IdLabelOption {
  id: number;
  label: string;
  model_code?: string;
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

export const workflowCategories = crud<WorkflowCategory>("categories");
export const workflowForms = crud<FormDefinition>("forms");
export const workflowDefinitions = crud<WorkflowDefinition>("definitions");
export const workflowUserGroups = crud<UserGroup>("user-groups");

export const publishWorkflow = (id: number) =>
  http.post<R<WorkflowDefinition>, any>(`${base}/definitions/${id}/publish/`);

export const disableWorkflow = (id: number) =>
  http.post<R<WorkflowDefinition>, any>(`${base}/definitions/${id}/disable/`);

export const cloneWorkflow = (id: number) =>
  http.post<R<WorkflowDefinition>, any>(`${base}/definitions/${id}/clone/`);

export const previewWorkflowCandidates = (
  id: number,
  data: {
    node_id: string;
    form_data?: Record<string, any>;
    project_id?: number | null;
    assignee_selections?: Record<string, any>;
    start_user_id?: number | null;
  }
) =>
  http.post<R<{ node_id: string; node_name: string; users: UserOption[]; auto_mode?: string }>, any>(
    `${base}/definitions/${id}/candidate_preview/`,
    { data }
  );

export const workflowInstances = {
  list: (params?: ListQuery) =>
    http.get<R<Paged<ProcessInstance>>, any>(`${base}/instances/`, { params }),
  get: (id: number) =>
    http.get<R<ProcessInstance>, any>(`${base}/instances/${id}/`),
  start: (data: Record<string, any>) =>
    http.post<R<ProcessInstance>, any>(`${base}/instances/start/`, { data }),
  cancel: (id: number, reason = "") =>
    http.post<R<ProcessInstance>, any>(`${base}/instances/${id}/cancel/`, {
      data: { reason }
    }),
  terminate: (id: number, reason = "") =>
    http.post<R<ProcessInstance>, any>(`${base}/instances/${id}/terminate/`, {
      data: { reason }
    })
};

export const workflowTasks = {
  list: (params?: ListQuery) =>
    http.get<R<Paged<WorkflowTask>>, any>(`${base}/tasks/`, { params }),
  get: (id: number) =>
    http.get<R<WorkflowTaskDetail>, any>(`${base}/tasks/${id}/`),
  approve: (
    id: number,
    data: {
      comment?: string;
      form_data?: Record<string, any> | null;
      node_assignees?: Record<string, number[]> | null;
    }
  ) => http.post<R<WorkflowTask>, any>(`${base}/tasks/${id}/approve/`, { data }),
  reject: (id: number, data: { comment?: string; form_data?: Record<string, any> | null }) =>
    http.post<R<WorkflowTask>, any>(`${base}/tasks/${id}/reject/`, { data }),
  returnTo: (id: number, data: { comment?: string; target_node_id?: string | null }) =>
    http.post<R<WorkflowTask>, any>(`${base}/tasks/${id}/return/`, { data }),
  transfer: (id: number, data: { target_user_id: number; comment?: string }) =>
    http.post<R<WorkflowTask>, any>(`${base}/tasks/${id}/transfer/`, { data }),
  delegate: (id: number, data: { target_user_id: number; comment?: string }) =>
    http.post<R<WorkflowTask>, any>(`${base}/tasks/${id}/delegate/`, { data }),
  addSign: (
    id: number,
    data: { user_ids: number[]; placement?: "before" | "after"; comment?: string }
  ) => http.post<R<WorkflowTask>, any>(`${base}/tasks/${id}/add_sign/`, { data }),
  removeSign: (id: number, data: { assignee_id: number; comment?: string }) =>
    http.post<R<WorkflowTask>, any>(`${base}/tasks/${id}/remove_sign/`, { data }),
  withdraw: (id: number, data: { comment?: string }) =>
    http.post<R<WorkflowTask>, any>(`${base}/tasks/${id}/withdraw/`, { data })
};

export const workflowCcs = {
  list: (params?: ListQuery) =>
    http.get<R<Paged<WorkflowCc>>, any>(`${base}/ccs/`, { params }),
  read: (id: number) =>
    http.post<R<WorkflowCc>, any>(`${base}/ccs/${id}/read/`)
};

export const getOptionUsers = (params?: { search?: string; ids?: string; limit?: number }) =>
  http.get<R<UserOption[]>, any>(`${base}/options/users/`, { params });

export const getOptionRoles = () =>
  http.get<R<RoleOption[]>, any>(`${base}/options/roles/`);

export const getOptionGroups = () =>
  http.get<R<GroupOption[]>, any>(`${base}/options/groups/`);

export const getOptionProjects = (search?: string) =>
  http.get<R<IdLabelOption[]>, any>(`${base}/options/projects/`, {
    params: { search }
  });

export const getOptionAssets = (modelCode: string, search?: string) =>
  http.get<R<IdLabelOption[]>, any>(`${base}/options/assets/`, {
    params: { model_code: modelCode, search }
  });

export const getCandidateStrategies = () =>
  http.get<R<CandidateStrategyMeta[]>, any>(`${base}/candidate-strategies/`);
