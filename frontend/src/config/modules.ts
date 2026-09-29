import { markRaw, type Component } from "vue";

import IconCmdb from "~icons/ri/database-2-line";
import IconCicd from "~icons/ri/rocket-line";
import IconTicket from "~icons/ri/file-list-3-line";
import IconContainer from "~icons/ri/ship-line";
import IconTask from "~icons/ri/task-line";
import IconMonitor from "~icons/ri/line-chart-line";
import IconSystem from "~icons/ri/settings-3-line";

export type AppModuleKey =
  | "cmdb"
  | "cicd"
  | "ticket"
  | "container"
  | "task"
  | "monitor"
  | "system";

export type AppModule = {
  key: AppModuleKey;
  title: string;
  icon: Component;
  /** 模块图标品牌色 */
  color: string;
};

/** 顶部模块切换器的模块列表（顺序即展示顺序） */
export const appModules: AppModule[] = [
  { key: "cmdb", title: "CMDB", icon: markRaw(IconCmdb), color: "#3b82f6" },
  { key: "cicd", title: "CI/CD", icon: markRaw(IconCicd), color: "#f97316" },
  { key: "ticket", title: "工单", icon: markRaw(IconTicket), color: "#8b5cf6" },
  {
    key: "container",
    title: "容器",
    icon: markRaw(IconContainer),
    color: "#06b6d4"
  },
  { key: "task", title: "任务", icon: markRaw(IconTask), color: "#22c55e" },
  {
    key: "monitor",
    title: "监控",
    icon: markRaw(IconMonitor),
    color: "#ec4899"
  },
  {
    key: "system",
    title: "系统",
    icon: markRaw(IconSystem),
    color: "#6366f1"
  }
];
