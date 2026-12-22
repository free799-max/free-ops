<script setup lang="ts">
import {
  computed,
  h,
  ref,
  onMounted,
  onBeforeUnmount,
  type Component,
  type VNode
} from "vue";
import { useRoute, useRouter } from "vue-router";
import dayjs from "dayjs";
import {
  NButton,
  NPopconfirm,
  NPopover,
  NTag,
  NText,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import Add from "~icons/ri/add-line";
import Mapping from "~icons/ri/git-pull-request-line";
import Refresh from "~icons/ri/refresh-line";
import Info from "~icons/ri/information-line";
import {
  assetSyncInputs,
  retryTaskRun,
  runTaskTemplate,
  taskTemplates,
  type TaskRun,
  type TaskRunDetail,
  type TaskRunPrefill,
  type TaskTemplate
} from "@/api/task";
import { message } from "@/utils/message";
import {
  kinds,
  statuses,
  syncApi,
  type Catalog,
  type Source,
  type Run,
  type Discovery
} from "@/api/cmdbSync";
import SourceModal from "./SourceModal.vue";
import MappingModal from "./MappingModal.vue";
import SyncSearch from "./SyncSearch.vue";
import SourceCards from "./SourceCards.vue";
import { filterSources, type SyncFilters } from "./filters";
import RunDetailDrawer from "@/views/task/components/RunDetailDrawer.vue";
import RunTaskDialog from "@/views/task/components/RunTaskDialog.vue";
import { providerBadges, providerLabels } from "./platforms";

const route = useRoute(),
  router = useRouter();
// 布局按 fullPath 重新挂载页面。离场动画期间保持原页面的数据类型。
const section = route.path.split("/").pop() || "";
const sourceModal = ref<InstanceType<typeof SourceModal>>();
const mappingModal = ref<InstanceType<typeof MappingModal>>();
const detailVisible = ref(false);
const detailRunId = ref<number | null>(null);
const runDialogVisible = ref(false);
const runDialogTemplate = ref<TaskTemplate | null>(null);
const runInitial = ref<TaskRunPrefill | null>(null);
const catalog = ref<Catalog>({
  secrets: [],
  providers: {},
  keys: {},
  fields: {},
  provider_fields: {},
  platform_mappings: {},
  platform_targets: {},
  target_types: {},
  model_ids: {},
  model_groups: [],
  protected_fields: [],
  kind_names: {},
  field_labels: {},
  missing_fields: {},
  targets: {}
});
const sources = ref<Source[]>([]),
  runs = ref<Run[]>([]),
  discoveries = ref<Discovery[]>([]);
const loading = ref(false),
  pending = ref(""),
  page = ref(1),
  pageSize = ref(20),
  total = ref(0),
  error = ref("");
const inventorySources = computed(() =>
  sources.value.filter(
    s => s.provider === "inventory" && s.enabled && s.template_enabled
  )
);
const retryId = ref<number | null>(null);
const upload = ref(false),
  sourceId = ref<number | null>(null),
  raw = ref("");
const isConfig = section === "sources";
const filters = ref<SyncFilters>({});
const visibleSources = computed(() =>
  filterSources(catalog.value.providers, sources.value, filters.value)
);
const hasFilters = computed(() => Object.values(filters.value).some(Boolean));
function search(next: SyncFilters) {
  filters.value = next;
  page.value = 1;
  if (!isConfig) load(false, !loading.value && !error.value);
}
const template = JSON.stringify(
  [
    {
      sn: "DEMO-001",
      bmc_ip: "10.1.0.10",
      bmc_type: "iDRAC",
      bmc_mac: "02:00:00:00:00:01",
      manufacturer: "Dell"
    }
  ],
  null,
  2
);
let timer: ReturnType<typeof setTimeout>,
  version = 0;
const date = (s?: string) => (s ? dayjs(s).format("YYYY-MM-DD HH:mm") : "—");
const emptyDescription = computed(() => {
  if (hasFilters.value)
    return section === "discovery"
      ? "没有符合查询条件的新发现资源"
      : "没有符合查询条件的记录";
  return section === "discovery" ? "暂无可导入的新发现资源" : "暂无采集记录";
});
function stop() {
  clearTimeout(timer);
  version++;
}
onBeforeUnmount(stop);
async function load(silent = false, runsOnly = false) {
  stop();
  const seq = version;
  if (!silent) loading.value = true;
  try {
    const isDiscovery = section === "discovery";
    const [c, s, r, d] = await Promise.all([
      section === "sources" ? syncApi.catalog() : null,
      runsOnly ? null : syncApi.sources(),
      isConfig || isDiscovery
        ? null
        : syncApi.runs(page.value, filters.value, pageSize.value),
      isDiscovery
        ? syncApi.discoveries(page.value, filters.value, pageSize.value)
        : null
    ]);
    if (seq !== version) return;
    if (c) catalog.value = c;
    if (s) sources.value = s;
    if (r) {
      runs.value = r.list || [];
      total.value = r.total || 0;
    }
    if (d) {
      discoveries.value = d.list || [];
      total.value = d.total || 0;
    }
    error.value = "";
    if (runs.value.some(r => ["queued", "running"].includes(r.status)))
      timer = setTimeout(() => load(true, true), 3500);
  } catch (e) {
    if (seq !== version) return;
    // 复核或取消后，当前页最后一条记录可能移出列表。
    if (
      page.value > 1 &&
      (e as { response?: { status: number } }).response?.status === 404
    ) {
      page.value = 1;
      return load(silent, runsOnly);
    }
    error.value = (e as Error).message;
  } finally {
    if (seq === version) loading.value = false;
  }
}
onMounted(async () => {
  await load();
  if (
    section === "discovery" &&
    route.query.source &&
    (route.query.retry || route.query.import)
  ) {
    const source = inventorySources.value.find(
      s => s.id === Number(route.query.source)
    );
    if (source) openImport(source.id, Number(route.query.retry));
    else message("请先启用对应的清单数据源", { type: "warning" });
  }
  const id = Number(route.query.run);
  if (section === "runs" && Number.isInteger(id) && id > 0) {
    const batch = await syncApi.run(id).catch(() => null);
    if (batch?.task_run) openTaskRun(batch.task_run);
  }
});
function openTaskRun(taskRunId?: number | null) {
  if (!taskRunId)
    return message("该记录未关联执行任务，无法查看执行详情", {
      type: "warning"
    });
  detailRunId.value = taskRunId;
  detailVisible.value = true;
}
async function onDrawerRetry(row: TaskRunDetail) {
  if (row.sync_run_id && row.input_snapshot?.provider === "inventory") {
    openImport(Number(row.input_snapshot.source_id), row.id);
    return;
  }
  try {
    const res = await retryTaskRun(row.id);
    message("重试已入队", { type: "success" });
    openTaskRun(res.data.id);
    load(true);
  } catch (e) {
    message((e as Error).message, { type: "error" });
  }
}
async function onDrawerAdjust(row: TaskRunDetail) {
  if (!row.template)
    return message("任务模板不存在，无法调整参数", { type: "warning" });
  try {
    const res = await taskTemplates.get(row.template);
    runDialogTemplate.value = res.data;
    runInitial.value = {
      mode: row.mode,
      inputs: { ...(row.inputs || {}) },
      targetHosts: row.target_hosts || [],
      ref: row.ref || null,
      debug: row.debug
    };
    runDialogVisible.value = true;
  } catch (e) {
    message((e as Error).message, { type: "error" });
  }
}
function onRunCreated(run: TaskRun) {
  load(true);
  openTaskRun(run.id);
}
async function perform(fn: () => Promise<void>, action = "run") {
  if (pending.value) return;
  pending.value = action;
  try {
    await fn();
    await load(true);
  } catch (e) {
    message((e as Error).message, { type: "error" });
  } finally {
    pending.value = "";
  }
}
function testSource(id: number) {
  perform(async () => {
    const r = await syncApi.test(id);
    message(
      r.account +
        " · " +
        r.region +
        (r.visible ? " 连接正常，可以读取资源" : " 连接成功，暂无可见资源"),
      { type: "success" }
    );
  }, "test:" + id);
}
function start(source: Source) {
  if (source.provider === "inventory") {
    openImport(source.id);
    return;
  }
  perform(async () => {
    if (!source.task_template) throw new Error("内部任务模板不可用");
    const { data } = await runTaskTemplate(source.task_template, {
      mode: "apply",
      inputs: assetSyncInputs(source.id)
    });
    if (data.id) openTaskRun(data.id);
  }, "start:" + source.id);
}
function openImport(id?: number, retry?: number) {
  retryId.value = retry || null;
  sourceId.value = id || inventorySources.value[0]?.id || null;
  raw.value = "";
  upload.value = true;
}
async function readFile(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0];
  if (!file) return;
  if (file.size > 2000000) {
    message("文件不能超过 2 MB", { type: "warning" });
    return;
  }
  raw.value = await file.text();
}
function submitInventory() {
  perform(async () => {
    if (!sourceId.value) throw new Error("请选择机房清单数据源");
    let rows: unknown;
    try {
      rows = JSON.parse(raw.value);
    } catch {
      throw new Error("请输入 JSON 数组，或选择正确的清单文件");
    }
    const templateId = inventorySources.value.find(
      s => s.id === sourceId.value
    )?.task_template;
    if (!templateId) throw new Error("请先启用内部任务模板");
    const { data } = retryId.value
      ? await retryTaskRun(retryId.value, rows)
      : await runTaskTemplate(templateId, {
          mode: "apply",
          inputs: assetSyncInputs(sourceId.value),
          rows
        });
    upload.value = false;
    raw.value = "";
    if (data.id) openTaskRun(data.id);
  });
}
function attrEntries(row: Discovery) {
  const source =
    row.after && Object.keys(row.after).length ? row.after : row.attrs;
  return Object.entries(source).filter(([key]) => !key.startsWith("@"));
}
function display(value: unknown) {
  if (value == null) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
function importDiscoveries(ids?: number[]) {
  perform(async () => {
    const result = await syncApi.importDiscoveries(ids);
    if (result.failed.length) {
      message(
        `已导入 ${result.imported} 条，${result.failed.length} 个批次失败：${result.failed[0].error}`,
        { type: "warning" }
      );
    } else {
      message(`已导入 ${result.imported} 条新资源到 CMDB`, { type: "success" });
    }
  }, "import");
}
function remove(id: number) {
  perform(async () => {
    await syncApi.remove(id);
  }, "remove:" + id);
}
function cancel(id: number) {
  perform(async () => {
    await syncApi.cancel(id);
  });
}
function retry(run: Run) {
  const source = sources.value.find(s => s.id === run.source);
  if (!source?.enabled)
    return message("请先启用对应数据源", { type: "warning" });
  if (!run.task_run) return start(source);
  if (source.provider === "inventory")
    return openImport(source.id, run.task_run);
  const taskId = run.task_run;
  perform(async () => {
    const res = await retryTaskRun(taskId);
    openTaskRun(res.data.id);
  });
}
function onPageSizeChange(size: number) {
  pageSize.value = size;
  page.value = 1;
  load(false, true);
}

const DetailIcon = useRenderIcon("ri:eye-line");
const ImportIcon = useRenderIcon("ri:download-2-line");
const RetryIcon = useRenderIcon("ri:refresh-line");
const StopIcon = useRenderIcon("ri:stop-circle-line");

function actionButton(
  label: string,
  icon: Component,
  type: "primary" | "error" | "default",
  onClick: () => void,
  disabled = false
) {
  return h(
    NTooltip,
    { trigger: "hover" },
    {
      default: () => label,
      trigger: () =>
        h(
          NButton,
          {
            quaternary: true,
            circle: true,
            size: "small",
            type,
            disabled,
            onClick
          },
          { icon: () => h(icon) }
        )
    }
  );
}
function textCell(value: unknown) {
  const text = value == null || value === "" ? "—" : String(value);
  return h("span", { class: "sync-cell-text", title: text }, text);
}
function providerCell(provider?: string) {
  if (!provider) return "—";
  const badge = providerBadges[provider];
  return h("div", { class: "sync-provider-cell" }, [
    badge
      ? h("span", { class: "sync-provider-icon" }, [
          h(badge.icon, {
            style: { color: badge.color }
          })
        ])
      : null,
    h(
      "span",
      { class: "sync-provider-label" },
      providerLabels[provider] || provider
    )
  ]);
}
const discoveryColumns = computed<DataTableColumns<Discovery>>(() => [
  {
    title: "资源类型",
    key: "kind",
    width: 100,
    render: row =>
      h(
        NTag,
        { size: "small", bordered: false },
        { default: () => kinds[row.kind] || row.kind }
      )
  },
  {
    title: "资源名称",
    key: "name",
    render: row => textCell(row.attrs.name || row.after.name || row.external_id)
  },
  {
    title: "资源标识",
    key: "external_id",
    width: 190,
    ellipsis: { tooltip: true }
  },
  {
    title: "平台",
    key: "provider",
    width: 108,
    render: row => providerCell(row.provider)
  },
  {
    title: "来源数据源",
    key: "source_name",
    width: 170,
    ellipsis: { tooltip: true }
  },
  {
    title: "目标模型",
    key: "target_model",
    width: 120,
    ellipsis: { tooltip: true }
  },
  {
    title: "地域",
    key: "region",
    width: 150,
    ellipsis: { tooltip: true }
  },
  {
    title: "采集属性",
    key: "attrs",
    width: 180,
    render: row => {
      const entries = attrEntries(row);
      return h("div", { class: "sync-attr-cell" }, [
        entries.length
          ? h(
              NPopover,
              { trigger: "click", style: "width: 440px; max-width: 90vw" },
              {
                trigger: () =>
                  h(
                    NButton,
                    { size: "tiny", secondary: true, type: "primary" },
                    { default: () => `${entries.length} 项属性` }
                  ),
                default: () =>
                  h(
                    "div",
                    { class: "discovery-attr-popover" },
                    entries.map(([k, v]) =>
                      h("div", { class: "attr-row", key: k }, [
                        h("span", { class: "attr-key" }, k),
                        h("span", { class: "attr-val" }, display(v))
                      ])
                    )
                  )
              }
            )
          : null,
        row.reason
          ? h(NText, { type: "warning" }, { default: () => row.reason })
          : !entries.length
            ? "—"
            : null
      ]);
    }
  },
  {
    title: "采集时间",
    key: "collected_at",
    width: 150,
    render: row => date(row.collected_at || undefined)
  },
  {
    title: "操作",
    key: "actions",
    width: 68,
    align: "center",
    fixed: "right",
    render: row =>
      h("div", { class: "sync-row-actions" }, [
        actionButton(
          "导入到 CMDB",
          ImportIcon,
          "primary",
          () => importDiscoveries([row.id]),
          !!pending.value
        )
      ])
  }
]);
const runColumns = computed<DataTableColumns<Run>>(() => [
  { title: "批次", key: "id", width: 68 },
  {
    title: "平台",
    key: "provider",
    width: 108,
    render: row => providerCell(row.provider)
  },
  {
    title: "数据源",
    key: "source_name",
    width: 180,
    ellipsis: { tooltip: true }
  },
  {
    title: "发起时间",
    key: "created_at",
    width: 150,
    render: row => date(row.created_at)
  },
  {
    title: "触发方式",
    key: "trigger",
    width: 132,
    render: row =>
      textCell(
        `${row.trigger === "cron" ? "定时" : "手动"} · ${row.operator_name || "—"}`
      )
  },
  {
    title: "状态",
    key: "status",
    width: 92,
    render: row =>
      h(
        NTag,
        {
          size: "small",
          bordered: false,
          type:
            row.status === "failed"
              ? "error"
              : row.status === "applied"
                ? "success"
                : row.status === "ready"
                  ? "warning"
                  : row.status === "queued" || row.status === "running"
                    ? "info"
                    : "default"
        },
        { default: () => statuses[row.status] || row.status }
      )
  },
  {
    title: "采集结果",
    key: "summary",
    render: row => {
      const s = row.summary || {};
      const parts =
        s.total != null
          ? [
              `共 ${s.total}`,
              `新增 ${s.create || 0}`,
              `更新 ${s.update || 0}`,
              `待核实 ${s.conflict || 0}`
            ]
          : [];
      if (s.suspected?.length) parts.push(`疑似下线 ${s.suspected.length}`);
      if (row.error) parts.push(row.error);
      return textCell(parts.join(" · ") || "—");
    }
  },
  {
    title: "操作",
    key: "actions",
    width: 84,
    align: "center",
    fixed: "right",
    render: row => {
      const buttons: VNode[] = [
        actionButton(
          "详情",
          DetailIcon,
          "primary",
          () => openTaskRun(row.task_run),
          !row.task_run
        )
      ];
      if (row.status === "failed")
        buttons.push(
          actionButton("重新采集", RetryIcon, "primary", () => retry(row))
        );
      if (["queued", "running", "ready"].includes(row.status))
        buttons.push(
          h(
            NPopconfirm,
            { onPositiveClick: () => cancel(row.id) },
            {
              trigger: () => actionButton("取消", StopIcon, "error", () => {}),
              default: () => "停止本批次？已确认的变更会保留。"
            }
          )
        );
      return h("div", { class: "sync-row-actions" }, buttons);
    }
  }
]);
</script>
<template>
  <div class="page">
    <SyncSearch
      :section="section"
      :providers="catalog.providers"
      :sources="sources"
      @search="search"
    >
      <n-space :size="8" :class="{ 'source-actions': section === 'sources' }">
        <n-button
          size="small"
          aria-label="刷新"
          :loading="loading"
          @click="load()"
        >
          <template #icon><Refresh /></template>
          <span class="refresh-label">刷新</span>
        </n-button>
        <n-button
          v-if="section === 'sources'"
          size="small"
          :disabled="
            !Object.keys(catalog.provider_fields).length || loading || !!error
          "
          @click="mappingModal?.open(filters.provider)"
        >
          <template #icon><Mapping /></template>
          字段映射
        </n-button>
        <n-button
          v-if="isConfig"
          size="small"
          type="primary"
          @click="sourceModal?.open()"
        >
          <template #icon><Add /></template>新建数据源
        </n-button>
        <n-button
          v-if="section === 'discovery'"
          size="small"
          :disabled="!inventorySources.length"
          @click="openImport()"
          >导入清单</n-button
        >
        <n-popconfirm
          v-if="section === 'discovery'"
          @positive-click="importDiscoveries()"
        >
          <template #trigger>
            <n-button
              size="small"
              type="primary"
              :loading="pending === 'import'"
              :disabled="!total || loading || !!error"
              >一键导入{{ total ? ` (${total})` : "" }}</n-button
            >
          </template>
          将把 {{ total }} 条新发现资源写入
          CMDB，已存在的资产已自动更新。确认导入？
        </n-popconfirm>
        <n-tooltip v-if="section === 'discovery'" trigger="hover">
          <template #trigger>
            <span class="info-tip" aria-label="资产发现说明">
              <Info aria-hidden="true" />
            </span>
          </template>
          <div style="max-width: 320px; line-height: 1.7">
            汇总各数据源同步发现、尚未写入 CMDB
            的新资源。已存在的资产会在同步时自动更新；核对后可一键导入，也可从机房清单导入物理机。
            <div v-if="!inventorySources.length">
              <n-button
                size="tiny"
                text
                type="primary"
                @click="router.push('/cmdb/sync/sources')"
                >配置并启用清单数据源 →</n-button
              >
            </div>
          </div>
        </n-tooltip>
      </n-space>
    </SyncSearch>
    <n-alert v-if="error" type="error">{{ error }}</n-alert>
    <template v-else>
      <n-spin v-if="section === 'sources'" :show="loading">
        <div
          v-if="loading && !Object.keys(catalog.providers).length"
          class="empty"
        />
        <SourceCards
          v-else
          :providers="catalog.providers"
          :sources="visibleSources"
          :filtered="hasFilters"
          :working="!!pending"
          @edit="s => sourceModal?.open(s)"
          @start="start"
          @test="testSource"
          @remove="remove"
        />
      </n-spin>
      <template v-else>
        <n-data-table
          v-if="section === 'discovery'"
          :columns="discoveryColumns"
          :data="discoveries"
          :loading="loading"
          :bordered="true"
          size="small"
          striped
          table-layout="fixed"
          :single-line="false"
          :scroll-x="1360"
        >
          <template #empty>
            <n-empty :description="emptyDescription" class="table-empty" />
          </template>
        </n-data-table>
        <n-data-table
          v-else
          :columns="runColumns"
          :data="runs"
          :loading="loading"
          :bordered="true"
          size="small"
          striped
          table-layout="fixed"
          :single-line="false"
          :scroll-x="1080"
        >
          <template #empty>
            <n-empty :description="emptyDescription" class="table-empty" />
          </template>
        </n-data-table>
        <div v-if="total > 0" class="pager">
          <n-pagination
            v-model:page="page"
            v-model:page-size="pageSize"
            :item-count="total"
            :page-sizes="[20, 50, 100]"
            show-size-picker
            @update:page="() => load(false, true)"
            @update:page-size="onPageSizeChange"
          >
            <template #prefix>共 {{ total }} 条</template>
          </n-pagination>
        </div>
      </template>
    </template>
    <SourceModal
      v-if="section === 'sources'"
      ref="sourceModal"
      :catalog="catalog"
      :default-provider="filters.provider"
      @saved="load()"
      @refresh-catalog="load(true)"
    />
    <MappingModal
      v-if="section === 'sources'"
      ref="mappingModal"
      :catalog="catalog"
      @saved="load(true, true)"
    />
    <RunDetailDrawer
      v-model:show="detailVisible"
      :run-id="detailRunId"
      hide-sync-link
      @updated="load(true)"
      @retry="onDrawerRetry"
      @adjust="onDrawerAdjust"
    />
    <RunTaskDialog
      v-model:show="runDialogVisible"
      :template="runDialogTemplate"
      :initial="runInitial"
      @created="onRunCreated"
    />
    <n-modal
      v-model:show="upload"
      preset="card"
      title="导入物理机管理清单"
      style="width: min(600px, 96vw)"
    >
      <n-space vertical :size="14">
        <n-select
          v-model:value="sourceId"
          :disabled="!!retryId"
          placeholder="选择机房清单数据源"
          :options="
            inventorySources.map(s => ({
              label: s.name + ' · ' + s.account,
              value: s.id
            }))
          "
        />
        <n-text depth="3"
          >选择 JSON 数组文件或直接粘贴，每次最多 5000
          条。校验后已建档物理机自动更新，新设备进入资产发现列表。</n-text
        >
        <input type="file" accept=".json,application/json" @change="readFile" />
        <n-input
          v-model:value="raw"
          type="textarea"
          :rows="10"
          :placeholder="template"
        />
        <n-button
          type="primary"
          block
          :loading="!!pending"
          :disabled="!sourceId || !raw"
          @click="submitInventory"
          >校验并同步</n-button
        >
      </n-space>
    </n-modal>
  </div>
</template>
<style scoped>
@container (width < 296px) {
  .source-actions .n-button {
    padding-inline: 6px;
  }

  .source-actions .refresh-label {
    display: none;
  }
}

.page :deep(.n-data-table) {
  flex: none;
  font-size: 12px;
}

.page :deep(.n-data-table .n-data-table-th) {
  height: auto;
  padding: 6px 12px;
  font-weight: 600;
  line-height: 20px;
}

.page :deep(.n-data-table .n-data-table-td) {
  height: auto;
  padding: 4px 12px;
  line-height: 20px;
}

:global(.sync-cell-text) {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

:global(.sync-row-actions) {
  display: flex;
  gap: 4px;
  align-items: center;
  justify-content: center;
}

:global(.sync-attr-cell) {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

:global(.sync-provider-cell) {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  line-height: 20px;
  white-space: nowrap;
}

:global(.sync-provider-icon) {
  display: inline-flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 16px;
  height: 16px;
}

:global(.sync-provider-icon svg) {
  display: block;
  width: 15px;
  height: 15px;
}

:global(.sync-provider-label) {
  line-height: 20px;
}

.info-tip {
  display: inline-flex;
  align-items: center;
  font-size: 17px;
  color: var(--text-secondary);
  cursor: help;
}

.info-tip:hover {
  color: var(--primary);
}

.n-pagination {
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
