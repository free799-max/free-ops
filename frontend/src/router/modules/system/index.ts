import User from "~icons/ri/user-3-line";
import ShieldUser from "~icons/ri/shield-user-line";
import Notification from "~icons/ri/notification-3-line";
import Team from "~icons/ri/team-line";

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
    flatMenu: true,
    module: "system",
    roles: ["admin"]
  },
  children: [
    {
      path: "/system/users",
      name: "SystemUsers",
      component: () => import("@/views/system/users/index.vue"),
      meta: {
        icon: User,
        title: "用户管理",
        menuGroup: "系统管理",
        roles: ["admin"]
      }
    },
    {
      path: "/system/roles",
      name: "SystemRoles",
      component: () => import("@/views/system/roles/index.vue"),
      meta: {
        icon: ShieldUser,
        title: "角色管理",
        menuGroup: "系统管理",
        roles: ["admin"]
      }
    },
    {
      path: "/system/notify/index",
      name: "SystemNotify",
      component: () => import("@/views/system/notify/index.vue"),
      meta: {
        icon: Notification,
        title: "通知管理",
        menuGroup: "系统管理",
        roles: ["admin"]
      }
    },
    {
      path: "/system/projects",
      name: "SystemProjects",
      component: () => import("@/views/system/projects/index.vue"),
      meta: {
        icon: Team,
        title: "项目成员",
        menuGroup: "系统管理",
        roles: ["admin"]
      }
    }
  ]
} satisfies RouteConfigsTable;
