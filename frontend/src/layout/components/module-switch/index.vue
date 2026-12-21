<script setup lang="ts">
import { posix } from "path-browserify";
import { NIconWrapper } from "naive-ui";
import { useRoute, useRouter } from "vue-router";
import { isUrl } from "@pureadmin/utils";
import { computed, h, watch } from "vue";
import type { DropdownOption } from "naive-ui";
import { useModuleStoreHook } from "@/store/modules/module";
import { usePermissionStoreHook } from "@/store/modules/permission";
import { appModules, type AppModuleKey } from "@/config/modules";

const route = useRoute();
const router = useRouter();
const moduleStore = useModuleStoreHook();

const currentModule = computed(
  () =>
    appModules.find(m => m.key === moduleStore.currentModule) ?? appModules[0]
);

/** 菜单数据源：静态 + 动态路由生成的整体菜单 */
const wholeMenus = computed(() => usePermissionStoreHook().wholeMenus as any[]);

function resolvePath(basePath: string, routePath: string): string {
  if (isUrl(routePath) || isUrl(basePath)) return routePath || basePath;
  return basePath ? posix.resolve(basePath, routePath) : routePath;
}

/**
 * 与侧边栏一致的拍平逻辑：单个子菜单且未设置 showParent 时直达子菜单，
 * 返回该模块第一个可见叶子菜单的完整路径
 */
function findFirstLeafPath(list: any[], basePath = ""): string | null {
  for (const item of list) {
    const fullPath = resolvePath(basePath, item.path);
    const children = item.children ?? [];
    const flatten =
      children.length === 1 && !item.meta?.showParent ? children[0] : null;
    if (flatten) return resolvePath(fullPath, flatten.path);
    if (children.length > 0) {
      const found = findFirstLeafPath(children, fullPath);
      if (found) return found;
    } else {
      return fullPath;
    }
  }
  return null;
}

const dropdownTheme = {
  borderRadius: "10px",
  optionHeightMedium: "40px",
  optionIconPrefixWidthMedium: "48px",
  optionSuffixWidthMedium: "20px"
};

const options = computed<DropdownOption[]>(() =>
  // 只展示过滤后 wholeMenus 中仍存在可见菜单的模块（如系统管理对非管理员自动隐藏）
  appModules
    .filter(m => wholeMenus.value.some(item => item.meta?.module === m.key))
    .map(m => ({
      label: m.title,
      key: m.key,
      icon: () =>
        h(
          NIconWrapper,
          {
            size: 28,
            borderRadius: 8,
            color: `${m.color}14`,
            iconColor: m.color,
            "aria-hidden": true
          },
          { default: () => h(m.icon, { width: 18, height: 18 }) }
        ),
      props:
        m.key === moduleStore.currentModule
          ? { style: { color: m.color, fontWeight: 600 } }
          : undefined
    }))
);

function handleSelect(key: string) {
  const moduleKey = key as AppModuleKey;
  moduleStore.setModule(moduleKey);
  const menus = wholeMenus.value.filter(
    item => item.meta?.module === moduleKey
  );
  const target = findFirstLeafPath(menus);
  if (target && !isUrl(target) && target !== route.path) router.push(target);
}

/** 刷新/直接输入 URL/登录跳转后，根据当前路由把模块同步回 store（不触发跳转，避免循环） */
watch(
  () => route.matched,
  matched => {
    // 从最深的匹配记录往浅找：所有布局内页面都挂在根路由 "/"（meta.module 为 cmdb）之下，
    // 从浅往深找会永远命中根记录而把模块重置回 cmdb
    const moduleKey = [...matched].reverse().find(r => r.meta?.module)?.meta
      ?.module as AppModuleKey;
    if (moduleKey && moduleKey !== moduleStore.currentModule) {
      moduleStore.setModule(moduleKey);
    }
  },
  { immediate: true }
);
</script>

<template>
  <n-dropdown
    trigger="click"
    placement="bottom-start"
    :theme-overrides="dropdownTheme"
    :options="options"
    @select="handleSelect"
  >
    <button
      type="button"
      class="module-trigger"
      :aria-label="`切换模块，当前为 ${currentModule.title}`"
      :style="{ color: currentModule.color }"
    >
      <component
        :is="currentModule.icon"
        width="22"
        height="22"
        aria-hidden="true"
      />
    </button>
  </n-dropdown>
</template>

<style scoped>
.module-trigger {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  margin-right: 8px;
  cursor: pointer;
  user-select: none;
  background: transparent;
  border: 0;
  border-radius: 8px;
  transition: background 0.15s;
}

.module-trigger:hover,
.module-trigger:focus-visible {
  background: color-mix(in srgb, currentColor 10%, transparent);
}
</style>
