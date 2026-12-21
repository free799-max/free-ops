import Link from "~icons/ri/link";
import Key from "~icons/ri/key-line";
import FileSettings from "~icons/ri/file-settings-line";
import History from "~icons/ri/history-line";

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
    flatMenu: true,
    module: "system",
    roles: ["admin"]
  },
  children: [
    {
      path: "/secret/bindings",
      name: "SecretBindings",
      component: () => import("@/views/secret/bindings/index.vue"),
      meta: {
        icon: Link,
        title: "资源关联",
        menuGroup: "凭证管理",
        roles: ["admin"]
      }
    },
    {
      path: "/secret/list",
      name: "SecretList",
      component: () => import("@/views/secret/list/index.vue"),
      meta: {
        icon: Key,
        title: "凭证列表",
        menuGroup: "凭证管理",
        roles: ["admin"]
      }
    },
    {
      path: "/secret/templates",
      name: "SecretTemplates",
      component: () => import("@/views/secret/templates/index.vue"),
      meta: {
        icon: FileSettings,
        title: "凭证模板",
        menuGroup: "凭证管理",
        roles: ["admin"]
      }
    },
    {
      path: "/secret/logs",
      name: "SecretLogs",
      component: () => import("@/views/secret/logs/index.vue"),
      meta: {
        icon: History,
        title: "访问日志",
        menuGroup: "凭证管理",
        roles: ["admin"]
      }
    }
  ]
} satisfies RouteConfigsTable;
