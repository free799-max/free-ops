<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import type { AssetModel } from "@/api/cmdb";
import SearchIcon from "~icons/ri/search-line";
import {
  searchTree,
  type TreeMatch,
  treeNodes,
  type TreeMenu,
  type TreeNode
} from "@/api/serviceTrees";
import { IconifyIconOffline } from "@/components/ReIcon";
import { modelIconColor } from "../../models/modelIcons";
import Arrow from "~icons/ri/arrow-right-s-line";
import Refresh from "~icons/ri/refresh-line";
import TreeIcon from "~icons/ri/node-tree";

const props = defineProps<{
  tree: TreeMenu;
  models: AssetModel[];
  selected: string;
}>();
const emit = defineEmits<{ select: [path: string]; refresh: [] }>();
interface Branch {
  list: TreeNode[];
  page: number;
  total: number;
  loading: boolean;
  error: string;
}
const branches = reactive<Record<string, Branch>>({});
const expanded = reactive(new Set<string>());
const models = computed(() => new Map(props.models.map(m => [m.id, m])));
const summary = computed(() => {
  const tree = props.tree;
  const chain = tree.models.every(
    (id, i) => !i || tree.parents[id] === tree.models[i - 1]
  );
  return chain
    ? tree.models.map(id => models.value.get(id)?.name).join(" → ")
    : models.value.get(tree.models[0])?.name +
        " · 共 " +
        tree.models.length +
        " 个模型";
});
const keyword = ref("");
const matches = ref<TreeMatch[]>([]);
const searching = ref(false);
const searchError = ref("");
watch(keyword, (value, _, onCleanup) => {
  let active = true;
  matches.value = [];
  searchError.value = "";
  searching.value = !!value.trim();
  if (!searching.value) return;
  const timer = setTimeout(async () => {
    try {
      const res = await searchTree(props.tree, value.trim());
      if (active) matches.value = res.data;
    } catch (e: any) {
      if (active) searchError.value = e.message || "搜索失败";
    } finally {
      if (active) searching.value = false;
    }
  }, 280);
  onCleanup(() => {
    active = false;
    clearTimeout(timer);
  });
});
function reset() {
  keyword.value = "";
  emit("select", "");
}
async function load(path: string) {
  branches[path] ??= { list: [], page: 0, total: 0, loading: false, error: "" };
  const branch = branches[path];
  if (branch.loading) return;
  branch.loading = true;
  branch.error = "";
  try {
    const { data } = await treeNodes(props.tree, path, branch.page + 1);
    branch.page++;
    branch.list.push(...data.list);
    branch.total = data.total;
  } catch (e: any) {
    branch.error = e.message || "加载失败";
  } finally {
    branch.loading = false;
  }
}
function toggle(path: string) {
  if (expanded.delete(path)) return;
  expanded.add(path);
  if (!branches[path]) load(path);
}
function select(path: string, node: TreeNode) {
  if (node.expandable && !expanded.has(path)) toggle(path);
  emit("select", path);
}
interface Entry {
  path: string;
  depth: number;
  node?: TreeNode;
  branch?: Branch;
}
const entries = computed(() => {
  const rows: Entry[] = [];
  function append(path: string, depth: number) {
    const branch = branches[path];
    if (!branch) return;
    for (const node of branch.list) {
      const key = path ? path + "," + node.id : String(node.id);
      rows.push({ path: key, node, depth });
      if (expanded.has(key)) append(key, depth + 1);
    }
    if (
      branch.loading ||
      branch.error ||
      branch.list.length < branch.total ||
      !branch.list.length
    )
      rows.push({ path, branch, depth });
  }
  append("", 0);
  return rows;
});
onMounted(() => load(""));
</script>
<template>
  <nav class="tree-panel" :aria-label="tree.name">
    <header>
      <TreeIcon /><b :title="tree.name">{{ tree.name }}</b
      ><n-button
        quaternary
        circle
        size="small"
        aria-label="刷新服务树"
        title="刷新服务树"
        @click="emit('refresh')"
        ><template #icon><Refresh /></template
      ></n-button>
    </header>
    <div class="path" :title="summary">{{ summary }}</div>
    <n-input
      v-model:value="keyword"
      class="node-search"
      size="small"
      clearable
      :maxlength="100"
      placeholder="搜索树中资产"
      ><template #prefix><SearchIcon /></template
    ></n-input>
    <button type="button" class="all" :aria-current="!selected" @click="reset">
      <span class="all-label">全部{{ models.get(tree.models[0])?.name }}</span>
      <span class="count">{{ branches[""]?.total ?? 0 }}</span>
    </button>
    <div v-if="keyword.trim()" class="scroll">
      <div v-if="searching || !matches.length" class="more">
        {{ searching ? "搜索中…" : searchError || "没有匹配的资产" }}
      </div>
      <button
        v-for="item in matches"
        :key="item.path"
        class="match"
        :aria-current="selected === item.path"
        @click="emit('select', item.path)"
      >
        <b>{{ item.labels.at(-1) }}</b>
        <small>{{ item.labels.slice(0, -1).join(" / ") }}</small>
      </button>
      <div v-if="matches.length === 30" class="more">
        仅展示前 30 条，请缩小搜索范围
      </div>
    </div>
    <div v-else class="scroll">
      <div
        v-for="{ path, node, depth, branch } in entries"
        :key="(node ? 'node' : 'more') + path"
        class="entry"
      >
        <div
          v-if="node"
          class="node"
          :aria-current="selected === path"
          :style="{ paddingLeft: 4 + depth * 18 + 'px' }"
        >
          <span
            v-for="i in depth"
            :key="i"
            class="guide"
            :style="{ left: 14 + (i - 1) * 18 + 'px' }"
          />
          <button
            v-if="node.expandable"
            type="button"
            class="arrow"
            :aria-label="(expanded.has(path) ? '收起' : '展开') + node.name"
            :aria-expanded="expanded.has(path)"
            @click="toggle(path)"
          >
            <Arrow class="arrow-icon" />
          </button>
          <span v-else class="arrow-spacer" />
          <button
            type="button"
            class="label"
            :title="models.get(node.model)?.name + ' · ' + node.name"
            @click="select(path, node)"
          >
            <IconifyIconOffline
              class="node-icon"
              :icon="models.get(node.model)?.icon || 'ri:database-2-line'"
              :style="{ color: modelIconColor(models.get(node.model)?.icon) }"
            />
            <span class="node-name">{{ node.name }}</span>
          </button>
        </div>
        <div v-else class="more">
          <n-spin v-if="branch.loading" size="small" />
          <template v-else-if="branch.error"
            >{{ branch.error }}
            <n-button text type="primary" @click="load(path)"
              >重试</n-button
            ></template
          >
          <span v-else-if="!branch.total">暂无关联数据</span>
          <n-button v-else text type="primary" size="small" @click="load(path)"
            >加载更多 ({{ branch.list.length }}/{{ branch.total }})</n-button
          >
        </div>
      </div>
    </div>
  </nav>
</template>
<style scoped>
.tree-panel {
  display: flex;
  flex: none;
  flex-direction: column;
  width: clamp(230px, 18vw, 280px);
  padding: 14px 12px;
  overflow: hidden;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

header,
.node,
.label,
.all,
.arrow {
  display: flex;
  align-items: center;
}

header {
  flex: none;
  gap: 8px;
  padding: 0 2px;
  font-size: 14px;
}

header > svg {
  flex: none;
  font-size: 18px;
  color: var(--primary);
}

header b {
  flex: 1;
  min-width: 0;
  font-weight: 600;
  color: var(--text-primary);
}

header b,
.node-name,
.all-label,
.path {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.path {
  flex: none;
  margin: 4px 2px 12px;
  font-size: 12px;
  color: var(--text-muted);
}

.node-search {
  flex: none;
  width: 100%;
  margin-bottom: 12px;
}

button {
  padding: 0;
  font: inherit;
  color: inherit;
  cursor: pointer;
  background: transparent;
  border: none;
}

.all {
  flex: none;
  justify-content: space-between;
  width: 100%;
  min-height: 34px;
  padding: 0 10px;
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
  border-radius: 8px;
  transition: background 0.15s;
}

.all-label {
  min-width: 0;
}

.all .count {
  flex: none;
  min-width: 22px;
  height: 18px;
  padding: 0 6px;
  margin-left: 8px;
  font-size: 11px;
  font-weight: 500;
  line-height: 18px;
  color: var(--text-secondary);
  text-align: center;
  background: var(--bg-page);
  border-radius: 9px;
}

.all[aria-current="true"] {
  color: var(--primary);
  background: var(--primary-mid);
}

.all[aria-current="true"] .count {
  color: var(--primary);
  background: var(--bg-card);
}

.scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
}

.entry {
  width: 100%;
}

.node {
  position: relative;
  min-height: 34px;
  margin-bottom: 2px;
  font-size: 13px;
  color: var(--text-primary);
  border-radius: 8px;
  transition: background 0.15s;
}

.guide {
  position: absolute;
  top: -2px;
  bottom: -2px;
  width: 1px;
  pointer-events: none;
  background: rgba(107, 114, 128, 0.16);
}

.arrow,
.arrow-spacer {
  position: relative;
  flex: none;
  justify-content: center;
  width: 20px;
  height: 32px;
  color: var(--text-muted);
}

.arrow:hover {
  color: var(--primary);
}

.arrow-icon {
  font-size: 15px;
  transition: transform 0.15s ease;
}

.arrow[aria-expanded="true"] .arrow-icon {
  transform: rotate(90deg);
}

.label {
  position: relative;
  flex: 1;
  gap: 7px;
  min-width: 0;
  height: 34px;
  padding-right: 8px;
  text-align: left;
}

.node-icon {
  flex: none;
  font-size: 16px;
}

.node:hover,
.all:hover {
  background: var(--primary-light);
}

.node[aria-current="true"],
.node[aria-current="true"]:hover {
  color: var(--primary);
  background: var(--primary-mid);
}

.node[aria-current="true"] .label {
  font-weight: 500;
  color: var(--primary);
}

.match {
  display: grid;
  width: 100%;
  padding: 7px 10px;
  font: inherit;
  text-align: left;
  overflow-wrap: anywhere;
  border-radius: 8px;
}

.match:hover {
  background: var(--primary-light);
}

.match[aria-current="true"] {
  color: var(--primary);
  background: var(--primary-mid);
}

.match small,
.more {
  font-size: 12px;
  color: var(--text-muted);
}

.more {
  padding: 10px;
  text-align: center;
}

button:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: -2px;
}

@media (width <= 760px) {
  .tree-panel {
    width: 100%;
    max-height: 37vh;
  }

  .path {
    margin-bottom: 8px;
  }
}
</style>
