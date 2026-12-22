import { http } from "@/utils/http";
import type { InstanceRow } from "./cmdb";

type Result<T> = { data: T };
export type TreeStatus = "draft" | "published" | "disabled";
export interface TreeStep {
  binding: number;
  reverse: boolean;
}
export interface TreeConfig {
  id?: number;
  version?: number;
  root: number | null;
  name: string;
  order: number;
  status: TreeStatus;
  steps: TreeStep[];
  error?: string;
}
export interface TreeMenu {
  id: number;
  name: string;
  version: number;
  models: number[];
  parents: Record<number, number>;
}
export interface TreeNode {
  model: number;
  id: number;
  name: string;
  expandable: boolean;
}
export interface TreePreview {
  linked: number;
  unlinked: number;
  samples: string[][];
}
export interface ResourceCount {
  model: number;
  count: number;
}
export interface TreeMatch {
  path: string;
  labels: string[];
}
interface TreeRows {
  totals: ResourceCount[];
  model_id: number;
  fields: number[];
  missing: string;
  total: number;
  list: InstanceRow[];
}
const base = "/api/cmdb/service-trees/";
export const visibleTrees = () =>
  http.request<Result<{ trees: TreeMenu[]; can_manage: boolean }>>(
    "get",
    base + "visible/"
  );
export const listTrees = () => http.request<Result<TreeConfig[]>>("get", base);
export const saveTree = (data: TreeConfig) =>
  http.request<Result<TreeConfig>>(
    data.id ? "put" : "post",
    data.id ? base + data.id + "/" : base,
    { data }
  );
export const deleteTree = (tree: TreeConfig) =>
  http.request("delete", base + tree.id + "/", {
    params: { version: tree.version }
  });
export const previewTree = (data: TreeConfig) =>
  http.request<Result<TreePreview>>("post", base + "preview/", { data });
export const treeNodes = (tree: TreeMenu, path: string, page: number) =>
  http.request<Result<{ total: number; list: TreeNode[] }>>(
    "get",
    base + tree.id + "/nodes/",
    { params: { version: tree.version, path, page } }
  );
export const treeRows = (tree: TreeMenu, path: string, params: object) =>
  http.request<Result<TreeRows>>("get", base + tree.id + "/rows/", {
    params: { version: tree.version, path, ...params }
  });
export const searchTree = (tree: TreeMenu, keyword: string) =>
  http.request<Result<TreeMatch[]>>("get", base + tree.id + "/search/", {
    params: { version: tree.version, keyword }
  });
