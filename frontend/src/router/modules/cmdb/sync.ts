import Database from "~icons/ri/database-2-line";
import Radar from "~icons/ri/radar-line";
import Diff from "~icons/ri/git-pull-request-line";
import History from "~icons/ri/history-line";

const entries = [
  ["sources", "CmdbSyncSources", "数据源管理", Database],
  ["discovery", "CmdbDiscovery", "资产发现", Radar],
  ["review", "CmdbSyncReview", "差异处理", Diff],
  ["runs", "CmdbSyncRuns", "同步记录", History]
] as const;

export default {
  path: "/cmdb/sync",
  name: "CmdbSync",
  component: () => import("@/layout/index.vue"),
  redirect: "/cmdb/sync/sources",
  meta: {
    title: "资产同步",
    rank: 3,
    module: "cmdb",
    flatMenu: true,
    roles: ["admin"]
  },
  children: entries.map(([key, name, title, icon]) => ({
    path: "/cmdb/sync/" + key,
    name,
    component: () => import("@/views/cmdb/sync/index.vue"),
    meta: { icon, title, menuGroup: "资产同步", roles: ["admin"] }
  }))
} satisfies RouteConfigsTable;
