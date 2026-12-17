const Layout = () => import("@/layout/index.vue");

export default {
  path: "/ticket",
  name: "Ticket",
  component: Layout,
  redirect: "/ticket/create",
  meta: {
    icon: "ri:file-list-3-line",
    title: "工单",
    rank: 11,
    module: "ticket",
    flatMenu: true
  },
  children: [
    {
      path: "/ticket/create",
      name: "TicketCreate",
      component: () => import("@/views/ticket/create/index.vue"),
      meta: {
        icon: "ri:file-add-line",
        title: "提交工单",
        menuGroup: "工单服务"
      }
    },
    {
      path: "/ticket/list",
      name: "TicketList",
      component: () => import("@/views/ticket/list/index.vue"),
      meta: {
        icon: "ri:file-list-3-line",
        title: "工单中心",
        menuGroup: "工单服务"
      }
    },
    {
      path: "/workflow/tasks",
      name: "WorkflowTasks",
      component: () => import("@/views/workflow/tasks/index.vue"),
      meta: {
        icon: "ri:checkbox-circle-line",
        title: "审批中心",
        menuGroup: "工单服务"
      }
    },
    {
      path: "/ticket/stats",
      name: "TicketStats",
      component: () => import("@/views/ticket/stats/index.vue"),
      meta: {
        icon: "ri:bar-chart-box-line",
        title: "工单统计",
        menuGroup: "运行管理"
      }
    },
    {
      path: "/workflow/instances",
      name: "WorkflowInstances",
      component: () => import("@/views/workflow/instances/index.vue"),
      meta: {
        icon: "ri:git-branch-line",
        title: "流程实例",
        menuGroup: "运行管理"
      }
    },
    {
      path: "/ticket/config",
      name: "TicketConfig",
      component: () => import("@/views/ticket/config/index.vue"),
      meta: {
        icon: "ri:settings-3-line",
        title: "工单配置",
        menuGroup: "配置管理"
      }
    },
    {
      path: "/workflow/definitions",
      name: "WorkflowDefinitions",
      component: () => import("@/views/workflow/definitions/index.vue"),
      meta: { icon: "ri:flow-chart", title: "流程管理", menuGroup: "配置管理" }
    },
    {
      path: "/workflow/forms",
      name: "WorkflowForms",
      component: () => import("@/views/workflow/forms/index.vue"),
      meta: { icon: "ri:survey-line", title: "表单管理", menuGroup: "配置管理" }
    },
    {
      path: "/workflow/groups",
      name: "WorkflowGroups",
      component: () => import("@/views/workflow/groups/index.vue"),
      meta: { icon: "ri:group-line", title: "用户组", menuGroup: "配置管理" }
    },
    {
      path: "/ticket/detail/:id",
      name: "TicketDetail",
      component: () => import("@/views/ticket/detail/index.vue"),
      meta: { title: "工单详情", showLink: false }
    },
    {
      path: "/workflow/design/:id",
      name: "WorkflowDesign",
      component: () => import("@/views/workflow/design/index.vue"),
      meta: { title: "流程设计", showLink: false }
    }
  ]
} satisfies RouteConfigsTable;
