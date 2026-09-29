<script setup lang="ts">
import { useRoute } from "vue-router";
import { ref, watch, onMounted, nextTick } from "vue";

defineOptions({
  name: "LayFrame"
});

const route = useRoute();
const loading = ref(true);
const frameSrc = ref<string>((route.meta?.frameSrc as string) ?? "");
const frameRef = ref<HTMLIFrameElement | null>(null);

function hideLoading() {
  loading.value = false;
}

watch(
  () => route.meta?.frameSrc,
  src => {
    if (src) {
      frameSrc.value = src as string;
      loading.value = true;
    }
  }
);

onMounted(() => {
  nextTick(() => {
    const iframe = frameRef.value;
    if (iframe) iframe.onload = hideLoading;
  });
});
</script>

<template>
  <div class="frame">
    <div v-if="loading" class="frame-loading">
      <n-spin size="medium" />
    </div>
    <iframe ref="frameRef" :src="frameSrc" class="frame-iframe" />
  </div>
</template>

<style scoped>
.frame {
  position: relative;
  width: 100%;
  height: calc(100vh - 96px - 28px);
  overflow: hidden;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.frame-loading {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}

.frame-iframe {
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  overflow: hidden;
  border: 0;
}
</style>
