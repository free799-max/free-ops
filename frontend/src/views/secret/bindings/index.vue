<script setup lang="ts">
import { ref } from "vue";
import BindingPanel from "../components/BindingPanel.vue";

defineOptions({ name: "SecretBindings" });

/**
 * 密钥列表「关联资源」跳转时暂存的预选密钥（与列表页约定同一 key），
 * 读取后立即删除；用 sessionStorage 而非 query 传值，避免同名路由产生重复页签
 */
function readPreset(): { secret_id: number | null; secret_name: string } {
  try {
    const raw = sessionStorage.getItem("secret-bindings-preset");
    if (!raw) return { secret_id: null, secret_name: "" };
    sessionStorage.removeItem("secret-bindings-preset");
    const v = JSON.parse(raw) || {};
    return {
      secret_id: v.secret_id ? Number(v.secret_id) : null,
      secret_name: v.secret_name || ""
    };
  } catch {
    return { secret_id: null, secret_name: "" };
  }
}

const preset = ref(readPreset());
</script>

<template>
  <div class="page">
    <BindingPanel
      :preset-secret-id="preset.secret_id"
      :preset-secret-name="preset.secret_name"
    />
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
