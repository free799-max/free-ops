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
    module: "task",
    flatMenu: true
  },
  children: [
    {
      path: "/task/list",
      name: "TaskList",
      component: () => import("@/views/task/runs/index.vue"),
      meta: {
        icon: "ri:list-check",
        title: "任务列表",
        menuGroup: "执行",
        // 同一页面只保留一个标签，避免不同筛选条件产生重复标签
        dynamicLevel: 1
      }
    },
    {
      path: "/task/templates",
      name: "TaskTemplates",
      component: () => import("@/views/task/templates/index.vue"),
      meta: {
        icon: "ri:file-list-3-line",
        title: "任务模板",
        menuGroup: "执行"
      }
    },
    {
      path: "/task/flows",
      name: "TaskFlows",
      component: () => import("@/views/task/flows/index.vue"),
      meta: {
        icon: "ri:flow-chart",
        title: "任务流",
        menuGroup: "执行"
      }
    },
    {
      path: "/task/flows/:id/design",
      name: "TaskFlowDesign",
      component: () => import("@/views/task/flows/design/index.vue"),
      meta: {
        title: "任务流设计",
        showLink: false
      }
    },
    {
      path: "/task/schedules",
      name: "TaskSchedules",
      component: () => import("@/views/task/schedules/index.vue"),
      meta: { icon: "ri:time-line", title: "定时任务", menuGroup: "执行" }
    },
    {
      path: "/task/workers",
      name: "TaskWorkers",
      component: () => import("@/views/task/workers/index.vue"),
      meta: {
        icon: "ri:node-tree",
        title: "执行节点",
        menuGroup: "运行资源"
      }
    },
    {
      path: "/task/inventories",
      name: "TaskInventories",
      component: () => import("@/views/task/inventories/index.vue"),
      meta: {
        icon: "ri:server-line",
        title: "主机清单",
        menuGroup: "运行资源"
      }
    },
    {
      path: "/task/projects",
      name: "TaskProjects",
      component: () => import("@/views/task/projects/index.vue"),
      meta: { icon: "ri:folder-3-line", title: "项目", menuGroup: "配置" }
    },
    {
      path: "/task/repositories",
      name: "TaskRepositories",
      component: () => import("@/views/task/repositories/index.vue"),
      meta: {
        icon: "ri:git-branch-line",
        title: "任务仓库",
        menuGroup: "配置"
      }
    },
    {
      path: "/task/environments",
      name: "TaskEnvironments",
      component: () => import("@/views/task/environments/index.vue"),
      meta: { icon: "ri:settings-6-line", title: "环境变量", menuGroup: "配置" }
    }
  ]
} satisfies RouteConfigsTable;
