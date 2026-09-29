const Layout = () => import("@/layout/index.vue");

export default {
  path: "/container",
  name: "Container",
  component: Layout,
  redirect: "/container/clusters",
  meta: {
    icon: "ri:ship-line",
    title: "容器",
    rank: 12,
    module: "container"
  },
  children: [
    {
      path: "/container/clusters",
      name: "ContainerClusters",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "集群管理" }
    },
    {
      path: "/container/apps",
      name: "ContainerApps",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "应用管理" }
    }
  ]
} satisfies RouteConfigsTable;
