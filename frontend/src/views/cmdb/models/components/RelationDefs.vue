<script setup lang="ts">
import { computed, h, ref, watch } from "vue";
import { message } from "@/utils/message";
import { NButton, NPopconfirm, NTag, type DataTableColumns } from "naive-ui";
import {
  CARDINALITY_LABELS,
  CARDINALITY_SHORT,
  createRelationBinding,
  deleteRelationBinding,
  getRelationBindings,
  getRelationDefs,
  type AssetModel,
  type ModelRelation,
  type ModelRelationBinding,
  type RelationCardinality
} from "@/api/cmdb";

const props = defineProps<{
  model: AssetModel;
  models: AssetModel[];
}>();

const rows = ref<ModelRelationBinding[]>([]);
const relationTypes = ref<ModelRelation[]>([]);
const loading = ref(false);
const dialog = ref(false);
const form = ref<{
  relation: number | null;
  direction: "out" | "in";
  peer_model: number | null;
  cardinality: RelationCardinality;
}>({
  relation: null,
  direction: "out",
  peer_model: null,
  cardinality: "many_to_many"
});

const cardinalityOptions = (
  Object.keys(CARDINALITY_LABELS) as RelationCardinality[]
).map(value => ({
  label: `${CARDINALITY_LABELS[value]}（${CARDINALITY_SHORT[value]}）`,
  value
}));

const typeOptions = computed(() =>
  relationTypes.value.map(t => ({
    label: t.is_symmetric ? `${t.name}（对称）` : t.name,
    value: t.id
  }))
);

/** 对端模型下拉按模型分组归类，未分组模型直接平铺 */
const peerModelOptions = computed(() => {
  const byGroup = new Map<number, { name: string; models: AssetModel[] }>();
  const loose: AssetModel[] = [];
  for (const m of props.models) {
    if (m.group && m.group_name) {
      const entry = byGroup.get(m.group) ?? { name: m.group_name, models: [] };
      entry.models.push(m);
      byGroup.set(m.group, entry);
    } else {
      loose.push(m);
    }
  }
  const opts: any[] = loose.map(m => ({ label: m.name, value: m.id }));
  for (const [gid, g] of byGroup) {
    opts.push({
      type: "group",
      label: g.name,
      key: `g-${gid}`,
      children: g.models.map(m => ({ label: m.name, value: m.id }))
    });
  }
  return opts;
});

async function load() {
  loading.value = true;
  try {
    const [b, t] = await Promise.all([
      getRelationBindings({ model: props.model.id }),
      getRelationDefs()
    ]);
    rows.value = b.data || [];
    relationTypes.value = t.data || [];
  } finally {
    loading.value = false;
  }
}

watch(() => props.model.id, load, { immediate: true });

function openCreate() {
  form.value = {
    relation: null,
    direction: "out",
    peer_model: null,
    cardinality: "many_to_many"
  };
  dialog.value = true;
}

async function save() {
  const { relation, direction, peer_model, cardinality } = form.value;
  if (!relation || !peer_model) {
    message("请选择关系类型与对端模型", { type: "warning" });
    return;
  }
  try {
    await createRelationBinding({
      relation,
      source_model: direction === "out" ? props.model.id : peer_model,
      target_model: direction === "out" ? peer_model : props.model.id,
      cardinality
    });
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  }
}

async function remove(row: ModelRelationBinding) {
  try {
    await deleteRelationBinding(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const columns: DataTableColumns<ModelRelationBinding> = [
  { title: "关系类型", key: "relation_name", width: 120 },
  { title: "类型编码", key: "relation_code", width: 120 },
  {
    title: "基数",
    key: "cardinality",
    width: 90,
    render(row) {
      return h(
        NTag,
        { size: "small", bordered: false },
        {
          default: () =>
            `${CARDINALITY_LABELS[row.cardinality]} ${CARDINALITY_SHORT[row.cardinality]}`
        }
      );
    }
  },
  {
    title: "方向",
    key: "direction",
    width: 260,
    render(row) {
      const outgoing = row.source_model === props.model.id;
      return h("div", { class: "direction-cell" }, [
        h(
          NTag,
          { size: "small", type: outgoing ? "success" : "info" },
          {
            default: () => (outgoing ? "当前模型" : row.source_model_name)
          }
        ),
        h(
          "span",
          { class: "direction-arrow" },
          row.relation_is_symmetric ? "↔" : "→"
        ),
        h(
          NTag,
          { size: "small", type: outgoing ? "info" : "success" },
          {
            default: () => (outgoing ? row.target_model_name : "当前模型")
          }
        )
      ]);
    }
  },
  {
    title: "操作",
    key: "actions",
    width: 100,
    fixed: "right",
    render(row) {
      return h(
        NPopconfirm,
        { onPositiveClick: () => remove(row) },
        {
          default: () => "删除该关联？（不影响已存在的实例关系）",
          trigger: () =>
            h(
              NButton,
              { text: true, type: "error", size: "small" },
              { default: () => "删除" }
            )
        }
      );
    }
  }
];
</script>

<template>
  <div class="relation-defs">
    <div class="toolbar">
      <span class="toolbar-tip">
        「{{ model.name }}」的模型关联：该模型与其他模型之间可用的关系类型
      </span>
      <n-button type="primary" size="small" @click="openCreate">
        新建关联
      </n-button>
    </div>

    <n-data-table
      flex-height
      class="relation-table"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :bordered="false"
      striped
      size="small"
    />

    <n-modal
      v-model:show="dialog"
      preset="dialog"
      title="新建关联"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px" class="dialog-form">
        <n-form-item label="关系类型" required>
          <n-select
            v-model:value="form.relation"
            :options="typeOptions"
            placeholder="从关系定义中选择"
          />
        </n-form-item>
        <n-form-item label="方向" required>
          <n-radio-group v-model:value="form.direction">
            <n-radio value="out">{{ model.name }} 作为源</n-radio>
            <n-radio value="in">{{ model.name }} 作为目标</n-radio>
          </n-radio-group>
        </n-form-item>
        <n-form-item label="对端模型" required>
          <n-select
            v-model:value="form.peer_model"
            :options="peerModelOptions"
          />
        </n-form-item>
        <n-form-item label="基数约束" required>
          <n-select
            v-model:value="form.cardinality"
            :options="cardinalityOptions"
          />
        </n-form-item>
        <div class="cardinality-hint">
          相对「源 → 目标」：一对多表示一个源实例可关联多个目标实例，
          每个目标实例只能关联一个源；多对一反之；一对一两侧都唯一；
          多对多不限制。
        </div>
      </n-form>
      <template #action>
        <n-button @click="dialog = false">取消</n-button>
        <n-button type="primary" @click="save">保存</n-button>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.relation-defs {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.toolbar {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.toolbar-tip {
  font-size: 12px;
  color: var(--text-muted);
}

.relation-table {
  flex: 1;
  min-height: 0;
}

.dialog-form {
  margin-top: 24px;
}

.cardinality-hint {
  margin: -4px 0 8px 90px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}
</style>

<style>
.direction-cell {
  display: flex;
  gap: 6px;
  align-items: center;
}

.direction-arrow {
  color: var(--text-muted);
}

.action-cell {
  display: flex;
  gap: 4px;
  align-items: center;
}
</style>
