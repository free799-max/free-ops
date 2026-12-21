<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from "vue";
import { useRouter } from "vue-router";
import Database from "~icons/ri/database-2-line";
import Monitor from "~icons/ri/pulse-line";
import Document from "~icons/ri/file-list-2-line";
import Terminal from "~icons/ri/terminal-box-line";
import Refresh from "~icons/ri/refresh-line";
import {
  configurePool,
  getWorkPools,
  type WorkPool,
  type WorkerNode
} from "@/api/task";
import { useUserStoreHook } from "@/store/modules/user";
import { message } from "@/utils/message";
import { formatTime } from "../helpers";

defineOptions({ name: "TaskWorkers" });
const router = useRouter();
const admin = computed(() => useUserStoreHook().roles.includes("admin"));
const pools = ref<WorkPool[]>([]);
const loading = ref(false),
  saving = ref(false),
  error = ref("");
const editing = ref<WorkPool | null>(null);
const limit = ref<number | null>(0);
const paused = ref(false);
const selected = ref<string | null>(null);
const onlineOnly = ref(false);
const updated = ref("");
const poolInfo = {
  default: { icon: Terminal, description: "Ansible · Terraform" },
  cmdb: { icon: Database, description: "云资源 · NetBox · 机房清单" },
  monitor: { icon: Monitor, description: "状态刷新 · 告警求值" },
  jenkins: { icon: Document, description: "构建状态 · 日志归档" }
};
const workers = computed(() => {
  const nodes = new Map<
    string,
    WorkerNode & { subscriptions: Map<string, string> }
  >();
  for (const pool of pools.value) {
    for (const worker of pool.workers) {
      const node = nodes.get(worker.worker_id) ?? {
        ...worker,
        subscriptions: new Map<string, string>(),
        run_ids: [] as number[]
      };
      node.subscriptions.set(pool.name, pool.title);
      node.run_ids.push(...worker.run_ids);
      nodes.set(worker.worker_id, node);
    }
  }
  return [...nodes.values()]
    .filter(
      w =>
        (!selected.value || w.subscriptions.has(selected.value)) &&
        (!onlineOnly.value || w.online)
    )
    .sort(
      (a, b) =>
        Number(b.online) - Number(a.online) ||
        a.worker_id.localeCompare(b.worker_id)
    );
});
let timer: ReturnType<typeof setInterval>;
let seq = 0;
async function load(silent = false) {
  const version = ++seq;
  if (!silent) loading.value = true;
  try {
    const res = await getWorkPools();
    if (version !== seq) return;
    pools.value = res.data;
    updated.value = new Date().toLocaleTimeString("zh-CN", { hour12: false });
    error.value = "";
  } catch (e) {
    if (version === seq) error.value = (e as Error).message || "加载工作池失败";
  } finally {
    if (version === seq) loading.value = false;
  }
}
onMounted(() => {
  load();
  timer = setInterval(() => {
    if (!document.hidden && !loading.value && !saving.value) load(true);
  }, 10000);
});
onBeforeUnmount(() => {
  clearInterval(timer);
  seq++;
});
function edit(pool: WorkPool) {
  editing.value = pool;
  paused.value = pool.paused;
  limit.value = pool.concurrency_limit;
}
async function save() {
  if (!editing.value || limit.value === null) return;
  saving.value = true;
  try {
    await configurePool(editing.value.name, {
      paused: paused.value,
      concurrency_limit: limit.value
    });
    editing.value = null;
    await load(true);
    message("工作池设置已保存", { type: "success" });
  } catch (e) {
    message((e as Error).message, { type: "error" });
  } finally {
    saving.value = false;
  }
}
function tasks(query: Record<string, string | number>) {
  router.push({ path: "/task/list", query });
}
</script>
<template>
  <div class="page workers">
    <header class="bar">
      <h2>工作池</h2>
      <span class="hint">{{
        updated ? updated + " 更新 · 每 10 秒刷新" : "正在读取节点状态"
      }}</span>
      <n-button size="small" :loading="loading" @click="load()"
        ><template #icon><Refresh /></template>刷新</n-button
      >
    </header>
    <n-alert v-if="error" type="error">{{ error }}</n-alert>
    <div class="pools">
      <article v-for="pool in pools" :key="pool.name">
        <div class="pool-title">
          <span class="logo" :class="pool.name"
            ><component :is="poolInfo[pool.name]?.icon || Terminal"
          /></span>
          <div>
            <strong>{{ pool.title }}</strong
            ><code>{{ pool.name }}</code>
          </div>
          <n-tag
            size="small"
            :bordered="false"
            :type="
              pool.paused
                ? 'warning'
                : pool.workers.some(w => w.online)
                  ? 'success'
                  : 'default'
            "
            >{{
              pool.paused
                ? "已暂停"
                : pool.workers.some(w => w.online)
                  ? "接收任务"
                  : "无在线节点"
            }}</n-tag
          >
        </div>
        <dl>
          <div>
            <dt>在线节点</dt>
            <dd>
              {{ pool.workers.filter(w => w.online).length
              }}<small> / {{ pool.workers.length }}</small>
            </dd>
          </div>
          <div>
            <dt>排队中</dt>
            <dd>{{ pool.queued }}</dd>
          </div>
          <div>
            <dt>执行中</dt>
            <dd>{{ pool.running }}</dd>
          </div>
          <div>
            <dt>并发上限</dt>
            <dd>{{ pool.concurrency_limit || "共享" }}</dd>
          </div>
        </dl>
        <footer>
          <span>{{ poolInfo[pool.name]?.description || pool.name }}</span>
          <n-button
            text
            type="primary"
            size="small"
            @click="tasks({ pool: pool.name })"
            >查看任务</n-button
          >
          <n-button v-if="admin" text size="small" @click="edit(pool)"
            >设置</n-button
          >
        </footer>
      </article>
    </div>
    <header class="bar">
      <h2>Worker 节点</h2>
      <n-select
        v-model:value="selected"
        size="small"
        style="width: 150px"
        clearable
        placeholder="全部工作池"
        :options="pools.map(p => ({ label: p.title, value: p.name }))"
      />
      <n-checkbox v-model:checked="onlineOnly">仅在线</n-checkbox>
    </header>
    <div class="scroll">
      <n-table size="small" :bordered="false">
        <thead>
          <tr>
            <th>节点名称</th>
            <th>订阅工作池</th>
            <th>主机</th>
            <th>状态</th>
            <th>并发占用</th>
            <th>当前任务</th>
            <th>最近心跳</th>
            <th>启动时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="w in workers" :key="w.worker_id">
            <td>
              <strong>{{ w.worker_id }}</strong>
            </td>
            <td>
              <div class="subscriptions">
                <n-tag
                  v-for="[name, title] in w.subscriptions"
                  :key="name"
                  size="small"
                  :bordered="false"
                  :type="selected === name ? 'primary' : 'default'"
                  >{{ title }}</n-tag
                >
              </div>
            </td>
            <td>{{ w.hostname }}</td>
            <td>
              <span
                class="state"
                :class="{
                  online: w.online,
                  busy: w.online && w.run_ids.length
                }"
                >{{
                  !w.online ? "离线" : w.run_ids.length ? "执行中" : "空闲"
                }}</span
              >
            </td>
            <td>{{ w.run_ids.length }} / {{ w.concurrency }}</td>
            <td>
              <div v-if="w.run_ids.length" class="subscriptions">
                <n-button
                  v-for="id in w.run_ids"
                  :key="id"
                  type="primary"
                  text
                  @click="tasks({ run: id })"
                  >#{{ id }}</n-button
                >
              </div>
              <span v-else>—</span>
            </td>
            <td>{{ formatTime(w.heartbeat_at) }}</td>
            <td>{{ formatTime(w.started_at) }}</td>
            <td>
              <n-button
                text
                type="primary"
                @click="tasks({ worker_id: w.worker_id })"
                >执行记录</n-button
              >
            </td>
          </tr>
        </tbody>
      </n-table>
    </div>
    <n-empty
      v-if="!loading && !workers.length"
      description="暂无符合条件的节点"
    />
    <n-modal
      :show="!!editing"
      preset="card"
      :title="editing?.title + ' · 工作池设置'"
      style="width: min(440px, 95vw)"
      :mask-closable="!saving"
      @update:show="v => !v && !saving && (editing = null)"
    >
      <n-form label-placement="top">
        <n-form-item label="最大并发数"
          ><n-input-number
            v-model:value="limit"
            :precision="0"
            :min="0"
            :max="32767"
            style="width: 100%"
        /></n-form-item>
        <p>
          填 0
          时共享所有订阅节点的可用并发。指定上限后，该工作池的运行任务总数不超过上限。
        </p>
        <n-checkbox v-model:checked="paused">暂停领取新任务</n-checkbox>
        <p>暂停期间新任务继续排队，执行中的任务不受影响。</p>
      </n-form>
      <template #footer
        ><div class="buttons">
          <n-button :disabled="saving" @click="editing = null">取消</n-button
          ><n-button
            type="primary"
            :disabled="limit === null"
            :loading="saving"
            @click="save"
            >保存</n-button
          >
        </div></template
      >
    </n-modal>
  </div>
</template>
<style scoped>
.bar,
.pool-title,
footer,
.buttons {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.bar {
  margin-bottom: 16px;
}

h2 {
  margin: 0 auto 0 0;
  font-size: 16px;
  font-weight: 600;
}

.hint,
footer,
p,
dt,
code {
  font-size: 12px;
  color: var(--db-text-secondary);
}

.pools {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 28px;
}

article {
  padding: 18px 18px 0;
  border: 1px solid var(--db-border);
  border-radius: 12px;
}

.logo {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  font-size: 21px;
  color: var(--db-primary);
  background: var(--db-primary-soft);
  border-radius: 10px;
}

.cmdb {
  color: #047857;
  background: var(--db-success-soft);
}

.monitor {
  color: #b45309;
  background: rgb(245 158 11 / 12%);
}

.jenkins {
  color: #2563eb;
  background: rgb(59 130 246 / 10%);
}

.subscriptions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-width: 285px;
}
@media (width < 1650px) {
  .pools {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (width < 940px) {
  .pools {
    grid-template-columns: minmax(0, 1fr);
  }
}

.pool-title div {
  margin-right: auto;
}

code {
  display: block;
  margin-top: 2px;
}

dl {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  margin: 20px 0;
}

dd {
  margin-top: 5px;
  font-size: 21px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 26px;
  color: var(--db-text-title);
}

dl div:last-child dd {
  font-size: 15px;
}

small {
  font-size: 13px;
  font-weight: 400;
  color: var(--db-text-muted);
}

footer {
  padding: 12px 0;
  border-top: 1px solid var(--db-border-light);
}

footer span {
  margin-right: auto;
}

.scroll {
  overflow: auto;
}

table {
  min-width: 970px;
  white-space: nowrap;
}

.state::before {
  display: inline-block;
  width: 7px;
  height: 7px;
  margin-right: 7px;
  vertical-align: 2px;
  content: "";
  background: var(--db-text-muted);
  border-radius: 50%;
}

.online::before {
  background: var(--db-success);
}

.busy::before {
  background: var(--db-primary);
}

.buttons {
  justify-content: flex-end;
}

p {
  margin: 0 0 16px;
}
@media (width < 500px) {
  dl {
    grid-template-columns: repeat(2, 1fr);
  }

  .hint {
    display: none;
  }
}
</style>
