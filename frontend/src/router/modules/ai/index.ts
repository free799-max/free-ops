import Plug from "~icons/ri/plug-line";
import Robot from "~icons/ri/robot-2-line";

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
    flatMenu: true,
    module: "system"
  },
  children: [
    {
      path: "/ai-agent/capabilities",
      name: "AiAgentCapabilities",
      component: () => import("@/views/ai-agent/capabilities/index.vue"),
      meta: { icon: Plug, title: "接入能力", menuGroup: "AI Agent" }
    },
    {
      path: "/ai-agent/models",
      name: "SystemAssistantModels",
      component: () => import("@/views/ai-agent/models/index.vue"),
      meta: {
        icon: Robot,
        title: "AI 模型",
        menuGroup: "AI Agent",
        roles: ["admin"]
      }
    }
  ]
} satisfies RouteConfigsTable;
