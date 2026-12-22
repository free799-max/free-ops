import { http } from "@/utils/http";
import dayjs from "dayjs";

export type PlatformMapping = Record<string, Record<string, string>>;
export type Catalog = {
  platform_mappings: Record<string, PlatformMapping>;
  platform_targets: Record<string, Record<string, string>>;
  model_ids: Record<string, number>;
  model_groups: { id: number | null; name: string; models: string[] }[];
  target_types: Record<string, Record<string, string>>;
  protected_fields: string[];
  kind_names: Record<string, string>;
  secrets: { id: number; name: string; secret_type: string }[];
  providers: Record<string, string>;
  keys: Record<string, string>;
  fields: Record<string, string[]>;
  provider_fields: Record<string, Record<string, string[]>>;
  field_labels: Record<string, string>;
  missing_fields: Record<string, Record<string, string>>;
  targets: Record<string, Record<string, string>>;
};
export type Source = {
  id: number;
  name: string;
  provider: string;
  account: string;
  region: string;
  endpoint: string;
  secret: number | null;
  secret_name?: string;
  networks: string[];
  excluded: string[];
  enabled: boolean;
  kinds: string[];
  cron?: string;
  auto_update?: boolean;
  task_template?: number | null;
  template_name?: string;
  template_enabled?: boolean;
  project_name?: string;
};
export type Run = {
  task_run: number | null;
  target_models: Record<string, string>;
  id: number;
  source: number;
  source_name: string;
  provider?: string;
  operator_name: string;
  reviewer: string;
  created_at: string;
  finished_at: string;
  trigger: string;
  status: string;
  error: string;
  summary: {
    total?: number;
    applied?: number;
    create?: number;
    update?: number;
    link?: number;
    conflict?: number;
    unchanged?: number;
    suspected?: string[];
  };
};
export type Diff = {
  id: number;
  action: string;
  kind: string;
  region: string;
  external_id: string;
  instance: number | null;
  attrs: Record<string, unknown>;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  applied: boolean;
  reason: string;
};
type Page<T> = { total: number; list: T[] };
export type RunQuery = {
  keyword?: string;
  source?: number | null;
  status?: string | null;
  trigger?: string | null;
  kind?: string | null;
  range?: [number, number] | null;
};
export type Discovery = {
  id: number;
  run: number;
  source: number;
  source_name: string;
  provider: string;
  kind: string;
  region: string;
  external_id: string;
  attrs: Record<string, unknown>;
  after: Record<string, unknown>;
  reason: string;
  target_model: string;
  collected_at: string | null;
};
async function call<T>(
  path: string,
  method: "get" | "post" | "patch" | "delete" = "get",
  data?: unknown
) {
  const result = await http.request<{ data: T }>(
    method,
    "/api/cmdb/sync/" + path,
    { data, timeout: 120000 }
  );
  return result.data;
}
export const syncApi = {
  catalog: () => call<Catalog>("sources/catalog/"),
  completeFields: (provider: string, kind: string, codes: string[]) =>
    call<Record<string, string>>("sources/complete-fields/", "post", {
      provider,
      kind,
      codes
    }),
  saveMapping: (
    provider: string,
    mapping: PlatformMapping,
    target_models: Record<string, string>
  ) =>
    call("sources/platform-mapping/", "post", {
      provider,
      mapping,
      target_models
    }),
  sources: () => call<Source[]>("sources/"),
  save: (item: Source) =>
    call<Source>(
      "sources/" + (item.id ? item.id + "/" : ""),
      item.id ? "patch" : "post",
      item
    ),
  setEnabled: (id: number, enabled: boolean) =>
    call<Source>("sources/" + id + "/", "patch", { enabled }),
  remove: (id: number) => call("sources/" + id + "/", "delete"),
  test: (source: number) =>
    call<{ visible: boolean; account: string; region: string }>(
      "sources/" + source + "/test/",
      "post"
    ),
  runs: (page: number, filters: RunQuery, pageSize = 20) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize)
    });
    for (const key of ["keyword", "source", "trigger", "status"] as const) {
      if (filters[key]) params.set(key, String(filters[key]));
    }
    if (filters.range) {
      const [start, end] = filters.range;
      params.set("start", dayjs(start).startOf("day").toISOString());
      params.set("end", dayjs(end).startOf("day").add(1, "day").toISOString());
    }
    return call<Page<Run>>("runs/?" + params);
  },
  discoveries: (page: number, filters: RunQuery, pageSize = 20) => {
    const params = new URLSearchParams({
      page: String(page),
      page_size: String(pageSize)
    });
    for (const key of ["keyword", "kind", "source"] as const) {
      const value = filters[key];
      if (value) params.set(key, String(value));
    }
    return call<Page<Discovery>>("discoveries/?" + params);
  },
  importDiscoveries: (ids?: number[]) =>
    call<{ imported: number; failed: { run: number; error: string }[] }>(
      "discoveries/import/",
      "post",
      ids?.length ? { ids } : {}
    ),
  run: (id: number) => call<Run>("runs/" + id + "/"),
  diffs: (id: number, page: number, filter: string) =>
    call<Page<Diff>>(
      "runs/" + id + "/diffs/?page=" + page + "&action=" + filter
    ),
  cancel: (id: number) => call("runs/" + id + "/cancel/", "post")
};
export const kinds: Record<string, string> = {
  cloud_vm: "云主机",
  vpc: "VPC / 网络",
  subnet: "子网",
  security_group: "安全组",
  physical_machine: "物理机"
};
export const actions: Record<string, string> = {
  create: "新增",
  link: "关联已有资产",
  update: "更新",
  unchanged: "无变化",
  conflict: "待核实"
};
export const statuses: Record<string, string> = {
  queued: "排队中",
  running: "采集中",
  ready: "待复核",
  failed: "失败",
  cancelled: "已取消",
  applied: "已处理"
};
