<script setup lang="ts">
import DefaultBindings from "../components/DefaultBindings.vue";

defineOptions({ name: "SecretDefaults" });
</script>

<template>
  <div class="page">
    <DefaultBindings />
  </div>
</template>

<style scoped>
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
  padding-top: 12px;
}
</style>
