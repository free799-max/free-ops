<script setup lang="ts">
import { useServiceTrees } from "@/store/modules/serviceTrees";
import { routerArrays } from "@/layout/types";
import { useRoute, useRouter } from "vue-router";
import { NIcon } from "naive-ui";
import { computed, h, nextTick, ref, watch } from "vue";
import { getTopMenu } from "@/router/utils";
import { usePermissionStoreHook } from "@/store/modules/permission";
import { useMultiTagsStoreHook } from "@/store/modules/multiTags";
import type { DropdownOption } from "naive-ui";

import Close from "~icons/ri/close-line";
import ArrowDown from "~icons/ri/arrow-down-s-line";

import ChromeBg from "./ChromeBg.vue";

const route = useRoute();
const serviceTrees = useServiceTrees();
const router = useRouter();
const multiTagsStore = useMultiTagsStoreHook();

const multiTags = computed(() => multiTagsStore.multiTags as any[]);

/** 固定标签（首页 + 路由 meta.fixedTag），不可关闭 */
const fixedTags = computed(() => [
  ...routerArrays,
  ...usePermissionStoreHook().flatteningRoutes.filter(
    (v: any) => v?.meta?.fixedTag
  )
]);

function isFixedTag(item: any): boolean {
  return fixedTags.value.some(v => v.path === item.path);
}

function isActive(item: any): boolean {
  return item.path === route.path;
}

/** 路由变化时把当前页面加入标签页（已存在则由 store 内部去重）
 * 注意：query/params 为空时不能传空对象——路由守卫（router/index.ts）加签时不带
 * 这两个字段，store 的 isEqual(undefined, {}) 判定为不等，会产生重复标签
 */
watch(
  () => route.fullPath,
  () => {
    if (!route.meta?.title) return;
    const tag: any = {
      path: route.path,
      name: route.name,
      meta:
        route.name === "AssetServiceTree"
          ? { ...route.meta, showLink: true }
          : route.meta
    };
    if (Object.keys(route.query).length) tag.query = route.query;
    if (Object.keys(route.params).length) tag.params = route.params;
    multiTagsStore.handleTags("push", tag);
  },
  { immediate: true }
);

function toTag(item: any) {
  if (item.query && Object.keys(item.query).length) {
    router.push({ name: item.name, query: item.query });
  } else if (item.params && Object.keys(item.params).length) {
    router.push({ name: item.name, params: item.params });
  } else if (item.name) {
    router.push({ name: item.name });
  } else {
    router.push({ path: item.path });
  }
}

function tagOnClick(item: any) {
  if (isActive(item)) return;
  toTag(item);
}

/** 关闭单个标签页，关闭当前页时跳转到最后一个标签 */
function closeTag(item: any) {
  if (isFixedTag(item)) return;
  multiTagsStore.handleTags("splice", item.path);
  // 同步清理 keep-alive 缓存
  usePermissionStoreHook().cacheOperate({ mode: "delete", name: item.name });
  if (isActive(item)) {
    const last = multiTagsStore.handleTags("slice") as any[];
    if (last?.length) toTag(last[0]);
  }
}

const moreOptions: DropdownOption[] = [
  { label: "关闭其他标签页", key: "closeOther" },
  { label: "关闭全部标签页", key: "closeAll" }
];

function handleMoreSelect(key: string) {
  if (key === "closeOther") {
    const current = multiTags.value.find(v => v.path === route.path);
    multiTagsStore.handleTags(
      "equal",
      current ? [...fixedTags.value, current] : [...fixedTags.value]
    );
    if (!current) router.push(getTopMenu()?.path);
  } else if (key === "closeAll") {
    multiTagsStore.handleTags("equal", [...fixedTags.value]);
    router.push(getTopMenu()?.path);
  }
  // 清理已不存在标签页对应的 keep-alive 缓存
  usePermissionStoreHook().clearCache();
}

/** 标签溢出时按住鼠标左键横向拖动滚动（滚动条已隐藏，保留拖动交互） */
const scrollRef = ref<HTMLElement>();
let dragging = false;
let dragStartX = 0;
let dragStartScrollLeft = 0;
let dragMoved = 0;

function onTrackMouseDown(e: MouseEvent) {
  if (e.button !== 0) return;
  const container = scrollRef.value;
  if (!container) return;
  dragging = true;
  dragMoved = 0;
  dragStartX = e.clientX;
  dragStartScrollLeft = container.scrollLeft;
  // 阻止拖动时选中文字
  e.preventDefault();
  window.addEventListener("mousemove", onDragMove);
  window.addEventListener("mouseup", onDragEnd);
}

function onDragMove(e: MouseEvent) {
  if (!dragging) return;
  const dx = e.clientX - dragStartX;
  dragMoved = Math.max(dragMoved, Math.abs(dx));
  const container = scrollRef.value;
  if (container) container.scrollLeft = dragStartScrollLeft - dx;
}

function onDragEnd() {
  dragging = false;
  window.removeEventListener("mousemove", onDragMove);
  window.removeEventListener("mouseup", onDragEnd);
}

/** 拖拽超过阈值后抑制随之而来的点击，避免误触标签切换/关闭 */
function onTrackClickCapture(e: MouseEvent) {
  if (dragMoved > 5) {
    e.stopPropagation();
    e.preventDefault();
    dragMoved = 0;
  }
}

/** 滚轮纵向滚动映射为标签栏横向滚动 */
function onTrackWheel(e: WheelEvent) {
  const container = scrollRef.value;
  if (!container || container.scrollWidth <= container.clientWidth) return;
  if (e.deltaY !== 0) {
    e.preventDefault();
    container.scrollLeft += e.deltaY;
  }
}

/** 路由变化（新标签加入/切换）后，把当前标签滚动到可见区域 */
watch(
  () => route.fullPath,
  async () => {
    await nextTick();
    scrollRef.value
      ?.querySelector(`[data-path="${CSS.escape(route.path)}"]`)
      ?.scrollIntoView({ block: "nearest", inline: "nearest" });
  },
  { immediate: true }
);
</script>

<template>
  <div class="tags-bar">
    <div
      ref="scrollRef"
      class="tags-scroll"
      @mousedown="onTrackMouseDown"
      @click.capture="onTrackClickCapture"
      @wheel="onTrackWheel"
    >
      <div class="tags-track">
        <span
          v-for="(item, index) in multiTags"
          :key="item.path"
          :data-path="item.path"
          :class="['tag-item', { 'is-active': isActive(item) }]"
          @click="tagOnClick(item)"
        >
          <div class="chrome-tab">
            <span
              v-if="index !== 0 && !isActive(item)"
              class="chrome-tab-divider"
            />
            <div class="chrome-tab__bg">
              <ChromeBg />
            </div>
            <span class="tag-title">{{ serviceTrees.title(item) }}</span>
            <span
              v-if="!isFixedTag(item)"
              class="chrome-close-btn"
              @click.stop="closeTag(item)"
            >
              <NIcon :size="12">
                <Close />
              </NIcon>
            </span>
          </div>
        </span>
      </div>
    </div>

    <n-dropdown
      trigger="click"
      placement="bottom-end"
      :options="moreOptions"
      @select="handleMoreSelect"
    >
      <span class="more-btn">
        <IconifyIconOffline :icon="ArrowDown" />
      </span>
    </n-dropdown>
  </div>
</template>

<style scoped>
.tags-bar {
  display: flex;
  align-items: center;
  height: 40px;
  padding: 0 12px;
  background: var(--bg-page);
}

/* 原生横向滚动容器：隐藏滚动条，溢出时用鼠标拖动/滚轮滚动 */
.tags-scroll {
  flex: 1;
  min-width: 0;
  overflow-x: auto;
  overflow-y: hidden;
  scrollbar-width: none;
}

.tags-scroll::-webkit-scrollbar {
  display: none;
}

.tags-track {
  display: flex;
  align-items: center;
  width: max-content;
  padding-top: 4px;
}

/* 以下逐条对应参考项目 lay-tag/index.scss 的 chrome 模式规则 */
.tag-item {
  position: relative;
  display: inline-block;
  height: 34px;
  margin-right: -18px;
  font-size: 13px;
  line-height: 34px;
  color: var(--text-secondary);
  white-space: nowrap;
  cursor: pointer;
  user-select: none;
}

.tag-item:last-child {
  margin-right: 0;
}

.chrome-tab {
  position: relative;
  z-index: 0;
  display: inline-flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
  padding: 0 24px;
  white-space: nowrap;
  cursor: pointer;
}

.chrome-tab__bg {
  position: absolute;
  top: 0;
  left: 0;
  z-index: -1;
  width: 100%;
  height: 100%;
  color: transparent;
  pointer-events: none;
}

.chrome-tab__bg .chrome-bg {
  display: block;
  width: 100%;
  height: 100%;
}

.chrome-tab-divider {
  position: absolute;
  left: 7px;
  width: 1px;
  height: 14px;
  background: #e2e2e2;
}

.chrome-close-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
  color: #666;
  border-radius: 50%;
  transition:
    background 0.15s,
    color 0.15s;
}

.chrome-close-btn:hover {
  color: #fff;
  background: #b1b3b8;
}

.chrome-tab:hover .chrome-tab__bg {
  color: #dee1e6;
}

.chrome-tab:hover .tag-title {
  color: #1f1f1f;
}

.chrome-tab:hover .chrome-tab-divider {
  opacity: 0;
}

.tag-item:hover:not(.is-active) {
  z-index: 3;
}

.tag-item.is-active {
  z-index: 4;
}

.tag-item.is-active .chrome-tab__bg {
  color: var(--primary-light);
}

.tag-item.is-active .tag-title {
  color: var(--primary);
}

.tag-item.is-active .chrome-close-btn {
  color: var(--primary);
}

.tag-item.is-active .chrome-close-btn:hover {
  color: #fff;
  background: var(--primary);
}

.tag-item.is-active .chrome-tab-divider {
  opacity: 0;
}

.tag-item.is-active + .tag-item .chrome-tab-divider,
.tag-item:hover + .tag-item .chrome-tab-divider {
  opacity: 0;
}

.more-btn {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  margin-left: 6px;
  font-size: 14px;
  color: var(--text-secondary);
  cursor: pointer;
  border-radius: 6px;
  transition:
    color 0.15s,
    background 0.15s;
}

.more-btn:hover {
  color: var(--text-primary);
  background: rgba(0, 0, 0, 0.05);
}
</style>
