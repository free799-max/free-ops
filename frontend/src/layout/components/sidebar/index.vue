<script setup lang="ts">
import { posix } from "path-browserify";
import { useRoute, useRouter } from "vue-router";
import { isUrl, openLink } from "@pureadmin/utils";
import { useAppStoreHook } from "@/store/modules/app";
import { useModuleStoreHook } from "@/store/modules/module";
import { appModules } from "@/config/modules";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { usePermissionStoreHook } from "@/store/modules/permission";
import { h, ref, toRaw, watch, computed, type Component } from "vue";
import type { MenuOption } from "naive-ui";

import { useServiceTrees } from "@/store/modules/serviceTrees";
import NodeTree from "~icons/ri/node-tree";
import MenuFold from "~icons/ri/menu-fold-line";
import MenuUnfold from "~icons/ri/menu-unfold-line";
import GitBranch from "~icons/ri/git-branch-line";
import Apps from "~icons/ri/apps-line";
import Equalizer from "~icons/ri/equalizer-line";
import Service from "~icons/ri/customer-service-2-line";
import Dashboard from "~icons/ri/dashboard-3-line";
import PlayCircle from "~icons/ri/play-circle-line";
import Pulse from "~icons/ri/pulse-line";
import Alarm from "~icons/ri/alarm-warning-line";
import Settings from "~icons/ri/settings-3-line";
import Key from "~icons/ri/key-2-line";
import Sparkling from "~icons/ri/sparkling-2-line";
import Database from "~icons/ri/database-2-line";
import Archive from "~icons/ri/archive-line";
import Server from "~icons/ri/server-line";
import Refresh from "~icons/ri/refresh-line";
import Folder from "~icons/ri/folder-3-line";
import Box from "~icons/ri/box-3-line";

const groupIconSize = 16;
const menuLayout = {
  iconSize: 17,
  collapsedIconSize: 17,
  rootIndent: 20,
  // Naive UI 的分组子项使用一半缩进，即 12px
  indent: 24
};

const groupIcons: Record<string, Component> = {
  资产数据: Archive,
  模型管理: Database,
  资产同步: Refresh,
  CMDB管理: Server,
  运行资源: Server,
  流水线: GitBranch,
  应用: Apps,
  配置: Equalizer,
  工单服务: Service,
  运行管理: Dashboard,
  配置管理: Equalizer,
  执行: PlayCircle,
  监控: Pulse,
  告警: Alarm,
  系统管理: Settings,
  凭证管理: Key,
  "AI Agent": Sparkling
};

function groupIcon(title: string) {
  return Object.hasOwn(groupIcons, title) ? groupIcons[title] : Folder;
}

const props = defineProps({
  /** 移动端抽屉内展示：始终展开，不显示折叠按钮 */
  inDrawer: {
    type: Boolean,
    default: false
  }
});

const route = useRoute();
const router = useRouter();
const appStore = useAppStoreHook();
const moduleStore = useModuleStoreHook();

const serviceTrees = useServiceTrees();
const collapsed = computed(() =>
  props.inDrawer ? false : !appStore.getSidebarStatus
);

/** 菜单数据源：静态 + 动态路由生成的整体菜单 */
const wholeMenus = computed(() => usePermissionStoreHook().wholeMenus as any[]);

/** 按当前功能模块过滤后的菜单；标记 flatMenu 的路由跳过自身层级，子菜单直接作为顶层菜单 */
const moduleMenus = computed(() =>
  wholeMenus.value
    .filter(item => item.meta?.module === moduleStore.currentModule)
    .flatMap(item => {
      if (item.name === "Assets") {
        const all = item.children?.[0];
        if (!all) return [];
        return [
          {
            ...all,
            meta: {
              ...all.meta,
              title: "全部资产",
              icon: item.meta?.icon,
              menuGroup: "资产数据"
            }
          },
          ...serviceTrees.trees.map(tree => ({
            path: "/assets/tree/" + tree.id,
            meta: {
              title: tree.name,
              icon: NodeTree,
              menuGroup: "资产数据"
            }
          }))
        ];
      }
      return item.meta?.flatMenu && item.children?.length
        ? item.children
        : [item];
    })
);

/** key（解析后的完整路径） -> 菜单节点，用于外链判断 */
const keyNodeMap = new Map<string, any>();

function resolvePath(basePath: string, routePath: string): string {
  if (isUrl(routePath) || isUrl(basePath)) return routePath || basePath;
  return basePath ? posix.resolve(basePath, routePath) : routePath;
}

function renderMenuIcon(icon: any): MenuOption["icon"] {
  if (!icon) return undefined;
  const comp = useRenderIcon(toRaw(icon));
  return () => h(comp as Component);
}

function buildMenuOption(item: any, basePath = ""): MenuOption {
  const fullPath = resolvePath(basePath, item.path);
  const children = item.children ?? [];
  // 只有一个子菜单且未设置 showParent 时，父级不渲染，直接渲染子菜单
  const flatten =
    children.length === 1 && !item.meta?.showParent ? children[0] : null;
  const node = flatten ?? item;
  const nodePath = flatten ? resolvePath(fullPath, flatten.path) : fullPath;

  if (!flatten && children.length > 0) {
    return {
      label: item.meta?.title,
      key: fullPath,
      icon: renderMenuIcon(item.meta?.icon || groupIcon(item.meta?.title)),
      children: children.map((child: any) => buildMenuOption(child, fullPath))
    };
  }

  keyNodeMap.set(nodePath, node);
  const icon = node.meta?.icon || item.meta?.icon;
  return {
    label: node.meta?.title,
    key: nodePath,
    icon: renderMenuIcon(icon || Box)
  };
}

const menuOptions = computed<MenuOption[]>(() => {
  keyNodeMap.clear();
  // 连续且 meta.menuGroup 相同的菜单项归入一个分组
  const options: MenuOption[] = [];
  let groupLabel: string | undefined;
  let groupChildren: MenuOption[] = [];
  const flushGroup = () => {
    if (!groupLabel || !groupChildren.length) return;
    const label = groupLabel;
    const Icon = groupIcon(label);
    options.push({
      type: "group",
      label: () => [
        h(Icon, {
          "aria-hidden": true,
          width: groupIconSize,
          height: groupIconSize
        }),
        label
      ],
      key: `menu-group-${label}`,
      children: groupChildren
    });
    groupChildren = [];
  };
  for (const item of moduleMenus.value) {
    const group = item.meta?.menuGroup;
    if (!group) {
      flushGroup();
      groupLabel = undefined;
      options.push(buildMenuOption(item));
      continue;
    }
    if (group !== groupLabel) {
      flushGroup();
      groupLabel = group;
    }
    groupChildren.push(buildMenuOption(item));
  }
  flushGroup();
  return options;
});

/** 当前激活菜单（当前路由路径） */
const activeKey = computed(() => route.path);

/** 根据激活菜单展开其父级目录 */
const expandedKeys = ref<string[]>([]);

function findParentKeys(
  list: any[],
  target: string,
  basePath = "",
  parents: string[] = []
): string[] {
  for (const item of list) {
    const fullPath = resolvePath(basePath, item.path);
    if (fullPath === target) return parents;
    if (item.children?.length > 1 || item.meta?.showParent) {
      const found = findParentKeys(item.children ?? [], target, fullPath, [
        ...parents,
        fullPath
      ]);
      if (found.length) return found;
    } else if (item.children?.length === 1) {
      if (resolvePath(fullPath, item.children[0].path) === target)
        return parents;
    }
  }
  return [];
}

watch(
  [activeKey, moduleMenus],
  ([key]) => {
    if (collapsed.value) return;
    // 手风琴模式：只展开当前激活菜单的父级链，其余目录自动收起
    expandedKeys.value = findParentKeys(moduleMenus.value, key);
  },
  { immediate: true }
);

function handleSelect(key: string) {
  const node = keyNodeMap.get(key);
  // 外链菜单（name 或 path 为 URL）用新标签页打开
  if (node && isUrl(node.name)) {
    openLink(node.name);
    return;
  }
  if (isUrl(key)) {
    openLink(key);
    return;
  }
  if (key !== route.path) router.push(key);
  // 移动端点击菜单后关闭抽屉
  if (props.inDrawer && appStore.sidebar.opened) appStore.toggleSideBar();
}

/** 桌面侧栏与移动端抽屉共用的菜单主题 */
const menuTheme = {
  fontSize: "14px",
  itemHeight: "40px",
  groupTextColor: "#465165",
  itemTextColor: "#636c7c",
  itemTextColorHover: "var(--primary)",
  itemTextColorActive: "var(--primary)",
  itemTextColorActiveHover: "var(--primary)",
  itemTextColorChildActive: "var(--primary)",
  itemTextColorChildActiveHover: "var(--primary)",
  itemIconColor: "#929bad",
  itemIconColorHover: "var(--primary)",
  itemIconColorActive: "var(--primary)",
  itemIconColorActiveHover: "var(--primary)",
  itemIconColorChildActive: "var(--primary)",
  itemIconColorChildActiveHover: "var(--primary)",
  itemColorHover: "var(--primary-light)",
  itemColorActive: "var(--primary-mid)",
  itemColorActiveHover: "var(--primary-mid)",
  itemColorActiveCollapsed: "var(--primary-mid)",
  borderRadius: "10px"
};

/** logo 处显示当前功能模块名称 */
const title = computed(
  () =>
    appModules.find(m => m.key === moduleStore.currentModule)?.title ??
    appModules[0].title
);
</script>

<template>
  <n-layout-sider
    v-if="!inDrawer"
    collapse-mode="width"
    :collapsed-width="64"
    :width="220"
    :collapsed="collapsed"
    class="app-sider"
  >
    <div class="sider-inner">
      <div class="logo-wrap" :class="{ collapsed }">
        <div class="logo-icon">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
            <rect x="3" y="3" width="8" height="8" rx="2" fill="#4f46e5" />
            <rect
              x="13"
              y="3"
              width="8"
              height="8"
              rx="2"
              fill="#4f46e5"
              opacity="0.4"
            />
            <rect
              x="3"
              y="13"
              width="8"
              height="8"
              rx="2"
              fill="#4f46e5"
              opacity="0.4"
            />
            <rect x="13" y="13" width="8" height="8" rx="2" fill="#4f46e5" />
          </svg>
        </div>
        <span class="logo-text">{{ title }}</span>
      </div>

      <n-scrollbar class="menu-scrollbar">
        <n-menu
          v-model:expanded-keys="expandedKeys"
          v-bind="menuLayout"
          :collapsed="collapsed"
          :collapsed-width="64"
          accordion
          :options="menuOptions"
          :value="activeKey"
          :theme-overrides="menuTheme"
          @update:value="handleSelect"
        />
      </n-scrollbar>

      <div
        class="collapse-btn"
        :class="{ collapsed }"
        @click="appStore.toggleSideBar()"
      >
        <IconifyIconOffline :icon="collapsed ? MenuUnfold : MenuFold" />
      </div>
    </div>
  </n-layout-sider>

  <!-- 移动端抽屉内：不渲染 sider，直接渲染 logo + 菜单 -->
  <div v-else class="drawer-sider">
    <div class="logo-wrap">
      <div class="logo-icon">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
          <rect x="3" y="3" width="8" height="8" rx="2" fill="#4f46e5" />
          <rect
            x="13"
            y="3"
            width="8"
            height="8"
            rx="2"
            fill="#4f46e5"
            opacity="0.4"
          />
          <rect
            x="3"
            y="13"
            width="8"
            height="8"
            rx="2"
            fill="#4f46e5"
            opacity="0.4"
          />
          <rect x="13" y="13" width="8" height="8" rx="2" fill="#4f46e5" />
        </svg>
      </div>
      <span class="logo-text">{{ title }}</span>
    </div>

    <n-menu
      v-model:expanded-keys="expandedKeys"
      v-bind="menuLayout"
      accordion
      :options="menuOptions"
      :value="activeKey"
      :theme-overrides="menuTheme"
      @update:value="handleSelect"
    />
  </div>
</template>

<style scoped>
.app-sider {
  position: relative;
  height: 100vh;
  background: var(--bg-page);
}

.sider-inner {
  display: flex;
  flex-direction: column;
  height: 100%;
}

/* 滚动区域只包住菜单：内容不会穿过 logo，也不会盖住底部折叠按钮。
   注意 n-scrollbar 是 inheritAttrs: false，scoped 的 [data-v] 属性落不到它的根节点上，
   必须写成 :deep(.menu-scrollbar) 才会真正命中 */
.sider-inner :deep(.menu-scrollbar) {
  flex: 1;
  /* 菜单最长内容（如 Kubernetes集群 二级项）min-content 约 236px，flex 项目
     min-width:auto 会把滚动区撑出 sider 的 220px，必须归零 */
  min-width: 0;
  min-height: 0;
}

/* 侧边栏菜单不显示滚动条（滚轮滚动不受影响） */
.sider-inner :deep(.menu-scrollbar .n-scrollbar-rail) {
  display: none;
}

.drawer-sider {
  height: 100%;
  background: var(--bg-page);
}

:deep(.n-menu .n-menu-item-group .n-menu-item-group-title) {
  gap: 7px;
  height: 32px;
  margin: 13px 0 4px;
  font-size: inherit;
  font-weight: 600;
  white-space: nowrap;
}

:deep(.n-menu .n-menu-item) {
  margin-top: 3px;
}

:deep(.n-menu .n-menu-item-content::before) {
  right: 10px;
  left: 10px;
}

.sider-inner :deep(.n-menu--collapsed .n-menu-item-group-title) {
  display: none;
}

.logo-wrap {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
  justify-content: center;
  height: 56px;
  overflow: hidden;
}

.logo-icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  background: var(--primary-light);
  border-radius: 10px;
}

.logo-text {
  max-width: 120px;
  overflow: hidden;
  font-size: 14px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: 0.02em;
  white-space: nowrap;
  opacity: 1;
  transition:
    max-width 0.25s,
    opacity 0.2s;
}

.logo-wrap.collapsed .logo-text {
  max-width: 0;
  opacity: 0;
}

.collapse-btn {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  margin: 4px auto 12px;
  font-size: 18px;
  color: var(--text-muted);
  cursor: pointer;
  border-radius: 10px;
  transition:
    background 0.15s,
    color 0.15s;
}

.collapse-btn:hover {
  color: var(--primary);
  background: var(--primary-light);
}
</style>
