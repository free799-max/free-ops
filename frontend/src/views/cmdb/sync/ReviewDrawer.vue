<script setup lang="ts">
import { ref, computed, onBeforeUnmount, watch } from "vue";
import {
  actions,
  kinds,
  statuses,
  syncApi,
  type Run,
  type Diff
} from "@/api/cmdbSync";
import { message } from "@/utils/message";

const emit = defineEmits<{ changed: [] }>();
const run = ref<Run | null>(null),
  show = ref(false),
  busy = ref(false);
const rows = ref<Diff[]>([]),
  total = ref(0),
  page = ref(1),
  filter = ref(""),
  checked = ref<number[]>([]);
const writable = computed(
  () =>
    run.value?.status === "ready" &&
    (run.value.summary.total || 0) >
      (run.value.summary.conflict || 0) + (run.value.summary.applied || 0)
);
let timer: ReturnType<typeof setTimeout>;
let version = 0;
function stop() {
  clearTimeout(timer);
  version++;
}
onBeforeUnmount(stop);
watch(show, value => {
  if (!value) stop();
});
async function fetchRows(id: number) {
  stop();
  const seq = version;
  try {
    const info = await syncApi.run(id);
    if (seq !== version) return;
    run.value = info;
    if (["queued", "running"].includes(info.status)) {
      timer = setTimeout(() => fetchRows(id), 2500);
      return;
    }
    const data = await syncApi.diffs(id, page.value, filter.value);
    if (seq !== version) return;
    rows.value = data.list;
    total.value = data.total;
    emit("changed");
  } catch (e) {
    message((e as Error).message, { type: "error" });
  }
}
function open(id: number) {
  show.value = true;
  run.value = null;
  rows.value = [];
  checked.value = [];
  page.value = 1;
  filter.value = "";
  total.value = 0;
  fetchRows(id);
}
defineExpose({ open });
function changePage(n: number) {
  page.value = n;
  if (run.value) fetchRows(run.value.id);
}
function changeFilter(value: string) {
  filter.value = value;
  checked.value = [];
  changePage(1);
}
function display(value: unknown) {
  if (value == null) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}
async function confirm() {
  if (!run.value) return;
  busy.value = true;
  try {
    await syncApi.confirm(
      run.value.id,
      checked.value.length ? checked.value : undefined
    );
    checked.value = [];
    message("所选差异已处理", { type: "success" });
    await fetchRows(run.value.id);
  } catch (e) {
    message((e as Error).message, { type: "error" });
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <n-drawer v-model:show="show" width="min(1040px, 100vw)">
    <n-drawer-content
      closable
      :title="run ? '批次 #' + run.id + ' · ' + run.source_name : '同步详情'"
    >
      <n-space v-if="run" vertical :size="16">
        <n-space align="center"
          ><n-tag :bordered="false" type="info">{{
            statuses[run.status]
          }}</n-tag
          >{{ run.operator_name }} 发起
          <router-link
            v-if="run.task_run"
            :to="{ path: '/task/list', query: { run: run.task_run } }"
            >查看执行 #{{ run.task_run }} →</router-link
          >
          <span v-if="run.reviewer"> · {{ run.reviewer }} 确认</span></n-space
        >
        <n-alert v-if="run.error" type="warning">{{ run.error }}</n-alert>
        <n-alert v-if="run.summary.suspected?.length" type="warning"
          >疑似下线，未删除资产。{{ run.summary.suspected.join("、") }}</n-alert
        >
        <n-spin
          v-if="['queued', 'running'].includes(run.status)"
          description="正在等待采集结果"
          ><div style="height: 180px"
        /></n-spin>
        <template v-else-if="run.summary.total">
          <n-space align="center">
            <n-button
              size="small"
              :type="filter === '' ? 'primary' : 'default'"
              @click="changeFilter('')"
              >全部 {{ run.summary.total }}</n-button
            >
            <n-button
              v-for="(label, key) in actions"
              :key="key"
              size="small"
              :type="filter === key ? 'primary' : 'default'"
              @click="changeFilter(String(key))"
              >{{ label }}
              {{ run.summary[key as keyof Run["summary"]] || 0 }}</n-button
            >
          </n-space>
          <n-text v-if="writable" depth="3"
            >请核对首次关联的账号、地域或物理机身份。勾选后仅提交所选变更，同时记录无变化资产的发现时间。</n-text
          >
          <n-checkbox-group v-model:value="checked">
            <n-table size="small" :single-line="false">
              <thead>
                <tr>
                  <th>资源</th>
                  <th>处理</th>
                  <th>字段差异与核对依据</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in rows" :key="row.id">
                  <td>
                    <n-space align="center">
                      <n-checkbox
                        v-if="
                          writable &&
                          !row.applied &&
                          !['conflict', 'unchanged'].includes(row.action)
                        "
                        :value="row.id"
                        :aria-label="row.external_id"
                      />
                      <span
                        >{{ kinds[row.kind] }} {{ row.attrs.name || ""
                        }}<br /><n-text depth="3"
                          >{{ row.region ? row.region + " · " : ""
                          }}{{ row.external_id }}</n-text
                        ></span
                      ></n-space
                    >
                  </td>
                  <td>
                    <n-tag
                      size="small"
                      :bordered="false"
                      :type="
                        row.applied
                          ? 'success'
                          : row.action === 'conflict'
                            ? 'warning'
                            : 'default'
                      "
                      >{{ row.applied ? "已处理 · " : ""
                      }}{{ actions[row.action] }}</n-tag
                    >
                    <div v-if="run?.target_models?.[row.kind]">
                      目标模型 {{ run.target_models[row.kind] }}
                    </div>
                    <div v-if="row.instance">实例 #{{ row.instance }}</div>
                  </td>
                  <td>
                    <n-text v-if="row.reason" type="warning">{{
                      row.reason
                    }}</n-text>
                    <div v-for="(v, k) in row.after" :key="k">
                      <b>{{ k }}</b
                      >　<n-text depth="3">{{ display(row.before[k]) }}</n-text>
                      → {{ display(v) }}
                    </div>
                    <details>
                      <summary>采集属性</summary>
                      <div v-for="(v, k) in row.attrs" :key="k">
                        {{ String(k).replace(/^extra:/, "") }}　{{ display(v) }}
                      </div>
                    </details>
                  </td>
                </tr>
              </tbody></n-table
            >
          </n-checkbox-group>
          <n-empty v-if="!rows.length" description="此分类没有记录" />
          <n-pagination
            v-if="total > 20"
            :page="page"
            :page-size="20"
            :item-count="total"
            @update:page="changePage"
          />
        </template>
      </n-space>
      <template #footer
        ><n-space align="center"
          ><n-button @click="show = false">关闭</n-button>
          <n-popconfirm v-if="writable" @positive-click="confirm">
            <template #trigger
              ><n-button
                type="primary"
                :loading="busy"
                :disabled="!!filter && !checked.length"
                >{{
                  checked.length
                    ? "确认所选 " + checked.length + " 条变更"
                    : "确认全部可用记录"
                }}</n-button
              ></template
            >
            {{
              checked.length
                ? "确认写入所选变更？"
                : "确认写入所有分页的可用记录？待核实记录会跳过。"
            }}
          </n-popconfirm></n-space
        ></template
      >
    </n-drawer-content>
  </n-drawer>
</template>
<style scoped>
td {
  overflow-wrap: anywhere;
}

td:first-child {
  width: 26%;
}

td:nth-child(2) {
  width: 18%;
}

summary {
  color: var(--n-text-color);
  cursor: pointer;
  opacity: 0.75;
}
</style>
