<script setup lang="ts">
import { useRouter } from "vue-router";
import noServer from "@/assets/status/500.svg?component";

defineOptions({
  name: "500"
});

const router = useRouter();
</script>

<template>
  <div class="error-page">
    <n-result status="500" title="500" description="抱歉，服务器出错了">
      <template #icon>
        <noServer class="error-svg" />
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
