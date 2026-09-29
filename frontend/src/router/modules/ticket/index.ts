const Layout = () => import("@/layout/index.vue");

export default {
  path: "/ticket",
  name: "Ticket",
  component: Layout,
  redirect: "/ticket/mine",
  meta: {
    icon: "ri:file-list-3-line",
    title: "工单",
    rank: 11,
    module: "ticket"
  },
  children: [
    {
      path: "/ticket/mine",
      name: "TicketMine",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "我的工单" }
    },
    {
      path: "/ticket/manage",
      name: "TicketManage",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "工单管理" }
    }
  ]
} satisfies RouteConfigsTable;
