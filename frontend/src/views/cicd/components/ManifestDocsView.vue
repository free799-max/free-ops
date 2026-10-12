<script setup lang="ts">
import { ref } from "vue";
import type { AppManifestDoc } from "@/api/cicd";
import ShellEditor from "@/components/ShellEditor/index.vue";
import { IconifyIconOnline } from "@/components/ReIcon";

defineOptions({ name: "ManifestDocsView" });

defineProps<{
  docs: AppManifestDoc[];
  /** 是否显示每个资源的编辑按钮 */
  editable?: boolean;
}>();

const emit = defineEmits<{
  edit: [index: number];
}>();

/** 展开的资源索引，默认全部折叠，每条单独展开/收起 */
const expanded = ref<Set<number>>(new Set());

function toggle(i: number) {
  const next = new Set(expanded.value);
  if (next.has(i)) {
    next.delete(i);
  } else {
    next.add(i);
  }
  expanded.value = next;
}
</script>

<template>
  <div class="docs-view">
    <n-empty
      v-if="!docs.length"
      description="暂无资源，从模板渲染后生成"
      size="small"
      style="padding: 24px 0"
    />
    <div v-for="(doc, i) in docs" :key="i" class="doc-card">
      <div class="doc-head" @click="toggle(i)">
        <IconifyIconOnline
          class="doc-arrow"
          :class="{ open: expanded.has(i) }"
          icon="ri:arrow-right-s-line"
        />
        <span class="doc-kind">{{ doc.kind || "Unknown" }}</span>
        <span class="doc-name">{{ doc.name || "-" }}</span>
        <n-button
          v-if="editable"
          size="tiny"
          type="primary"
          secondary
          @click.stop="emit('edit', i)"
        >
          编辑
        </n-button>
      </div>
      <ShellEditor
        v-if="expanded.has(i)"
        :model-value="doc.yaml"
        readonly
        lang="yaml"
        :label="doc.kind || 'YAML'"
        height="auto"
      />
    </div>
  </div>
</template>

<style scoped>
.docs-view {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.doc-card {
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.doc-head {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 12px;
  cursor: pointer;
  background: rgba(250, 250, 252, 0.8);
  border-bottom: 1px solid transparent;
  transition: background 0.15s;
}

.doc-head:hover {
  background: rgba(243, 243, 247, 0.9);
}

.doc-arrow {
  flex-shrink: 0;
  font-size: 14px;
  color: #999;
  transition: transform 0.2s;
}

.doc-arrow.open {
  transform: rotate(90deg);
}

.doc-kind {
  font-size: 12px;
  font-weight: 600;
  color: var(--primary-color, #18a058);
}

.doc-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  white-space: nowrap;
  opacity: 0.75;
}
</style>
