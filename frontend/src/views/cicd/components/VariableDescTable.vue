<script setup lang="ts">
import { message } from "@/utils/message";
import { copyText } from "@/utils/copy";

defineOptions({ name: "VariableDescTable" });

defineProps<{
  /** 变量说明项：变量名 + 含义 */
  items: Array<{ name: string; desc: string }>;
}>();

async function copyVarRef(name: string) {
  const ok = await copyText(`\${${name}}`);
  if (ok) {
    message(`已复制 \${${name}}`, { type: "success", duration: 1200 });
  } else {
    message("复制失败", { type: "warning" });
  }
}
</script>

<template>
  <div class="desc-table">
    <div v-for="item in items" :key="item.name" class="desc-row">
      <code class="desc-name" title="点击复制" @click="copyVarRef(item.name)">
        ${{ "{" + item.name + "}" }}
      </code>
      <span class="desc-text">{{ item.desc }}</span>
    </div>
  </div>
</template>

<style scoped>
.desc-table {
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
  background: #fff;
}

.desc-row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 6px 12px;
  font-size: 12px;
}

.desc-row + .desc-row {
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.desc-name {
  flex-shrink: 0;
  width: 170px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: var(--primary-color, #18a058);
  cursor: pointer;
}

.desc-text {
  opacity: 0.85;
}
</style>
