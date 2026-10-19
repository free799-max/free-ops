<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import type { AppConfigDetail, AppDeployConfig } from "@/api/cicd";
import {
  createTask,
  getTasks,
  TASK_STATUS_LABELS,
  TASK_STATUS_TAG_TYPE,
  type Task,
  type TaskDetail,
  type TaskTargets,
  type TaskType
} from "@/api/task";
import TaskResultView from "./TaskResultView.vue";

defineOptions({ name: "InitPanel" });

const props = defineProps<{
  appConfig: AppConfigDetail | null;
  /** CMDB 区域标识值 → 中文名 */
  regionLabels: Record<string, string>;
}>();

const emit = defineEmits<{
  /** 配置回写成功后触发，详情页据此重新加载 */
  (e: "refresh"): void;
}>();

const router = useRouter();

const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

const TASK_TABS: Array<{ key: TaskType; label: string; hint: string }> = [
  {
    key: "config_compare",
    label: "配置比对",
    hint: "采集目标上的线上配置，与平台配置做差异比对，不做任何修改。"
  },
  {
    key: "config_writeback",
    label: "配置回写",
    hint: "采集线上配置并覆盖平台配置，平台原配置会保存在任务快照中。"
  },
  {
    key: "service_init",
    label: "服务初始化",
    hint: "将平台配置下发到目标：写配置文件并触发 systemd / supervisor 重读，或 apply 资源清单。"
  }
];

const show = ref(false);
const dc = ref<AppDeployConfig | null>(null);
const activeTab = ref<TaskType>("config_compare");
const running = ref(false);

const isKube = computed(() => props.appConfig?.release_type === "kube");

// ---------------- 目标选择（三个 tab 共用） ----------------

const hostTargets = computed(() => dc.value?.deploy_targets || []);
const docTargets = computed(() => dc.value?.manifest_docs || []);
const checkedHosts = ref<string[]>([]);
const checkedDocs = ref<string[]>([]);
const configPath = ref("");

function hostKey(t: { resource: string; value: string }) {
  return `${t.resource}::${t.value}`;
}

function docKey(d: { kind: string; name: string }) {
  return `${d.kind}/${d.name}`;
}

/** 配置文件路径默认值：systemd → /etc/systemd/system/{系统}.service；supervisor → /etc/supervisor/conf.d/{系统}.conf */
function defaultConfigPath() {
  const sys = props.appConfig?.system || "app";
  return dc.value?.manage_type === "supervisor"
    ? `/etc/supervisor/conf.d/${sys}.conf`
    : `/etc/systemd/system/${sys}.service`;
}

// ---------------- 结果区 / 最近任务（按 tab 分开） ----------------

const currentTaskIds = reactive<Record<TaskType, number | null>>({
  config_compare: null,
  config_writeback: null,
  service_init: null
});

const recentTasks = reactive<Record<TaskType, Task[]>>({
  config_compare: [],
  config_writeback: [],
  service_init: []
});

async function loadRecent(taskType: TaskType) {
  if (!dc.value) return;
  try {
    const r = await getTasks({
      deploy_config: dc.value.id,
      task_type: taskType,
      page: 1,
      page_size: 5
    });
    recentTasks[taskType] = r.data?.list || [];
  } catch {
    recentTasks[taskType] = [];
  }
}

function loadAllRecent() {
  TASK_TABS.forEach(t => loadRecent(t.key));
}

function open(deployConfig: AppDeployConfig) {
  dc.value = deployConfig;
  activeTab.value = "config_compare";
  checkedHosts.value = deployConfig.deploy_targets.map(hostKey);
  checkedDocs.value = (deployConfig.manifest_docs || []).map(docKey);
  configPath.value = defaultConfigPath();
  TASK_TABS.forEach(t => {
    currentTaskIds[t.key] = null;
  });
  show.value = true;
  loadAllRecent();
}

defineExpose({ open });

// ---------------- 执行任务 ----------------

function buildTargets(): TaskTargets | null {
  if (isKube.value) {
    const docs = docTargets.value
      .filter(d => checkedDocs.value.includes(docKey(d)))
      .map(d => ({ kind: d.kind, name: d.name }));
    if (!docs.length) {
      message("请至少勾选一个资源清单", { type: "warning" });
      return null;
    }
    return { docs };
  }
  const hosts = hostTargets.value
    .filter(t => checkedHosts.value.includes(hostKey(t)))
    .map(t => ({ resource: t.resource, value: t.value, label: t.label }));
  if (!hosts.length) {
    message("请至少勾选一台目标主机", { type: "warning" });
    return null;
  }
  if (!configPath.value.trim()) {
    message("请填写配置文件路径", { type: "warning" });
    return null;
  }
  return { hosts, config_path: configPath.value.trim() };
}

async function execute(taskType: TaskType) {
  if (!dc.value || running.value) return;
  const targets = buildTargets();
  if (!targets) return;
  running.value = true;
  try {
    const r = await createTask({
      task_type: taskType,
      deploy_config_id: dc.value.id,
      targets
    });
    if (r.data?.id) {
      currentTaskIds[taskType] = r.data.id;
      message("任务已创建，正在执行", { type: "success" });
    }
  } catch (e: any) {
    message(e?.message || "创建任务失败", { type: "error" });
  } finally {
    running.value = false;
  }
}

function onTaskFinished(taskType: TaskType, task: TaskDetail) {
  loadRecent(taskType);
  if (
    taskType === "config_writeback" &&
    (task.status === "success" || task.status === "partial")
  ) {
    emit("refresh");
  }
}

// ---------------- 其他 ----------------

/** 预选条件暂存 sessionStorage（与任务列表页约定同一 key），避免带 query 跳转产生重复页签 */
function goTaskList(taskType: TaskType) {
  sessionStorage.setItem(
    "task-list-filter",
    JSON.stringify({
      deploy_config: dc.value?.id || null,
      task_type: taskType
    })
  );
  router.push("/task/list");
}

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

function recentSummary(task: Task) {
  const s = task.summary;
  if (!s) return "-";
  return `总 ${s.total} · 成 ${s.success} · 败 ${s.failed}`;
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="card"
    title="配置初始化"
    :bordered="false"
    style="width: 1000px; max-width: 94vw"
    :segmented="{ content: true }"
  >
    <template v-if="dc">
      <n-descriptions
        bordered
        size="small"
        label-placement="left"
        :column="3"
        :label-style="{ width: '90px' }"
      >
        <n-descriptions-item label="发布配置">
          {{ regionLabels[dc.origin] || dc.origin }} /
          {{ ENV_LABELS[dc.env] || dc.env }}
        </n-descriptions-item>
        <n-descriptions-item label="部署类型">
          {{ isKube ? "容器" : "服务器" }}
        </n-descriptions-item>
        <n-descriptions-item v-if="!isKube" label="管理方式">
          {{ dc.manage_type === "supervisor" ? "Supervisor" : "Systemd" }}
        </n-descriptions-item>
        <n-descriptions-item v-else label="集群">
          {{ dc.kube_cluster || "-" }}
        </n-descriptions-item>
      </n-descriptions>

      <n-tabs
        v-model:value="activeTab"
        type="line"
        animated
        class="init-tabs"
      >
        <n-tab-pane
          v-for="t in TASK_TABS"
          :key="t.key"
          :name="t.key"
          :tab="t.label"
        >
          <n-alert type="info" :bordered="false" class="tab-hint">
            {{ t.hint }}
          </n-alert>

          <div class="section-title">目标选择</div>
          <template v-if="isKube">
            <n-empty
              v-if="!docTargets.length"
              description="该发布配置暂无资源清单"
              size="small"
              style="padding: 16px 0"
            />
            <n-checkbox-group v-else v-model:value="checkedDocs">
              <div class="target-list">
                <n-checkbox
                  v-for="d in docTargets"
                  :key="docKey(d)"
                  :value="docKey(d)"
                >
                  <span class="target-kind">{{ d.kind }}</span>
                  <span class="target-name">{{ d.name }}</span>
                </n-checkbox>
              </div>
            </n-checkbox-group>
          </template>
          <template v-else>
            <n-empty
              v-if="!hostTargets.length"
              description="该发布配置未配置部署主机"
              size="small"
              style="padding: 16px 0"
            />
            <n-checkbox-group v-else v-model:value="checkedHosts">
              <div class="target-list">
                <n-checkbox
                  v-for="host in hostTargets"
                  :key="hostKey(host)"
                  :value="hostKey(host)"
                >
                  <span class="target-name">{{ host.label || host.value }}</span>
                  <span
                    v-if="host.label && host.label !== host.value"
                    class="target-sub"
                  >
                    {{ host.value }}
                  </span>
                </n-checkbox>
              </div>
            </n-checkbox-group>
            <div class="config-path">
              <span class="config-path-label">配置文件路径</span>
              <n-input
                v-model:value="configPath"
                size="small"
                placeholder="/etc/systemd/system/xxx.service"
              />
            </div>
          </template>

          <div class="action-row">
            <n-popconfirm
              v-if="t.key === 'config_writeback'"
              @positive-click="execute(t.key)"
            >
              <template #trigger>
                <n-button type="primary" :loading="running">执行回写</n-button>
              </template>
              将以线上配置覆盖平台配置（平台原配置保存在任务快照中），确认执行回写？
            </n-popconfirm>
            <n-popconfirm
              v-else-if="t.key === 'service_init'"
              @positive-click="execute(t.key)"
            >
              <template #trigger>
                <n-button type="primary" :loading="running">执行初始化</n-button>
              </template>
              将把平台配置下发到所选目标（写配置文件 / apply
              资源清单），确认执行初始化？
            </n-popconfirm>
            <n-button
              v-else
              type="primary"
              :loading="running"
              @click="execute(t.key)"
            >
              开始比对
            </n-button>
          </div>

          <TaskResultView
            v-if="currentTaskIds[t.key]"
            :task-id="currentTaskIds[t.key]"
            class="result-view"
            @finished="onTaskFinished(t.key, $event)"
          />

          <div class="section-title recent-title-row">
            <span>最近任务</span>
            <n-a class="recent-more" @click="goTaskList(t.key)">查看全部</n-a>
          </div>
          <div v-if="recentTasks[t.key].length" class="recent-list">
            <div
              v-for="task in recentTasks[t.key]"
              :key="task.id"
              class="recent-row"
              title="点击查看结果"
              @click="currentTaskIds[t.key] = task.id"
            >
              <span class="recent-id">#{{ task.id }}</span>
              <n-tag
                size="small"
                :type="TASK_STATUS_TAG_TYPE[task.status]"
                :bordered="false"
              >
                {{ TASK_STATUS_LABELS[task.status] }}
              </n-tag>
              <span class="recent-summary">{{ recentSummary(task) }}</span>
              <span class="recent-by">{{ task.created_by_name || "-" }}</span>
              <span class="recent-time">{{ formatTime(task.created_at) }}</span>
            </div>
          </div>
          <n-empty
            v-else
            description="暂无任务"
            size="small"
            style="padding: 16px 0"
          />
        </n-tab-pane>
      </n-tabs>
    </template>
  </n-modal>
</template>

<style scoped>
.init-tabs {
  margin-top: 12px;
}

.tab-hint {
  margin-bottom: 4px;
  font-size: 12px;
}

.section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 14px 0 10px;
  font-size: 13px;
  font-weight: 600;
}

.target-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.target-kind {
  margin-right: 8px;
  font-size: 12px;
  font-weight: 600;
  color: var(--primary-color, #18a058);
}

.target-name {
  font-size: 13px;
}

.target-sub {
  margin-left: 8px;
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.config-path {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-top: 12px;
}

.config-path-label {
  flex-shrink: 0;
  font-size: 13px;
  color: var(--text-secondary, #606266);
}

.action-row {
  display: flex;
  justify-content: flex-end;
  margin: 14px 0;
}

.result-view {
  margin-bottom: 6px;
}

.recent-title-row {
  padding-top: 6px;
  border-top: 1px dashed var(--n-border-color, #efeff5);
}

.recent-more {
  font-size: 12px;
  font-weight: 400;
}

.recent-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.recent-row {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 5px 10px;
  font-size: 12px;
  cursor: pointer;
  border-radius: 6px;
  transition: background 0.15s;
}

.recent-row:hover {
  background: rgba(243, 243, 247, 0.9);
}

.recent-id {
  width: 44px;
  font-family:
    "JetBrains Mono", "Fira Code", Consolas, Monaco, monospace;
  color: var(--text-secondary, #606266);
}

.recent-summary {
  flex: 1;
  color: var(--text-secondary, #606266);
}

.recent-by {
  color: var(--text-muted, #909399);
}

.recent-time {
  color: var(--text-muted, #909399);
}
</style>
