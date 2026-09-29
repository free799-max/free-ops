import { cloneDeep } from "@pureadmin/utils";
import { router } from "./index";
import { handleAsyncRoutes } from "./utils";
import { getAsyncRoutes } from "@/api/routes";

/** 资产数据动态路由的 name 前缀：模型叶子与分组目录（见 api/routes.ts） */
const ASSET_ROUTE_PREFIXES = ["AssetsModel_", "AssetsGroup_"];

function isAssetDynamicRoute(name: unknown) {
  return ASSET_ROUTE_PREFIXES.some(prefix => String(name).startsWith(prefix));
}

/**
 * 订阅/取消订阅后刷新「资产数据」菜单：
 * 先移除旧的模型/分组动态路由（handleAsyncRoutes 会跳过已存在的 path，
 * 不移除会导致已取消订阅的模型路由残留、新增的路由无法注册），
 * 再重新拉取并注册动态路由。
 */
export async function refreshAssetMenus() {
  router.getRoutes().forEach(r => {
    if (isAssetDynamicRoute(r.name)) {
      router.removeRoute(r.name as string);
    }
  });
  const root = router.options.routes[0];
  if (root?.children) {
    root.children = root.children.filter(
      (c: any) => !isAssetDynamicRoute(c.name)
    );
  }
  const { data } = await getAsyncRoutes();
  handleAsyncRoutes(cloneDeep(data));
}
