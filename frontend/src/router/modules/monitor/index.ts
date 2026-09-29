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
    module: "monitor"
  },
  children: [
    {
      path: "/monitor/dashboard",
      name: "MonitorDashboard",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "监控大盘" }
    },
    {
      path: "/monitor/alerts",
      name: "MonitorAlerts",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "告警管理" }
    }
  ]
} satisfies RouteConfigsTable;
