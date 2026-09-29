<script setup lang="ts">
import { computed } from "vue";
import { useRoute } from "vue-router";

import IconConstruction from "~icons/ri/tools-line";

defineOptions({
  name: "UnderConstruction"
});

const route = useRoute();
const title = computed(() => (route.meta?.title as string) || "当前页面");
</script>

<template>
  <div class="page under-construction">
    <n-result status="info" :title="`${title} 功能建设中`">
      <template #icon>
        <n-icon :size="64" color="var(--primary)">
          <IconConstruction />
        </n-icon>
      </template>
      <template #default>
        <p class="desc">该模块正在开发中，敬请期待。</p>
      </template>
    </n-result>
  </div>
</template>

<style scoped>
.under-construction {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: calc(100vh - 160px);
}

.desc {
  font-size: 13px;
  color: var(--text-muted);
}
</style>
