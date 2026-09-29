const Layout = () => import("@/layout/index.vue");

export default {
  path: "/task",
  name: "Task",
  component: Layout,
  redirect: "/task/list",
  meta: {
    icon: "ri:task-line",
    title: "任务",
    rank: 13,
    module: "task"
  },
  children: [
    {
      path: "/task/list",
      name: "TaskList",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "任务列表" }
    },
    {
      path: "/task/cron",
      name: "TaskCron",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { title: "定时任务" }
    }
  ]
} satisfies RouteConfigsTable;
