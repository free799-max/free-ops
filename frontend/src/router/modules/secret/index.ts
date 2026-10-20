const Layout = () => import("@/layout/index.vue");

export default {
  path: "/secret",
  name: "Secret",
  component: Layout,
  redirect: "/secret/bindings",
  meta: {
    icon: "ri:key-2-line",
    title: "凭证管理",
    rank: 16,
    // 仍归属「系统」应用模块，但作为独立根路由与「系统管理」在侧边栏平级
    module: "system",
    roles: ["admin"]
  },
  children: [
    {
      path: "/secret/bindings",
      name: "SecretBindings",
      component: () => import("@/views/secret/bindings/index.vue"),
      meta: { title: "资源关联", roles: ["admin"] }
    },
    {
      path: "/secret/list",
      name: "SecretList",
      component: () => import("@/views/secret/list/index.vue"),
      meta: { title: "凭证列表", roles: ["admin"] }
    },
    {
      path: "/secret/templates",
      name: "SecretTemplates",
      component: () => import("@/views/secret/templates/index.vue"),
      meta: { title: "凭证模板", roles: ["admin"] }
    },
    {
      path: "/secret/logs",
      name: "SecretLogs",
      component: () => import("@/views/secret/logs/index.vue"),
      meta: { title: "访问日志", roles: ["admin"] }
    }
  ]
} satisfies RouteConfigsTable;
