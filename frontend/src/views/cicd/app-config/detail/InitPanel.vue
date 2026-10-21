<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import type { Component } from "vue";
import { message } from "@/utils/message";
import { useConfirm } from "@/utils/confirm";
import {
  PROVISION_ACTIONS,
  executeReleasePlan,
  getAppGitRefs,
  getProvisionContext,
  getReleaseRecordLog,
  runProvision,
  type AppConfigDetail,
  type AppDeployConfig,
  type ProvisionAction,
  type ProvisionContext,
  type ProvisionHostTarget,
  type ProvisionResult
} from "@/api/cicd";
import ProvisionResultView from "./ProvisionResultView.vue";
import LogView from "@/views/cicd/components/LogView.vue";
import { IconifyIconOffline } from "@/components/ReIcon";
import RiFileSearchLine from "~icons/ri/file-search-line";
import RiRocket2Line from "~icons/ri/rocket-2-line";
import RiSave3Line from "~icons/ri/save-3-line";
import RiCheckLine from "~icons/ri/check-line";
import RiGitBranchLine from "~icons/ri/git-branch-line";
import RiPriceTag3Line from "~icons/ri/price-tag-3-line";
import RiSearchLine from "~icons/ri/search-line";

defineOptions({ name: "InitPanel" });

const props = defineProps<{
  appConfig: AppConfigDetail | null;
  /** CMDB 区域标识值 → 中文名 */
  regionLabels: Record<string, string>;
}>();

const emit = defineEmits<{
  /** 配置回写落库后触发，详情页据此重新加载 */
  (e: "refresh"): void;
}>();

const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

/** 空态图标：比对 / 回写 / 初始化 */
const ACTION_ICONS: Record<ProvisionAction, Component> = {
  config_compare: RiFileSearchLine,
  config_writeback: RiSave3Line,
  service_init: RiRocket2Line
};

const show = ref(false);
const confirm = useConfirm();

/** 回写会覆盖平台配置，执行前统一走全局确认弹窗 */
function confirmWriteback() {
  confirm({
    title: "执行回写",
    content: "将用线上配置覆盖平台配置，确认执行回写？",
    positiveText: "确认回写",
    onConfirm: () => execute()
  });
}
const dc = ref<AppDeployConfig | null>(null);
const activeTab = ref<ProvisionAction>("config_compare");
const loading = ref(false);
const running = ref(false);
const context = ref<ProvisionContext | null>(null);
const result = ref<ProvisionResult | null>(null);

const serviceName = ref("");
const configPath = ref("");

/** 服务初始化：选中的发布版本（git 标签/分支） */
const selectedVersion = ref("");
/** 服务初始化（server 型）：勾选的目标主机（resource:value 组合键） */
const selectedHosts = ref<string[]>([]);
/** 应用仓库的 tag/分支与对应 commit（{ref: 完整 sha}） */
const gitRefs = ref<{
  branches: string[];
  tags: string[];
  commits: Record<string, string>;
}>({ branches: [], tags: [], commits: {} });
const refsLoading = ref(false);
/** 打包并初始化：构建状态与日志（构建日志 + 初始化执行日志合并展示） */
const building = ref(false);
const logText = ref("");
const buildNumber = ref<number | null>(null);
const logRef = ref<HTMLElement | null>(null);
let buildLogOffset = 0;
let buildPollTimer: ReturnType<typeof setTimeout> | null = null;

const isKube = computed(
  () =>
    (context.value?.release_type || props.appConfig?.release_type) === "kube"
);

const hasTargets = computed(() =>
  isKube.value ? !!context.value?.docs.length : !!context.value?.targets.length
);

/** 主机勾选键：resource:value 组合，避免跨资源类型标识值撞车 */
function hostKey(target: ProvisionHostTarget) {
  return `${target.resource}:${target.value}`;
}

function formatTime(iso: string) {
  return (iso || "").slice(0, 16).replace("T", " ");
}

/** 已构建成功的版本集合（tag_branch） */
const builtVersions = computed(
  () => new Set((context.value?.versions || []).map(v => v.tag_branch))
);

const isProd = computed(() => (dc.value?.env || "") === "prod");

function commit8(ref: string) {
  return (gitRefs.value.commits[ref] || "").slice(0, 8);
}

/** 构建产物版本号：{分支或tag}_{commit 前八位}，与流水线镜像 tag 约定一致 */
const buildVersion = computed(() => {
  if (!selectedVersion.value) return "";
  const short = commit8(selectedVersion.value);
  return short ? `${selectedVersion.value}_${short}` : selectedVersion.value;
});

/** 选中的版本是否已构建成功（可直接初始化） */
const selectedBuilt = computed(() =>
  builtVersions.value.has(selectedVersion.value)
);

/** 版本选择弹窗的行数据 */
interface VersionRow {
  ref: string;
  /** commit 前八位 */
  commit: string;
  /** 是否已构建成功 */
  built: boolean;
  /** 补充说明（回退列表用：构建号/时间/计划名） */
  note: string;
  disabled: boolean;
}

function toRow(ref: string): VersionRow {
  const plans = context.value?.plans || [];
  return {
    ref,
    commit: commit8(ref),
    built: builtVersions.value.has(ref),
    note: "",
    // 生产环境打包固定为发布单版本，其余版本不可选
    disabled: isProd.value && !plans.some(p => p.tag_branch === ref)
  };
}

/** 版本选择弹窗：标签 / 分支分组；git 拉取失败时回退为已构建版本列表 */
const tagRows = computed(() => gitRefs.value.tags.map(toRow));
const branchRows = computed(() => gitRefs.value.branches.map(toRow));
const hasRefs = computed(
  () => !!(gitRefs.value.tags.length || gitRefs.value.branches.length)
);
const fallbackRows = computed<VersionRow[]>(() => {
  const seen = new Set<string>();
  return (context.value?.versions || [])
    .filter(item => {
      if (!item.tag_branch || seen.has(item.tag_branch)) return false;
      seen.add(item.tag_branch);
      return true;
    })
    .map(item => ({
      ref: item.tag_branch,
      commit: "",
      built: true,
      note: `#${item.build_number ?? "-"} · ${formatTime(item.triggered_at)}（${item.plan_name}）`,
      disabled: false
    }));
});

const showVersionPicker = ref(false);
/** 版本选择面板的搜索关键字 */
const refSearch = ref("");

watch(showVersionPicker, v => {
  if (v) refSearch.value = "";
});

function matchRef(row: VersionRow) {
  const kw = refSearch.value.trim().toLowerCase();
  return !kw || row.ref.toLowerCase().includes(kw);
}

/** GitLab 样式分组：分支在上、标签在下，支持搜索过滤 */
const filteredBranchRows = computed(() => branchRows.value.filter(matchRef));
const filteredTagRows = computed(() => tagRows.value.filter(matchRef));
const filteredFallbackRows = computed(() =>
  fallbackRows.value.filter(matchRef)
);

/** 弹窗中选定版本后直接触发：已构建的直接初始化，未构建的先打包再自动初始化 */
function pickVersion(row: VersionRow) {
  if (row.disabled) return;
  selectedVersion.value = row.ref;
  showVersionPicker.value = false;
  if (row.built) {
    execute();
  } else {
    triggerBuildAndInit();
  }
}

/** 为选中版本匹配发布计划：优先 tag_branch 一致，非生产可任选计划 */
function findPlan(ref: string) {
  const plans = context.value?.plans || [];
  return (
    plans.find(p => p.tag_branch === ref) ||
    (isProd.value ? undefined : plans[0])
  );
}

const canRun = computed(() => {
  if (!context.value || !hasTargets.value) return false;
  if (activeTab.value === "service_init") {
    if (!selectedBuilt.value) return false;
    if (!isKube.value && !selectedHosts.value.length) return false;
  }
  if (isKube.value) return true;
  return !!serviceName.value.trim() && !!configPath.value.trim();
});

const originLabel = computed(() => {
  const origin = dc.value?.origin || "";
  return props.regionLabels[origin] || origin;
});

const envLabel = computed(() => {
  const env = dc.value?.env || "";
  return ENV_LABELS[env] || env;
});

/** 服务器型：顶部直接展示本次可操作的主机清单 */
const serverLabels = computed(() =>
  (context.value?.targets || []).map(item => item.label || item.value)
);

const actionLabel = computed(() => {
  if (activeTab.value === "config_writeback") return "执行回写";
  if (activeTab.value === "service_init") return "执行初始化";
  return "开始比对";
});

/** 无法执行的原因（无目标 / 平台未配置），为空表示可执行 */
const blocker = computed(() => {
  const current = context.value;
  if (!current) return "";
  if (isKube.value) {
    return current.docs.length
      ? ""
      : "该发布配置暂无资源清单，请先在「创建」中按模板渲染后再执行。";
  }
  if (!current.targets.length) {
    return "该发布配置暂无关联主机，请先在 CMDB 维护系统与主机的关联关系。";
  }
  if (!current.has_config) {
    return "平台尚未配置配置文件内容：可先执行「配置回写」从线上采集，或在「编辑」中补充。";
  }
  return "";
});

function stopBuildPolling() {
  if (buildPollTimer) {
    clearTimeout(buildPollTimer);
    buildPollTimer = null;
  }
}

/** 日志区滚动到底部 */
function scrollLogToBottom() {
  nextTick(() => {
    const el = logRef.value;
    if (el) el.scrollTop = el.scrollHeight;
  });
}

/** 日志区标题：构建中显示构建号，其余为合并后的执行日志 */
const logTitle = computed(() => {
  if (building.value) {
    return `构建日志${buildNumber.value ? ` #${buildNumber.value}` : ""}`;
  }
  return "执行日志";
});

/** 追加初始化执行日志：每个目标一段（状态 + 说明 + 采集/下发输出） */
function appendInitLog(res: ProvisionResult) {
  const parts: string[] = [
    "",
    `========== 服务初始化（版本 ${buildVersion.value || selectedVersion.value}） ==========`
  ];
  for (const item of res.results) {
    const state =
      item.status !== "success" ? "失败" : item.changed ? "已变更" : "无变化";
    parts.push(
      "",
      `----- ${item.target_label || item.target} · ${state} -----`
    );
    if (item.message) parts.push(item.message);
    if (item.log) parts.push(item.log.replace(/\n+$/, ""));
  }
  if (!res.results.length) parts.push(res.message || "无执行结果");
  logText.value += `${parts.join("\n")}\n`;
  scrollLogToBottom();
}

async function open(deployConfig: AppDeployConfig) {
  dc.value = deployConfig;
  activeTab.value = "config_compare";
  result.value = null;
  context.value = null;
  selectedVersion.value = "";
  selectedHosts.value = [];
  gitRefs.value = { branches: [], tags: [], commits: {} };
  building.value = false;
  logText.value = "";
  buildNumber.value = null;
  stopBuildPolling();
  show.value = true;
  await loadContext();
}

defineExpose({ open });

onBeforeUnmount(stopBuildPolling);

// 弹窗关闭时停止打包轮询，避免关窗后还刷新上下文
watch(show, value => {
  if (!value) {
    stopBuildPolling();
    building.value = false;
  }
});

/** 拉取应用仓库的 tag/分支（含 commit），失败不阻塞弹窗 */
async function loadGitRefs(appId: number) {
  refsLoading.value = true;
  try {
    const response = await getAppGitRefs(appId);
    if (response.data) {
      gitRefs.value = {
        branches: response.data.branches || [],
        tags: response.data.tags || [],
        commits: response.data.commits || {}
      };
    }
  } catch {
    // 仓库不可达时下拉回退为已构建版本列表
  } finally {
    refsLoading.value = false;
  }
}

async function loadContext() {
  if (!dc.value) return;
  loading.value = true;
  try {
    const response = await getProvisionContext(dc.value.id);
    const data = response.data;
    if (!data) return;
    context.value = data;
    serviceName.value = data.service_name || "";
    configPath.value = data.config_path || "";
    // 默认选最新一次构建成功的版本；主机默认全选
    selectedVersion.value = data.versions[0]?.tag_branch || "";
    selectedHosts.value = (data.targets || []).map(hostKey);
    loadGitRefs(data.app);
  } catch (e: any) {
    message(e?.message || "加载初始化信息失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

/** 增量拉取 Jenkins 构建日志并回显状态；成功后自动执行初始化 */
async function pollBuildLog(recordId: number) {
  try {
    const response = await getReleaseRecordLog(recordId, buildLogOffset);
    const data = response.data;
    if (!data) return;
    if (data.text) {
      logText.value += data.text;
      scrollLogToBottom();
    }
    buildLogOffset = data.size;
    if (data.status === "success") {
      building.value = false;
      logText.value += "\n[INFO] 打包成功，开始执行初始化…\n";
      scrollLogToBottom();
      await loadContext();
      await execute();
      return;
    }
    if (data.status === "failed") {
      building.value = false;
      message("打包失败，请查看上方构建日志", { type: "error" });
      return;
    }
    buildPollTimer = setTimeout(() => pollBuildLog(recordId), 3000);
  } catch {
    building.value = false;
    message("构建日志拉取失败，请到「应用发布」查看构建状态", {
      type: "error"
    });
  }
}

/** 选中版本尚未构建：触发发布计划的「打包」，成功后直接初始化 */
async function triggerBuildAndInit() {
  if (!context.value || building.value) return;
  const plan = findPlan(selectedVersion.value);
  if (!plan) {
    message("该区域+环境没有可用的发布计划，请先在「应用发布」中创建", {
      type: "warning"
    });
    return;
  }
  building.value = true;
  logText.value = "";
  buildNumber.value = null;
  buildLogOffset = 0;
  stopBuildPolling();
  try {
    const response = await executeReleasePlan(plan.id, {
      action: "build",
      tag_branch: selectedVersion.value
    });
    const record = response.data;
    if (!record) {
      building.value = false;
      return;
    }
    buildNumber.value = record.jenkins_build_number;
    buildPollTimer = setTimeout(() => pollBuildLog(record.id), 2000);
  } catch (e: any) {
    building.value = false;
    message(e?.message || "触发打包失败", { type: "error" });
  }
}

/** kube 全量资源下发；server 初始化按勾选主机执行，其余动作保持全量 */
function buildPayload() {
  if (!context.value) return null;
  const isInit = activeTab.value === "service_init";
  if (isInit && !selectedVersion.value) {
    message("请先选择已构建成功的发布版本", { type: "warning" });
    return null;
  }
  if (isKube.value) {
    return isInit
      ? {
          action: activeTab.value,
          tag_branch: selectedVersion.value,
          build_version: buildVersion.value
        }
      : { action: activeTab.value };
  }
  if (!serviceName.value.trim()) {
    message("请填写服务名称", { type: "warning" });
    return null;
  }
  if (!configPath.value.trim()) {
    message("请填写配置文件路径", { type: "warning" });
    return null;
  }
  const payload: {
    action: ProvisionAction;
    service_name: string;
    config_path: string;
    tag_branch?: string;
    build_version?: string;
    hosts?: ProvisionHostTarget[];
  } = {
    action: activeTab.value,
    service_name: serviceName.value.trim(),
    config_path: configPath.value.trim()
  };
  if (isInit) {
    const chosen = (context.value.targets || []).filter(item =>
      selectedHosts.value.includes(hostKey(item))
    );
    if (!chosen.length) {
      message("请至少选择一台目标主机", { type: "warning" });
      return null;
    }
    payload.tag_branch = selectedVersion.value;
    payload.build_version = buildVersion.value;
    payload.hosts = chosen;
  }
  return payload;
}

async function execute() {
  if (!dc.value || running.value) return;
  const payload = buildPayload();
  if (!payload) return;
  running.value = true;
  result.value = null;
  try {
    const response = await runProvision(dc.value.id, payload);
    result.value = response.data || null;
    if (response.data?.saved && context.value) {
      context.value.has_config = true;
    }
    // 任一动作都可能记住服务名/路径，刷新详情保持一致
    if (response.data?.results?.length) {
      emit("refresh");
    }
    // 服务初始化的下发/创建日志合并进日志区，与构建日志连续展示
    if (response.data && activeTab.value === "service_init") {
      appendInitLog(response.data);
    }
    message(response.data?.message || "执行完成", {
      type: response.data?.summary?.failed ? "warning" : "success"
    });
  } catch (e: any) {
    if (activeTab.value === "service_init") {
      logText.value += `\n[ERROR] 初始化执行失败：${e?.message || "请求失败"}\n`;
      scrollLogToBottom();
    }
    message(e?.message || "执行失败", { type: "error" });
  } finally {
    running.value = false;
  }
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="card"
    :bordered="false"
    :mask-closable="!running && !building"
    :close-on-esc="!running && !building"
    style="width: 960px; max-width: 94vw"
    :segmented="{ content: true }"
  >
    <template #header>
      <span class="dialog-title">配置初始化</span>
    </template>
    <n-spin :show="loading">
      <div class="init-body">
        <template v-if="dc && context">
          <n-descriptions
            class="summary-desc"
            bordered
            size="small"
            label-placement="left"
            :column="3"
          >
            <n-descriptions-item label="区域">
              {{ originLabel }}
            </n-descriptions-item>
            <n-descriptions-item label="环境">
              {{ envLabel }}
            </n-descriptions-item>
            <n-descriptions-item v-if="isKube" label="容器集群">
              {{ context?.kube_cluster || "-" }}
            </n-descriptions-item>
            <n-descriptions-item v-else label="服务器">
              <span v-if="serverLabels.length">{{
                serverLabels.join("、")
              }}</span>
              <span v-else class="cfg-empty">尚未关联主机</span>
            </n-descriptions-item>
          </n-descriptions>

          <n-alert
            v-if="blocker"
            type="warning"
            :bordered="false"
            class="hint-alert"
          >
            {{ blocker }}
          </n-alert>

          <template v-if="!isKube">
            <div class="section-title">
              <span>服务配置</span>
            </div>
            <div class="config-grid">
              <div class="config-field">
                <span class="config-label">服务名称</span>
                <n-input
                  v-model:value="serviceName"
                  size="small"
                  placeholder="systemd unit / supervisor program 名"
                />
                <span class="config-hint">
                  用于 systemd / supervisor 纳管，空则按系统名自动推导
                </span>
              </div>
              <div class="config-field">
                <span class="config-label">配置文件路径</span>
                <n-input
                  v-model:value="configPath"
                  size="small"
                  placeholder="/etc/systemd/system/xxx.service"
                />
                <span class="config-hint">
                  比对、回写与下发共用的远程路径，留空按管理方式推导
                </span>
              </div>
            </div>
          </template>

          <n-tabs
            v-model:value="activeTab"
            class="ops-tabs"
            type="line"
            animated
          >
            <template #suffix>
              <div class="tab-actions">
                <n-button
                  v-if="activeTab === 'config_writeback'"
                  size="small"
                  type="primary"
                  :loading="running"
                  :disabled="!canRun"
                  @click="confirmWriteback"
                >
                  执行回写
                </n-button>
                <n-popover
                  v-else-if="activeTab === 'service_init'"
                  v-model:show="showVersionPicker"
                  trigger="click"
                  placement="bottom-end"
                  :show-arrow="false"
                  raw
                >
                  <template #trigger>
                    <n-button
                      size="small"
                      type="primary"
                      :loading="building || running"
                      :disabled="!context"
                    >
                      打包并初始化
                    </n-button>
                  </template>
                  <div class="ref-picker">
                    <div class="ref-picker-search">
                      <n-input
                        v-model:value="refSearch"
                        size="small"
                        clearable
                        placeholder="搜索分支或标签"
                      >
                        <template #prefix>
                          <n-icon>
                            <IconifyIconOffline :icon="RiSearchLine" />
                          </n-icon>
                        </template>
                      </n-input>
                    </div>
                    <div v-if="hasRefs" class="ref-picker-body">
                      <template v-if="filteredBranchRows.length">
                        <div class="ref-group-title">分支</div>
                        <div
                          v-for="row in filteredBranchRows"
                          :key="row.ref"
                          class="version-row"
                          :class="{
                            active: row.ref === selectedVersion,
                            disabled: row.disabled
                          }"
                          :title="
                            row.disabled ? '生产环境仅可选择发布单版本' : ''
                          "
                          @click="pickVersion(row)"
                        >
                          <n-icon class="version-ref-icon">
                            <IconifyIconOffline :icon="RiGitBranchLine" />
                          </n-icon>
                          <span class="version-name">{{ row.ref }}</span>
                          <span class="version-commit">
                            {{ row.commit || "-" }}
                          </span>
                          <n-tag
                            v-if="row.built"
                            size="tiny"
                            type="success"
                            :bordered="false"
                          >
                            已构建
                          </n-tag>
                          <n-icon
                            v-if="row.ref === selectedVersion"
                            class="version-check"
                          >
                            <IconifyIconOffline :icon="RiCheckLine" />
                          </n-icon>
                        </div>
                      </template>
                      <template v-if="filteredTagRows.length">
                        <div class="ref-group-title">标签</div>
                        <div
                          v-for="row in filteredTagRows"
                          :key="row.ref"
                          class="version-row"
                          :class="{
                            active: row.ref === selectedVersion,
                            disabled: row.disabled
                          }"
                          :title="
                            row.disabled ? '生产环境仅可选择发布单版本' : ''
                          "
                          @click="pickVersion(row)"
                        >
                          <n-icon class="version-ref-icon">
                            <IconifyIconOffline :icon="RiPriceTag3Line" />
                          </n-icon>
                          <span class="version-name">{{ row.ref }}</span>
                          <span class="version-commit">
                            {{ row.commit || "-" }}
                          </span>
                          <n-tag
                            v-if="row.built"
                            size="tiny"
                            type="success"
                            :bordered="false"
                          >
                            已构建
                          </n-tag>
                          <n-icon
                            v-if="row.ref === selectedVersion"
                            class="version-check"
                          >
                            <IconifyIconOffline :icon="RiCheckLine" />
                          </n-icon>
                        </div>
                      </template>
                      <n-empty
                        v-if="
                          !filteredBranchRows.length && !filteredTagRows.length
                        "
                        description="无匹配的分支或标签"
                        size="small"
                        style="padding: 24px 0"
                      />
                    </div>
                    <div v-else class="ref-picker-body">
                      <div
                        v-for="row in filteredFallbackRows"
                        :key="row.ref"
                        class="version-row"
                        :class="{ active: row.ref === selectedVersion }"
                        @click="pickVersion(row)"
                      >
                        <n-icon class="version-ref-icon">
                          <IconifyIconOffline :icon="RiGitBranchLine" />
                        </n-icon>
                        <span class="version-name">{{ row.ref }}</span>
                        <span class="version-note">{{ row.note }}</span>
                        <n-tag size="tiny" type="success" :bordered="false">
                          已构建
                        </n-tag>
                        <n-icon
                          v-if="row.ref === selectedVersion"
                          class="version-check"
                        >
                          <IconifyIconOffline :icon="RiCheckLine" />
                        </n-icon>
                      </div>
                      <n-empty
                        v-if="!filteredFallbackRows.length"
                        description="仓库不可达且暂无已构建版本"
                        size="small"
                        style="padding: 24px 0"
                      />
                    </div>
                  </div>
                </n-popover>
                <n-button
                  v-else
                  size="small"
                  type="primary"
                  :loading="running"
                  :disabled="!canRun"
                  @click="execute"
                >
                  {{ actionLabel }}
                </n-button>
                <span v-if="running" class="running-hint"> 正在执行… </span>
              </div>
            </template>
            <n-tab-pane
              v-for="item in PROVISION_ACTIONS"
              :key="item.key"
              :name="item.key"
              :tab="item.label"
            >
              <template v-if="item.key === 'service_init'">
                <div v-if="!isKube" class="config-grid init-select-grid">
                  <div class="config-field">
                    <span class="config-label">目标主机</span>
                    <n-checkbox-group v-model:value="selectedHosts">
                      <n-checkbox
                        v-for="target in context.targets"
                        :key="hostKey(target)"
                        :value="hostKey(target)"
                        :label="target.label || target.value"
                      />
                    </n-checkbox-group>
                    <span class="config-hint"> 默认全选，可勾选部分主机 </span>
                  </div>
                </div>
                <n-alert
                  v-if="!context.plans.length"
                  type="warning"
                  :bordered="false"
                  class="hint-alert"
                >
                  该区域+环境还没有发布计划，请先在「应用发布」中创建后再打包。
                </n-alert>
                <div v-if="building || logText" class="build-log">
                  <div class="build-log-title">{{ logTitle }}</div>
                  <div ref="logRef" class="build-log-body">
                    <LogView
                      :text="logText"
                      :empty-text="
                        building ? '排队中，等待构建日志…' : '暂无日志'
                      "
                    />
                  </div>
                </div>
              </template>
              <div v-if="item.key !== 'service_init'" class="pane-result">
                <ProvisionResultView
                  v-if="result && result.action === item.key"
                  :result="result"
                />
                <div v-else class="pane-empty">
                  <n-spin v-if="running" size="small" />
                  <n-icon v-else :size="40" class="pane-empty-icon">
                    <IconifyIconOffline :icon="ACTION_ICONS[item.key]" />
                  </n-icon>
                  <span>{{
                    running ? "正在执行…" : `尚未执行${item.label}`
                  }}</span>
                </div>
              </div>
            </n-tab-pane>
          </n-tabs>
        </template>
        <n-empty
          v-else-if="dc && !loading"
          description="初始化信息加载失败，请关闭后重试"
          style="padding: 32px 0"
        />
      </div>
    </n-spin>
  </n-modal>
</template>

<style scoped>
.dialog-title {
  font-size: 16px;
  font-weight: 600;
  line-height: 1.5;
}

.cfg-empty {
  color: var(--n-text-color-disabled, #999);
}

.hint-alert {
  margin-top: 12px;
  font-size: 12px;
}

.section-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 16px 0 10px;
  font-size: 13px;
  font-weight: 600;
}

.summary-desc :deep(.n-descriptions-table) {
  table-layout: fixed;
}

.summary-desc :deep(.n-descriptions-table-header) {
  width: 12%;
}

.summary-desc :deep(.n-descriptions-table-content) {
  width: 21.33%;
}

.ops-tabs {
  margin-top: 16px;
}

.init-body {
  min-height: 560px;
}

.ops-tabs :deep(.n-tab-pane) {
  min-height: 380px;
  padding-top: 12px;
}

.pane-result {
  max-height: 56vh;
  overflow: auto;
}

.pane-empty {
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: center;
  justify-content: center;
  height: 56vh;
  font-size: 13px;
  color: var(--text-muted, #9ca3af);
}

.init-select-grid {
  margin-bottom: 4px;
}

.build-log {
  margin-top: 12px;
  overflow: hidden;
  border: 1px solid var(--n-border-color, #e5e7eb);
  border-radius: 6px;
}

.build-log-title {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 10px;
  font-size: 12px;
  font-weight: 600;
  background: var(--n-color-embedded, #f5f7fa);
  border-bottom: 1px solid var(--n-border-color, #e5e7eb);
}

.build-log-body {
  height: 56vh;
  padding: 8px 0;
  overflow: auto;
  font-family: Consolas, "JetBrains Mono", "Courier New", Courier, monospace;
  font-size: 12.5px;
  line-height: 1.65;
  color: #e8e8e8;
  background: #1e1e1e;
}

.pane-empty-icon {
  color: #c2ccd9;
}

.tab-actions {
  display: inline-flex;
  gap: 8px;
  align-items: center;
}

.config-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.config-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.config-label {
  font-size: 13px;
  color: var(--text-secondary, #606266);
}

.config-hint {
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.running-hint {
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.ref-picker {
  width: 300px;
  overflow: hidden;
  background: var(--n-color, #fff);
  border-radius: 6px;
}

.ref-picker-search {
  padding: 8px;
  border-bottom: 1px solid var(--n-border-color, #efeff5);
}

.ref-picker-body {
  max-height: 46vh;
  padding: 4px;
  overflow: auto;
}

.ref-group-title {
  padding: 8px 10px 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted, #909399);
}

.version-ref-icon {
  flex-shrink: 0;
  color: var(--text-muted, #909399);
}

.version-row {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 7px 10px;
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: 6px;
  transition: background 0.15s;
}

.version-row:hover {
  background: rgb(243 243 247 / 90%);
}

.version-row.active {
  background: rgb(24 160 88 / 8%);
  border-color: rgb(24 160 88 / 40%);
}

.version-row.disabled {
  cursor: not-allowed;
  opacity: 0.45;
}

.version-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  font-size: 13px;
  font-weight: 500;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.version-commit {
  font-family: Consolas, "JetBrains Mono", monospace;
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.version-note {
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.version-check {
  color: #18a058;
}
</style>
