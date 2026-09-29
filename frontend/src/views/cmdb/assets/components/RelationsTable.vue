<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import {
  addInstanceRelation,
  CARDINALITY_SHORT,
  getInstanceRelations,
  getInstances,
  getRelationBindings,
  removeInstanceRelation,
  type AssetModel,
  type InstanceRelation,
  type ModelRelationBinding
} from "@/api/cmdb";
import { IconifyIconOnline } from "@/components/ReIcon";
import { modelNodeSvgUri } from "../../models/modelIcons";

defineOptions({ name: "CmdbRelationsTable" });

const props = defineProps<{
  /** 要展示关系的实例 id */
  instanceId: number | null;
  model: AssetModel | null;
}>();

const relations = ref<InstanceRelation[]>([]);
/** 当前模型作为源（出向添加）/ 作为目标（入向添加）的模型关联绑定 */
const outBindings = ref<ModelRelationBinding[]>([]);
const inBindings = ref<ModelRelationBinding[]>([]);
const loading = ref(false);

async function load() {
  if (!props.instanceId) return;
  loading.value = true;
  try {
    const res = await getInstanceRelations(props.instanceId);
    relations.value = res.data || [];
  } catch {
    message("加载关联关系失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadBindings() {
  if (!props.model) return;
  const [out, inn] = await Promise.all([
    getRelationBindings({ source_model: props.model.id }),
    getRelationBindings({ target_model: props.model.id })
  ]);
  outBindings.value = out.data || [];
  inBindings.value = inn.data || [];
}

/** 关系展示方向：当前实例是源还是目标 */
function relView(rel: InstanceRelation) {
  const isSource = rel.source === props.instanceId;
  // 对称关系无方向；非对称时入向用反向名称（未配置则回退「名称（被）」）
  const label = rel.relation_is_symmetric
    ? rel.relation_name
    : isSource
      ? rel.relation_name
      : rel.relation_inverse_name || `${rel.relation_name}（被）`;
  const arrow = rel.relation_is_symmetric ? "—" : isSource ? "→" : "←";
  return {
    direction: `${arrow} ${label}`,
    peer: isSource ? rel.target_display : rel.source_display
  };
}

// ---------------- 按对端模型分组 ----------------

interface RelGroup {
  key: string;
  modelCode: string;
  modelName: string;
  modelIcon: string | null;
  /** true=对端是源（它 → 当前实例）；对称与出向都为 false */
  incoming: boolean;
  rels: InstanceRelation[];
}

const groups = computed<RelGroup[]>(() => {
  const map = new Map<string, RelGroup>();
  relations.value.forEach(rel => {
    const isSource = rel.source === props.instanceId;
    const incoming = !isSource && !rel.relation_is_symmetric;
    const peer = isSource
      ? {
          modelCode: rel.target_model_code,
          modelName: rel.target_model_name,
          modelIcon: rel.target_model_icon
        }
      : {
          modelCode: rel.source_model_code,
          modelName: rel.source_model_name,
          modelIcon: rel.source_model_icon
        };
    const key = `${incoming ? "in" : "out"}-${peer.modelCode}`;
    if (!map.has(key)) {
      map.set(key, { key, incoming, rels: [], ...peer });
    }
    map.get(key)!.rels.push(rel);
  });
  return [...map.values()];
});

const groupIconCache = new Map<string, string>();
function groupIcon(g: RelGroup) {
  const key = `${g.modelIcon}|${g.modelName}`;
  if (!groupIconCache.has(key)) {
    groupIconCache.set(key, modelNodeSvgUri(g.modelIcon, g.modelName));
  }
  return groupIconCache.get(key)!;
}

/** 该分组可用来添加关系的绑定（出向组查 target 侧，入向组查 source 侧） */
function groupBindings(g: RelGroup) {
  const pool = g.incoming ? inBindings.value : outBindings.value;
  return pool.filter(b =>
    g.incoming
      ? b.source_model_code === g.modelCode
      : b.target_model_code === g.modelCode
  );
}

// ---------------- 添加 / 移除关系 ----------------

const addDialog = ref(false);
const addGroup = ref<RelGroup | null>(null);
const selectedBinding = ref<number | null>(null);
const selectedTarget = ref<number | null>(null);
const targetOptions = ref<Array<{ id: number; label: string }>>([]);

const addBindingOptions = computed(() =>
  addGroup.value ? groupBindings(addGroup.value) : []
);

const relationOptions = computed(() =>
  addBindingOptions.value.map(b => ({
    label: `${b.relation_name}（${CARDINALITY_SHORT[b.cardinality]}）`,
    value: b.id
  }))
);

const targetSelectOptions = computed(() =>
  targetOptions.value.map(o => ({ label: o.label, value: o.id }))
);

function openAdd(g: RelGroup) {
  addGroup.value = g;
  selectedBinding.value = null;
  selectedTarget.value = null;
  targetOptions.value = [];
  addDialog.value = true;
  // 该模型只有一种关系绑定时自动预选
  if (groupBindings(g).length === 1) {
    onRelationChange(groupBindings(g)[0].id);
  }
}

async function onRelationChange(bindingId: number) {
  selectedBinding.value = bindingId;
  selectedTarget.value = null;
  targetOptions.value = [];
  const binding = addBindingOptions.value.find(b => b.id === bindingId);
  if (!binding || !addGroup.value) return;
  const modelCode = addGroup.value.incoming
    ? binding.source_model_code
    : binding.target_model_code;
  try {
    const res = await getInstances(modelCode, { page_size: 500 });
    targetOptions.value = res.data.list.map(i => ({
      id: i.id,
      label: i.display_name
    }));
  } catch (e: any) {
    targetOptions.value = [];
    message(e?.message || "对端模型未订阅，无法加载候选实例", {
      type: "warning"
    });
  }
}

async function submitRelation() {
  const binding = addBindingOptions.value.find(
    b => b.id === selectedBinding.value
  );
  const g = addGroup.value;
  if (!binding || !g || !selectedTarget.value) {
    message("请选择关系与对端实例", { type: "warning" });
    return;
  }
  // 入向组：关系方向为 对端实例 → 当前实例，在对端实例上创建
  if (g.incoming) {
    await addInstanceRelation(selectedTarget.value, {
      relation: binding.relation,
      target: props.instanceId!
    });
  } else {
    await addInstanceRelation(props.instanceId!, {
      relation: binding.relation,
      target: selectedTarget.value
    });
  }
  message("关系已添加", { type: "success" });
  addDialog.value = false;
  await load();
}

async function removeRel(rel: InstanceRelation) {
  await removeInstanceRelation(props.instanceId!, rel.id);
  message("已移除", { type: "success" });
  relations.value = relations.value.filter(r => r.id !== rel.id);
}

onMounted(() => {
  load();
  loadBindings();
});

watch(
  () => props.instanceId,
  (id, oldId) => {
    if (!id || id === oldId) return;
    relations.value = [];
    load();
  }
);
</script>

<template>
  <div class="relations-table">
    <div class="rt-toolbar">
      <span class="rt-stat">{{ relations.length }} 条关联</span>
      <n-button size="small" :loading="loading" @click="load">刷新</n-button>
    </div>
    <n-spin :show="loading">
      <n-empty
        v-if="!groups.length"
        description="暂无关联数据"
        class="rt-empty"
      />
      <div v-for="g in groups" :key="g.key" class="rel-group">
        <div class="group-header">
          <img class="group-icon" :src="groupIcon(g)" alt="" />
          <span class="group-name">{{ g.modelName }}</span>
          <span class="group-dir">{{ g.incoming ? "入向" : "出向" }}</span>
          <span class="group-count">{{ g.rels.length }} 条</span>
          <n-button
            text
            size="small"
            class="group-add"
            :disabled="!groupBindings(g).length"
            :title="
              groupBindings(g).length
                ? `添加与「${g.modelName}」的关联`
                : '当前模型未定义与该模型的关系绑定'
            "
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
              <th style="width: 220px">关系</th>
              <th>对端实例</th>
              <th style="width: 160px">创建时间</th>
              <th style="width: 60px">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="rel in g.rels" :key="rel.id">
              <td>{{ relView(rel).direction }}</td>
              <td>{{ relView(rel).peer }}</td>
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
      :title="`添加关联${addGroup ? ` → ${addGroup.modelName}` : ''}`"
      style="width: 480px"
      :bordered="false"
    >
      <n-form label-placement="left" :label-width="90">
        <n-form-item label="关系类型" required>
          <n-select
            v-model:value="selectedBinding"
            placeholder="选择关系"
            :options="relationOptions"
            @update:value="onRelationChange"
          />
        </n-form-item>
        <n-form-item
          :label="addGroup?.incoming ? '源实例' : '目标实例'"
          required
        >
          <n-select
            v-model:value="selectedTarget"
            filterable
            placeholder="选择对端实例"
            :options="targetSelectOptions"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="addDialog = false">取消</n-button>
          <n-button type="primary" @click="submitRelation">确定</n-button>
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

.group-add:disabled {
  color: #cbd5e1;
}

.table {
  width: 100%;
  font-size: 12px;
  border-collapse: collapse;
}

.table th,
.table td {
  padding: 8px 10px;
  text-align: left;
  border-bottom: 1px solid #f2f3f7;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>
