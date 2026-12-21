import Instance from "~icons/ri/instance-line";
import Links from "~icons/ri/links-line";
import NodeTree from "~icons/ri/node-tree";
import Rss from "~icons/ri/rss-line";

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
    module: "cmdb",
    flatMenu: true
  },
  children: [
    {
      path: "/cmdb/models",
      name: "CmdbModels",
      component: () => import("@/views/cmdb/models/index.vue"),
      meta: { icon: Instance, title: "模型配置", menuGroup: "模型管理" }
    },
    {
      path: "/cmdb/relations",
      name: "CmdbRelations",
      component: () => import("@/views/cmdb/relations/index.vue"),
      meta: { icon: Links, title: "关系定义", menuGroup: "模型管理" }
    },
    {
      path: "/cmdb/graph",
      name: "CmdbGraph",
      component: () => import("@/views/cmdb/graph/index.vue"),
      meta: { icon: NodeTree, title: "关系图谱", menuGroup: "模型管理" }
    },
    {
      path: "/cmdb/subscriptions",
      name: "CmdbSubscriptions",
      component: () => import("@/views/cmdb/subscriptions/index.vue"),
      meta: { icon: Rss, title: "模型订阅", menuGroup: "模型管理" }
    }
  ]
} satisfies RouteConfigsTable;
