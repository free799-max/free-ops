import ShieldKeyhole from "~icons/ri/shield-keyhole-line";
import FileSearch from "~icons/ri/file-search-line";

const Layout = () => import("@/layout/index.vue");

export default {
  path: "/cmdb-manage",
  name: "CmdbManage",
  component: Layout,
  redirect: "/cmdb/permissions",
  meta: {
    icon: "ri:server-line",
    title: "CMDB管理",
    rank: 4,
    module: "cmdb",
    flatMenu: true
  },
  children: [
    {
      path: "/cmdb/permissions",
      name: "CmdbPermissions",
      component: () => import("@/views/cmdb/permissions/index.vue"),
      meta: { icon: ShieldKeyhole, title: "权限管理", menuGroup: "CMDB管理" }
    },
    {
      path: "/cmdb/audit",
      name: "CmdbAudit",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { icon: FileSearch, title: "操作审计", menuGroup: "CMDB管理" }
    }
  ]
} satisfies RouteConfigsTable;
