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
      component: () => import("@/views/ticket/mine/index.vue"),
      meta: { title: "我的工单" }
    },
    {
      path: "/ticket/create",
      name: "TicketCreate",
      component: () => import("@/views/ticket/create/index.vue"),
      meta: { title: "提交工单", showLink: false }
    },
    {
      path: "/ticket/approval",
      name: "TicketApproval",
      component: () => import("@/views/ticket/approval/index.vue"),
      meta: { title: "审批中心" }
    },
    {
      path: "/ticket/manage",
      name: "TicketManage",
      component: () => import("@/views/ticket/manage/index.vue"),
      meta: { title: "工单管理" }
    },
    {
      path: "/ticket/category",
      name: "TicketCategory",
      component: () => import("@/views/ticket/category/index.vue"),
      meta: { title: "工单分类" }
    },
    {
      path: "/ticket/process",
      name: "TicketProcess",
      component: () => import("@/views/ticket/process/index.vue"),
      meta: { title: "流程定义" }
    },
    {
      path: "/ticket/process/design",
      name: "TicketProcessDesign",
      component: () => import("@/views/ticket/process/design/index.vue"),
      meta: { title: "流程设计", showLink: false }
    },
    {
      path: "/ticket/stats",
      name: "TicketStats",
      component: () => import("@/views/ticket/stats/index.vue"),
      meta: { title: "工单统计" }
    }
  ]
} satisfies RouteConfigsTable;
