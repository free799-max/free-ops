/** 资源模型卡片展示元信息：模型 code → 图标与品牌色（浅底 + 深一档图标色） */
export interface ResourceMeta {
  icon: string;
  /** 图标色（深一档） */
  color: string;
  /** 图标方块底色（浅色） */
  bg: string;
}

const META: Record<string, ResourceMeta> = {
  vm: { icon: "ri:server-line", color: "#2f6bff", bg: "#e8f0ff" },
  cloud_vm: { icon: "ri:server-line", color: "#2f6bff", bg: "#e8f0ff" },
  physical_machine: { icon: "ri:server-line", color: "#3a5a8c", bg: "#eaf0f8" },
  mysql_cluster: {
    icon: "ri:database-2-line",
    color: "#e8821a",
    bg: "#fdf1e2"
  },
  redis_cluster: { icon: "ri:stack-line", color: "#d64545", bg: "#fdeaea" },
  mongodb: { icon: "ri:database-line", color: "#2f9e5f", bg: "#e6f6ec" },
  kafka: { icon: "ri:stack-line", color: "#7b5cd6", bg: "#f0ebfc" },
  rabbitmq: { icon: "ri:message-2-line", color: "#e0651f", bg: "#fdefe6" },
  elasticsearch: { icon: "ri:search-line", color: "#0ea5a5", bg: "#e2f6f6" },
  k8s_cluster: { icon: "ri:ship-line", color: "#2563eb", bg: "#e6eefe" },
  image_registry: {
    icon: "ri:inbox-archive-line",
    color: "#6366f1",
    bg: "#ececfe"
  },
  vpc: { icon: "ri:global-line", color: "#0891b2", bg: "#e0f5fa" },
  subnet: { icon: "ri:share-line", color: "#0284c7", bg: "#e2f2fd" },
  security_group: {
    icon: "ri:shield-check-line",
    color: "#16a34a",
    bg: "#e5f7ec"
  },
  slb: { icon: "ri:scales-line", color: "#8b5cf6", bg: "#f1ebfe" },
  idc: { icon: "ri:building-line", color: "#64748b", bg: "#eef2f6" },
  rack: { icon: "ri:building-line", color: "#475569", bg: "#eef1f5" },
  system: { icon: "ri:apps-2-line", color: "#db2777", bg: "#fceaf3" },
  project: { icon: "ri:folder-line", color: "#ca8a04", bg: "#fdf6e3" },
  region: { icon: "ri:map-pin-line", color: "#059669", bg: "#e3f6ef" },
  flavor: { icon: "ri:cpu-line", color: "#7c3aed", bg: "#f1eafd" }
};

const FALLBACK: ResourceMeta = {
  icon: "ri:box-3-line",
  color: "#64748b",
  bg: "#eef2f6"
};

export function resourceMeta(code: string | null | undefined): ResourceMeta {
  return (code && META[code]) || FALLBACK;
}
