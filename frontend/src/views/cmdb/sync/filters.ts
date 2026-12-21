import type { Plan, RunQuery, Source } from "@/api/cmdbSync";

export type SyncFilters = RunQuery & {
  category?: string | null;
  provider?: string | null;
  kind?: string | null;
};

export const categories = [
  { value: "public", label: "公有云" },
  { value: "private", label: "私有云" },
  { value: "physical", label: "物理机" }
];

export function categoryOf(provider: string) {
  if (provider === "openstack") return "private";
  if (provider === "inventory" || provider === "netbox") return "physical";
  return "public";
}

function matches(
  keyword: string | undefined,
  ...values: (string | undefined)[]
) {
  return (
    !keyword ||
    values.some(v => v?.toLowerCase().includes(keyword.toLowerCase()))
  );
}

export function filterPlans(plans: Plan[], f: SyncFilters) {
  return plans.filter(
    p =>
      matches(f.keyword, p.name, p.source_name) &&
      (!f.source || f.source === p.source) &&
      (!f.kind || p.kinds.includes(f.kind)) &&
      (!f.trigger || f.trigger === (p.cron ? "cron" : "manual")) &&
      (!f.status || f.status === (p.enabled ? "enabled" : "disabled"))
  );
}

export function filterSources(
  providers: Record<string, string>,
  sources: Source[],
  f: SyncFilters
) {
  return sources.filter(
    s =>
      (!f.provider || s.provider === f.provider) &&
      (!f.category || categoryOf(s.provider) === f.category) &&
      (!f.status || f.status === (s.enabled ? "enabled" : "disabled")) &&
      matches(
        f.keyword,
        s.provider,
        providers[s.provider],
        s.name,
        s.account,
        s.region,
        s.secret_name,
        ...s.networks
      )
  );
}
