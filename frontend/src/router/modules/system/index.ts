const Layout = () => import("@/layout/index.vue");

export default {
  path: "/system",
  name: "System",
  component: Layout,
  redirect: "/system/users",
  meta: {
    icon: "ri:settings-3-line",
    title: "系统管理",
    rank: 15,
    module: "system",
    roles: ["admin"]
  },
  children: [
    {
      path: "/system/users",
      name: "SystemUsers",
      component: () => import("@/views/system/users/index.vue"),
      meta: { title: "用户管理", roles: ["admin"] }
    },
    {
      path: "/system/roles",
      name: "SystemRoles",
      component: () => import("@/views/system/roles/index.vue"),
      meta: { title: "角色管理", roles: ["admin"] }
    },
    {
      path: "/system/notify/index",
      name: "SystemNotify",
      component: () => import("@/views/system/notify/index.vue"),
      meta: { title: "通知管理", roles: ["admin"] }
    },
    {
      path: "/system/projects",
      name: "SystemProjects",
      component: () => import("@/views/system/projects/index.vue"),
      meta: { title: "项目成员", roles: ["admin"] }
    }
  ]
} satisfies RouteConfigsTable;
