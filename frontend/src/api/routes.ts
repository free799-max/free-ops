import { getModels } from "./cmdb";

type Result = {
  success: boolean;
  data: Array<any>;
};

/** 未归入任何分组的模型，统一挂在该目录下 */
const UNGROUPED_KEY = "ungrouped";

type SubscribedModel = {
  code: string;
  name: string;
  icon: string;
  group: number | null;
  group_name: string | null;
};

function modelRoute(m: SubscribedModel) {
  return {
    path: `/assets/model/${m.code}`,
    name: `AssetsModel_${m.code}`,
    component: "cmdb/assets/index",
    meta: {
      title: m.name,
      modelCode: m.code,
      icon: m.icon || undefined
    }
  };
}

/**
 * 二级目录：按模型分组。
 * 分组顺序、组内模型顺序都沿用模型配置里的顺序（接口已按分组与组内排序返回）。
 */
function buildGroupRoutes(list: SubscribedModel[]) {
  const groups: Array<{ key: string; name: string; items: SubscribedModel[] }> =
    [];
  for (const m of list) {
    const key = m.group == null ? UNGROUPED_KEY : String(m.group);
    let group = groups.find(g => g.key === key);
    if (!group) {
      group = { key, name: m.group_name || "未分组", items: [] };
      groups.push(group);
    }
    group.items.push(m);
  }
  return groups.map(g => ({
    path: `/assets/group/${g.key}`,
    name: `AssetsGroup_${g.key}`,
    meta: {
      title: g.name,
      // 分组下只有一个模型时也保留分组层级
      showParent: true
    },
    children: g.items.map(modelRoute)
  }));
}

/**
 * 动态路由：资产数据菜单。
 * 三级结构：「资产数据」-> 模型分组 -> 模型，
 * 按当前用户已订阅的模型动态生成，订阅/取消订阅后调用 refreshAssetMenus() 刷新。
 */
export const getAsyncRoutes = async (): Promise<Result> => {
  let subscribed: SubscribedModel[] = [];
  try {
    const res = await getModels();
    subscribed = (res.data || []).filter((m: any) => m.subscribed);
  } catch {
    subscribed = [];
  }
  return {
    success: true,
    data: [
      {
        path: "/assets",
        name: "Assets",
        // 无订阅模型时跳到模型订阅页引导开通
        redirect: subscribed.length
          ? `/assets/model/${subscribed[0].code}`
          : "/cmdb/subscriptions",
        meta: {
          icon: "ri:archive-line",
          title: "资产数据",
          // 仅订阅一个分组时也保留可折叠的资产入口
          showParent: true,
          rank: 1,
          module: "cmdb"
        },
        component: "cmdb/assets/index",
        children: buildGroupRoutes(subscribed)
      }
    ]
  };
};
