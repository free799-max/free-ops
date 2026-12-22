<script setup lang="ts">
// 注册本地图标（addIcon 过的图标才能在菜单中通过 IconifyIconOffline 渲染）
import "@/components/ReIcon/src/offlineIcon";
import { useUserStoreHook } from "@/store/modules/user";
import { useModuleStoreHook } from "@/store/modules/module";
import { useServiceTrees } from "@/store/modules/serviceTrees";
import { watch, computed, onMounted, onBeforeUnmount } from "vue";
import { useAppStoreHook } from "@/store/modules/app";

import LayNavbar from "./components/navbar/index.vue";
import LayContent from "./components/content/index.vue";
import LaySidebar from "./components/sidebar/index.vue";
import AgentChat from "@/components/AgentChat/index.vue";

const appStore = useAppStoreHook();

const moduleStore = useModuleStoreHook();
const serviceTrees = useServiceTrees();
const user = useUserStoreHook();
watch(
  () => user.username,
  () => serviceTrees.reset(),
  { immediate: true }
);
watch(
  () => [moduleStore.currentModule, user.username],
  () => {
    if (moduleStore.currentModule === "cmdb" && user.username)
      serviceTrees.load();
  },
  { immediate: true }
);

const isMobile = computed(() => appStore.getDevice === "mobile");
const drawerShow = computed(() => isMobile.value && appStore.sidebar.opened);

function onDrawerUpdate(show: boolean) {
  if (!show && appStore.sidebar.opened) appStore.toggleSideBar();
}

/**
 * 监听视口宽度，自适应切换设备与侧边栏状态
 * width <= 760 视为移动端（抽屉式侧边栏）
 * 760 < width <= 990 自动折叠侧边栏
 * width > 990 展开侧边栏（用户手动折叠过则保持）
 */
function handleResize() {
  const width = document.documentElement.clientWidth;
  appStore.setViewportSize({
    width,
    height: document.documentElement.clientHeight
  });
  if (width <= 760) {
    appStore.toggleDevice("mobile");
    if (appStore.sidebar.opened) appStore.toggleSideBar(false, "resize");
  } else {
    appStore.toggleDevice("desktop");
    if (width <= 990) {
      if (appStore.sidebar.opened) appStore.toggleSideBar(false, "resize");
    } else if (!appStore.sidebar.opened && !appStore.sidebar.isClickCollapse) {
      appStore.toggleSideBar(true, "resize");
    }
  }
}

onMounted(() => {
  handleResize();
  window.addEventListener("resize", handleResize);
});

onBeforeUnmount(() => {
  window.removeEventListener("resize", handleResize);
});
</script>

<template>
  <n-layout has-sider class="app-shell">
    <!-- 桌面端：固定侧边栏 -->
    <LaySidebar v-if="!isMobile" />
    <!-- 移动端：抽屉式侧边栏 -->
    <n-drawer
      v-else
      :show="drawerShow"
      :width="220"
      placement="left"
      @update:show="onDrawerUpdate"
    >
      <n-drawer-content
        :native-scrollbar="false"
        body-content-style="padding: 0"
      >
        <LaySidebar in-drawer />
      </n-drawer-content>
    </n-drawer>

    <n-layout class="app-main">
      <LayNavbar />
      <LayContent />
      <AgentChat />
    </n-layout>
  </n-layout>
</template>

<style scoped>
.app-shell {
  height: 100vh;
  background: var(--bg-page);
}

.app-main {
  display: flex;
  flex-direction: column;
  background: var(--bg-page);
}
</style>
