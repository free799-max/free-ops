<script setup lang="ts">
import { computed } from "vue";
import { getConfig } from "@/config";
import { usePermissionStoreHook } from "@/store/modules/permission";

/** 是否开启页面缓存（platform-config.json 的 KeepAlive） */
const isKeepAlive = computed(() => getConfig()?.KeepAlive);

/** keep-alive 缓存名单：路由 name 列表（由路由守卫与标签页关闭动作维护） */
const cachePageList = computed(() => usePermissionStoreHook().cachePageList);
</script>

<template>
  <n-layout-content
    class="app-content"
    content-style="padding: 12px 16px 16px; background: var(--bg-page)"
  >
    <router-view v-slot="{ Component, route }">
      <transition name="fade" mode="out-in" appear>
        <keep-alive v-if="isKeepAlive" :include="cachePageList">
          <component :is="Component" :key="route.fullPath" />
        </keep-alive>
        <component :is="Component" v-else :key="route.fullPath" />
      </transition>
    </router-view>
  </n-layout-content>
</template>

<style scoped>
.app-content {
  flex: 1;
  overflow: hidden;
}

.fade-enter-active,
.fade-leave-active {
  transition: opacity 0.18s ease;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
}
</style>
