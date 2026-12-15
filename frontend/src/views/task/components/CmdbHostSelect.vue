<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { NButton, NIcon, NInput, NPopover, NVirtualList } from "naive-ui";
import type { InputInst } from "naive-ui";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  getTaskHostOptions,
  type TaskHostOption,
  type TaskHostTarget
} from "@/api/task";

defineOptions({ name: "CmdbHostSelect" });

const props = withDefaults(
  defineProps<{
    value?: TaskHostTarget[];
    placeholder?: string;
    disabled?: boolean;
    size?: "small" | "medium" | "large";
  }>(),
  {
    value: () => [],
    placeholder: "选择 CMDB 主机",
    disabled: false,
    size: "medium"
  }
);

const emit = defineEmits<{
  "update:value": [value: TaskHostTarget[]];
}>();

const RESOURCE_GROUPS: Array<{
  resource: TaskHostTarget["resource"];
  label: string;
}> = [
  { resource: "vm", label: "虚拟机" },
  { resource: "physical_machine", label: "物理机" },
  { resource: "cloud_vm", label: "云主机" }
];

const PAGE_SIZE = 20;
const MAX_TAGS = 4;

const SearchIcon = useRenderIcon("ri:search-line");
const ChevronIcon = useRenderIcon("ri:arrow-down-s-line");
const ClearIcon = useRenderIcon("ri:close-circle-fill");
const CheckIcon = useRenderIcon("ri:check-line");

const fieldRef = ref<HTMLElement | null>(null);
const searchRef = ref<InputInst | null>(null);
const show = ref(false);
const panelWidth = ref(360);
const keyword = ref("");

let searchTimer: ReturnType<typeof setTimeout> | undefined;

function optionValue(target: TaskHostTarget) {
  return `${target.resource}:${target.value}`;
}

/** 本地副本：连续点击时不必等待父组件回传 props，避免漏选 */
const selected = ref<TaskHostTarget[]>([...props.value]);
watch(
  () => props.value,
  value => {
    selected.value = [...value];
  },
  { deep: true }
);

function commit(next: TaskHostTarget[]) {
  selected.value = next;
  emit("update:value", next);
}

const selectedKeys = computed(() => new Set(selected.value.map(optionValue)));

interface GroupState {
  resource: TaskHostTarget["resource"];
  label: string;
  hosts: TaskHostOption[];
  total: number;
  loading: boolean;
  loaded: boolean;
  error: string;
}

const groupStates = ref<GroupState[]>(
  RESOURCE_GROUPS.map(group => ({
    ...group,
    hosts: [],
    total: 0,
    loading: false,
    loaded: false,
    error: ""
  }))
);
const groupSeq = new Map<string, number>();

interface HostGroup {
  resource: TaskHostTarget["resource"];
  label: string;
  hosts: TaskHostOption[];
  pageHosts: TaskHostOption[];
  total: number;
  loading: boolean;
  loaded: boolean;
  error: string;
  allSelected: boolean;
  hasMore: boolean;
}

const groups = computed<HostGroup[]>(() => {
  const searching = Boolean(keyword.value.trim());
  return groupStates.value
    .map(state => {
      const pageKeys = new Set(state.hosts.map(optionValue));
      const extras = searching
        ? []
        : selected.value.filter(
            target =>
              target.resource === state.resource &&
              !pageKeys.has(optionValue(target))
          );
      return {
        ...state,
        hosts: [...extras, ...state.hosts],
        pageHosts: state.hosts,
        allSelected:
          state.hosts.length > 0 && state.hosts.every(host => isSelected(host)),
        hasMore: state.hosts.length < state.total
      };
    })
    .filter(group => group.loading || group.error || group.total > 0);
});

type FlatItem =
  | { type: "group"; key: string; group: HostGroup }
  | { type: "host"; key: string; host: TaskHostOption }
  | { type: "more"; key: string; group: HostGroup }
  | { type: "status"; key: string; text: string };

const flatItems = computed<FlatItem[]>(() => {
  const rows: FlatItem[] = [];
  for (const group of groups.value) {
    rows.push({ type: "group", key: `group:${group.resource}`, group });
    for (const host of group.hosts) {
      rows.push({ type: "host", key: optionValue(host), host });
    }
    if (group.error) {
      rows.push({
        type: "status",
        key: `error:${group.resource}`,
        text: group.error
      });
    } else if (group.loading && !group.pageHosts.length) {
      rows.push({
        type: "status",
        key: `loading:${group.resource}`,
        text: "加载中…"
      });
    } else if (group.hasMore) {
      rows.push({ type: "more", key: `more:${group.resource}`, group });
    }
  }
  return rows;
});

const totalMatches = computed(() =>
  groupStates.value.reduce((sum, group) => sum + group.total, 0)
);
const anyLoading = computed(() =>
  groupStates.value.some(group => group.loading)
);

function groupCountText(group: HostGroup) {
  if (!group.total) return "";
  return group.pageHosts.length < group.total
    ? `${group.pageHosts.length}/${group.total}`
    : `${group.total} 台`;
}

function groupActionText(group: HostGroup) {
  if (group.allSelected) {
    return group.hasMore ? "取消已加载" : "取消全选";
  }
  return group.hasMore ? "全选已加载" : "全选";
}

const tags = computed(() =>
  selected.value.map(target => {
    const isNamed = Boolean(target.label) && target.label !== target.value;
    return {
      key: optionValue(target),
      target,
      name: isNamed ? target.label : target.value,
      address: isNamed ? target.value : ""
    };
  })
);

const visibleTags = computed(() => tags.value.slice(0, MAX_TAGS));
const hiddenTagCount = computed(() =>
  Math.max(0, tags.value.length - MAX_TAGS)
);

function isSelected(host: TaskHostOption) {
  return selectedKeys.value.has(optionValue(host));
}

function toggleHost(host: TaskHostOption) {
  const key = optionValue(host);
  const next = selectedKeys.value.has(key)
    ? selected.value.filter(item => optionValue(item) !== key)
    : [
        ...selected.value,
        { resource: host.resource, value: host.value, label: host.label }
      ];
  commit(next);
}

function toggleGroup(resource: string) {
  const group = groups.value.find(item => item.resource === resource);
  if (!group || !group.pageHosts.length) return;
  if (group.allSelected) {
    const keys = new Set(group.pageHosts.map(optionValue));
    commit(selected.value.filter(item => !keys.has(optionValue(item))));
    return;
  }
  const next = [...selected.value];
  for (const host of group.pageHosts) {
    if (!selectedKeys.value.has(optionValue(host))) {
      next.push({
        resource: host.resource,
        value: host.value,
        label: host.label
      });
    }
  }
  commit(next);
}

function removeTarget(target: TaskHostTarget) {
  const key = optionValue(target);
  commit(selected.value.filter(item => optionValue(item) !== key));
}

function clearAll() {
  commit([]);
}

function findGroup(resource: string) {
  return groupStates.value.find(group => group.resource === resource);
}

/** 只取一页，翻页由用户触发，避免一次性下发全部主机 */
async function loadGroup(resource: string, offset = 0) {
  const group = findGroup(resource);
  if (!group) return;
  const seq = (groupSeq.get(resource) || 0) + 1;
  groupSeq.set(resource, seq);
  group.loading = true;
  try {
    const res = await getTaskHostOptions({
      resource: group.resource,
      search: keyword.value.trim() || undefined,
      offset,
      limit: PAGE_SIZE
    });
    if (groupSeq.get(resource) !== seq) return;
    const page = res.data;
    const seen = new Set(group.hosts.map(optionValue));
    const items = (page?.items || []).filter(
      item => !seen.has(optionValue(item))
    );
    group.hosts = offset === 0 ? items : [...group.hosts, ...items];
    group.total = page?.total ?? group.hosts.length;
    group.error = "";
  } catch (e: any) {
    if (groupSeq.get(resource) !== seq) return;
    group.error = e?.message || "加载 CMDB 主机失败";
  } finally {
    if (groupSeq.get(resource) === seq) {
      group.loading = false;
      group.loaded = true;
    }
  }
}

function loadAll() {
  for (const group of groupStates.value) {
    group.hosts = [];
    group.total = 0;
    group.loaded = false;
    group.error = "";
    loadGroup(group.resource, 0);
  }
}

function loadMore(resource: string) {
  const group = findGroup(resource);
  if (!group || group.loading) return;
  loadGroup(resource, group.hosts.length);
}

function onKeywordInput() {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadAll, 250);
}

function onShowChange(value: boolean) {
  show.value = value;
  if (!value) {
    clearTimeout(searchTimer);
    return;
  }
  panelWidth.value = Math.min(
    Math.max(fieldRef.value?.offsetWidth || 0, 360),
    520
  );
  keyword.value = "";
  loadAll();
  nextTick(() => searchRef.value?.focus());
}

function onOpen() {
  if (props.disabled) return;
  onShowChange(true);
}

onBeforeUnmount(() => clearTimeout(searchTimer));
</script>

<template>
  <div class="cmdb-host-select">
    <n-popover
      v-model:show="show"
      trigger="click"
      placement="bottom-start"
      :show-arrow="false"
      :disabled="disabled"
      raw
      :style="{ padding: '0', background: 'transparent', boxShadow: 'none' }"
      @update:show="onShowChange"
    >
      <template #trigger>
        <div
          ref="fieldRef"
          class="host-field"
          :class="[
            `host-field--${size}`,
            { 'host-field--open': show, 'host-field--disabled': disabled }
          ]"
          role="combobox"
          :aria-expanded="show"
          tabindex="0"
          @keydown.enter.prevent="onOpen"
        >
          <div v-if="tags.length" class="host-field__tags">
            <span
              v-for="tag in visibleTags"
              :key="tag.key"
              class="host-tag"
              :title="`${tag.target.label}（${tag.target.value}）`"
            >
              <span class="host-tag__name">{{ tag.name }}</span>
              <span v-if="tag.address" class="host-tag__ip">{{
                tag.address
              }}</span>
              <button
                v-if="!disabled"
                type="button"
                class="host-tag__close"
                aria-label="移除主机"
                @click.stop="removeTarget(tag.target)"
              >
                ✕
              </button>
            </span>
            <span
              v-if="hiddenTagCount"
              class="host-tag host-tag--more"
              :title="`还有 ${hiddenTagCount} 台主机`"
            >
              +{{ hiddenTagCount }}
            </span>
          </div>
          <span v-else class="host-field__placeholder">{{ placeholder }}</span>
          <span class="host-field__suffix">
            <n-icon
              v-if="selected.length && !disabled"
              class="host-field__clear"
              :component="ClearIcon"
              @click.stop="clearAll"
            />
            <n-icon
              class="host-field__arrow"
              :class="{ 'host-field__arrow--open': show }"
              :component="ChevronIcon"
            />
          </span>
        </div>
      </template>

      <div
        class="host-panel"
        :style="{ width: `${panelWidth}px` }"
        @keydown.esc.stop="show = false"
      >
        <div class="host-panel__search">
          <n-input
            ref="searchRef"
            v-model:value="keyword"
            size="small"
            clearable
            placeholder="搜索主机名 / IP"
            @input="onKeywordInput"
            @clear="loadAll"
          >
            <template #prefix>
              <n-icon :component="SearchIcon" />
            </template>
          </n-input>
        </div>

        <div class="host-panel__meta">
          <span>
            {{ anyLoading ? "加载中…" : `共 ${totalMatches} 台可选主机` }}
          </span>
          <n-button
            v-if="selected.length"
            text
            size="tiny"
            type="primary"
            @click="clearAll"
          >
            清空已选
          </n-button>
        </div>

        <div v-if="flatItems.length" class="host-panel__list">
          <n-virtual-list :items="flatItems" :item-size="32" key-field="key">
            <template #default="{ item }">
              <div
                v-if="item.type === 'group'"
                class="host-group"
                @click="toggleGroup(item.group.resource)"
              >
                <span class="host-group__label">{{ item.group.label }}</span>
                <span class="host-group__count">
                  {{ groupCountText(item.group) }}
                </span>
                <span class="host-group__action">
                  {{ groupActionText(item.group) }}
                </span>
              </div>
              <div
                v-else-if="item.type === 'host'"
                class="host-option"
                :class="{ 'host-option--active': isSelected(item.host) }"
                @click="toggleHost(item.host)"
              >
                <span class="host-option__name">
                  {{ item.host.label || item.host.value }}
                </span>
                <span
                  v-if="item.host.label !== item.host.value"
                  class="host-option__ip"
                >
                  {{ item.host.value }}
                </span>
                <n-icon
                  v-if="isSelected(item.host)"
                  class="host-option__check"
                  :component="CheckIcon"
                />
              </div>
              <button
                v-else-if="item.type === 'more'"
                type="button"
                class="host-more"
                @click="loadMore(item.group.resource)"
              >
                加载更多（还有
                {{ item.group.total - item.group.pageHosts.length }} 台）
              </button>
              <div v-else class="host-status">{{ item.text }}</div>
            </template>
          </n-virtual-list>
        </div>
        <div v-else class="host-panel__empty">
          {{
            anyLoading ? "加载中…" : keyword ? "没有匹配的主机" : "暂无可用主机"
          }}
        </div>

        <div class="host-panel__footer">
          <span class="host-panel__count">已选 {{ selected.length }} 台</span>
          <n-button size="tiny" type="primary" @click="show = false">
            完成
          </n-button>
        </div>
      </div>
    </n-popover>
  </div>
</template>

<style scoped>
.cmdb-host-select {
  width: 100%;
}

.host-field {
  position: relative;
  display: flex;
  gap: 8px;
  align-items: flex-start;
  min-height: 34px;
  padding: 4px 28px 4px 8px;
  font-size: 13px;
  cursor: pointer;
  outline: none;
  background: var(--bg-card);
  border: 1px solid var(--db-border);
  border-radius: 8px;
  transition:
    border-color 0.15s,
    box-shadow 0.15s;
}

.host-field--small {
  min-height: 30px;
  font-size: 12px;
}

.host-field--large {
  min-height: 40px;
}

.host-field:hover,
.host-field--open {
  border-color: var(--db-primary);
}

.host-field--open {
  box-shadow: 0 0 0 2px var(--db-primary-soft);
}

.host-field--disabled {
  cursor: not-allowed;
  background: var(--db-bg-hover);
  opacity: 0.7;
}

.host-field__tags {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: 4px;
  padding: 1px 0;
}

.host-field__placeholder {
  flex: 1;
  padding: 4px 2px;
  color: var(--text-muted);
}

.host-field__suffix {
  position: absolute;
  top: 50%;
  right: 8px;
  display: flex;
  gap: 2px;
  align-items: center;
  transform: translateY(-50%);
}

.host-field__suffix :deep(.n-icon) {
  color: var(--text-muted);
}

.host-field__clear {
  font-size: 14px;
  cursor: pointer;
  opacity: 0;
  transition: opacity 0.15s;
}

.host-field:hover .host-field__clear {
  opacity: 1;
}

.host-field__clear:hover {
  color: var(--text-secondary) !important;
}

.host-field__arrow {
  font-size: 16px;
  transition: transform 0.2s;
}

.host-field__arrow--open {
  transform: rotate(180deg);
}

.host-tag {
  display: inline-flex;
  flex-shrink: 0;
  gap: 5px;
  align-items: center;
  max-width: 240px;
  height: 22px;
  padding: 0 3px 0 7px;
  font-size: 12px;
  line-height: 1;
  background: var(--db-bg-inset);
  border: 1px solid var(--db-border-light);
  border-radius: 5px;
}

.host-tag__name {
  overflow: hidden;
  color: var(--text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.host-tag--more {
  padding: 0 7px;
  font-size: 11px;
  font-weight: 600;
  color: var(--db-primary);
  cursor: pointer;
  background: var(--db-primary-mist);
  border-color: var(--db-primary-border);
}

.host-tag__ip {
  flex-shrink: 0;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  color: var(--text-muted);
}

.host-tag__close {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 15px;
  height: 15px;
  padding: 0;
  font-size: 9px;
  color: var(--text-muted);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 4px;
}

.host-tag__close:hover {
  color: var(--text-primary);
  background: var(--db-bg-hover);
}

.host-panel {
  overflow: hidden;
  background: var(--bg-card);
  border: 1px solid var(--db-border);
  border-radius: 10px;
  box-shadow: var(--db-shadow-hover);
}

.host-panel__search {
  padding: 8px 10px;
  border-bottom: 1px solid var(--db-border-light);
}

.host-panel__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 5px 12px;
  font-size: 12px;
  color: var(--text-muted);
}

.host-panel__list {
  height: 320px;
  border-top: 1px solid var(--db-border-light);
}

.host-panel__empty {
  display: grid;
  place-items: center;
  height: 180px;
  font-size: 12px;
  color: var(--text-muted);
  text-align: center;
  border-top: 1px solid var(--db-border-light);
}

.host-group {
  display: flex;
  gap: 6px;
  align-items: center;
  height: 32px;
  padding: 0 12px;
  font-size: 12px;
  color: var(--text-secondary);
  cursor: pointer;
  background: var(--db-bg-inset);
}

.host-group__label {
  font-weight: 600;
  color: var(--text-secondary);
}

.host-group__count {
  color: var(--text-muted);
}

.host-group__action {
  margin-left: auto;
  font-size: 12px;
  color: var(--db-primary);
}

.host-group__action:hover {
  color: var(--db-primary-hover);
}

.host-option {
  display: flex;
  gap: 10px;
  align-items: center;
  height: 32px;
  padding: 0 12px;
  font-size: 13px;
  cursor: pointer;
}

.host-option:hover {
  background: var(--db-bg-hover);
}

.host-option--active {
  background: var(--db-primary-mist);
}

.host-option--active:hover {
  background: var(--db-primary-mist);
}

.host-option__name {
  overflow: hidden;
  color: var(--text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.host-option__ip {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  color: var(--text-muted);
}

.host-option__check {
  margin-left: auto;
  font-size: 15px;
  color: var(--db-primary);
}

.host-more {
  display: block;
  width: 100%;
  height: 32px;
  font-size: 12px;
  color: var(--db-primary);
  text-align: center;
  cursor: pointer;
  background: transparent;
  border: none;
  border-top: 1px dashed var(--db-border-light);
}

.host-more:hover {
  background: var(--db-bg-hover);
}

.host-status {
  display: flex;
  align-items: center;
  height: 32px;
  padding: 0 12px;
  font-size: 12px;
  color: var(--text-muted);
}

.host-panel__footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 7px 12px;
  border-top: 1px solid var(--db-border-light);
}

.host-panel__count {
  font-size: 12px;
  color: var(--text-muted);
}
</style>
