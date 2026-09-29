// import "@/utils/sso";
import Cookies from "js-cookie";
import { getConfig } from "@/config";
import NProgress from "@/utils/progress";
import { buildHierarchyTree } from "@/utils/tree";
import remainingRouter from "./modules/remaining";
import { useMultiTagsStoreHook } from "@/store/modules/multiTags";
import { usePermissionStoreHook } from "@/store/modules/permission";
import {
  isUrl,
  openLink,
  cloneDeep,
  isAllEmpty,
  storageLocal
} from "@pureadmin/utils";
import {
  ascending,
  getTopMenu,
  initRouter,
  isOneOfArray,
  getHistoryMode,
  findRouteByPath,
  getFirstMenuPath,
  handleAliveRoute,
  inheritModuleMeta,
  formatTwoStageRoutes,
  formatFlatteningRoutes
} from "./utils";
import {
  type Router,
  type RouteRecordRaw,
  type RouteComponent,
  createRouter
} from "vue-router";
import { defineComponent } from "vue";
import {
  type DataInfo,
  userKey,
  removeToken,
  multipleTabsKey
} from "@/utils/auth";

/** 自动导入全部静态路由，无需再手动引入！匹配 src/router/modules 目录（任何嵌套级别）中具有 .ts 扩展名的所有文件，除了 remaining.ts 文件
 * 如何匹配所有文件请看：https://github.com/mrmlnc/fast-glob#basic-syntax
 * 如何排除文件请看：https://cn.vitejs.dev/guide/features.html#negative-patterns
 */
const modules: Record<string, any> = import.meta.glob(
  ["./modules/**/*.ts", "!./modules/**/remaining.ts"],
  {
    eager: true
  }
);

/** 原始静态路由（未做任何处理） */
const routes = [];

Object.keys(modules).forEach(key => {
  routes.push(modules[key].default);
});

/** 将各模块根路由的 meta.module 继承到未声明 module 的子路由上 */
inheritModuleMeta(routes);

/** 导出处理后的静态路由（三级及以上的路由全部拍成二级） */
export const constantRoutes: Array<RouteRecordRaw> = formatTwoStageRoutes(
  formatFlatteningRoutes(buildHierarchyTree(ascending(routes.flat(Infinity))))
);

/** 初始的静态路由，用于退出登录时重置路由 */
const initConstantRoutes: Array<RouteRecordRaw> = cloneDeep(constantRoutes);

/** 用于渲染菜单，保持原始层级 */
export const constantMenus: Array<RouteComponent> = ascending(
  routes.flat(Infinity)
).concat(...remainingRouter);

/** 不参与菜单的路由 */
export const remainingPaths = Object.keys(remainingRouter).map(v => {
  return remainingRouter[v].path;
});

/** 创建路由实例 */
export const router: Router = createRouter({
  history: getHistoryMode(import.meta.env.VITE_ROUTER_HISTORY),
  routes: constantRoutes.concat(...(remainingRouter as any)),
  strict: true,
  scrollBehavior(to, from, savedPosition) {
    return new Promise(resolve => {
      if (savedPosition) {
        return savedPosition;
      } else {
        if (from.meta.saveSrollTop) {
          const top: number =
            document.documentElement.scrollTop || document.body.scrollTop;
          resolve({ left: 0, top });
        }
      }
    });
  }
});

/** 记录已经加载的页面路径 */
const loadedPaths = new Set<string>();

/**
 * 启动占位路由：动态路由（如 /assets/model/:code）要等 initRouter 拉取后才注册，
 * 而刷新页面时首次导航立即发生，此时任何路径都无匹配，会打印
 * "[Vue Router warn]: No match found" 警告。
 * 先注册一个匹配所有路径的空路由接住首次导航；守卫在动态路由就绪后重推
 * （见下方 beforeEach 中 to.name === BOOT_PENDING_ROUTE 的判断），
 * addPathMatch 注册真正的 404 前会把它移除。
 */
export const BOOT_PENDING_ROUTE = "BootPending";

const bootPendingComponent = defineComponent({
  name: BOOT_PENDING_ROUTE,
  setup: () => () => null
});

export function addBootPendingRoute() {
  if (!router.hasRoute(BOOT_PENDING_ROUTE)) {
    router.addRoute({
      path: "/:pathMatch(.*)*",
      name: BOOT_PENDING_ROUTE,
      component: bootPendingComponent
    });
  }
}

addBootPendingRoute();

/** 重置已加载页面记录 */
export function resetLoadedPaths() {
  loadedPaths.clear();
}

/** 重置路由 */
export function resetRouter() {
  router.clearRoutes();
  for (const route of initConstantRoutes.concat(...(remainingRouter as any))) {
    router.addRoute(route);
  }
  router.options.routes = formatTwoStageRoutes(
    formatFlatteningRoutes(buildHierarchyTree(ascending(routes.flat(Infinity))))
  );
  usePermissionStoreHook().clearAllCachePage();
  resetLoadedPaths();
  // clearRoutes 会连占位路由一起清掉，重新挂上以保持首次导航无警告
  addBootPendingRoute();
}

/** 路由白名单 */
const whiteList = ["/login"];

/** 静态可见菜单（剔除 showLink:false）的路由 name 集合，用于菜单权限兜底判断 */
const staticMenuNames = (() => {
  const names = new Set<string>();
  const collect = (list: any[]) => {
    list.forEach(item => {
      if (item.meta?.showLink === false) return;
      if (item.name) names.add(item.name as string);
      if (item.children?.length) collect(item.children);
    });
  };
  collect(constantMenus);
  return names;
})();

router.beforeEach((to: ToRouteType, _from, next) => {
  to.meta.loaded = loadedPaths.has(to.path);

  if (!to.meta.loaded) {
    NProgress.start();
  }

  if (to.meta?.keepAlive) {
    handleAliveRoute(to, "add");
    // 页面整体刷新和点击标签页刷新
    if (_from.name === undefined || _from.name === "Redirect") {
      handleAliveRoute(to);
    }
  }
  const userInfo = storageLocal().getItem<DataInfo<number>>(userKey);
  const externalLink = isUrl(to?.name as string);
  if (!externalLink) {
    to.matched.some(item => {
      if (!item.meta.title) return "";
      const Title = getConfig().Title;
      if (Title) document.title = `${item.meta.title} | ${Title}`;
      else document.title = item.meta.title as string;
    });
  }
  /** 如果已经登录并存在登录信息后不能跳转到路由白名单，而是继续保持在当前页面 */
  function toCorrectRoute() {
    whiteList.includes(to.fullPath) ? next(_from.fullPath) : next();
  }
  if (Cookies.get(multipleTabsKey) && userInfo) {
    // 无权限跳转403页面
    if (to.meta?.roles && !isOneOfArray(to.meta?.roles, userInfo?.roles)) {
      next({ path: "/error/403" });
    }
    /**
     * 菜单权限兜底：目标是静态菜单路由（有 name 且为可见菜单），但不在用户允许的
     * menus 中时（超管 / menus 含 "*" 放行），重定向到过滤后 wholeMenus 的第一个可见叶子。
     * meta.backstage 的动态路由（资产数据，订阅体系控制）不在 staticMenuNames 中，天然放行；
     * 刷新时 wholeMenus 尚未组装则放行（roles 检查与菜单隐藏仍兜底），initRouter 后自然生效。
     */
    const userRoles = userInfo?.roles ?? [];
    const userMenus = userInfo?.menus;
    if (
      userMenus !== undefined &&
      !userRoles.includes("admin") &&
      !userMenus.includes("*") &&
      to.name &&
      staticMenuNames.has(to.name as string) &&
      !userMenus.includes(to.name as string) &&
      usePermissionStoreHook().wholeMenus.length > 0
    ) {
      const target = getFirstMenuPath(usePermissionStoreHook().wholeMenus);
      if (target && target !== to.path) {
        next({ path: target });
      } else if (!target) {
        // 没有任何可见菜单时跳转404，避免白屏
        next({ path: "/error/404" });
      } else {
        next();
      }
      return;
    }
    if (_from?.name) {
      // name为超链接
      if (externalLink) {
        openLink(to?.name as string);
        NProgress.done();
      } else {
        toCorrectRoute();
      }
    } else {
      // 刷新
      if (
        usePermissionStoreHook().wholeMenus.length === 0 &&
        to.path !== "/login"
      ) {
        initRouter().then((router: Router) => {
          if (!useMultiTagsStoreHook().getMultiTagsCache) {
            const { path } = to;
            const route = findRouteByPath(
              path,
              router.options.routes[0].children
            );
            getTopMenu(true);
            // query、params模式路由传参数的标签页不在此处处理
            if (route && route.meta?.title) {
              if (isAllEmpty(route.parentId) && route.meta?.backstage) {
                // 此处为动态顶级路由（目录）
                const { path, name, meta } = route.children[0];
                useMultiTagsStoreHook().handleTags("push", {
                  path,
                  name,
                  meta
                });
              } else {
                const { path, name, meta } = route;
                useMultiTagsStoreHook().handleTags("push", {
                  path,
                  name,
                  meta
                });
              }
            }
          }
          // 确保动态路由完全加入路由列表并且不影响静态路由（注意：动态路由刷新时router.beforeEach可能会触发两次，第一次触发动态路由还未完全添加，第二次动态路由才完全添加到路由列表，如果需要在router.beforeEach做一些判断可以在to.name存在的条件下去判断，这样就只会触发一次）
          // to.name 为启动占位路由时同样需要重推：占位路由只是为避免首次导航警告而兜底匹配的
          if (isAllEmpty(to.name) || to.name === BOOT_PENDING_ROUTE)
            router.push(to.fullPath);
        });
      }
      toCorrectRoute();
    }
  } else {
    if (to.path !== "/login") {
      if (whiteList.indexOf(to.path) !== -1) {
        next();
      } else {
        removeToken();
        next({ path: "/login" });
      }
    } else {
      next();
    }
  }
});

router.afterEach(to => {
  loadedPaths.add(to.path);
  NProgress.done();
});

export default router;
