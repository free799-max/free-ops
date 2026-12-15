const Layout = () => import("@/layout/index.vue");

export default {
  path: "/monitor",
  name: "Monitor",
  component: Layout,
  redirect: "/monitor/dashboard",
  meta: {
    icon: "ri:line-chart-line",
    title: "监控",
    rank: 14,
    module: "monitor",
    flatMenu: true
  },
  children: [
    {
      path: "/monitor/dashboard",
      name: "MonitorDashboard",
      component: () => import("@/views/monitor/overview/index.vue"),
      meta: {
        icon: "ri:dashboard-3-line",
        title: "监控总览",
        menuGroup: "监控"
      }
    },
    {
      path: "/monitor/infra",
      name: "MonitorInfra",
      component: () => import("@/views/monitor/infra/index.vue"),
      meta: { icon: "ri:server-line", title: "基础监控", menuGroup: "监控" }
    },
    {
      path: "/monitor/middleware",
      name: "MonitorMiddleware",
      component: () => import("@/views/monitor/middleware/index.vue"),
      meta: { icon: "ri:stack-line", title: "中间件监控", menuGroup: "监控" }
    },
    {
      path: "/monitor/logs",
      name: "MonitorLogs",
      component: () => import("@/views/monitor/logs/index.vue"),
      meta: { icon: "ri:file-text-line", title: "日志监控", menuGroup: "监控" }
    },
    {
      path: "/monitor/apps",
      name: "MonitorApps",
      component: () => import("@/views/monitor/apps/index.vue"),
      meta: { icon: "ri:apps-2-line", title: "应用监控", menuGroup: "监控" }
    },
    {
      path: "/monitor/alerts",
      name: "MonitorAlerts",
      component: () => import("@/views/monitor/alerts/index.vue"),
      meta: {
        icon: "ri:notification-3-line",
        title: "告警管理",
        menuGroup: "告警"
      }
    },
    {
      path: "/monitor/datasources",
      name: "MonitorDatasources",
      component: () => import("@/views/monitor/datasources/index.vue"),
      meta: { icon: "ri:database-2-line", title: "数据源", menuGroup: "配置" }
    }
  ]
} satisfies RouteConfigsTable;
