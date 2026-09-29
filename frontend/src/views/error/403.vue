<script setup lang="ts">
import { useRouter } from "vue-router";
import noAccess from "@/assets/status/403.svg?component";

defineOptions({
  name: "403"
});

const router = useRouter();
</script>

<template>
  <div class="error-page">
    <n-result status="403" title="403" description="抱歉，你无权访问该页面">
      <template #icon>
        <noAccess class="error-svg" />
      </template>
      <template #footer>
        <n-button type="primary" size="large" @click="router.push('/')">
          返回首页
        </n-button>
      </template>
    </n-result>
  </div>
</template>

<style scoped>
.error-page {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  min-height: 100%;
  padding: 32px 16px;
  background: var(--bg-page);
}

.error-svg {
  width: 320px;
  max-width: 80vw;
  height: auto;
}

.main-content {
  margin: 0 !important;
}
</style>
