<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  deleteBuildNode,
  deleteJenkinsInstance,
  getBuildNodes,
  getBuildRegions,
  getJenkinsInstances,
  type BuildNode,
  type JenkinsInstance
} from "@/api/cicd";
import JenkinsConfigCard from "./JenkinsConfigCard.vue";
import NodeConfigCard from "./NodeConfigCard.vue";

interface PlatformEntry {
  key: string;
  type: "jenkins" | "node";
  typeLabel: string;
  icon: string;
  name: string;
  instance: JenkinsInstance | BuildNode;
}

const TYPE_META = {
  jenkins: { label: "Jenkins", icon: "devicon:jenkins" },
  node: { label: "自建节点", icon: "ri:server-line" }
} as const;

const jenkinsList = ref<JenkinsInstance[]>([]);
const nodeList = ref<BuildNode[]>([]);
const regionOptions = ref<{ label: string; value: number }[]>([]);
const loading = ref(false);

const selectedKey = ref("");
/** 是否处于「添加平台」模式 */
const adding = ref(false);
const addType = ref<"jenkins" | "node">("jenkins");

const entries = computed<PlatformEntry[]>(() => [
  ...jenkinsList.value.map(x => ({
    key: `jenkins-${x.id}`,
    type: "jenkins" as const,
    typeLabel: TYPE_META.jenkins.label,
    icon: TYPE_META.jenkins.icon,
    name: x.name,
    instance: x
  })),
  ...nodeList.value.map(x => ({
    key: `node-${x.id}`,
    type: "node" as const,
    typeLabel: TYPE_META.node.label,
    icon: TYPE_META.node.icon,
    name: x.name,
    instance: x
  }))
]);

const selected = computed(
  () => entries.value.find(e => e.key === selectedKey.value) ?? null
);

async function load() {
  loading.value = true;
  try {
    const [j, n] = await Promise.all([
      getJenkinsInstances({ page: 1, page_size: 100 }),
      getBuildNodes({ page: 1, page_size: 100 })
    ]);
    jenkinsList.value = j.data?.list || [];
    nodeList.value = n.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载平台接入失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadRegions() {
  try {
    const r = await getBuildRegions({ page_size: 500 });
    regionOptions.value = (r.data?.list || []).map(x => ({
      label: x.name,
      value: x.id
    }));
  } catch {
    message("加载构建区域失败", { type: "error" });
  }
}

function select(key: string) {
  selectedKey.value = key;
  adding.value = false;
}

function openAdd() {
  adding.value = true;
  addType.value = "jenkins";
}

async function onCreated(instance: JenkinsInstance | BuildNode, type: string) {
  adding.value = false;
  await load();
  selectedKey.value = `${type}-${instance.id}`;
}

async function removeEntry(e: PlatformEntry) {
  try {
    if (e.type === "jenkins") {
      await deleteJenkinsInstance(e.instance.id);
    } else {
      await deleteBuildNode(e.instance.id);
    }
    message("已删除", { type: "success" });
  } catch (err: any) {
    message(err?.message || "删除失败", { type: "error" });
    return;
  }
  await load();
  if (!entries.value.some(x => x.key === selectedKey.value)) {
    selectedKey.value = entries.value[0]?.key ?? "";
  }
}

const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

onMounted(async () => {
  await Promise.all([load(), loadRegions()]);
  selectedKey.value = entries.value[0]?.key ?? "";
});
</script>

<template>
  <div class="platform-access">
    <div class="platform-menu">
      <n-scrollbar class="menu-scrollbar">
        <div
          v-for="e in entries"
          :key="e.key"
          class="menu-item"
          :class="{ active: !adding && selectedKey === e.key }"
          @click="select(e.key)"
        >
          <IconifyIconOnline :icon="e.icon" class="item-icon" />
          <div class="item-text">
            <span class="item-name">{{ e.name }}</span>
            <span class="item-type">{{ e.typeLabel }}</span>
          </div>
          <n-popconfirm @positive-click="removeEntry(e)">
            <template #trigger>
              <n-button
                quaternary
                circle
                size="tiny"
                type="error"
                class="item-delete"
                @click.stop
              >
                <template #icon><DeleteIcon /></template>
              </n-button>
            </template>
            确认删除{{ e.typeLabel }}「{{ e.name }}」？
          </n-popconfirm>
        </div>
      </n-scrollbar>
      <n-button
        v-if="entries.length"
        dashed
        size="small"
        class="add-btn"
        :type="adding ? 'primary' : 'default'"
        @click="openAdd"
      >
        + 添加平台
      </n-button>
    </div>

    <div class="platform-content">
      <n-spin :show="loading" class="content-spin">
        <n-scrollbar>
          <div class="content-inner">
            <!-- 添加平台：先选类型，再填基础配置 -->
            <template v-if="adding">
              <div class="type-picker">
                <div
                  v-for="(meta, key) in TYPE_META"
                  :key="key"
                  class="type-card"
                  :class="{ active: addType === key }"
                  @click="addType = key"
                >
                  <IconifyIconOnline :icon="meta.icon" class="type-icon" />
                  <span>{{ meta.label }}</span>
                </div>
              </div>
              <JenkinsConfigCard
                v-if="addType === 'jenkins'"
                :instance="null"
                @saved="x => onCreated(x, 'jenkins')"
              />
              <NodeConfigCard
                v-else
                :instance="null"
                :regions="regionOptions"
                @saved="x => onCreated(x, 'node')"
              />
            </template>

            <!-- 已接入平台的配置 -->
            <template v-else-if="selected">
              <JenkinsConfigCard
                v-if="selected.type === 'jenkins'"
                :key="selected.key"
                :instance="selected.instance as JenkinsInstance"
                @saved="load"
              />
              <NodeConfigCard
                v-else
                :key="selected.key"
                :instance="selected.instance as BuildNode"
                :regions="regionOptions"
                @saved="load"
              />
            </template>

            <!-- 空状态：中间一个添加按钮 -->
            <div v-else class="empty-state">
              <IconifyIconOnline icon="ri:cloud-off-line" class="empty-icon" />
              <p class="empty-text">尚未接入任何平台</p>
              <n-button type="primary" @click="openAdd">添加平台</n-button>
            </div>
          </div>
        </n-scrollbar>
      </n-spin>
    </div>
  </div>
</template>

<style scoped>
.platform-access {
  display: flex;
  gap: 20px;
  height: 100%;
  min-height: 0;
}

.platform-menu {
  display: flex;
  flex-shrink: 0;
  flex-direction: column;
  width: 180px;
  padding: 8px;
  background: var(--bg-card, #fff);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 12px;
}

.menu-scrollbar {
  flex: 1;
  min-height: 0;
}

.menu-item {
  position: relative;
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 9px 12px;
  margin-bottom: 2px;
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: 10px;
  transition:
    background 0.15s,
    border-color 0.15s,
    box-shadow 0.15s;
}

.menu-item:hover {
  background: var(--bg-page, #f5f6f8);
}

/* 选中项：浅主色底 + 主色描边 + 轻投影，图标变为实心徽章 */
.menu-item.active {
  background: var(--primary-light);
  border-color: color-mix(in srgb, var(--primary) 35%, transparent);
  box-shadow: 0 2px 8px rgb(79 70 229 / 10%);
}

.item-icon {
  flex-shrink: 0;
  padding: 2px;
  font-size: 24px;
  color: var(--text-muted);
  border-radius: 7px;
  transition:
    background 0.15s,
    color 0.15s;
}

.menu-item:hover .item-icon {
  color: var(--primary);
}

.menu-item.active .item-icon {
  color: var(--primary);
  background: #fff;
}

.item-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.item-name {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
  white-space: nowrap;
}

.menu-item.active .item-name {
  font-weight: 600;
  color: var(--primary);
}

.item-type {
  font-size: 12px;
  color: var(--text-muted);
}

.item-delete {
  flex-shrink: 0;
  margin-left: auto;
  opacity: 0;
  transition: opacity 0.15s;
}

.menu-item:hover .item-delete {
  opacity: 1;
}

.add-btn {
  flex-shrink: 0;
  margin-top: 8px;
}

.platform-content {
  flex: 1;
  min-width: 0;
  min-height: 0;
}

.content-spin {
  height: 100%;
}

.content-spin :deep(.n-spin-content) {
  height: 100%;
}

/* 打通滚动区高度链，让内容（尤其是空状态）能撑满并垂直居中 */
.platform-content :deep(.n-scrollbar) {
  height: 100%;
}

.platform-content :deep(.n-scrollbar-content) {
  display: flex;
  flex-direction: column;
  min-height: 100%;
}

.content-inner {
  display: flex;
  flex: 1;
  flex-direction: column;
  width: 100%;
  max-width: 980px;
  padding-right: 8px;
  padding-bottom: 8px;
}

/* 平台类型选择卡片 */
.type-picker {
  display: flex;
  gap: 10px;
  margin-bottom: 16px;
}

.type-card {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
  padding: 6px 16px;
  font-size: 13px;
  color: var(--text-secondary);
  cursor: pointer;
  background: var(--bg-card, #fff);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 8px;
  transition:
    border-color 0.15s,
    color 0.15s,
    background 0.15s;
}

.type-card:hover {
  color: var(--primary);
  border-color: var(--primary);
}

.type-card.active {
  font-weight: 600;
  color: var(--primary);
  background: var(--primary-light);
  border-color: var(--primary);
}

.type-icon {
  font-size: 18px;
}

/* 空状态：撑满内容区并垂直居中（整体略偏上，视觉更舒适） */
.empty-state {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 12px;
  align-items: center;
  justify-content: center;
  padding-bottom: 120px;
}

.empty-icon {
  font-size: 48px;
  color: var(--text-muted);
}

.empty-text {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
}
</style>
