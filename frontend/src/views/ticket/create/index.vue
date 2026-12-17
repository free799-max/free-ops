<script setup lang="ts">
import { computed, onMounted, ref, shallowRef } from "vue";
import { useRouter } from "vue-router";
import { NButton, NEmpty, NIcon, NInput, NSpin } from "naive-ui";
import Search from "~icons/ri/search-line";
import ArrowRight from "~icons/ri/arrow-right-line";
import Incident from "~icons/ri/alarm-warning-line";
import Problem from "~icons/ri/bug-line";
import Change from "~icons/ri/git-pull-request-line";
import Release from "~icons/ri/rocket-2-line";
import Service from "~icons/ri/customer-service-2-line";
import Access from "~icons/ri/shield-keyhole-line";
import Other from "~icons/ri/apps-2-line";
import Workflow from "~icons/ri/flow-chart";
import Flag from "~icons/ri/flag-line";
import {
  CATEGORY_LABELS,
  PRIORITY_LABELS,
  ticketTypes,
  type TicketCategory,
  type TicketType
} from "@/api/ticket";
import TicketFormDrawer from "./TicketFormDrawer.vue";

defineOptions({ name: "TicketCreate" });

const router = useRouter();
const categoryIcons = {
  incident: Incident,
  problem: Problem,
  change: Change,
  release: Release,
  service_request: Service,
  access: Access,
  other: Other
};
const loading = ref(true);
const failed = ref(false);
const types = shallowRef<TicketType[]>([]);
const keyword = ref("");
const category = ref<TicketCategory | null>(null);
const selected = shallowRef<TicketType | null>(null);

// 以配置的排序为准，分类按其中第一个工单类型的顺序展示。
const groups = computed(() => {
  const byCategory = new Map<TicketCategory, TicketType[]>();
  for (const item of types.value) {
    const items = byCategory.get(item.category) ?? [];
    items.push(item);
    byCategory.set(item.category, items);
  }
  return Array.from(byCategory, ([key, items]) => ({
    key,
    label: CATEGORY_LABELS[key] || items[0].category_label || key,
    items
  }));
});

const visibleGroups = computed(() => {
  const query = keyword.value.trim().toLowerCase();
  const filtered = groups.value.filter(
    group => !category.value || group.key === category.value
  );
  if (!query) return filtered;
  return filtered
    .map(group => ({
      ...group,
      items: group.items.filter(item =>
        [group.label, item.name, item.code, item.description]
          .join(" ")
          .toLowerCase()
          .includes(query)
      )
    }))
    .filter(group => group.items.length);
});

function resetFilters() {
  keyword.value = "";
  category.value = null;
}

async function loadTypes() {
  loading.value = true;
  failed.value = false;
  try {
    const items: TicketType[] = [];
    for (let page = 1; ; page++) {
      const { data } = await ticketTypes.list({
        page,
        page_size: 200,
        is_active: true,
        ordering: "sort,id"
      });
      items.push(...data.list);
      if (!data.list.length || items.length >= data.total) break;
    }
    types.value = items.filter(item => item.is_active);
  } catch {
    failed.value = true;
  } finally {
    loading.value = false;
  }
}

onMounted(loadTypes);
</script>

<template>
  <div class="catalog">
    <header class="catalog-header">
      <h1>提交工单</h1>
      <p>选择需要的服务，填写并提交工单。</p>
      <n-input
        v-model:value="keyword"
        class="search"
        size="large"
        clearable
        placeholder="搜索工单类型、分类或描述"
        :input-props="{ 'aria-label': '搜索工单类型、分类或描述' }"
      >
        <template #prefix>
          <n-icon :size="18"><Search /></n-icon>
        </template>
      </n-input>
    </header>

    <div v-if="loading" class="state"><n-spin size="large" /></div>
    <n-empty v-else-if="failed" class="state" description="工单类型加载失败">
      <template #extra>
        <n-button @click="loadTypes">重新加载</n-button>
      </template>
    </n-empty>
    <n-empty
      v-else-if="!types.length"
      class="state"
      description="暂无启用的工单类型"
    >
      <template #extra>
        <n-button @click="router.push('/ticket/config')">前往工单配置</n-button>
      </template>
    </n-empty>
    <template v-else>
      <div class="filters" role="group" aria-label="工单分类">
        <button
          type="button"
          :aria-pressed="!category"
          @click="category = null"
        >
          全部 <span>{{ types.length }}</span>
        </button>
        <button
          v-for="group in groups"
          :key="group.key"
          type="button"
          :aria-pressed="category === group.key"
          @click="category = group.key"
        >
          {{ group.label }} <span>{{ group.items.length }}</span>
        </button>
      </div>

      <n-empty
        v-if="!visibleGroups.length"
        class="state"
        description="没有匹配的工单类型"
      >
        <template #extra>
          <n-button @click="resetFilters">清除筛选</n-button>
        </template>
      </n-empty>
      <div v-else class="groups">
        <section
          v-for="group in visibleGroups"
          :key="group.key"
          class="category"
          :class="[group.key, { multiple: group.items.length > 1 }]"
        >
          <h2>
            <span class="category-icon">
              <component
                :is="categoryIcons[group.key] || Other"
                aria-hidden="true"
              />
            </span>
            {{ group.label }}
            <small>{{ group.items.length }} 项</small>
          </h2>
          <button
            v-for="item in group.items"
            :key="item.id"
            class="type-card"
            type="button"
            aria-haspopup="dialog"
            @click="selected = item"
          >
            <strong>{{ item.name }}</strong>
            <span v-if="item.description" class="description">{{
              item.description
            }}</span>
            <span class="meta">
              <span
                ><Workflow aria-hidden="true" />{{
                  item.workflow_name || "无需审批"
                }}</span
              >
              <span
                ><Flag aria-hidden="true" />默认优先级 ·
                {{ PRIORITY_LABELS[item.default_priority] }}</span
              >
            </span>
            <span class="action" aria-hidden="true"><ArrowRight /></span>
          </button>
        </section>
      </div>
    </template>

    <TicketFormDrawer
      v-if="selected"
      :type="selected"
      @closed="selected = null"
    />
  </div>
</template>

<style scoped>
.catalog {
  max-width: 1400px;
  margin: 0 auto;
  container-type: inline-size;
  color: var(--text-primary);
}

.catalog-header {
  padding: 24px 32px;
  background:
    url("./ticket-banner.svg") right 6% center / min(38%, 378px) auto no-repeat,
    linear-gradient(108deg, var(--bg-card) 12%, #f2f3ff 64%, #e2e7ff);
  border: 1px solid var(--border);
  border-radius: var(--db-radius-card);
}

h1 {
  font-size: 24px;
  line-height: 1.4;
}

.catalog-header p {
  margin: 4px 0 16px;
  font-size: 14px;
  color: var(--db-text-secondary);
}

.search {
  --n-border-radius: 10px !important;
  width: min(100%, 460px);
  box-shadow: var(--shadow-md);
}

.search .n-icon {
  color: var(--text-secondary);
}

.state {
  display: flex;
  justify-content: center;
  min-height: 250px;
  padding: 72px 0;
}

.filters {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 20px 0 16px;
}

button {
  font: inherit;
  color: inherit;
  cursor: pointer;
  background: none;
  border: 0;
  transition:
    background-color 0.16s,
    color 0.16s;
}

button:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: -2px;
}

.filters button {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  padding: 8px 16px;
  font-size: 14px;
  line-height: 20px;
  color: var(--db-text-body);
  background: var(--bg-card);
  border: 1px solid var(--db-border);
  border-radius: 20px;
}

.filters button:hover {
  color: var(--primary);
  border-color: currentColor;
}

.filters button[aria-pressed="true"] {
  color: white;
  outline-offset: 2px;
  background: var(--primary);
  border-color: var(--primary);
}

.filters span {
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  opacity: 0.85;
}

.groups {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  align-items: start;
}

.category {
  --accent: var(--primary);

  overflow: hidden;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--db-radius-card);
  box-shadow: var(--db-shadow-card);
}

@container (width > 760px) {
  .category.multiple:only-child {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-column: 1 / -1;
  }

  .category.multiple:only-child h2 {
    grid-column: 1 / -1;
  }

  .category.multiple:only-child .type-card:nth-of-type(even) {
    border-left: 1px solid var(--db-border-light);
  }
}

.incident {
  --accent: var(--db-error);
}

.problem {
  --accent: #d97706;
}

.change {
  --accent: #2563eb;
}

.release {
  --accent: #0891b2;
}

.access {
  --accent: var(--db-purple);
}

.service_request {
  --accent: #059669;
}

.other {
  --accent: var(--db-text-secondary);
}

h2 {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 14px 20px;
  font-size: 16px;
  background: linear-gradient(
    100deg,
    color-mix(in srgb, var(--accent) 6%, transparent),
    transparent
  );
}

.category-icon,
.action {
  display: inline-grid;
  flex-shrink: 0;
  place-items: center;
  width: 34px;
  height: 34px;
  font-size: 20px;
  color: var(--accent);
  background: color-mix(in srgb, var(--accent) 12%, transparent);
  border-radius: 10px;
}

small {
  margin-left: auto;
  font-size: 12px;
  font-weight: 400;
  color: var(--text-secondary);
}

.type-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 5px;
  width: 100%;
  padding: 16px 68px 18px 22px;
  text-align: left;
  overflow-wrap: anywhere;
  border-top: 1px solid var(--db-border-light);
}

.type-card:is(:hover, :focus-visible) {
  color: var(--primary);
  background: var(--db-primary-mist);
}

.type-card strong {
  font-size: 16px;
  font-weight: 600;
}

.description {
  font-size: 13px;
  line-height: 1.6;
  color: var(--db-text-body);
}

.meta {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 18px;
  margin-top: 8px;
  font-size: 12px;
  color: var(--text-secondary);
}

.meta span {
  display: flex;
  gap: 5px;
  align-items: center;
}

.meta svg {
  flex-shrink: 0;
  font-size: 15px;
}

.action {
  position: absolute;
  top: 50%;
  right: 20px;
  font-size: 18px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 50%;
  transform: translateY(-50%);
}

.type-card:is(:hover, :focus-visible) .action {
  color: white;
  background: var(--primary);
}

@container (max-width: 760px) {
  .catalog-header {
    padding: 20px;
    background-position:
      right top,
      center;
    background-size:
      180px auto,
      cover;
  }

  .groups {
    grid-template-columns: minmax(0, 1fr);
  }
}

@container (max-width: 440px) {
  .catalog-header {
    padding: 16px;
    background-size:
      110px auto,
      cover;
  }

  h1 {
    font-size: 20px;
  }

  .catalog-header p {
    max-width: calc(100% - 76px);
    font-size: 13px;
  }

  .filters button {
    padding: 7px 12px;
  }

  .type-card {
    padding: 14px 54px 16px 16px;
  }

  .action {
    right: 12px;
  }

  h2 {
    padding: 12px 16px;
  }
}

@media (prefers-reduced-motion: reduce) {
  button {
    transition: none;
  }
}
</style>
