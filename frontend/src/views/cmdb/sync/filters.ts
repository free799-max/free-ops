import type { RunQuery, Source } from "@/api/cmdbSync";

export type SyncFilters = RunQuery & {
  provider?: string | null;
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

export function filterSources(
  providers: Record<string, string>,
  sources: Source[],
  f: SyncFilters
) {
  return sources.filter(
    s =>
      (!f.provider || s.provider === f.provider) &&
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
