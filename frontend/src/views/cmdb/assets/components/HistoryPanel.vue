<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from "vue";
import {
  NButton,
  NPopconfirm,
  NPopover,
  NTag,
  type DataTableColumns,
  type TagProps
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import {
  getInstanceHistory,
  rollbackInstance,
  type AssetModel,
  type InstanceChange,
  type InstanceChangeItem,
  type ModelField
} from "@/api/cmdb";
import { fmtCell } from "../fieldFormat";

defineOptions({ name: "CmdbAssetHistoryPanel" });

const props = defineProps<{
  model: AssetModel | null;
  /** 要展示变更记录的实例 id */
  instanceId: number | null;
}>();

const emit = defineEmits<{
  (e: "rolled-back"): void;
}>();

const loading = ref(false);
const rows = ref<InstanceChange[]>([]);
const total = ref(0);
const page = ref(1);
const pageSize = 20;

const fieldMap = computed<Record<string, ModelField>>(() => {
  const map: Record<string, ModelField> = {};
  props.model?.fields.forEach(f => (map[f.code] = f));
  return map;
});

/** 回退按钮权限：与详情页字段编辑同一模型级 change 权限 */
const canRollback = computed(() =>
  props.model ? hasPerms([`*:*:*`, `cmdb:${props.model.code}:change`]) : false
);

const ACTION_META: Record<
  InstanceChange["action"],
  { label: string; type: TagProps["type"] }
> = {
  create: { label: "新增", type: "success" },
  update: { label: "修改", type: "info" },
  rollback: { label: "回退", type: "warning" },
  delete: { label: "删除", type: "error" }
};

/** 变更值展示：空值显示（空）；有字段定义走 fmtCell，ref 字段优先 display 名 */
function fmtValue(value: any, display?: string | null, fieldCode?: string) {
  if (value === null || value === undefined) return "（空）";
  const f = fieldCode ? fieldMap.value[fieldCode] : undefined;
  if (!f) return String(display ?? value);
  return String(fmtCell(f, value, display ?? null) ?? value);
}

function changeLine(c: InstanceChangeItem) {
  return h("div", { class: "change-item", key: c.field }, [
    h("span", { class: "change-field" }, c.field_name),
    "：",
    h("span", { class: "change-old" }, fmtValue(c.old, c.old_display, c.field)),
    " → ",
    h("span", { class: "change-new" }, fmtValue(c.new, c.new_display, c.field))
  ]);
}

/** 删除记录的快照内容：按字段定义格式化逐条展示 */
function snapshotList(snapshot: Record<string, any>) {
  const entries = Object.entries(snapshot || {});
  if (!entries.length)
    return h("div", { class: "snapshot-empty" }, "（无快照）");
  return h(
    "div",
    { class: "snapshot-list" },
    entries.map(([code, value]) =>
      h("div", { class: "change-item", key: code }, [
        h(
          "span",
          { class: "change-field" },
          fieldMap.value[code]?.name ?? code
        ),
        "：",
        h("span", { class: "change-new" }, fmtValue(value, null, code))
      ])
    )
  );
}

function renderChanges(row: InstanceChange) {
  if (row.action === "update" || row.action === "rollback") {
    if (!row.changes?.length) return "—";
    return h("div", { class: "change-list" }, row.changes.map(changeLine));
  }
  if (row.action === "create") return "新增实例";
  return h("div", { class: "change-list" }, [
    h("span", null, "删除实例"),
    h(
      NPopover,
      { trigger: "click", style: "max-width: 420px" },
      {
        trigger: () =>
          h(
            NButton,
            {
              text: true,
              size: "tiny",
              type: "primary",
              class: "snapshot-btn"
            },
            { default: () => "查看快照" }
          ),
        default: () => snapshotList(row.snapshot)
      }
    )
  ]);
}

const rollingBackId = ref<number | null>(null);

async function onRollback(row: InstanceChange) {
  if (!props.instanceId) return;
  rollingBackId.value = row.id;
  try {
    await rollbackInstance(props.instanceId, row.id);
    message("回退成功", { type: "success" });
    await load();
    emit("rolled-back");
  } catch (err: any) {
    message(err?.message || "回退失败", { type: "error" });
  } finally {
    rollingBackId.value = null;
  }
}

const columns = computed<DataTableColumns<InstanceChange>>(() => [
  {
    title: "时间",
    key: "created_at",
    width: 175,
    render: row => dayjs(row.created_at).format("YYYY-MM-DD HH:mm:ss")
  },
  {
    title: "操作人",
    key: "operator",
    width: 150,
    ellipsis: true,
    render: row => row.operator ?? "—"
  },
  {
    title: "类型",
    key: "action",
    width: 70,
    render: row => {
      const meta = ACTION_META[row.action];
      return h(
        NTag,
        { size: "small", type: meta.type, bordered: false },
        {
          default: () => meta.label
        }
      );
    }
  },
  {
    title: "变更内容",
    key: "changes",
    render: renderChanges
  },
  {
    title: "操作",
    key: "ops",
    width: 70,
    align: "center",
    render: row => {
      if (
        !canRollback.value ||
        (row.action !== "update" && row.action !== "rollback")
      ) {
        return null;
      }
      return h(
        NPopconfirm,
        { onPositiveClick: () => onRollback(row) },
        {
          trigger: () =>
            h(
              NButton,
              {
                size: "tiny",
                secondary: true,
                loading: rollingBackId.value === row.id
              },
              { default: () => "回退" }
            ),
          default: () => "将该记录变更的字段恢复为变更前的值？"
        }
      );
    }
  }
]);

async function load() {
  if (!props.instanceId) return;
  loading.value = true;
  try {
    const res = await getInstanceHistory(props.instanceId, {
      page: page.value,
      page_size: pageSize
    });
    rows.value = res.data.list || [];
    total.value = res.data.total || 0;
  } catch (e: any) {
    rows.value = [];
    total.value = 0;
    message(e?.message || "加载变更记录失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

onMounted(load);

watch(
  () => props.instanceId,
  (id, oldId) => {
    if (!id || id === oldId) return;
    page.value = 1;
    load();
  }
);
</script>

<template>
  <div class="history-panel">
    <n-empty
      v-if="!loading && !rows.length"
      description="暂无变更记录"
      class="history-empty"
    />
    <n-data-table
      v-else
      size="small"
      remote
      striped
      :columns="columns"
      :data="rows"
      :loading="loading"
      :row-key="row => row.id"
      :pagination="{
        page,
        pageSize,
        itemCount: total
      }"
      @update:page="
        p => {
          page = p;
          load();
        }
      "
    />
  </div>
</template>

<style scoped>
.history-panel {
  font-size: 12px;
}

/* 固定表格布局：宽度设置才精确生效，剩余空间全部归"变更内容"列 */
.history-panel :deep(.n-data-table-table) {
  table-layout: fixed;
}

.history-empty {
  padding: 64px 0;
}

.history-panel :deep(.change-list) {
  display: flex;
  flex-direction: column;
  gap: 2px;
  align-items: flex-start;
  white-space: normal;
  word-break: break-all;
}

.history-panel :deep(.change-field) {
  font-weight: 600;
}

.history-panel :deep(.change-old) {
  color: #d03050;
}

.history-panel :deep(.change-new) {
  color: #18a058;
}

.history-panel :deep(.snapshot-btn) {
  margin-left: 8px;
}

.history-panel :deep(.snapshot-list) {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 320px;
  overflow: auto;
  font-size: 12px;
}

.history-panel :deep(.snapshot-empty) {
  color: #94a3b8;
}
</style>
