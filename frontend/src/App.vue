<template>
  <n-config-provider
    :locale="zhCN"
    :date-locale="dateZhCN"
    :theme-overrides="themeOverrides"
  >
    <n-message-provider>
      <n-dialog-provider>
        <router-view />
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>

<script setup lang="ts">
import { zhCN, dateZhCN } from "naive-ui";
import type { GlobalThemeOverrides } from "naive-ui";

/** 组件主色对齐项目主题色 --primary: #4F46E5 */
const themeOverrides: GlobalThemeOverrides = {
  common: {
    primaryColor: "#4F46E5",
    primaryColorHover: "#6366F1",
    primaryColorPressed: "#4338CA",
    primaryColorSuppl: "#4F46E5"
  },
  Radio: {
    buttonColorActive: "#4F46E5",
    buttonTextColorActive: "#FFFFFF",
    buttonBorderColorActive: "#4F46E5"
  }
};
</script>
