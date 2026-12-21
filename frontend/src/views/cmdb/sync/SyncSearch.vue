<script setup lang="ts">
import { computed, ref } from "vue";
import { actions, statuses, type Source } from "@/api/cmdbSync";
import { categoryOf, type SyncFilters } from "./filters";

const props = defineProps<{
  section: string;
  providers: Record<string, string>;
  sources: Source[];
}>();
const emit = defineEmits<{ search: [filters: SyncFilters] }>();
const defaults: SyncFilters = {
  keyword: "",
  provider: null,
  source: null,
  status: null,
  trigger: null,
  diff: null,
  range: null
};
const draft = ref<SyncFilters>({ ...defaults });
const isSource = props.section === "sources";
const isReview = props.section === "review";
const placeholder = isSource
  ? "名称 / 平台 / 账号 / 地域"
  : "批次 / 数据源 / 发起人";
const options = (items: Record<string, string>) =>
  Object.entries(items).map(([value, label]) => ({ value, label }));
const configured = computed(() => new Set(props.sources.map(s => s.provider)));
const providerOptions = computed(() =>
  options(props.providers).filter(p => configured.value.has(p.value))
);
const sourceOptions = computed(() =>
  props.sources
    .filter(
      s =>
        props.section !== "discovery" || categoryOf(s.provider) === "physical"
    )
    .map(s => ({ value: s.id, label: s.name }))
);
const statusOptions = options(statuses);
const triggerOptions = options({ manual: "手动", cron: "定时" });
function search() {
  emit("search", { ...draft.value, keyword: draft.value.keyword?.trim() });
}
function reset() {
  draft.value = { ...defaults };
  search();
}
</script>
<template>
  <div class="toolbar" role="search" aria-label="查询条件">
    <div class="filters">
      <n-input
        v-model:value="draft.keyword"
        size="small"
        clearable
        maxlength="120"
        :placeholder="placeholder"
        class="keyword"
        @keyup.enter="search"
      />
      <template v-if="isSource">
        <n-select
          v-model:value="draft.provider"
          size="small"
          clearable
          placeholder="平台"
          :options="providerOptions"
        />
      </template>
      <template v-else>
        <n-select
          v-model:value="draft.source"
          filterable
          size="small"
          clearable
          placeholder="数据源"
          :options="sourceOptions"
        />
        <n-select
          v-if="isReview"
          v-model:value="draft.diff"
          size="small"
          clearable
          placeholder="差异类型"
          :options="options(actions)"
        />
      </template>
      <n-select
        v-if="!isSource"
        v-model:value="draft.trigger"
        size="small"
        clearable
        placeholder="触发方式"
        :options="triggerOptions"
      />
      <n-select
        v-if="!isReview && !isSource"
        v-model:value="draft.status"
        size="small"
        clearable
        placeholder="状态"
        :options="statusOptions"
      />
      <n-date-picker
        v-if="!isSource"
        v-model:value="draft.range"
        type="daterange"
        size="small"
        clearable
        start-placeholder="发起日期"
        end-placeholder="结束日期"
      />
    </div>
    <div class="actions">
      <n-space :size="8" :wrap="false">
        <n-button size="small" type="primary" @click="search">查询</n-button>
        <n-button size="small" @click="reset">重置</n-button>
      </n-space>
      <slot />
    </div>
  </div>
</template>
<style scoped>
@container (width < 640px) {
  .toolbar .filters {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    width: 100%;
  }

  .filters .keyword,
  .filters .n-date-picker {
    grid-column: 1 / -1;
    width: 100%;
  }

  .filters .n-select {
    width: 100%;
  }
}

.toolbar,
.filters,
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.toolbar {
  margin-bottom: 12px;
  container-type: inline-size;
}

.filters {
  min-width: 0;
}

/* 空间不足时两组按钮一起换行，查询靠左，页面操作靠右。 */
.actions {
  flex: auto;
  justify-content: space-between;
}

.keyword {
  width: clamp(180px, 20cqi, 220px);
}

.n-select {
  width: clamp(105px, 9.5cqi, 140px);
}

.n-date-picker {
  width: clamp(224px, 20cqi, 240px);
}
</style>
