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
      meta: { icon: "ri:flow-chart", title: "流水线", menuGroup: "流水线" }
    },
    {
      path: "/cicd/pipeline/templates",
      name: "CicdPipelineTemplates",
      component: () => import("@/views/cicd/pipeline/templates/index.vue"),
      meta: {
        icon: "ri:layout-grid-line",
        title: "流水线模板",
        menuGroup: "流水线"
      }
    },
    {
      path: "/cicd/templates",
      name: "CicdAppTemplate",
      component: () => import("@/views/cicd/app-template/index.vue"),
      meta: {
        icon: "ri:apps-2-line",
        title: "应用模板",
        menuGroup: "应用"
      }
    },
    {
      path: "/cicd/app-config",
      name: "CicdAppConfig",
      component: () => import("@/views/cicd/app-config/index.vue"),
      meta: { icon: "ri:settings-4-line", title: "应用配置", menuGroup: "应用" }
    },
    {
      path: "/cicd/app-release",
      name: "CicdAppRelease",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { icon: "ri:rocket-2-line", title: "应用发布", menuGroup: "应用" }
    },
    {
      path: "/cicd/deployments",
      name: "CicdDeployments",
      component: () => import("@/views/common/under-construction/index.vue"),
      meta: { icon: "ri:history-line", title: "部署记录", menuGroup: "应用" }
    },
    {
      path: "/cicd/basic-config",
      name: "CicdBasicConfig",
      component: () => import("@/views/cicd/basic-config/index.vue"),
      meta: {
        icon: "ri:settings-3-line",
        title: "基本配置",
        menuGroup: "配置"
      }
    },
    {
      path: "/cicd/build-env",
      name: "CicdBuildEnv",
      component: () => import("@/views/cicd/build-env/index.vue"),
      meta: { icon: "ri:cloud-line", title: "构建环境", menuGroup: "配置" }
    },
    {
      path: "/cicd/resource-mapping",
      name: "CicdResourceMapping",
      component: () => import("@/views/cicd/resource-mapping/index.vue"),
      meta: { icon: "ri:links-line", title: "资源映射", menuGroup: "配置" }
    }
  ]
} satisfies RouteConfigsTable;
