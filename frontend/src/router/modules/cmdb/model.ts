const Layout = () => import("@/layout/index.vue");

export default {
  path: "/cmdb",
  name: "Cmdb",
  component: Layout,
  redirect: "/cmdb/models",
  meta: {
    icon: "ri:database-2-line",
    title: "模型管理",
    rank: 2,
    module: "cmdb"
  },
  children: [
    {
      path: "/cmdb/models",
      name: "CmdbModels",
      component: () => import("@/views/cmdb/models/index.vue"),
      meta: { title: "模型配置" }
    },
    {
      path: "/cmdb/relations",
      name: "CmdbRelations",
      component: () => import("@/views/cmdb/relations/index.vue"),
      meta: { title: "关系定义" }
    },
    {
      path: "/cmdb/graph",
      name: "CmdbGraph",
      component: () => import("@/views/cmdb/graph/index.vue"),
      meta: { title: "关系图谱" }
    },
    {
      path: "/cmdb/subscriptions",
      name: "CmdbSubscriptions",
      component: () => import("@/views/cmdb/subscriptions/index.vue"),
      meta: { title: "模型订阅" }
    }
  ]
} satisfies RouteConfigsTable;
