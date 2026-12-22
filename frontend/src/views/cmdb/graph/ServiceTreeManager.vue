<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from "vue";
import { onBeforeRouteLeave, useRouter } from "vue-router";
import {
  NButton,
  NPopconfirm,
  NTree,
  useDialog,
  type SelectOption,
  type TreeOption
} from "naive-ui";
import {
  CARDINALITY_SHORT,
  type AssetModel,
  type ModelRelationBinding
} from "@/api/cmdb";
import {
  deleteTree,
  listTrees,
  previewTree,
  saveTree,
  type TreeConfig,
  type TreePreview,
  type TreeStatus,
  type TreeStep
} from "@/api/serviceTrees";
import { useServiceTrees } from "@/store/modules/serviceTrees";
import { groupAssetModels } from "@/utils/assetModels";
import { IconifyIconOffline } from "@/components/ReIcon";
import { modelIconColor } from "../models/modelIcons";
import { message } from "@/utils/message";
import Back from "~icons/ri/arrow-left-line";
import Add from "~icons/ri/add-line";
import Refresh from "~icons/ri/refresh-line";
import Tree from "~icons/ri/node-tree";
import Eye from "~icons/ri/eye-line";

const props = defineProps<{
  models: AssetModel[];
  bindings: ModelRelationBinding[];
  initial: { root?: number; edge?: number };
}>();
const emit = defineEmits<{ close: [] }>();
const router = useRouter();
const dialog = useDialog();
const menu = useServiceTrees();
const statuses = { draft: "草稿", published: "已发布", disabled: "已停用" };
const models = computed(() => new Map(props.models.map(m => [m.id, m])));
const bindings = computed(() => new Map(props.bindings.map(b => [b.id, b])));
const busy = ref(false);
const error = ref("");
const formError = ref("");
const trees = ref<TreeConfig[]>([]);
const keyword = ref("");
const query = ref("");
const workspace = ref<HTMLElement>();
const showForm = ref(false);
const showSamples = ref(false);
const expandedKeys = ref<Array<string | number>>([]);
const childDialog = ref(false);
const pickerParentId = ref<number | null>(null);
const selectedCandidateKey = ref("");
const emptyTree = (): TreeConfig => ({
  name: "",
  order: 0,
  root: null,
  status: "draft",
  steps: []
});
const form = ref<TreeConfig>(emptyTree());
const original = ref("");
const dirty = computed(
  () => !!original.value && JSON.stringify(form.value) !== original.value
);
const visibleIds = computed(() => new Set(menu.trees.map(t => t.id)));
const filterOption = (pattern: string, option: SelectOption) =>
  [option.label, option.code]
    .join(" ")
    .toLowerCase()
    .includes(pattern.trim().toLowerCase());
const roots = computed(() => {
  const ids = new Set(
    props.bindings
      .filter(b => b.source_model !== b.target_model)
      .flatMap(b => [b.source_model, b.target_model])
  );
  return groupAssetModels(props.models.filter(m => ids.has(m.id))).map(g => ({
    type: "group" as const,
    key: g.key,
    label: g.name,
    children: g.items.map(m => ({ label: m.name, value: m.id, code: m.code }))
  }));
});

function confirm(title: string, content: string, positiveText: string) {
  return new Promise<boolean>(resolve =>
    dialog.warning({
      title,
      content,
      positiveText,
      negativeText: "取消",
      onPositiveClick: () => resolve(true),
      onAfterLeave: () => resolve(false)
    })
  );
}
function canLeave() {
  if (busy.value) return false;
  return (
    !dirty.value ||
    confirm("放弃未保存的修改？", "当前服务树的修改还没有保存。", "放弃修改")
  );
}
onBeforeRouteLeave(canLeave);
async function close() {
  if (await canLeave()) emit("close");
}
function setTree(tree: TreeConfig) {
  formError.value = "";
  showSamples.value = false;
  form.value = { ...tree, steps: tree.steps.map(s => ({ ...s })) };
  expandedKeys.value = structure.value.map(node => node.model.id);
  original.value = JSON.stringify(form.value);
}
async function edit(tree = emptyTree()) {
  if (!(await canLeave())) return;
  setTree(tree);
  showForm.value = true;
}
async function closeForm() {
  if (!showForm.value || !(await canLeave())) return;
  showForm.value = false;
  setTree(emptyTree());
}
function updateFormVisible(visible: boolean) {
  if (!visible) closeForm();
}
async function resetForm() {
  if (!(await canLeave())) return;
  setTree(JSON.parse(original.value));
}
function searchTrees() {
  query.value = keyword.value.trim();
}
function resetSearch() {
  keyword.value = "";
  query.value = "";
}
async function load() {
  if (!(await canLeave())) return;
  busy.value = true;
  error.value = "";
  try {
    trees.value = (await listTrees()).data;
    const current = trees.value.find(t => t.id === form.value.id);
    const { root, edge } = props.initial;
    const fromGraph = !original.value && root;
    setTree(current ?? emptyTree());
    if (fromGraph) {
      form.value.root = root;
      expandedKeys.value = [root];
      if (edge) {
        const initialRelation = relations.value.find(o => o.value === edge);
        if (initialRelation) addRelation(initialRelation);
      }
      showForm.value = true;
    }
  } catch (e: any) {
    error.value = e.message || "加载服务树失败";
  } finally {
    busy.value = false;
  }
}
onMounted(load);

async function replaceRoot(id: number | null) {
  if (id === form.value.root) return;
  if (
    form.value.steps.length &&
    !(await confirm(
      "更换根模型？",
      `更换根模型将清空当前表单中的 ${form.value.steps.length} 条关系，已保存的配置不受影响。`,
      "更换并清空"
    ))
  )
    return;
  form.value.root = id;
  form.value.steps = [];
  expandedKeys.value = id ? [id] : [];
}
function relation(b: ModelRelationBinding, reverse: boolean) {
  const name =
    reverse && !b.relation_is_symmetric
      ? b.relation_inverse_name || b.relation_name
      : b.relation_name;
  const card = CARDINALITY_SHORT[b.cardinality];
  return { name, ratio: reverse ? card.split(":").reverse().join(":") : card };
}

interface Branch {
  model: AssetModel;
  depth: number;
  parent?: number;
  edge?: number;
  label?: string;
  ratio?: string;
  distance?: number;
}
function branchOf(step: TreeStep) {
  const b = bindings.value.get(step.binding);
  if (!b) return;
  return {
    parent: step.reverse ? b.target_model : b.source_model,
    child: step.reverse ? b.source_model : b.target_model,
    ...relation(b, step.reverse)
  };
}
// 配置按添加顺序提交，列表展开后按父子顺序展示。
function branches(tree: TreeConfig) {
  const rows: Branch[] = [];
  const children = new Map<number, Branch[]>();
  const root = models.value.get(tree.root);
  if (!root) return rows;
  for (const step of tree.steps) {
    const link = branchOf(step);
    if (!link || !models.value.has(link.child)) continue;
    if (!children.has(link.parent)) children.set(link.parent, []);
    children.get(link.parent).push({
      model: models.value.get(link.child),
      depth: 0,
      parent: link.parent,
      edge: step.binding,
      label: link.name,
      ratio: link.ratio
    });
  }
  const visited = new Set<number>();
  function visit(node: Branch, depth: number) {
    if (visited.has(node.model.id)) return;
    visited.add(node.model.id);
    const parentIndex = rows.findIndex(row => row.model.id === node.parent);
    rows.push({ ...node, depth, distance: rows.length - parentIndex });
    for (const child of children.get(node.model.id) ?? [])
      visit(child, depth + 1);
  }
  visit({ model: root, depth: 0 }, 0);
  return rows;
}
const filteredTrees = computed(() =>
  trees.value.filter(t =>
    t.name.toLowerCase().includes(query.value.trim().toLowerCase())
  )
);
const treeCards = computed(() =>
  filteredTrees.value.map(tree => ({ tree, nodes: branches(tree) }))
);
function treeStatusType(tree: TreeConfig) {
  if (tree.error) return "error";
  if (tree.status === "published") return "success";
  if (tree.status === "draft") return "warning";
  return "default";
}
const structure = computed(() => branches(form.value));
const invalid = computed(
  () =>
    form.value.steps.length > 0 &&
    structure.value.length !== form.value.steps.length + 1
);
const ready = computed(() => !invalid.value && form.value.steps.length > 0);
const canSubmit = computed(
  () => ready.value && !!form.value.name.trim() && !busy.value
);
const stepIds = computed(() => form.value.steps.map(s => s.binding));
const treeLevels = computed(() =>
  structure.value.length
    ? Math.max(...structure.value.map(node => node.depth)) + 1
    : 0
);
const missingRequirements = computed(() => {
  const missing: string[] = [];
  if (!form.value.name.trim()) missing.push("服务树名称");
  if (!form.value.root) missing.push("根模型");
  if (!form.value.steps.length) missing.push("至少 1 条下级关系");
  if (invalid.value) missing.push("有效的模型关系");
  return missing;
});
const submitHint = computed(() =>
  missingRequirements.value.length
    ? `保存前还需完善：${missingRequirements.value.join("、")}`
    : "已满足保存条件"
);

interface RelationOption {
  value: number;
  reverse: boolean;
  parent: number;
  child: number;
  relationName: string;
  ratio: string;
}

// 新关系必须从已选模型指向尚未使用的模型。
const relations = computed<RelationOption[]>(() => {
  const used = new Map(structure.value.map(n => [n.model.id, n.depth]));
  const chosen = new Map(form.value.steps.map(s => [s.binding, s.reverse]));
  const options: RelationOption[] = [];
  for (const binding of props.bindings) {
    const { source_model: source, target_model: target } = binding;
    const reverse = chosen.get(binding.id) ?? used.has(target);
    const parent = reverse ? target : source;
    const child = reverse ? source : target;
    if (
      !chosen.has(binding.id) &&
      (chosen.size >= 16 ||
        !used.has(parent) ||
        used.get(parent) >= 4 ||
        used.has(child))
    )
      continue;
    const from = models.value.get(parent);
    const to = models.value.get(child);
    if (!from || !to) continue;
    const { name, ratio } = relation(binding, reverse);
    options.push({
      value: binding.id,
      reverse,
      parent,
      child,
      relationName: name,
      ratio
    });
  }
  return options.sort(
    (a, b) =>
      (used.get(a.parent) ?? 0) - (used.get(b.parent) ?? 0) ||
      a.child - b.child ||
      a.relationName.localeCompare(b.relationName, "zh-CN")
  );
});

function relationOptionsFor(parent: number) {
  return relations.value.filter(
    option => option.parent === parent && !stepIds.value.includes(option.value)
  );
}
function relationEmptyText(parent: number) {
  if (stepIds.value.length >= 16)
    return "已达到 16 条关系上限，可移除部分分支后再添加。";
  const depth = structure.value.find(node => node.model.id === parent)?.depth;
  if ((depth ?? 0) >= 4) return "服务树最多支持 5 层，该模型不能继续添加下级。";
  return "暂无可添加的关系：关系可能已被使用、目标模型已在树中，或尚未配置模型间的关联。";
}
function canAddModel(parent: number) {
  return relationOptionsFor(parent).length > 0;
}
function addRelation(option: RelationOption) {
  if (
    busy.value ||
    form.value.steps.length >= 16 ||
    stepIds.value.includes(option.value)
  )
    return;
  form.value.steps.push({
    binding: option.value,
    reverse: option.reverse
  });
  if (!expandedKeys.value.includes(option.parent))
    expandedKeys.value.push(option.parent);
}
async function removeBranch(node: Branch) {
  if (!node.depth || !node.edge || busy.value) return;
  const removed = new Set([node.model.id]);
  for (const row of structure.value)
    if (row.parent && removed.has(row.parent)) removed.add(row.model.id);
  if (
    removed.size > 1 &&
    !(await confirm(
      "移除整个分支？",
      `将同时移除「${node.model.name}」及其 ${removed.size - 1} 个下级模型，只修改当前表单，不影响资产和关联数据。`,
      "移除"
    ))
  )
    return;
  form.value.steps = form.value.steps.filter(
    s => !removed.has(branchOf(s)?.child)
  );
  expandedKeys.value = expandedKeys.value.filter(
    key => !removed.has(Number(key))
  );
}
async function clearStructure() {
  if (!form.value.steps.length || busy.value) return;
  if (
    !(await confirm(
      "清空已配置的关系？",
      "将移除当前表单中的全部下级分支，只保留根模型。已保存的配置不受影响。",
      "清空"
    ))
  )
    return;
  form.value.steps = [];
  expandedKeys.value = form.value.root ? [form.value.root] : [];
}

interface ModelTreeOption extends TreeOption {
  key: number;
  label: string;
  branch: Branch;
  children?: ModelTreeOption[];
}
const treeData = computed<ModelTreeOption[]>(() => {
  const nodes = new Map<number, ModelTreeOption>();
  for (const branch of structure.value)
    nodes.set(branch.model.id, {
      key: branch.model.id,
      label: branch.model.name,
      branch,
      children: []
    });
  const roots: ModelTreeOption[] = [];
  for (const node of nodes.values()) {
    if (!node.branch.depth) roots.push(node);
    else if (node.branch.parent)
      nodes.get(node.branch.parent)?.children?.push(node);
  }
  for (const node of nodes.values())
    if (node.children && !node.children.length) delete node.children;
  return roots;
});
function renderServiceNode({ option }: { option: TreeOption }) {
  const branch = (option as ModelTreeOption).branch;
  return h("div", { class: "service-tree-node" }, [
    h("span", { class: "node-icon" }, [
      h(IconifyIconOffline, {
        icon: branch.model.icon || "ri:database-2-line",
        style: { color: modelIconColor(branch.model.icon) }
      })
    ]),
    h("div", { class: "node-info" }, [
      h("strong", null, branch.model.name),
      branch.edge
        ? h(
            "small",
            null,
            `上级：${models.value.get(branch.parent)?.name} · ${branch.label} · ${branch.ratio}`
          )
        : h("small", null, "服务树起点")
    ]),
    h("span", { class: "level-text" }, `第 ${branch.depth + 1} 层`),
    renderServiceActions({ option })
  ]);
}
function renderServiceActions({ option }: { option: TreeOption }) {
  const branch = (option as ModelTreeOption).branch;
  const disabled = busy.value || !canAddModel(branch.model.id);
  return h(
    "div",
    {
      class: "tree-node-actions",
      onClick: (event: MouseEvent) => event.stopPropagation()
    },
    [
      h(
        NButton,
        {
          text: true,
          type: "primary",
          size: "small",
          disabled,
          title: canAddModel(branch.model.id)
            ? "添加下级模型"
            : relationEmptyText(branch.model.id),
          onClick: () => openModelPicker(branch.model.id)
        },
        { default: () => "添加" }
      ),
      branch.depth
        ? h(
            NButton,
            {
              text: true,
              type: "error",
              size: "small",
              disabled: busy.value,
              onClick: () => removeBranch(branch)
            },
            { default: () => "移除" }
          )
        : null
    ]
  );
}

const childPickerOptions = computed(() =>
  pickerParentId.value ? relationOptionsFor(pickerParentId.value) : []
);
const pickerParent = computed(() =>
  pickerParentId.value ? models.value.get(pickerParentId.value) : undefined
);
const pickerParentName = computed(() => pickerParent.value?.name || "");
type ChildCandidateOption = SelectOption & {
  relation: string;
};
const childModelOptions = computed<ChildCandidateOption[]>(() => {
  const options: ChildCandidateOption[] = [];
  for (const option of childPickerOptions.value) {
    const model = models.value.get(option.child);
    if (!model) continue;
    options.push({
      label: model.name,
      value: candidateKey(option),
      code: model.code,
      relation: `${option.relationName} · ${option.ratio}`
    });
  }
  return options;
});
const candidateKey = (option: RelationOption) =>
  `${option.value}:${option.reverse ? 1 : 0}`;
const selectedCandidate = computed(() =>
  childPickerOptions.value.find(
    option => candidateKey(option) === selectedCandidateKey.value
  )
);
function childNodeProps(option: SelectOption) {
  return { "data-relation": (option as ChildCandidateOption).relation };
}
function openModelPicker(parent: number) {
  if (!canAddModel(parent) || busy.value) return;
  pickerParentId.value = parent;
  selectedCandidateKey.value = "";
  childDialog.value = true;
}
function closeModelPicker() {
  childDialog.value = false;
  pickerParentId.value = null;
  selectedCandidateKey.value = "";
}
function selectCandidate(key: string | null) {
  selectedCandidateKey.value = key ? String(key) : "";
}
function confirmAddChild() {
  if (!selectedCandidate.value) return;
  addRelation(selectedCandidate.value);
  closeModelPicker();
}

const preview = ref<TreePreview>();
const previewError = ref("");
const previewing = ref(false);
const refresh = ref(0);
watch(
  () => [form.value.root, JSON.stringify(form.value.steps), refresh.value],
  (_, __, onCleanup) => {
    preview.value = undefined;
    previewError.value = "";
    previewing.value = ready.value;
    if (!ready.value) return;
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const result = await previewTree(form.value);
        if (current) preview.value = result.data;
      } catch (e: any) {
        if (current) previewError.value = e.message || "预览失败";
      } finally {
        if (current) previewing.value = false;
      }
    }, 240);
    onCleanup(() => {
      current = false;
      clearTimeout(timer);
    });
  }
);

async function commit(tree: TreeConfig, status?: TreeStatus) {
  if (busy.value) return;
  const editing = tree === form.value;
  busy.value = true;
  error.value = "";
  formError.value = "";
  try {
    if (status) {
      const { data } = await saveTree({
        ...tree,
        status,
        name: tree.name.trim(),
        order: tree.order ?? 0
      });
      trees.value = [...trees.value.filter(t => t.id !== data.id), data].sort(
        (a, b) => a.order - b.order || a.id - b.id
      );
      if (editing) resetSearch();
      message(status === "draft" ? "草稿已保存" : "服务树" + statuses[status], {
        type: "success"
      });
    } else {
      await deleteTree(tree);
      trees.value = trees.value.filter(t => t.id !== tree.id);
      message("服务树已删除", { type: "success" });
    }
    if (editing) showForm.value = false;
    if (tree.id === form.value.id) setTree(emptyTree());
    await menu.load(true);
  } catch (e: any) {
    if (editing) formError.value = e.message || "操作失败";
    else {
      error.value = e.message || "操作失败";
      workspace.value?.scrollTo({ top: 0 });
    }
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <header class="bar panel">
    <n-button text :disabled="busy" @click="close"
      ><template #icon><Back /></template>返回图谱</n-button
    >
    <strong>服务树管理</strong>
  </header>
  <div ref="workspace" class="workspace">
    <n-alert v-if="error" class="notice" type="error">
      {{ error }}
      <n-button text @click="load">重新加载</n-button>
    </n-alert>

    <section class="panel collection">
      <section
        class="service-tree-toolbar toolbar"
        role="search"
        aria-label="查询条件"
      >
        <n-input
          id="service-tree-keyword"
          v-model:value="keyword"
          class="keyword"
          size="small"
          clearable
          aria-label="服务树名称"
          placeholder="请输入服务树名称"
          @keyup.enter="searchTrees"
        />
        <n-button
          size="small"
          type="primary"
          :disabled="busy"
          @click="searchTrees"
          >查询</n-button
        >
        <n-button size="small" :disabled="busy" @click="resetSearch"
          >重置</n-button
        >
        <n-button
          class="create-button"
          size="small"
          type="primary"
          :disabled="busy"
          @click="edit()"
        >
          <template #icon><Add /></template>新增服务树
        </n-button>
      </section>

      <div class="heading">
        <strong>服务树列表</strong>
        <small>共 {{ filteredTrees.length }} 条</small>
      </div>
      <n-spin :show="busy" class="collection-spin">
        <div v-if="treeCards.length" class="tree-card-grid">
          <article
            v-for="card in treeCards"
            :key="card.tree.id"
            class="tree-card"
          >
            <div class="tree-card-header">
              <span class="tree-card-icon"><Tree /></span>
              <div class="tree-card-title">
                <strong :title="card.tree.name">{{ card.tree.name }}</strong>
                <small
                  >根模型：{{ models.get(card.tree.root)?.name || "-" }}</small
                >
              </div>
              <n-tag
                size="small"
                round
                :bordered="false"
                :type="treeStatusType(card.tree)"
              >
                {{ card.tree.error ? "已失效" : statuses[card.tree.status] }}
              </n-tag>
            </div>
            <div class="tree-card-stats">
              <div class="stat-cell">
                <strong>{{ card.nodes.length }}</strong>
                <span>模型数</span>
              </div>
              <div class="stat-cell">
                <strong>{{ card.tree.steps.length }}</strong>
                <span>关联数</span>
              </div>
              <div class="stat-cell">
                <strong>{{ card.tree.order }}</strong>
                <span>显示顺序</span>
              </div>
            </div>
            <div class="tree-card-preview">
              <p v-if="card.tree.error" class="preview-error">
                {{ card.tree.error }}
              </p>
              <template v-else>
                <div
                  v-for="node in card.nodes"
                  :key="node.model.id"
                  class="preview-node"
                  :class="{ 'is-child': node.depth > 0 }"
                  :style="{ '--depth': node.depth }"
                >
                  <span class="preview-model">
                    <IconifyIconOffline
                      :icon="node.model.icon || 'ri:database-2-line'"
                      :style="{ color: modelIconColor(node.model.icon) }"
                    />
                    <span>{{ node.model.name }}</span>
                  </span>
                  <small v-if="node.edge" class="preview-relation"
                    >{{ node.label }} · {{ node.ratio }}</small
                  >
                </div>
              </template>
            </div>
            <div class="tree-card-footer">
              <n-button
                v-if="visibleIds.has(card.tree.id)"
                size="small"
                :disabled="busy"
                @click="router.push('/assets/tree/' + card.tree.id)"
                >查看数据</n-button
              >
              <div class="tree-card-actions">
                <n-button size="small" :disabled="busy" @click="edit(card.tree)"
                  >编辑</n-button
                >
                <n-popconfirm
                  v-if="card.tree.status === 'published' && !card.tree.error"
                  @positive-click="commit(card.tree, 'disabled')"
                >
                  <template #trigger>
                    <n-button size="small" :disabled="busy">停用</n-button>
                  </template>
                  停用后将从资产数据菜单中隐藏，确认停用？
                </n-popconfirm>
                <n-button
                  v-else-if="!card.tree.error"
                  size="small"
                  :disabled="busy"
                  @click="commit(card.tree, 'published')"
                  >发布</n-button
                >
                <n-popconfirm @positive-click="commit(card.tree)">
                  <template #trigger>
                    <n-button type="error" size="small" :disabled="busy"
                      >删除</n-button
                    >
                  </template>
                  确定删除「{{ card.tree.name }}」？原资产及关联将保留。
                </n-popconfirm>
              </div>
            </div>
          </article>
        </div>
        <n-empty
          v-else
          class="empty"
          :description="
            trees.length
              ? '未找到匹配的服务树，请调整查询条件'
              : '暂无服务树，请点击“新增服务树”创建'
          "
        >
          <template #icon><Tree /></template>
        </n-empty>
      </n-spin>
    </section>
  </div>

  <n-modal
    :show="showForm"
    preset="card"
    class="editor-modal"
    style="width: 1080px; max-width: calc(100vw - 32px)"
    :mask-closable="false"
    :closable="!busy"
    :close-on-esc="!busy"
    @update:show="updateFormVisible"
  >
    <template #header>
      <div class="modal-title">
        <span>{{ form.id ? "编辑服务树" : "新增服务树" }}</span>
        <n-tag v-if="dirty" size="small" type="warning" :bordered="false" round
          >未保存</n-tag
        >
      </div>
    </template>
    <n-alert v-if="formError" class="notice" type="error">
      {{ formError }}
    </n-alert>

    <section class="form-section">
      <div class="section-heading">
        <div>
          <span class="section-index">1</span>
          <div>
            <strong>基础信息</strong>
            <small>名称将显示在「资产数据」菜单中，数字越小越靠前</small>
          </div>
        </div>
      </div>
      <n-form
        label-placement="top"
        :show-feedback="false"
        :disabled="busy"
        class="basic-form"
        @submit.prevent
      >
        <n-form-item label="服务树名称" required>
          <n-input
            v-model:value="form.name"
            clearable
            show-count
            placeholder="例如：业务服务树"
            :maxlength="48"
          />
        </n-form-item>
        <n-form-item label="根模型（服务树的起点）" required>
          <n-select
            class="root-select"
            :value="form.root"
            :options="roots"
            :filter="filterOption"
            filterable
            clearable
            placeholder="请选择起点模型，如项目、部门"
            @update:value="replaceRoot"
          >
            <template #empty>{{
              roots.length ? "未找到匹配的模型" : "请先配置模型间的关联"
            }}</template>
          </n-select>
        </n-form-item>
        <n-form-item label="菜单显示顺序">
          <n-input-number
            v-model:value="form.order"
            :min="0"
            :max="2147483647"
            :precision="0"
            style="width: 100%"
          />
        </n-form-item>
      </n-form>
    </section>

    <section class="form-section builder-section">
      <div class="section-heading builder-heading">
        <div>
          <span class="section-index">2</span>
          <div>
            <strong>配置树结构</strong>
          </div>
        </div>
        <div class="builder-stats">
          <small v-if="form.root"
            >{{ treeLevels }} 层 · {{ structure.length }} 个模型 ·
            {{ form.steps.length }} 条关系</small
          >
          <small v-else>最多 5 层 · 16 条关系</small>
          <n-button
            v-if="form.steps.length"
            text
            type="error"
            size="small"
            :disabled="busy"
            @click="clearStructure"
            >清空关系</n-button
          >
        </div>
      </div>

      <div v-if="!form.root" class="builder-empty">
        <span class="tree-icon large"><Tree /></span>
        <strong>先选择一个根模型</strong>
        <p>
          根模型是服务树的起点。选择后，点击树节点上的「添加」即可扩展下级。
        </p>
        <div class="empty-flow">
          <span><b>1</b> 选择根模型</span>
          <span><b>2</b> 弹窗选择模型</span>
          <span><b>3</b> 预览并发布</span>
        </div>
      </div>

      <template v-else>
        <div class="service-tree-frame">
          <n-tree
            v-model:expanded-keys="expandedKeys"
            class="service-tree"
            :data="treeData"
            :render-label="renderServiceNode"
            :selectable="false"
            :expand-on-click="false"
            :indent="40"
            block-line
            show-line
          />
        </div>

        <n-alert v-if="invalid" class="structure-warning" type="warning">
          当前关系已失效或不连续，请移除后重新添加，或清空关系重新配置。
        </n-alert>

        <div v-if="ready" class="preview-bar">
          <div class="preview-info">
            <Eye />
            <strong>真实数据预览</strong>
            <small v-if="preview"
              >可展示 {{ preview.linked }} 个{{
                models.get(form.root)?.name
              }}，另有 {{ preview.unlinked }} 个未关联</small
            >
            <small v-else>{{ previewError || "正在统计关联数据…" }}</small>
          </div>
          <div class="preview-actions">
            <n-button
              text
              type="primary"
              size="small"
              :aria-expanded="showSamples"
              @click="showSamples = !showSamples"
            >
              {{ showSamples ? "收起路径示例" : "查看路径示例" }}
            </n-button>
            <n-button
              quaternary
              circle
              size="tiny"
              aria-label="刷新预览"
              :loading="previewing"
              @click="refresh++"
            >
              <template #icon><Refresh /></template>
            </n-button>
          </div>
        </div>
        <div v-if="showSamples && preview" class="samples">
          <div class="sample-title">真实实例路径示例</div>
          <div v-for="(path, i) in preview.samples" :key="i">
            {{ path.join(" → ") }}
          </div>
          <span v-if="!preview.linked"
            >暂无关联实例，请先在资产详情中建立模型实例间的关联。</span
          >
        </div>
      </template>
    </section>

    <template #footer>
      <div class="form-actions">
        <div
          class="submit-status"
          :class="{ complete: !missingRequirements.length }"
        >
          <small>{{ submitHint }}</small>
        </div>
        <div class="buttons">
          <n-button :disabled="busy" @click="closeForm">取消</n-button>
          <n-button
            v-if="dirty"
            :disabled="busy"
            title="还原到打开弹窗时的内容"
            @click="resetForm"
            >还原</n-button
          >
          <n-button
            v-if="form.status !== 'published'"
            :disabled="!canSubmit"
            @click="commit(form, 'draft')"
            >保存草稿</n-button
          >
          <n-button
            type="primary"
            :disabled="!canSubmit || (!dirty && form.status === 'published')"
            @click="commit(form, 'published')"
            >{{
              form.status === "published" ? "更新并发布" : "保存并发布"
            }}</n-button
          >
        </div>
      </div>
    </template>
  </n-modal>

  <n-modal
    v-model:show="childDialog"
    preset="card"
    class="child-dialog"
    style="width: 480px; max-width: calc(100vw - 32px)"
    :mask-closable="false"
    :closable="!busy"
    :close-on-esc="!busy"
  >
    <template #header>
      <div class="child-dialog-header">
        <span class="child-dialog-title">添加下级模型</span>
        <span class="child-dialog-subtitle">仅展示可直接关联的模型</span>
      </div>
    </template>
    <n-form
      label-placement="left"
      label-width="76"
      :show-feedback="false"
      :disabled="busy"
      class="child-form"
      @submit.prevent
    >
      <n-form-item label="上级模型">
        <div class="parent-model-inline">
          <IconifyIconOffline
            :icon="pickerParent?.icon || 'ri:database-2-line'"
            :style="{ color: modelIconColor(pickerParent?.icon) }"
          />
          <strong>{{ pickerParentName }}</strong>
        </div>
      </n-form-item>
      <n-form-item label="选择模型" required>
        <n-select
          :value="selectedCandidateKey || null"
          :options="childModelOptions"
          :node-props="childNodeProps"
          :filter="filterOption"
          filterable
          clearable
          placeholder="搜索并选择要添加的模型"
          @update:value="selectCandidate"
        >
          <template #empty>暂无可添加的模型</template>
        </n-select>
      </n-form-item>
    </n-form>

    <template #footer>
      <div class="child-footer">
        <div class="child-buttons">
          <n-button size="small" :disabled="busy" @click="closeModelPicker"
            >取消</n-button
          >
          <n-button
            size="small"
            type="primary"
            :disabled="!selectedCandidate || busy"
            @click="confirmAddChild"
            >确认添加</n-button
          >
        </div>
      </div>
    </template>
  </n-modal>
</template>
<style scoped>
.panel {
  min-width: 0;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

strong {
  font-size: 15px;
  color: #1e293b;
}

.bar,
.heading,
.form-actions,
.buttons,
.preview-bar,
.preview-info,
.preview-actions,
.modal-title,
.section-heading,
.builder-stats,
.empty-flow {
  display: flex;
  gap: 10px;
  align-items: center;
}

.bar {
  padding: 12px 16px;
  margin-bottom: 12px;
}

.bar strong {
  padding-left: 12px;
  border-left: 1px solid #e4e7ef;
}

small {
  font-size: 12px;
  color: #788499;
}

.workspace {
  flex: 1;
  min-height: 0;
  padding: 2px 2px 24px;
  overflow: auto;
}

.notice {
  margin-bottom: 12px;
}

.empty {
  padding: 32px 12px;
}

.service-tree-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 14px;
}

.service-tree-toolbar .keyword {
  width: 220px;
}

.service-tree-toolbar .create-button {
  margin-left: auto;
}

.collection {
  padding: 16px 20px 20px;
}

.heading {
  margin-bottom: 14px;
}

.modal-title {
  gap: 10px;
}

.modal-title > span {
  font-size: 16px;
  font-weight: 600;
}

.form-section {
  padding: 18px 20px;
  border: 1px solid #e5e7f0;
  border-radius: 10px;
}

.builder-section {
  margin-top: 16px;
}

.section-heading {
  gap: 12px;
  justify-content: space-between;
  margin-bottom: 16px;
}

.section-heading > div:first-child {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.section-heading > div:first-child > div {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.section-index {
  display: grid;
  flex: none;
  place-items: center;
  width: 24px;
  height: 24px;
  font-size: 13px;
  font-weight: 600;
  color: var(--primary);
  background: #efefff;
  border-radius: 50%;
}

.basic-form {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1.25fr) minmax(
      150px,
      0.55fr
    );
  gap: 14px 20px;
}

.basic-form :deep(.n-form-item) {
  min-width: 0;
}

.basic-form :deep(.n-form-item-label) {
  font-weight: 500;
}

.builder-stats {
  flex-wrap: wrap;
  justify-content: flex-end;
}

.builder-empty {
  padding: 28px 20px 24px;
  margin-top: 14px;
  text-align: center;
  background: #fafbfe;
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
}

.builder-empty p {
  margin: 8px 0 18px;
  color: #64748b;
}

.empty-flow {
  flex-wrap: wrap;
  gap: 12px 28px;
  justify-content: center;
  font-size: 13px;
  color: #475569;
}

.empty-flow b {
  display: inline-grid;
  place-items: center;
  width: 22px;
  height: 22px;
  margin-right: 5px;
  font-size: 12px;
  color: var(--primary);
  background: #efefff;
  border-radius: 50%;
}

.service-tree-frame {
  padding: 14px 16px;
  margin-top: 14px;
  overflow-x: auto;
  background: #fafbfe;
  border: 1px solid #e5e7f0;
  border-radius: 10px;
}

.service-tree {
  --n-node-color-hover: transparent !important;
  min-width: 680px;
}

.service-tree :deep(.n-tree-node-content) {
  margin: 3px 0;
}

.service-tree :deep(.n-tree-node:hover),
.service-tree :deep(.n-tree-node-content:hover) {
  background: transparent;
}

.service-tree :deep(.n-tree-node-content__text) {
  width: 100%;
  min-width: 0;
}

.service-tree :deep(.service-tree-node) {
  display: flex;
  gap: 12px;
  align-items: center;
  width: 100%;
  min-width: 0;
  padding: 10px 12px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
}

.service-tree :deep(.node-icon) {
  display: grid;
  flex: none;
  place-items: center;
  width: 32px;
  height: 32px;
  background: #f1f5f9;
  border-radius: 8px;
}

.service-tree :deep(.node-icon svg) {
  font-size: 18px;
}

.service-tree :deep(.node-info) {
  flex: 1;
  min-width: 0;
}

.service-tree :deep(.node-info strong),
.service-tree :deep(.node-info small) {
  display: block;
}

.service-tree :deep(.node-info strong) {
  font-size: 14px;
}

.service-tree :deep(.node-info small) {
  margin-top: 3px;
  line-height: 1.4;
}

.service-tree :deep(.level-text) {
  flex: none;
  padding: 3px 7px;
  font-size: 12px;
  color: #64748b;
  background: #f1f5f9;
  border-radius: 5px;
}

.service-tree :deep(.tree-node-actions) {
  display: flex;
  flex: none;
  gap: 14px;
  align-items: center;
  margin-left: 12px;
  white-space: nowrap;
}

:global(.child-dialog .n-card-header) {
  padding: 12px 18px;
  border-bottom: 1px solid #f1f5f9;
}

:global(.child-dialog .n-card-header__main) {
  font-size: 15px;
  line-height: 22px;
}

:global(.child-dialog .n-card-header__close) {
  top: 12px;
  right: 18px;
}

:global(.child-dialog .n-card-content) {
  padding: 14px 18px 16px;
}

:global(.child-dialog .n-card__footer) {
  padding: 12px 18px;
  border-top: 1px solid #f1f5f9;
}

.child-dialog-header {
  display: flex;
  gap: 10px;
  align-items: baseline;
}

.child-dialog-title {
  font-size: 15px;
  font-weight: 600;
  color: #1e293b;
}

.child-dialog-subtitle {
  font-size: 12px;
  font-weight: 400;
  color: #94a3b8;
}

.child-form :deep(.n-form-item) {
  margin-bottom: 12px;
}

.child-form :deep(.n-form-item:last-child) {
  margin-bottom: 0;
}

.child-form :deep(.n-form-item-label__text) {
  font-size: 13px;
  color: #475569;
}

.parent-model-inline {
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 34px;
  font-size: 13px;
  color: #1e293b;
}

.parent-model-inline svg {
  font-size: 16px;
}

.parent-model-inline strong {
  font-weight: 600;
}

:global(.n-base-select-option[data-relation]) {
  padding-right: 132px;
}

:global(.n-base-select-option[data-relation] .n-base-select-option__content) {
  min-width: 0;
}

:global(.n-base-select-option[data-relation]::after) {
  position: absolute;
  top: 50%;
  right: 34px;
  padding: 1px 7px;
  font-size: 12px;
  line-height: 18px;
  color: #4f46e5;
  pointer-events: none;
  content: attr(data-relation);
  background: #eef2ff;
  border-radius: 4px;
  transform: translateY(-50%);
}

.child-footer {
  display: flex;
  align-items: center;
  justify-content: flex-end;
}

.child-buttons {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
}

.child-buttons :deep(.n-button) {
  font-size: 13px;
}

.structure-warning {
  margin-top: 12px;
}

.preview-bar {
  gap: 12px;
  justify-content: space-between;
  padding: 10px 12px;
  margin-top: 14px;
  background: #f8fafc;
  border-radius: 8px;
}

.preview-info {
  flex-wrap: wrap;
  gap: 6px 10px;
}

.preview-info svg {
  flex: none;
  font-size: 18px;
  color: var(--primary);
}

.preview-info strong {
  font-size: 13px;
}

.preview-actions {
  flex: none;
  gap: 4px;
  margin-left: auto;
}

.sample-title {
  font-weight: 600;
}

.tree-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 30px;
  height: 30px;
  font-size: 18px;
  color: var(--primary);
  background: #efefff;
  border-radius: 8px;
}

.tree-icon.large {
  width: 44px;
  height: 44px;
  margin: 0 auto 12px;
  font-size: 24px;
}

.collection-spin {
  display: block;
  min-height: 120px;
}

.tree-card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(360px, 100%), 1fr));
  gap: 18px;
}

.tree-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding: 18px 20px 14px;
  background: #fff;
  border: 1px solid #e8ecf4;
  border-radius: 12px;
  box-shadow: 0 2px 6px rgb(15 23 42 / 3%);
  transition:
    border-color 0.2s,
    box-shadow 0.2s;
}

.tree-card:hover {
  border-color: #c7d2fe;
  box-shadow: 0 6px 20px rgb(79 70 229 / 8%);
}

.tree-card-header {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  min-width: 0;
}

.tree-card-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 40px;
  height: 40px;
  font-size: 20px;
  color: var(--primary);
  background: #eef2ff;
  border-radius: 10px;
}

.tree-card-title {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding-top: 1px;
}

.tree-card-title strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 15px;
  font-weight: 600;
  line-height: 20px;
  color: #1e293b;
  white-space: nowrap;
}

.tree-card-title small {
  font-size: 12px;
  color: #64748b;
}

.tree-card-header .n-tag {
  flex: none;
  margin-top: 1px;
}

.tree-card-stats {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  padding: 9px 0;
  margin-top: 16px;
  background: #f8fafc;
  border-radius: 8px;
}

.stat-cell {
  display: flex;
  gap: 6px;
  align-items: baseline;
  justify-content: center;
}

.stat-cell + .stat-cell {
  border-left: 1px solid #e5e9f2;
}

.stat-cell strong {
  font-size: 15px;
  font-weight: 600;
  color: #1e293b;
}

.stat-cell span {
  font-size: 12px;
  color: #64748b;
}

.tree-card-preview {
  min-height: 76px;
  max-height: 160px;
  padding: 8px 12px;
  margin-top: 12px;
  overflow: auto;
  background: #fafbfe;
  border: 1px solid #f1f5f9;
  border-radius: 8px;
}

.preview-node {
  position: relative;
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 30px;
  padding-left: calc(var(--depth) * 20px);
  font-size: 13px;
  color: #1e293b;
}

.preview-node.is-child::before {
  position: absolute;
  top: 0;
  bottom: 15px;
  left: calc(var(--depth) * 20px - 12px);
  width: 9px;
  content: "";
  border-bottom: 1px solid #cbd5e1;
  border-left: 1px solid #cbd5e1;
  border-bottom-left-radius: 4px;
}

.preview-model {
  display: flex;
  gap: 7px;
  align-items: center;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.preview-model svg {
  flex: none;
  font-size: 15px;
}

.preview-relation {
  flex: none;
  padding: 0 6px;
  font-size: 11px;
  line-height: 18px;
  color: #6366f1;
  background: #eef2ff;
  border-radius: 4px;
}

.preview-error {
  margin: 0;
  font-size: 12px;
  color: #dc2626;
}

.tree-card-footer {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  padding-top: 14px;
  margin-top: auto;
}

.tree-card-actions {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.tree-card-footer :deep(.n-button) {
  border-radius: 6px;
}

.tree-card-footer :deep(.n-button--default-type) {
  padding: 0 12px;
  font-size: 13px;
}

.tree-card-actions :deep(.n-popconfirm) {
  display: inline-flex;
}

.form-actions {
  flex-wrap: wrap;
  justify-content: space-between;
  width: 100%;
}

.submit-status small {
  font-weight: 500;
  color: #b45309;
}

.submit-status.complete small {
  color: #15803d;
}

.buttons {
  flex-wrap: wrap;
  margin-left: auto;
}

.samples {
  padding: 10px 14px;
  margin-top: 14px;
  font-size: 13px;
  line-height: 2;
  overflow-wrap: anywhere;
  background: #f7f8fc;
  border-radius: 8px;
}

.editor-modal :deep(.n-card__content) {
  max-height: calc(100vh - 230px);
  overflow: auto;
}

@media (width <= 920px) {
  .basic-form {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .basic-form > :last-child {
    grid-column: 1/-1;
    max-width: 260px;
  }
}

@media (width <= 720px) {
  .service-tree-toolbar .keyword {
    flex: 1 1 200px;
    width: auto;
  }

  .service-tree-toolbar .create-button {
    margin-left: 0;
  }

  .builder-heading {
    flex-wrap: wrap;
    align-items: flex-start;
  }
}

@media (width <= 560px) {
  .collection,
  .form-section {
    padding: 14px;
  }

  .service-tree-toolbar .keyword,
  .service-tree-toolbar .create-button {
    width: 100%;
  }

  .basic-form {
    grid-template-columns: minmax(0, 1fr);
    gap: 12px;
  }

  .basic-form > :last-child {
    grid-column: auto;
    max-width: none;
  }

  .builder-stats {
    justify-content: flex-start;
  }

  .empty-flow {
    flex-direction: column;
    gap: 8px;
    align-items: flex-start;
    width: fit-content;
    margin: 0 auto;
    text-align: left;
  }

  .service-tree-frame {
    padding: 10px;
  }

  .service-tree {
    min-width: 580px;
  }

  .service-tree :deep(.level-text) {
    display: none;
  }

  .preview-bar {
    align-items: flex-start;
  }

  .preview-actions {
    margin-left: 0;
  }

  .submit-status {
    width: 100%;
  }

  .buttons {
    gap: 6px;
  }

  .buttons :deep(.n-button) {
    padding: 0 10px;
  }

  .buttons :deep(.n-button__content) {
    font-size: 13px;
  }
}
</style>
