import { markRaw, type Component } from "vue";

import IconCmdb from "~icons/solar/layers-bold-duotone";
import IconCicd from "~icons/solar/rocket-2-bold-duotone";
import IconTicket from "~icons/solar/ticket-bold-duotone";
import IconTask from "~icons/solar/play-circle-bold-duotone";
import IconMonitor from "~icons/solar/pulse-2-bold-duotone";
import IconSystem from "~icons/solar/settings-bold-duotone";

export type AppModuleKey =
  | "cmdb"
  | "cicd"
  | "ticket"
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
