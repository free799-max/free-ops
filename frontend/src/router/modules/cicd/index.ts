const Layout = () => import("@/layout/index.vue");

export default {
  path: "/cicd",
  name: "Cicd",
  component: Layout,
  redirect: "/cicd/pipeline",
  meta: {
    icon: "ri:rocket-line",
    title: "CI/CD",
    rank: 10,
    module: "cicd",
    flatMenu: true
  },
  children: [
    {
      path: "/cicd/pipeline",
      name: "CicdPipeline",
      component: () => import("@/views/cicd/pipeline/config/index.vue"),
      meta: { icon: "ri:flow-chart", title: "流水线" }
    },
    {
      path: "/cicd/app-config",
      name: "CicdAppConfig",
      component: () => import("@/views/cicd/app-config/index.vue"),
      meta: { icon: "ri:settings-4-line", title: "应用配置" }
    },
    {
      path: "/cicd/build-env",
      name: "CicdBuildEnv",
      component: () => import("@/views/cicd/build-env/index.vue"),
      meta: { icon: "ri:cloud-line", title: "构建环境" }
    },
    {
      path: "/cicd/app-release",
      name: "CicdAppRelease",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { icon: "ri:rocket-2-line", title: "应用发布" }
    },
    {
      path: "/cicd/templates",
      name: "CicdPipelineTemplates",
      component: () => import("@/views/cicd/pipeline/templates/index.vue"),
      meta: { icon: "ri:layout-grid-line", title: "应用模板" }
    },
    {
      path: "/cicd/deployments",
      name: "CicdDeployments",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { icon: "ri:history-line", title: "部署记录" }
    }
  ]
} satisfies RouteConfigsTable;
