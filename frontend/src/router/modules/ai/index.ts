const Layout = () => import("@/layout/index.vue");

export default {
  path: "/ai-agent",
  name: "AiAgent",
  component: Layout,
  redirect: "/ai-agent/capabilities",
  meta: {
    icon: "ri:sparkling-2-line",
    title: "AI Agent",
    rank: 17,
    // 归属「系统」应用模块，但作为独立根路由与「系统管理」「凭证管理」在侧边栏平级
    module: "system"
  },
  children: [
    {
      path: "/ai-agent/capabilities",
      name: "AiAgentCapabilities",
      component: () => import("@/views/ai-agent/capabilities/index.vue"),
      meta: { title: "接入能力" }
    },
    {
      path: "/ai-agent/models",
      name: "SystemAssistantModels",
      component: () => import("@/views/ai-agent/models/index.vue"),
      meta: { title: "AI 模型", roles: ["admin"] }
    }
  ]
} satisfies RouteConfigsTable;
