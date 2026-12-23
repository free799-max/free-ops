<script setup lang="ts">
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { hasPerms } from "@/utils/auth";
import {
  getInstance,
  type AssetModel,
  type InstanceRow,
  type ModelField
} from "@/api/cmdb";
import { IconifyIconOnline } from "@/components/ReIcon";
import InlineEditCell from "./InlineEditCell.vue";
import RelationsPanel from "./RelationsPanel.vue";
import RelationsTable from "./RelationsTable.vue";
import HistoryPanel from "./HistoryPanel.vue";
import HookLogsTable from "@/views/cmdb/components/HookLogsTable.vue";

defineOptions({ name: "CmdbAssetDetailDrawer" });

type DetailTab = "data" | "relation" | "relTable" | "history" | "hookLogs";

const props = withDefaults(
  defineProps<{
    show: boolean;
    readonly?: boolean;
    model: AssetModel | null;
    /** 要展示的实例 id */
    instanceId: number | null;
    /** 打开时定位的标签页（详情按钮用 data，关联关系按钮用 relation） */
    initialTab?: DetailTab;
  }>(),
  { initialTab: "data" }
);

const emit = defineEmits<{
  (e: "update:show", v: boolean): void;
  /** 实例数据发生变化（字段编辑 / 回退），父级据此刷新列表 */
  (e: "changed"): void;
}>();

const drawerShow = computed({
  get: () => props.show,
  set: v => emit("update:show", v)
});

const activeTab = ref<DetailTab>("data");
const loading = ref(false);
const instance = ref<InstanceRow | null>(null);

// ---------------- 数据详情（按字段分组） ----------------

interface FieldSection {
  key: string;
  /** 整模型无分组时为 null（不显示标题） */
  name: string | null;
  fields: ModelField[];
}

const sections = computed<FieldSection[]>(() => {
  const m = props.model;
  if (!m) return [];
  const active = m.fields.filter(f => f.is_active);
  const byOrder = (a: ModelField, b: ModelField) => a.order - b.order;
  const list: FieldSection[] = [...(m.field_groups || [])]
    .sort((a, b) => a.order - b.order)
    .map(g => ({
      key: `g-${g.id}`,
      name: g.name,
      fields: active.filter(f => f.group === g.id).sort(byOrder)
    }))
    .filter(s => s.fields.length > 0);
  const ungrouped = active.filter(f => f.group == null).sort(byOrder);
  if (ungrouped.length) {
    list.push({
      key: "ungrouped",
      name: list.length ? "未分组" : null,
      fields: ungrouped
    });
  }
  return list;
});

/** 模型级编辑权限：决定是否出现字段悬停编辑入口（字段级写权限由后端校验兜底） */
const canChange = computed(() =>
  !props.readonly && props.model
    ? hasPerms([`*:*:*`, `cmdb:${props.model.code}:change`])
    : false
);

/** 单字段保存成功：先就地更新，再静默拉取实例刷新系统信息（updated_at 等） */
async function onFieldSaved(code: string, value: any) {
  if (!instance.value) return;
  instance.value[code] = value;
  emit("changed");
  try {
    const res = await getInstance(props.instanceId!);
    instance.value = res.data;
  } catch {
    // 刷新失败不影响已保存的值
  }
}

/** 回退成功：刷新抽屉内数据并通知外层列表 */
function onRolledBack() {
  emit("changed");
  load();
}

// ---------------- 数据加载 ----------------

async function load() {
  if (!props.instanceId) return;
  loading.value = true;
  try {
    const res = await getInstance(props.instanceId);
    instance.value = res.data;
  } catch {
    message("加载实例详情失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

watch(
  () => [props.show, props.instanceId] as const,
  ([show, id]) => {
    if (!show || !id) return;
    activeTab.value = props.initialTab;
    instance.value = null;
    load();
  },
  { immediate: true }
);
</script>

<template>
  <n-drawer v-model:show="drawerShow" placement="left" width="80%">
    <n-drawer-content body-content-style="padding: 0 20px 20px">
      <div class="tabs-bar">
        <n-tabs v-model:value="activeTab" type="line" class="tabs-nav">
          <n-tab name="data" tab="数据详情" />
          <n-tab name="relation" tab="关联关系" />
          <n-tab v-if="!readonly" name="relTable" tab="关联表格" />
          <n-tab v-if="!readonly" name="history" tab="数据变更" />
          <n-tab v-if="!readonly" name="hookLogs" tab="触发记录" />
        </n-tabs>
        <n-button quaternary circle @click="drawerShow = false">
          <template #icon>
            <IconifyIconOnline icon="ri:close-line" width="18" />
          </template>
        </n-button>
      </div>

      <!-- 数据详情 -->
      <div v-show="activeTab === 'data'" class="pane">
        <n-spin :show="loading">
          <template v-if="instance">
            <div v-for="sec in sections" :key="sec.key" class="field-section">
              <div v-if="sec.name" class="section-title">{{ sec.name }}</div>
              <n-descriptions
                :column="2"
                size="small"
                bordered
                label-placement="left"
              >
                <n-descriptions-item
                  v-for="f in sec.fields"
                  :key="f.code"
                  :label="f.name"
                  :span="f.field_type === 'json' ? 2 : 1"
                >
                  <InlineEditCell
                    :field="f"
                    :value="instance[f.code]"
                    :ref-label="instance.ref_display?.[f.code]"
                    :instance-id="instance.id"
                    :can-edit="canChange"
                    @saved="onFieldSaved(f.code, $event)"
                  />
                </n-descriptions-item>
              </n-descriptions>
            </div>
            <div v-if="instance._asset_sync?.run" class="field-section">
              <div class="section-title">资产同步</div>
              <n-descriptions
                :column="2"
                size="small"
                bordered
                label-placement="left"
              >
                <n-descriptions-item label="数据源">{{
                  instance._asset_sync.source
                }}</n-descriptions-item>
                <n-descriptions-item label="外部标识">{{
                  instance._asset_sync.external_id
                }}</n-descriptions-item>
                <n-descriptions-item label="最近采集">{{
                  dayjs(instance._asset_sync.last_seen).format(
                    "YYYY-MM-DD HH:mm"
                  )
                }}</n-descriptions-item>
                <n-descriptions-item label="同步批次">
                  <router-link
                    :to="{
                      path: '/cmdb/sync/runs',
                      query: { run: instance._asset_sync.run }
                    }"
                    >#{{ instance._asset_sync.run }}</router-link
                  >
                </n-descriptions-item>
                <n-descriptions-item
                  v-if="instance._asset_sync.management?.bmc_ip"
                  label="带外管理地址"
                >
                  {{ instance._asset_sync.management.bmc_ip }}
                </n-descriptions-item>
                <n-descriptions-item
                  v-if="instance._asset_sync.management?.bmc_mac"
                  label="管理口 MAC"
                >
                  {{ instance._asset_sync.management.bmc_mac }}
                </n-descriptions-item>
              </n-descriptions>
            </div>
            <div class="field-section">
              <div class="section-title">系统信息</div>
              <n-descriptions
                :column="2"
                size="small"
                bordered
                label-placement="left"
              >
                <n-descriptions-item label="创建时间">
                  {{ dayjs(instance.created_at).format("YYYY-MM-DD HH:mm") }}
                </n-descriptions-item>
                <n-descriptions-item label="更新时间">
                  {{ dayjs(instance.updated_at).format("YYYY-MM-DD HH:mm") }}
                </n-descriptions-item>
              </n-descriptions>
            </div>
          </template>
        </n-spin>
      </div>

      <!-- 关联关系：切到该标签才挂载，保证拓扑图拿到真实容器尺寸 -->
      <div v-if="activeTab === 'relation'" class="pane">
        <RelationsPanel
          :instance-id="instanceId"
          :model="model"
          :instance="instance"
        />
      </div>

      <!-- 关联表格：按对端模型分组的关系明细 -->
      <div v-if="activeTab === 'relTable'" class="pane">
        <RelationsTable :instance-id="instanceId" :model="model" />
      </div>

      <!-- 数据变更 -->
      <div v-if="activeTab === 'history'" class="pane">
        <HistoryPanel
          :model="model"
          :instance-id="instanceId"
          @rolled-back="onRolledBack"
        />
      </div>

      <!-- 触发记录 -->
      <div v-if="activeTab === 'hookLogs'" class="pane">
        <HookLogsTable :model="model" :instance-id="instanceId" />
      </div>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.tabs-bar {
  display: flex;
  align-items: center;
}

.tabs-nav {
  flex: 1;
  min-width: 0;
}

.tabs-nav :deep(.n-tabs-tab) {
  font-size: 13px;
}

.pane {
  padding-top: 12px;
  font-size: 12px;
}

/* 隐藏抽屉滚动条（保留滚动），避免内容加载后滚动条出现导致整页横向位移 */
:deep(.n-drawer-body-content-wrapper) {
  scrollbar-width: none;
}

:deep(.n-drawer-body-content-wrapper)::-webkit-scrollbar {
  display: none;
}

/* 详情页整体缩小字号，容纳更多数据 */
.pane :deep(.n-descriptions) {
  font-size: 12px;
}

.pane :deep(.n-descriptions .n-descriptions-table-header),
.pane :deep(.n-descriptions .n-descriptions-table-content) {
  padding: 6px 12px;
}

.field-section + .field-section {
  margin-top: 12px;
}

.section-title {
  padding-left: 8px;
  margin: 4px 0 8px;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.4;
  border-left: 3px solid var(--primary-color);
}
</style>
