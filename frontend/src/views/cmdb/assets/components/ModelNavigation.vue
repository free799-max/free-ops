<script setup lang="ts">
import { computed, ref } from "vue";
import type { AssetModel } from "@/api/cmdb";
import { IconifyIconOffline } from "@/components/ReIcon";
import { groupAssetModels } from "@/utils/assetModels";
import { modelIconColor } from "../../models/modelIcons";
import SearchIcon from "~icons/ri/search-line";

const props = defineProps<{
  models: AssetModel[];
  current: AssetModel;
}>();
defineEmits<{ select: [model: AssetModel] }>();

const keyword = ref("");
const groups = computed(() => {
  const text = keyword.value.trim().toLowerCase();
  return groupAssetModels(
    props.models.filter(
      m =>
        m.name.toLowerCase().includes(text) ||
        m.code.toLowerCase().includes(text)
    )
  );
});
</script>

<template>
  <nav class="model-panel" aria-label="资产模型">
    <div class="panel-header">
      <b>资产模型</b>
      <n-input
        v-model:value="keyword"
        size="small"
        clearable
        placeholder="搜索模型"
        class="model-search"
      >
        <template #prefix><SearchIcon /></template>
      </n-input>
    </div>
    <div class="model-list">
      <section v-for="group in groups" :key="group.key">
        <div class="group-header">
          <b>{{ group.name }}</b>
          <span>{{ group.items.length }}</span>
        </div>
        <button
          v-for="model in group.items"
          :key="model.id"
          type="button"
          class="model-item"
          :aria-current="current.id === model.id"
          :title="`${model.name} · ${model.code}`"
          @click="$emit('select', model)"
        >
          <span class="model-icon">
            <IconifyIconOffline
              :icon="model.icon || 'ri:database-2-line'"
              :style="{ color: modelIconColor(model.icon) }"
            />
          </span>
          <span class="model-info">
            <b>{{ model.name }}</b>
            <span>{{ model.code }}</span>
          </span>
        </button>
      </section>
      <n-empty
        v-if="!groups.length"
        description="未找到匹配的模型"
        size="small"
      />
    </div>
  </nav>
</template>

<style scoped>
.model-panel {
  display: flex;
  flex-direction: column;
  width: clamp(210px, 16vw, 240px);
  padding: 16px 6px 16px 14px;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.panel-header {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin: 0 8px 12px 0;
  white-space: nowrap;
}

.model-search {
  width: 120px;
  min-width: 0;
}

.model-list {
  overflow-y: auto;
}

.model-list section {
  display: flex;
  flex-direction: column;
  padding-left: 4px;
  margin-bottom: 4px;
}

.group-header {
  display: flex;
  gap: 6px;
  align-items: baseline;
  padding: 6px 0;
}

.model-item {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 6px 8px;
  margin-bottom: 2px;
  font: inherit;
  color: inherit;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 8px;
  transition: background 0.15s;
}

.model-item:hover {
  background: var(--primary-light);
}

.model-item[aria-current="true"] {
  background: var(--primary-mid);
}

.model-item:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: -2px;
}

.model-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  font-size: 20px;
  background: var(--bg-page);
  border-radius: 8px;
}

.model-info {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.model-info > * {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.group-header span,
.model-info span {
  font-size: 12px;
  color: var(--text-muted);
}

@media (width <= 760px) {
  .model-panel {
    width: 100%;
    max-height: 32vh;
    padding: 12px;
  }

  .panel-header {
    margin: 0 0 8px;
  }
}
</style>
