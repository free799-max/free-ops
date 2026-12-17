<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  ref,
  shallowRef,
  watch
} from "vue";
import type { Component } from "vue";
import { message } from "@/utils/message";
import { useConfirm } from "@/utils/confirm";
import {
  PROVISION_ACTIONS,
  buildProvisionVersion,
  getAppGitRefs,
  getProvisionContext,
  getReleaseRecordLog,
  runProvision,
  type AppConfigDetail,
  type AppDeployConfig,
  type ProvisionAction,
  type ProvisionContext,
  type ProvisionHostTarget,
  type ProvisionRecordDetail,
  type ProvisionResult
} from "@/api/cicd";
import ProvisionHistory from "./ProvisionHistory.vue";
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
const historyEntry = ref<ProvisionRecordDetail | null>(null);
// 每次打开独立处理响应，避免上个部署配置的请求覆盖当前历史。
let session = 0;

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
type ProvisionPayload = Parameters<typeof runProvision>[1];
const pendingInit = shallowRef<ProvisionPayload | null>(null);
const building = computed(() => !!pendingInit.value);
const busy = computed(() => building.value || running.value);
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

/** 历史构建记录仅用于展示，同名分支的提交可能已经变化。 */
const builtVersions = ref(new Set<string>());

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
    // 生产环境已有发布计划时打包固定为发布单版本；没有计划时按所选版本构建
    disabled:
      isProd.value && plans.length > 0 && !plans.some(p => p.tag_branch === ref)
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
      ...toRow(item.tag_branch),
      note: `#${item.build_number ?? "-"} · ${formatTime(item.triggered_at)}（${item.plan_name}）`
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

/** 每次选择都重新构建，只有本次构建成功才能执行初始化。 */
function pickVersion(row: VersionRow) {
  if (row.disabled || busy.value || activeTab.value !== "service_init") return;
  selectedVersion.value = row.ref;
  showVersionPicker.value = false;
  execute();
}

const canRun = computed(() => {
  if (!context.value || !hasTargets.value || busy.value) return false;
  if (isKube.value) return true;
  if (activeTab.value === "service_init" && !selectedHosts.value.length) {
    return false;
  }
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
  if (activeTab.value === "service_init") return "构建并初始化";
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
  pendingInit.value = null;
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
function appendInitLog(res: ProvisionResult, version: string) {
  const parts: string[] = ["", `[STAGE] 服务初始化（版本 ${version}）`];
  for (const item of res.results) {
    const label = item.target_label || item.target;
    if (item.status !== "success") {
      parts.push("", `[ERROR] ${label} · 失败`);
    } else if (item.changed) {
      parts.push("", `[CHANGED] ${label} · 已变更`);
    } else {
      parts.push("", `[OK] ${label} · 无变化`);
    }
    if (item.message) parts.push(item.message);
    if (item.log) parts.push(item.log.replace(/\n+$/, ""));
  }
  if (!res.results.length) parts.push(res.message || "无执行结果");
  logText.value += `${parts.join("\n")}\n`;
  scrollLogToBottom();
}

function showHistory(entry: ProvisionRecordDetail) {
  if (!show.value || busy.value || entry.action !== activeTab.value) return;
  historyEntry.value = entry;
  result.value = entry.result;
  if (entry.action !== "service_init") return;
  logText.value = entry.build_log;
  if (entry.result) {
    appendInitLog(entry.result, entry.version);
  } else {
    const level = entry.status === "failed" ? "ERROR" : "INFO";
    logText.value += `\n[${level}] ${entry.message || entry.status_label}\n`;
    scrollLogToBottom();
  }
}

watch(activeTab, () => {
  historyEntry.value = null;
  result.value = null;
  logText.value = "";
});

async function open(deployConfig: AppDeployConfig) {
  session++;
  running.value = false;
  refsLoading.value = false;
  dc.value = deployConfig;
  activeTab.value = "config_compare";
  result.value = null;
  historyEntry.value = null;
  context.value = null;
  selectedVersion.value = "";
  selectedHosts.value = [];
  gitRefs.value = { branches: [], tags: [], commits: {} };
  showVersionPicker.value = false;
  logText.value = "";
  buildNumber.value = null;
  stopBuildPolling();
  show.value = true;
  await loadContext();
}

defineExpose({ open });

onBeforeUnmount(stopBuildPolling);

// 关闭弹窗后不再根据构建结果触发初始化
watch(show, value => {
  if (!value) stopBuildPolling();
});

/** 拉取应用仓库的 tag/分支（含 commit），失败不阻塞弹窗 */
async function loadGitRefs(appId: number) {
  const current = session;
  refsLoading.value = true;
  try {
    const response = await getAppGitRefs(appId);
    if (current !== session) return;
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
    if (current === session) refsLoading.value = false;
  }
}

async function loadContext() {
  if (!dc.value) return;
  const current = session;
  loading.value = true;
  try {
    const response = await getProvisionContext(dc.value.id);
    if (current !== session) return;
    const data = response.data;
    if (!data) return;
    context.value = data;
    serviceName.value = data.service_name || "";
    configPath.value = data.config_path || "";
    // 默认选最新一次构建成功的版本；主机默认全选
    builtVersions.value = new Set(data.versions.map(v => v.tag_branch));
    selectedVersion.value = data.versions[0]?.tag_branch || "";
    selectedHosts.value = (data.targets || []).map(hostKey);
    loadGitRefs(data.app);
  } catch (e: any) {
    if (current === session)
      message(e?.message || "加载初始化信息失败", { type: "error" });
  } finally {
    if (current === session) loading.value = false;
  }
}

/** 只处理当前弹窗中本次构建的响应，关闭后不再下发。 */
async function pollBuildLog(recordId: number, payload: ProvisionPayload) {
  try {
    const response = await getReleaseRecordLog(recordId, buildLogOffset);
    if (pendingInit.value !== payload) return;
    const data = response.data;
    if (!data) throw new Error("构建日志为空");
    if (data.text) {
      logText.value += data.text;
      scrollLogToBottom();
    }
    buildLogOffset = data.size;
    if (data.status === "success") {
      stopBuildPolling();
      builtVersions.value.add(payload.tag_branch);
      logText.value += "\n[INFO] 打包成功，开始执行初始化…\n";
      if (isKube.value) {
        logText.value +=
          "[INFO] 正在下发资源，随后将等待工作负载就绪（最多 120 秒）。失败时会收集启动日志。\n";
      }
      scrollLogToBottom();
      await submitProvision({ ...payload, build_record_id: recordId });
      return;
    }
    if (data.status === "failed" || data.status === "unknown") {
      stopBuildPolling();
      message(
        data.status === "failed"
          ? "打包失败，未执行初始化"
          : "构建状态未知，未执行初始化",
        { type: "error" }
      );
      return;
    }
    buildPollTimer = setTimeout(() => pollBuildLog(recordId, payload), 3000);
  } catch {
    if (pendingInit.value !== payload) return;
    stopBuildPolling();
    message("构建日志拉取失败，请到「应用发布」查看构建状态", {
      type: "error"
    });
  }
}

/** 保留点击时的版本、主机和配置，避免构建后重新加载默认值。 */
async function triggerBuildAndInit(payload: ProvisionPayload) {
  historyEntry.value = null;
  result.value = null;
  pendingInit.value = payload;
  logText.value = "";
  buildNumber.value = null;
  buildLogOffset = 0;
  try {
    const response = await buildProvisionVersion(
      dc.value.id,
      payload.tag_branch,
      payload.build_version
    );
    if (pendingInit.value !== payload) return;
    const record = response.data;
    if (!record || record.tag_branch !== payload.tag_branch) {
      throw new Error("未获取到所选版本的构建记录，未执行初始化");
    }
    buildNumber.value = record.jenkins_build_number;
    buildPollTimer = setTimeout(() => pollBuildLog(record.id, payload), 2000);
  } catch (e: any) {
    if (pendingInit.value !== payload) return;
    stopBuildPolling();
    message(e?.message || "触发打包失败", { type: "error" });
  }
}

/** kube 全量资源下发；server 初始化按勾选主机执行，其余动作保持全量 */
function buildPayload(): ProvisionPayload | null {
  if (!context.value) return null;
  const isInit = activeTab.value === "service_init";
  if (isInit && !selectedVersion.value) {
    message("请先选择要构建的发布版本", { type: "warning" });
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
  const payload: ProvisionPayload = {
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
  if (!dc.value || busy.value) return;
  const payload = buildPayload();
  if (!payload) return;
  if (payload.action === "service_init") return triggerBuildAndInit(payload);
  return submitProvision(payload);
}

async function submitProvision(payload: ProvisionPayload) {
  const current = session;
  running.value = true;
  result.value = null;
  historyEntry.value = null;
  try {
    const response = await runProvision(dc.value.id, payload);
    if (current !== session) return;
    result.value = response.data || null;
    if (response.data?.saved && context.value) {
      context.value.has_config = true;
    }
    // 任一动作都可能记住服务名/路径，刷新详情保持一致
    if (response.data?.results?.length) {
      emit("refresh");
    }
    // 服务初始化的下发/创建日志合并进日志区，与构建日志连续展示
    if (response.data && payload.action === "service_init") {
      appendInitLog(response.data, payload.build_version);
    }
    message(response.data?.message || "执行完成", {
      type: response.data?.summary?.failed ? "warning" : "success"
    });
  } catch (e: any) {
    if (current !== session) return;
    if (payload.action === "service_init") {
      logText.value += `\n[ERROR] 初始化执行失败：${e?.message || "请求失败"}\n`;
      scrollLogToBottom();
    }
    message(e?.message || "执行失败", { type: "error" });
  } finally {
    if (current === session) running.value = false;
  }
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="card"
    :bordered="false"
    :mask-closable="!busy"
    :close-on-esc="!busy"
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
                  :disabled="busy"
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
                  :disabled="busy"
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
                  {{ actionLabel }}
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
                      :disabled="!canRun || refsLoading"
                      :loading="busy"
                    >
                      {{ actionLabel }}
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
                            曾构建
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
                            曾构建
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
                        <span class="version-note">{{ row.note }}</span>
                        <n-tag size="tiny" type="success" :bordered="false">
                          曾构建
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
              :disabled="busy && activeTab !== item.key"
            >
              <div class="operation-pane">
                <ProvisionHistory
                  v-if="
                    show &&
                    context.can_view_history &&
                    activeTab === item.key &&
                    !busy
                  "
                  :key="dc.id + '-' + item.key"
                  :config-id="dc.id"
                  :action="item.key"
                  :current-id="result?.record_id"
                  @select="showHistory"
                />
                <template v-if="item.key === 'service_init'">
                  <div class="init-pane">
                    <div v-if="!isKube" class="config-grid init-select-grid">
                      <div class="config-field">
                        <span class="config-label">目标主机</span>
                        <n-checkbox-group
                          v-model:value="selectedHosts"
                          :disabled="busy"
                        >
                          <n-checkbox
                            v-for="target in context.targets"
                            :key="hostKey(target)"
                            :value="hostKey(target)"
                            :label="target.label || target.value"
                          />
                        </n-checkbox-group>
                        <span class="config-hint">
                          默认全选，可勾选部分主机
                        </span>
                      </div>
                    </div>
                    <div class="build-log">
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
                  </div>
                </template>
                <div v-if="item.key !== 'service_init'" class="pane-result">
                  <ProvisionResultView
                    v-if="result && result.action === item.key"
                    :result="result"
                  />
                  <n-alert
                    v-else-if="historyEntry && historyEntry.action === item.key"
                    :type="historyEntry.status === 'failed' ? 'error' : 'info'"
                    :bordered="false"
                  >
                    {{ historyEntry.message || historyEntry.status_label }}
                  </n-alert>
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
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  margin-top: 16px;
}

.init-body {
  display: flex;
  flex-direction: column;
  height: 72vh;
}

.ops-tabs :deep(.n-tabs-nav) {
  flex-shrink: 0;
}

.ops-tabs :deep(.n-tabs-pane-wrapper) {
  flex: 1;
  min-height: 0;
}

.ops-tabs :deep(.n-tab-pane) {
  box-sizing: border-box;
  height: 100%;
  padding-top: 12px;
}

.operation-pane {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
}

.pane-result {
  flex: 1;
  min-height: 0;
  overflow: auto;
}

.pane-empty {
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: center;
  justify-content: center;
  height: 100%;
  font-size: 13px;
  color: var(--text-muted, #9ca3af);
}

.init-pane {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}

.build-log {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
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
  flex: 1;
  min-height: 0;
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
