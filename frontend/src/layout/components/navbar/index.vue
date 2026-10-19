<script setup lang="ts">
import { NIcon } from "naive-ui";
import { useFullscreen } from "@vueuse/core";
import { computed, h } from "vue";
import { useRouter } from "vue-router";
import { isAllEmpty } from "@pureadmin/utils";
import { useAppStoreHook } from "@/store/modules/app";
import { useUserStoreHook } from "@/store/modules/user";
import type { DropdownOption } from "naive-ui";

import LayTags from "../tags/index.vue";
import ModuleSwitch from "../module-switch/index.vue";
import NotifyBell from "./notify-bell.vue";

import Fold from "~icons/ri/menu-fold-line";
import Unfold from "~icons/ri/menu-unfold-line";
import Fullscreen from "~icons/ri/fullscreen-fill";
import ExitFullscreen from "~icons/ri/fullscreen-exit-fill";
import ArrowDown from "~icons/ri/arrow-down-s-line";
import ProfileIcon from "~icons/ri/user-settings-line";
import LogoutIcon from "~icons/ri/logout-box-r-line";

const router = useRouter();
const appStore = useAppStoreHook();
const userStore = useUserStoreHook();
const { isFullscreen, toggle } = useFullscreen();

const isMobile = computed(() => appStore.getDevice === "mobile");
const collapsed = computed(() => !appStore.getSidebarStatus);

/** 昵称（如果昵称为空则显示用户名） */
const username = computed(() =>
  isAllEmpty(userStore?.nickname) ? userStore?.username : userStore?.nickname
);

const avatarLetter = computed(() =>
  (username.value || "U").charAt(0).toUpperCase()
);

const userOptions: DropdownOption[] = [
  {
    label: "个人中心",
    key: "profile",
    icon: () => h(NIcon, null, { default: () => h(ProfileIcon) })
  },
  {
    label: "退出登录",
    key: "logout",
    icon: () => h(NIcon, null, { default: () => h(LogoutIcon) })
  }
];

function handleUserSelect(key: string) {
  if (key === "logout") userStore.logOut();
  else if (key === "profile") router.push("/profile");
}
</script>

<template>
  <n-layout-header class="app-header">
    <!-- 折叠按钮：桌面端用侧边栏底部那个，仅移动端保留（用于展开抽屉） -->
    <span v-if="isMobile" class="header-btn" @click="appStore.toggleSideBar()">
      <IconifyIconOffline :icon="collapsed ? Unfold : Fold" />
    </span>

    <ModuleSwitch />

    <div class="nav-tags">
      <LayTags />
    </div>

    <div class="header-right">
      <!-- 工单通知 -->
      <NotifyBell />

      <!-- 全屏切换 -->
      <n-tooltip>
        <template #trigger>
          <span class="header-btn" @click="toggle()">
            <IconifyIconOffline
              :icon="isFullscreen ? ExitFullscreen : Fullscreen"
            />
          </span>
        </template>
        {{ isFullscreen ? "退出全屏" : "全屏" }}
      </n-tooltip>

      <!-- 用户下拉 -->
      <n-dropdown
        trigger="click"
        placement="bottom-end"
        :options="userOptions"
        @select="handleUserSelect"
      >
        <div class="user-trigger">
          <span class="user-avatar">{{ avatarLetter }}</span>
          <span v-if="!isMobile" class="user-name">{{ username }}</span>
          <IconifyIconOffline :icon="ArrowDown" class="user-arrow" />
        </div>
      </n-dropdown>
    </div>
  </n-layout-header>
</template>

<style scoped>
.app-header {
  z-index: 20;
  display: flex;
  align-items: center;
  width: auto;
  height: 48px;
  padding: 0 16px;
  margin: 12px 16px 0;
  background: #fff;
  border-radius: 24px;
  box-shadow: 0 1px 4px rgba(0, 21, 41, 0.08);
}

.header-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  margin-right: 8px;
  font-size: 18px;
  color: var(--text-secondary);
  cursor: pointer;
  border-radius: 8px;
  transition:
    background 0.15s,
    color 0.15s;
}

.header-btn:hover {
  color: var(--primary);
  background: var(--primary-light);
}

.nav-tags {
  flex: 1;
  min-width: 0;
  margin-right: 12px;
  overflow: hidden;
}

.nav-tags :deep(.tags-bar) {
  height: 100%;
  padding: 0;
  background: transparent;
}

/* 与模块切换器在同一水平线上：去掉标签轨道的顶部偏移，使标签在头部栏内垂直居中 */
.nav-tags :deep(.tags-track) {
  padding-top: 0;
}

.header-right {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.user-trigger {
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 42px;
  padding: 5px 10px 5px 5px;
  cursor: pointer;
  user-select: none;
  border-radius: 24px;
  transition: background 0.15s;
}

.user-trigger:hover {
  background: var(--primary-light);
}

.user-avatar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  font-size: 13px;
  font-weight: 700;
  color: #fff;
  background: var(--primary);
  border-radius: 50%;
}

.user-name {
  max-width: 80px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 500;
  line-height: 1;
  color: var(--text-secondary);
  white-space: nowrap;
}

.user-arrow {
  font-size: 12px;
  color: var(--text-muted);
}
</style>
