<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import type { DataTableColumns } from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import {
  addInstanceRelation,
  CARDINALITY_SHORT,
  getInstanceRelations,
  getInstances,
  getModels,
  getRelationBindings,
  removeInstanceRelation,
  type AssetModel,
  type InstanceRelation,
  type InstanceRow,
  type ModelField,
  type ModelRelationBinding
} from "@/api/cmdb";
import { IconifyIconOnline } from "@/components/ReIcon";
import { modelNodeSvgUri } from "../../models/modelIcons";
import { fmtCell } from "../fieldFormat";

defineOptions({ name: "CmdbRelationsTable" });

const props = defineProps<{
  /** 要展示关系的实例 id */
  instanceId: number | null;
  model: AssetModel | null;
}>();

const relations = ref<InstanceRelation[]>([]);
/** 当前模型作为源（出向）/ 作为目标（入向）的模型关联绑定 */
const outBindings = ref<ModelRelationBinding[]>([]);
const inBindings = ref<ModelRelationBinding[]>([]);
const models = ref<AssetModel[]>([]);
const loading = ref(false);

/** 对端实例数据：modelCode -> (实例 id -> 行)，用于渲染默认展示字段列 */
const peerRows = ref<Record<string, Record<number, InstanceRow>>>({});
/** 无权限或加载失败的对端模型，表格退化为只展示实例名 */
const peerFailed = ref<Set<string>>(new Set());

async function load() {
  if (!props.instanceId) return;
  loading.value = true;
  try {
    await loadRelations();
  } finally {
    loading.value = false;
  }
}

async function loadRelations() {
  if (!props.instanceId) return;
  try {
    const res = await getInstanceRelations(props.instanceId);
    relations.value = res.data || [];
  } catch {
    message("加载关联关系失败", { type: "error" });
  }
}

async function loadMeta() {
  if (!props.model) return;
  try {
    const [out, inn, ms] = await Promise.all([
      getRelationBindings({ source_model: props.model.id }),
      getRelationBindings({ target_model: props.model.id }),
      getModels()
    ]);
    outBindings.value = out.data || [];
    inBindings.value = inn.data || [];
    models.value = ms.data || [];
  } catch {
    message("加载关联配置失败", { type: "error" });
  }
}

// ---------------- 按关系（模型关联绑定）分组 ----------------

interface RelGroup {
  key: string;
  binding: ModelRelationBinding;
  /** true=当前实例是目标（对端 → 当前实例）；对称关系恒为 false */
  incoming: boolean;
  /** 当前视角下的关系名（入向取反向名称） */
  label: string;
  peerModelCode: string;
  peerModelName: string;
  rels: InstanceRelation[];
}

const groups = computed<RelGroup[]>(() => {
  const list: RelGroup[] = [];
  const push = (
    binding: ModelRelationBinding,
    incoming: boolean,
    label: string,
    peer: { code: string; name: string }
  ) => {
    const rels = relations.value.filter(rel => {
      if (rel.relation !== binding.relation) return false;
      if (rel.relation_is_symmetric) {
        return (
          (rel.source === props.instanceId &&
            rel.target_model_code === peer.code) ||
          (rel.target === props.instanceId &&
            rel.source_model_code === peer.code)
        );
      }
      return incoming
        ? rel.target === props.instanceId && rel.source_model_code === peer.code
        : rel.source === props.instanceId &&
            rel.target_model_code === peer.code;
    });
    list.push({
      key: `b-${binding.id}-${incoming ? "in" : "out"}-${peer.code}`,
      binding,
      incoming,
      label,
      peerModelCode: peer.code,
      peerModelName: peer.name,
      rels
    });
  };
  for (const b of outBindings.value) {
    push(b, false, b.relation_name, {
      code: b.target_model_code,
      name: b.target_model_name
    });
  }
  for (const b of inBindings.value) {
    if (b.relation_is_symmetric) {
      // 对称关系无方向，当前模型为源时已并入出向组；仅作目标时补一组（对端为源）
      if (b.source_model === props.model?.id) continue;
      push(b, false, b.relation_name, {
        code: b.source_model_code,
        name: b.source_model_name
      });
    } else {
      push(b, true, b.relation_inverse_name || `${b.relation_name}（被）`, {
        code: b.source_model_code,
        name: b.source_model_name
      });
    }
  }
  // 有数据的分组排在前面，空分组沉底（保持各自原有顺序）
  return list.sort(
    (a, b) => (b.rels.length > 0 ? 1 : 0) - (a.rels.length > 0 ? 1 : 0)
  );
});

function groupModel(g: RelGroup) {
  return models.value.find(m => m.code === g.peerModelCode) ?? null;
}

/** 表格列：对端模型的默认展示字段（有序），未配置时展示全部启用字段 */
function groupFields(g: RelGroup): ModelField[] {
  const m = groupModel(g);
  if (!m || peerFailed.value.has(g.peerModelCode)) return [];
  const active = m.fields.filter(f => f.is_active);
  const defaults = (m.default_fields || [])
    .map(c => active.find(f => f.code === c))
    .filter((f): f is ModelField => !!f);
  return defaults.length ? defaults : active;
}

const groupIconCache = new Map<string, string>();
function groupIcon(g: RelGroup) {
  const icon = groupModel(g)?.icon ?? null;
  const key = `${icon}|${g.peerModelName}`;
  if (!groupIconCache.has(key)) {
    groupIconCache.set(key, modelNodeSvgUri(icon, g.peerModelName));
  }
  return groupIconCache.get(key)!;
}

// ---------------- 对端实例数据 ----------------

/** 关系中对端实例的 id */
function peerIdOf(g: RelGroup, rel: InstanceRelation) {
  if (!g.incoming) {
    return rel.source === props.instanceId ? rel.target : rel.source;
  }
  return rel.source;
}

function peerNameOf(rel: InstanceRelation) {
  return rel.source === props.instanceId
    ? rel.target_display
    : rel.source_display;
}

function peerRowOf(g: RelGroup, rel: InstanceRow | InstanceRelation) {
  return (
    peerRows.value[g.peerModelCode]?.[peerIdOf(g, rel as InstanceRelation)] ??
    null
  );
}

/** 对端实例行缺失（未加载到）时首列退化为展示名 */
function cellText(g: RelGroup, rel: InstanceRelation, f: ModelField) {
  const row = peerRowOf(g, rel);
  if (!row) return f === groupFields(g)[0] ? peerNameOf(rel) : "-";
  return fmtCell(f, row[f.code], row.ref_display?.[f.code]) ?? "-";
}

/** 加载中的对端模型，避免 watcher 与 init 并发重复请求 */
const peerLoading = new Set<string>();

/** 对端实例并行加载，全部就绪后一次性赋值，避免表格逐组跳变 */
async function loadPeerRows() {
  const codes = [...new Set(groups.value.map(g => g.peerModelCode))].filter(
    c => !peerRows.value[c] && !peerFailed.value.has(c) && !peerLoading.has(c)
  );
  if (!codes.length) return;
  codes.forEach(c => peerLoading.add(c));
  const results = await Promise.all(
    codes.map(async code => {
      try {
        const res = await getInstances(code, { page_size: 500 });
        const map: Record<number, InstanceRow> = {};
        res.data.list.forEach(i => (map[i.id] = i));
        return { code, map };
      } catch {
        return { code, map: null };
      } finally {
        peerLoading.delete(code);
      }
    })
  );
  const rows = { ...peerRows.value };
  const failed = new Set(peerFailed.value);
  for (const r of results) {
    if (r.map) rows[r.code] = r.map;
    else failed.add(r.code);
  }
  peerRows.value = rows;
  peerFailed.value = failed;
}

watch(() => groups.value.map(g => g.peerModelCode).join(","), loadPeerRows);

// ---------------- 添加 / 移除关联数据 ----------------

const addDialog = ref(false);
const addGroup = ref<RelGroup | null>(null);
const adding = ref(false);

/** 弹窗内候选实例表格：远程搜索 + 分页 */
const candRows = ref<InstanceRow[]>([]);
const candTotal = ref(0);
const candPage = ref(1);
const candPageSize = 10;
const candSearch = ref("");
const candLoading = ref(false);
const checkedIds = ref<number[]>([]);

/** 已关联（或自身）的对端实例，表格里禁止再勾选 */
const linkedIds = computed(() => {
  const g = addGroup.value;
  const set = new Set(g?.rels.map(rel => peerIdOf(g, rel)) ?? []);
  if (props.instanceId) set.add(props.instanceId);
  return set;
});

/** 基数约束下当前实例侧是否可关联多个对端 */
const multiPick = computed(() => {
  const b = addGroup.value?.binding;
  if (!b) return true;
  return addGroup.value!.incoming
    ? b.cardinality !== "one_to_one" && b.cardinality !== "one_to_many"
    : b.cardinality !== "one_to_one" && b.cardinality !== "many_to_one";
});

/** 候选表格列：对端模型的默认展示字段（有序），无字段定义时只展示实例名 */
const candColumns = computed<DataTableColumns<InstanceRow>>(() => {
  const cols: DataTableColumns<InstanceRow> = [
    {
      type: "selection",
      disabled: row => linkedIds.value.has(row.id)
    }
  ];
  const fields = addGroup.value ? groupFields(addGroup.value) : [];
  if (!fields.length) {
    cols.push({ title: "实例", key: "display_name" });
    return cols;
  }
  fields.forEach(f =>
    cols.push({
      title: f.name,
      key: f.code,
      ellipsis: { tooltip: true },
      render: row =>
        String(fmtCell(f, row[f.code], row.ref_display?.[f.code]) ?? "-")
    })
  );
  return cols;
});

async function loadCandidates() {
  const g = addGroup.value;
  if (!g) return;
  candLoading.value = true;
  try {
    const res = await getInstances(g.peerModelCode, {
      page: candPage.value,
      page_size: candPageSize,
      search: candSearch.value || undefined
    });
    candRows.value = res.data.list;
    candTotal.value = res.data.total;
  } catch (e: any) {
    candRows.value = [];
    candTotal.value = 0;
    message(e?.message || "对端模型未订阅，无法加载候选实例", {
      type: "warning"
    });
  } finally {
    candLoading.value = false;
  }
}

function onCandSearch() {
  candPage.value = 1;
  loadCandidates();
}

function onCheck(ids: Array<string | number>) {
  const list = ids.map(Number);
  // 基数为「一」时只允许单选，保留最后勾选的一项
  checkedIds.value = multiPick.value ? list : list.slice(-1);
}

function openAdd(g: RelGroup) {
  addGroup.value = g;
  checkedIds.value = [];
  candSearch.value = "";
  candPage.value = 1;
  candRows.value = [];
  candTotal.value = 0;
  addDialog.value = true;
  loadCandidates();
}

async function submitRelation() {
  const g = addGroup.value;
  if (!g || !checkedIds.value.length) {
    message("请勾选要关联的对端实例", { type: "warning" });
    return;
  }
  adding.value = true;
  let okCount = 0;
  let failMsg = "";
  for (const id of checkedIds.value) {
    try {
      // 入向组：关系方向为 对端实例 → 当前实例，在对端实例上创建
      if (g.incoming) {
        await addInstanceRelation(id, {
          relation: g.binding.relation,
          target: props.instanceId!
        });
      } else {
        await addInstanceRelation(props.instanceId!, {
          relation: g.binding.relation,
          target: id
        });
      }
      okCount++;
    } catch (e: any) {
      failMsg = e?.message || "添加失败";
    }
  }
  adding.value = false;
  if (okCount) {
    message(`已添加 ${okCount} 条关联数据`, { type: "success" });
    addDialog.value = false;
    await loadRelations();
  }
  if (okCount < checkedIds.value.length) {
    message(failMsg || "部分关联添加失败", { type: "error" });
  }
}

async function removeRel(rel: InstanceRelation) {
  try {
    await removeInstanceRelation(props.instanceId!, rel.id);
    message("已移除", { type: "success" });
    relations.value = relations.value.filter(r => r.id !== rel.id);
  } catch (e: any) {
    message(e?.message || "移除失败", { type: "error" });
  }
}

/** 首次/切换实例时一次性就绪：关系+绑定+模型+对端实例都加载完再渲染，避免多次布局跳变 */
async function init() {
  if (!props.instanceId || !props.model) return;
  loading.value = true;
  try {
    await Promise.all([loadRelations(), loadMeta()]);
    await loadPeerRows();
  } finally {
    loading.value = false;
  }
}

onMounted(init);

watch(
  () => props.instanceId,
  (id, oldId) => {
    if (!id || id === oldId) return;
    relations.value = [];
    init();
  }
);

watch(
  () => props.model?.id,
  (id, oldId) => {
    if (!id || id === oldId) return;
    outBindings.value = [];
    inBindings.value = [];
    init();
  }
);
</script>

<template>
  <div class="relations-table">
    <div class="rt-toolbar">
      <span class="rt-stat">{{ relations.length }} 条关联</span>
      <n-button size="small" :loading="loading" @click="load">刷新</n-button>
    </div>
    <n-spin :show="loading" class="rt-spin">
      <n-empty
        v-if="!loading && !groups.length"
        description="当前模型未配置模型关联，请先在「模型管理」中添加模型的关联关系"
        class="rt-empty"
      />
      <div v-for="g in groups" :key="g.key" class="rel-group">
        <div class="group-header">
          <img class="group-icon" :src="groupIcon(g)" alt="" />
          <span class="group-name">{{ g.label }}</span>
          <span class="group-model">{{ g.peerModelName }}</span>
          <span class="group-dir">
            {{
              g.binding.relation_is_symmetric
                ? "双向"
                : g.incoming
                  ? "入向"
                  : "出向"
            }}
            · {{ CARDINALITY_SHORT[g.binding.cardinality] }}
          </span>
          <span class="group-count">{{ g.rels.length }} 条</span>
          <n-button
            text
            size="small"
            class="group-add"
            :title="`添加关联数据（${g.peerModelName}）`"
            @click="openAdd(g)"
          >
            <template #icon>
              <IconifyIconOnline icon="ri:add-circle-line" width="17" />
            </template>
          </n-button>
        </div>
        <table class="table">
          <thead>
            <tr>
              <template v-if="groupFields(g).length">
                <th v-for="f in groupFields(g)" :key="f.code">{{ f.name }}</th>
              </template>
              <th v-else>实例</th>
              <th style="width: 140px">创建时间</th>
              <th style="width: 60px">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-if="!g.rels.length">
              <td
                :colspan="(groupFields(g).length || 1) + 2"
                class="empty-cell"
              >
                暂无数据，点右上角「+」添加关联数据
              </td>
            </tr>
            <tr v-for="rel in g.rels" :key="rel.id">
              <template v-if="groupFields(g).length">
                <td v-for="f in groupFields(g)" :key="f.code">
                  {{ cellText(g, rel, f) }}
                </td>
              </template>
              <td v-else>{{ peerNameOf(rel) }}</td>
              <td>{{ dayjs(rel.created_at).format("YYYY-MM-DD HH:mm") }}</td>
              <td>
                <n-popconfirm @positive-click="removeRel(rel)">
                  <template #trigger>
                    <n-button text type="error" size="small" title="移除关系">
                      <template #icon>
                        <IconifyIconOnline
                          icon="ri:delete-bin-line"
                          width="15"
                        />
                      </template>
                    </n-button>
                  </template>
                  确认移除该关系？
                </n-popconfirm>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </n-spin>

    <n-modal
      v-model:show="addDialog"
      preset="card"
      :title="`添加关联数据 - ${addGroup?.label ?? ''}`"
      style="width: 75%; max-width: 1200px"
      :bordered="false"
    >
      <div class="cand-toolbar">
        <n-input
          v-model:value="candSearch"
          size="small"
          clearable
          :placeholder="`按名称搜索${addGroup?.peerModelName ?? '对端实例'}`"
          class="cand-search"
          @keyup.enter="onCandSearch"
          @clear="onCandSearch"
        />
        <n-button size="small" @click="onCandSearch">搜索</n-button>
      </div>
      <n-data-table
        size="small"
        remote
        class="cand-table"
        :columns="candColumns"
        :data="candRows"
        :loading="candLoading"
        :row-key="row => row.id"
        :checked-row-keys="checkedIds"
        :pagination="{
          page: candPage,
          pageSize: candPageSize,
          itemCount: candTotal
        }"
        @update:checked-row-keys="onCheck"
        @update:page="
          p => {
            candPage = p;
            loadCandidates();
          }
        "
      />
      <div class="cand-tip">
        已选 {{ checkedIds.length }} 个{{
          multiPick ? "" : "（该关系为一对一约束，只能选一个）"
        }}，已关联的实例不可重复勾选
      </div>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="addDialog = false">取消</n-button>
          <n-button
            type="primary"
            :loading="adding"
            :disabled="!checkedIds.length"
            @click="submitRelation"
          >
            确定{{ checkedIds.length ? `（${checkedIds.length}）` : "" }}
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.rt-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.rt-stat {
  font-size: 12px;
  color: #94a3b8;
}

.rt-empty {
  padding: 64px 0;
}

.rt-spin {
  min-height: 200px;
}

.rel-group + .rel-group {
  margin-top: 16px;
}

.group-header {
  display: flex;
  align-items: center;
  padding-left: 8px;
  margin-bottom: 8px;
  border-left: 3px solid var(--primary-color);
}

.group-icon {
  width: 22px;
  height: 22px;
  margin-right: 8px;
}

.group-name {
  font-size: 13px;
  font-weight: 600;
  color: #1e293b;
}

.group-model {
  margin-left: 8px;
  font-size: 12px;
  color: #64748b;
}

.group-dir {
  margin-left: 8px;
  font-size: 11px;
  color: #94a3b8;
}

.group-count {
  margin-left: 8px;
  font-size: 11px;
  color: #cbd5e1;
}

.group-add {
  margin-left: 6px;
  color: var(--primary-color);
}

.table {
  width: 100%;
  font-size: 12px;
  table-layout: fixed;
  border-collapse: collapse;
}

.table th,
.table td {
  padding: 8px 10px;
  overflow: hidden;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  border-bottom: 1px solid #f2f3f7;
}

.empty-cell {
  color: #cbd5e1;
  text-align: center !important;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.cand-toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 10px;
}

.cand-search {
  width: 240px;
}

.cand-table {
  font-size: 12px;
}

.cand-tip {
  margin-top: 8px;
  font-size: 12px;
  color: #94a3b8;
}
</style>
