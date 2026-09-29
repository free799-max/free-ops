const Layout = () => import("@/layout/index.vue");

export default {
  path: "/cmdb-manage",
  name: "CmdbManage",
  component: Layout,
  redirect: "/cmdb/permissions",
  meta: {
    icon: "ri:server-line",
    title: "CMDB管理",
    rank: 3,
    module: "cmdb"
  },
  children: [
    {
      path: "/cmdb/permissions",
      name: "CmdbPermissions",
      component: () => import("@/views/cmdb/permissions/index.vue"),
      meta: { title: "权限管理" }
    },
    {
      path: "/cmdb/audit",
      name: "CmdbAudit",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "操作审计" }
    }
  ]
} satisfies RouteConfigsTable;
