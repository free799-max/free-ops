<script setup lang="ts">
import { computed, ref, watch } from "vue";
import {
  monitorResources,
  type DiscoveredResource,
  type MonitorDatasource
} from "@/api/monitor";
import { message } from "@/utils/message";
import { KIND_LABELS, labelsText, SCOPE_LABELS } from "../helpers";
import type { MonitorScope } from "@/api/monitor";

const props = withDefaults(
  defineProps<{
    show: boolean;
    scope: MonitorScope;
    mode?: "discover" | "apps";
    datasources: MonitorDatasource[];
  }>(),
  { mode: "discover" }
);

const emit = defineEmits<{
  "update:show": [boolean];
  saved: [];
}>();

const loading = ref(false);
const importing = ref(false);
const items = ref<DiscoveredResource[]>([]);
const selected = ref<Set<string>>(new Set());
const datasource = ref<number | null>(null);

const expectedKind = computed(() =>
  props.scope === "log" ? "loki" : "prometheus"
);

const datasourceOptions = computed(() =>
  props.datasources
    .filter(item => item.kind === expectedKind.value)
    .map(item => ({ label: item.name, value: item.id }))
);

const keyOf = (item: DiscoveredResource) => `${item.kind}:${item.name}`;

async function loadDiscover() {
  loading.value = true;
  try {
    const res = await monitorResources.discover({
      scope: props.scope,
      datasource: datasource.value ?? undefined
    });
    items.value = res.data.items || [];
    selected.value = new Set(
      items.value.filter(item => !item.exists).map(item => keyOf(item))
    );
  } catch (e: any) {
    items.value = [];
    message(e?.message || "自动发现失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function toggle(item: DiscoveredResource) {
  const next = new Set(selected.value);
  const key = keyOf(item);
  if (next.has(key)) next.delete(key);
  else next.add(key);
  selected.value = next;
}

async function importSelected() {
  const chosen = items.value.filter(item => selected.value.has(keyOf(item)));
  if (!chosen.length) {
    message("请选择要导入的对象", { type: "warning" });
    return;
  }
  importing.value = true;
  try {
    const res = await monitorResources.importItems({
      scope: props.scope,
      datasource: datasource.value,
      items: chosen.map(item => ({
        name: item.name,
        kind: item.kind,
        labels: item.labels,
        log_selector: item.log_selector
      }))
    });
    message(`导入完成：新增 ${res.data.created} 个`, { type: "success" });
    emit("saved");
    emit("update:show", false);
  } catch (e: any) {
    message(e?.message || "导入失败", { type: "error" });
  } finally {
    importing.value = false;
  }
}

async function importApps() {
  importing.value = true;
  try {
    const res = await monitorResources.importApps({
      datasource: datasource.value
    });
    message(`导入完成：新增 ${res.data.created} 个应用`, { type: "success" });
    emit("saved");
    emit("update:show", false);
  } catch (e: any) {
    message(e?.message || "导入失败", { type: "error" });
  } finally {
    importing.value = false;
  }
}

watch(
  () => props.show,
  show => {
    if (!show) return;
    datasource.value = datasourceOptions.value.length
      ? datasourceOptions.value[0].value
      : null;
    items.value = [];
    selected.value = new Set();
    if (props.mode === "discover") loadDiscover();
  }
);
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    :title="
      mode === 'apps'
        ? '从应用配置导入'
        : `从数据源发现${SCOPE_LABELS[scope]}对象`
    "
    style="width: 720px"
    @update:show="value => emit('update:show', value)"
  >
    <div class="import-toolbar">
      <n-select
        v-model:value="datasource"
        size="small"
        clearable
        placeholder="默认数据源"
        style="width: 200px"
        :options="datasourceOptions"
        @update:value="mode === 'discover' && loadDiscover()"
      />
      <n-button
        v-if="mode === 'discover'"
        size="small"
        :loading="loading"
        @click="loadDiscover"
      >
        重新发现
      </n-button>
      <span class="mon-muted">
        {{
          mode === "apps"
            ? "读取应用发布配置，按应用名生成监控对象（标签 app=<名称>）"
            : "根据 Prometheus 的 up 序列 / Loki 的 app 标签发现可监控对象"
        }}
      </span>
    </div>

    <template v-if="mode === 'discover'">
      <n-spin :show="loading">
        <div v-if="items.length" class="import-list">
          <div
            v-for="item in items"
            :key="keyOf(item)"
            class="import-row"
            :class="{ disabled: item.exists }"
          >
            <n-checkbox
              :checked="selected.has(keyOf(item))"
              :disabled="item.exists"
              @update:checked="() => toggle(item)"
            />
            <span class="import-name">{{ item.name }}</span>
            <n-tag size="tiny" :bordered="false">
              {{ KIND_LABELS[item.kind] || item.kind }}
            </n-tag>
            <span class="mon-mono import-labels">
              {{ item.log_selector || labelsText(item.labels) }}
            </span>
            <n-tag
              v-if="item.exists"
              size="tiny"
              :bordered="false"
              type="default"
            >
              已导入
            </n-tag>
          </div>
        </div>
        <n-empty
          v-else-if="!loading"
          class="mon-empty"
          description="没有发现可导入的对象，请确认导出器已在数据源中注册"
        />
      </n-spin>
    </template>
    <div v-else class="apps-hint">
      <p>将读取「CICD → 应用配置」中未下线的应用，生成应用监控对象。</p>
      <p class="mon-muted">
        应用指标需要业务侧暴露 http_requests_total /
        http_request_duration_seconds 等标准指标，或用 blackbox_exporter
        做探活。
      </p>
    </div>

    <template #footer>
      <div class="footer-row">
        <n-button size="small" @click="emit('update:show', false)"
          >取消</n-button
        >
        <n-button
          v-if="mode === 'discover'"
          type="primary"
          size="small"
          :loading="importing"
          @click="importSelected"
        >
          导入选中（{{ selected.size }}）
        </n-button>
        <n-button
          v-else
          type="primary"
          size="small"
          :loading="importing"
          @click="importApps"
        >
          开始导入
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.import-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.import-list {
  max-height: 400px;
  overflow: auto;
  border: 1px solid #f0f0f3;
  border-radius: 8px;
}
.import-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  border-bottom: 1px solid #f5f5f8;
  font-size: 13px;
}
.import-row:last-child {
  border-bottom: none;
}
.import-row.disabled {
  opacity: 0.55;
}
.import-name {
  min-width: 120px;
  font-weight: 500;
}
.import-labels {
  flex: 1;
  min-width: 0;
  color: #8a8a8a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.apps-hint {
  padding: 12px 4px;
  font-size: 13px;
  line-height: 1.8;
}
.apps-hint p {
  margin: 0;
}
.footer-row {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
