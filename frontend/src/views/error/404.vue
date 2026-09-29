<script setup lang="ts">
import { useRouter } from "vue-router";
import noExist from "@/assets/status/404.svg?component";

defineOptions({
  name: "404"
});

const router = useRouter();
</script>

<template>
  <div class="error-page">
    <n-result status="404" title="404" description="抱歉，你访问的页面不存在">
      <template #icon>
        <noExist class="error-svg" />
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
