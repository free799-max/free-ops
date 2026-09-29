import { http } from "@/utils/http";

/** 后端统一响应 */
type R<T = any> = { code: number; message: string; data: T };

// ---------------- 类型定义 ----------------

export interface SysUser {
  id: number;
  username: string;
  nickname: string;
  email: string;
  is_active: boolean;
  is_superuser: boolean;
  /** 角色 id 数组 */
  roles: number[];
  role_names: string[];
  date_joined: string;
}

export interface SysRole {
  id: number;
  code: string;
  name: string;
  description: string;
  is_builtin: boolean;
  /** 允许的路由 name 列表，["*"] 表示全部 */
  menu_codes: string[];
  created_at: string;
}

// ---------------- 用户 ----------------

export const getUsers = (params?: {
  page?: number;
  page_size?: number;
  search?: string;
  is_active?: boolean | string;
}) =>
  http.get<R<{ total: number; list: SysUser[] }>, any>(`/api/users/`, {
    params
  });

export const createUser = (data: {
  username: string;
  nickname?: string;
  email?: string;
  password?: string;
  roles?: number[];
  is_active?: boolean;
}) => http.post<R<SysUser>, any>(`/api/users/`, { data });

export const updateUser = (
  id: number,
  data: Partial<{
    username: string;
    nickname: string;
    email: string;
    password: string;
    roles: number[];
    is_active: boolean;
  }>
) => http.request<R<SysUser>>("patch", `/api/users/${id}/`, { data });

export const deleteUser = (id: number) =>
  http.request<R>("delete", `/api/users/${id}/`);

// ---------------- 角色 ----------------

export const getRoles = (params?: { page?: number; page_size?: number }) =>
  http.get<R<{ total: number; list: SysRole[] }>, any>(`/api/roles/`, {
    params
  });

export const createRole = (data: {
  code: string;
  name: string;
  description?: string;
}) => http.post<R<SysRole>, any>(`/api/roles/`, { data });

export const updateRole = (
  id: number,
  data: Partial<{
    code: string;
    name: string;
    description: string;
    menu_codes: string[];
  }>
) => http.request<R<SysRole>>("patch", `/api/roles/${id}/`, { data });

export const deleteRole = (id: number) =>
  http.request<R>("delete", `/api/roles/${id}/`);
