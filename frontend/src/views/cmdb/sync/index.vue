<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from "vue";
import { useRoute, useRouter } from "vue-router";
import dayjs from "dayjs";
import Add from "~icons/ri/add-line";
import Mapping from "~icons/ri/git-pull-request-line";
import Refresh from "~icons/ri/refresh-line";
import { message } from "@/utils/message";
import {
  kinds,
  statuses,
  syncApi,
  type Catalog,
  type Plan,
  type Source,
  type Run
} from "@/api/cmdbSync";
import SourceModal from "./SourceModal.vue";
import MappingModal from "./MappingModal.vue";
import PlanDrawer from "./PlanDrawer.vue";
import SyncSearch from "./SyncSearch.vue";
import SourceCards from "./SourceCards.vue";
import { filterPlans, filterSources, type SyncFilters } from "./filters";
import ReviewDrawer from "./ReviewDrawer.vue";

const route = useRoute(),
  router = useRouter();
// 布局按 fullPath 重新挂载页面。离场动画期间保持原页面的数据类型。
const section = route.path.split("/").pop() || "";
const sourceModal = ref<InstanceType<typeof SourceModal>>();
const mappingModal = ref<InstanceType<typeof MappingModal>>();
const planDrawer = ref<InstanceType<typeof PlanDrawer>>();
const review = ref<InstanceType<typeof ReviewDrawer>>();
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
  plans = ref<Plan[]>([]),
  runs = ref<Run[]>([]);
const loading = ref(false),
  working = ref(false),
  page = ref(1),
  total = ref(0),
  error = ref("");
function isImport(p: Plan) {
  return sources.value.some(
    s => s.id === p.source && s.provider === "inventory"
  );
}
const inventoryPlans = computed(() =>
  plans.value.filter(
    p =>
      p.enabled &&
      isImport(p) &&
      sources.value.some(s => s.id === p.source && s.enabled)
  )
);
const upload = ref(false),
  planId = ref<number | null>(null),
  raw = ref("");
const isConfig = ["sources", "plans"].includes(section);
const filters = ref<SyncFilters>({});
const visibleSources = computed(() =>
  filterSources(catalog.value.providers, sources.value, filters.value)
);
const visiblePlans = computed(() => filterPlans(plans.value, filters.value));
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
const date = (s?: string) => (s ? dayjs(s).format("YYYY-MM-DD HH:mm:ss") : "—");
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
    const [c, s, p, r] = await Promise.all([
      section === "sources" ? syncApi.catalog() : null,
      runsOnly ? null : syncApi.sources(),
      runsOnly || section === "sources" ? null : syncApi.plans(),
      isConfig ? null : syncApi.runs(page.value, section, filters.value)
    ]);
    if (seq !== version) return;
    if (c) catalog.value = c;
    if (s) sources.value = s;
    if (p) plans.value = p;
    runs.value = r?.list || [];
    total.value = r?.total || 0;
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
onMounted(() => {
  load();
  const id = Number(route.query.run);
  if (section === "runs" && Number.isInteger(id) && id > 0)
    review.value?.open(id);
});
async function perform(fn: () => Promise<void>) {
  working.value = true;
  try {
    await fn();
    await load(true);
  } catch (e) {
    message((e as Error).message, { type: "error" });
  } finally {
    working.value = false;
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
  });
}
function start(plan: Plan) {
  if (isImport(plan)) {
    openImport(plan.id);
    return;
  }
  perform(async () => {
    const r = await syncApi.preview(plan.id);
    review.value?.open(r.id);
  });
}
function openImport(id?: number) {
  planId.value = id || inventoryPlans.value[0]?.id || null;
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
    if (!planId.value) throw new Error("请选择物理机同步任务");
    let rows: unknown;
    try {
      rows = JSON.parse(raw.value);
    } catch {
      throw new Error("请输入 JSON 数组，或选择正确的清单文件");
    }
    const r = await syncApi.preview(planId.value, rows);
    upload.value = false;
    raw.value = "";
    review.value?.open(r.id);
  });
}
function remove(id: number) {
  perform(async () => {
    await syncApi.remove(section, id);
  });
}
function cancel(id: number) {
  perform(async () => {
    await syncApi.cancel(id);
  });
}
function retry(id: number) {
  const p = plans.value.find(p => p.id === id);
  if (p) start(p);
}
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
          @click="
            section === 'sources' ? sourceModal?.open() : planDrawer?.openPlan()
          "
        >
          <template #icon><Add /></template>新建{{
            section === "sources" ? "数据源" : "任务"
          }}</n-button
        >
        <n-button
          v-if="section === 'discovery'"
          size="small"
          type="primary"
          :disabled="!inventoryPlans.length"
          @click="openImport()"
          >导入发现清单</n-button
        >
      </n-space>
    </SyncSearch>
    <n-alert v-if="error" type="error">{{ error }}</n-alert>
    <template v-else>
      <n-alert v-if="section === 'discovery'" type="info" class="hint">
        可从 NetBox
        同步或导入机房管理平台的清单。按序列号核对物理机，带外地址与业务 IP
        分开保存。
        <n-button
          v-if="!inventoryPlans.length"
          text
          type="primary"
          @click="
            router.push(
              '/cmdb/sync/' +
                (sources.some(s => s.provider === 'inventory')
                  ? 'plans'
                  : 'sources')
            )
          "
          >配置清单数据源和任务 →</n-button
        >
      </n-alert>
      <n-alert
        v-if="section === 'plans' && !sources.length && !loading"
        type="info"
        class="hint"
        >先连接云账号或登记机房范围。<router-link to="/cmdb/sync/sources"
          >添加数据源 →</router-link
        ></n-alert
      >
      <n-spin :show="loading">
        <template v-if="section === 'sources'">
          <div
            v-if="loading && !Object.keys(catalog.providers).length"
            class="empty"
          />
          <SourceCards
            v-else
            :providers="catalog.providers"
            :sources="visibleSources"
            :filtered="hasFilters"
            :working="working"
            @edit="s => sourceModal?.open(s)"
            @test="testSource"
            @remove="remove"
          />
        </template>
        <div v-else class="scroll">
          <n-table v-if="section === 'plans'" size="small" :bordered="false">
            <thead>
              <tr>
                <th>任务名称</th>
                <th>数据源</th>
                <th>资源类型</th>
                <th>触发方式</th>
                <th>下次采集</th>
                <th>写入策略</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="p in visiblePlans" :key="p.id">
                <td>
                  {{ p.name }}
                  <n-tag v-if="!p.enabled" size="small">已停用</n-tag>
                </td>
                <td>{{ p.source_name }}</td>
                <td>{{ p.kinds.map(k => kinds[k]).join("、") }}</td>
                <td>{{ p.cron || "手动" }}</td>
                <td>{{ p.enabled ? date(p.next_run) : "—" }}</td>
                <td>
                  {{ p.cron && p.auto_update ? "定时更新已绑定" : "人工确认" }}
                </td>
                <td>
                  <n-space
                    ><n-button
                      text
                      type="primary"
                      :disabled="!p.enabled || working"
                      @click="start(p)"
                      >{{ isImport(p) ? "导入清单" : "执行预览" }}</n-button
                    ><n-button
                      text
                      type="primary"
                      @click="planDrawer?.openPlan(p)"
                      >编辑</n-button
                    >
                    <n-popconfirm @positive-click="remove(p.id)"
                      ><template #trigger
                        ><n-button text type="error">删除</n-button></template
                      >确认删除此任务？</n-popconfirm
                    ></n-space
                  >
                </td>
              </tr>
            </tbody>
          </n-table>
          <n-table v-else size="small" :bordered="false">
            <thead>
              <tr>
                <th>批次</th>
                <th>任务 / 数据源</th>
                <th>发起时间</th>
                <th>触发方式</th>
                <th>状态</th>
                <th>采集结果</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="r in runs" :key="r.id">
                <td>#{{ r.id }}</td>
                <td>
                  {{ r.plan_name }}<br /><n-text depth="3">{{
                    r.source_name
                  }}</n-text>
                </td>
                <td>{{ date(r.created_at) }}</td>
                <td>
                  {{ r.trigger === "cron" ? "定时" : "手动" }} ·
                  {{ r.operator_name }}
                </td>
                <td>
                  <n-tag
                    size="small"
                    :bordered="false"
                    :type="
                      r.status === 'failed'
                        ? 'error'
                        : r.status === 'applied'
                          ? 'success'
                          : r.status === 'ready'
                            ? 'warning'
                            : 'default'
                    "
                    >{{ statuses[r.status] }}</n-tag
                  >
                </td>
                <td>
                  <span v-if="r.summary.total"
                    >共 {{ r.summary.total }} · 新增
                    {{ r.summary.create || 0 }} · 更新
                    {{ r.summary.update || 0 }} · 待核实
                    {{ r.summary.conflict || 0 }}</span
                  >
                  <n-text v-if="r.error" type="warning">{{ r.error }}</n-text
                  ><n-text v-if="r.summary.suspected?.length" type="warning">
                    疑似下线 {{ r.summary.suspected.length }}</n-text
                  >
                </td>
                <td>
                  <n-space
                    ><n-button
                      text
                      type="primary"
                      @click="review?.open(r.id)"
                      >{{
                        r.status === "ready" ? "处理差异" : "详情"
                      }}</n-button
                    ><n-button
                      v-if="r.status === 'failed'"
                      text
                      type="primary"
                      @click="retry(r.plan)"
                      >重新采集</n-button
                    >
                    <n-popconfirm
                      v-if="['queued', 'running', 'ready'].includes(r.status)"
                      @positive-click="cancel(r.id)"
                      ><template #trigger
                        ><n-button text>取消</n-button></template
                      >停止本批次？已确认的变更会保留。</n-popconfirm
                    ></n-space
                  >
                </td>
              </tr>
            </tbody>
          </n-table>
        </div>
        <n-empty
          v-if="
            section !== 'sources' &&
            !loading &&
            !(section === 'plans' ? visiblePlans : runs).length
          "
          class="empty"
          :description="
            hasFilters
              ? '没有符合查询条件的记录'
              : section === 'plans'
                ? '暂无同步任务'
                : section === 'review'
                  ? '暂无待复核批次'
                  : '暂无采集记录'
          "
        />
        <n-pagination
          v-if="!isConfig && total > 20"
          v-model:page="page"
          :page-size="20"
          :item-count="total"
          @update:page="load(false, true)"
        />
      </n-spin>
    </template>
    <PlanDrawer
      v-if="section === 'plans'"
      ref="planDrawer"
      :sources="sources"
      @saved="load()"
    />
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
    <ReviewDrawer ref="review" @changed="load(true)" />
    <n-modal
      v-model:show="upload"
      preset="card"
      title="导入物理机管理清单"
      style="width: min(600px, 96vw)"
    >
      <n-space vertical :size="14">
        <n-select
          v-model:value="planId"
          placeholder="选择机房任务"
          :options="
            inventoryPlans.map(p => ({
              label: p.name + ' · ' + p.source_name,
              value: p.id
            }))
          "
        />
        <n-text depth="3"
          >选择 JSON 数组文件或直接粘贴，每次最多 5000
          条。缺少序列号的地址只作为候选保留。</n-text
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
          :loading="working"
          :disabled="!planId || !raw"
          @click="submitInventory"
          >校验并预览</n-button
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

.scroll {
  overflow-x: auto;
}

.scroll table {
  min-width: 800px;
}

.scroll td {
  max-width: 320px;
  overflow-wrap: anywhere;
}

.empty {
  padding: 80px 0;
}

.hint {
  margin-bottom: 12px;
}

.n-pagination {
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
