<script setup lang="ts">
import { computed, ref } from "vue";
import { message } from "@/utils/message";
import {
  deleteDeployConfig,
  getAppConfigDetail,
  getResourceOptions,
  type AppConfigDetail as AppConfigDetailType,
  type AppDeployConfig,
  type AppEnvVar
} from "@/api/cicd";
import DeployConfigView from "./DeployConfigView.vue";
import DeployConfigModal from "./DeployConfigModal.vue";
import ApplyTemplateModal from "./ApplyTemplateModal.vue";
import StepHooksPanel from "./StepHooksPanel.vue";
import InitPanel from "./InitPanel.vue";
import SyncStatusTag from "../../basic-config/components/jenkins/SyncStatusTag.vue";

defineOptions({ name: "AppConfigDetail" });

const LANGUAGE_LABELS: Record<string, string> = {
  java: "Java",
  node: "Node",
  python: "Python",
  go: "Go",
  rust: "Rust"
};

const GRAY_TYPE_LABELS: Record<string, string> = {
  none: "不灰度",
  canary: "金丝雀",
  blue_green: "蓝绿",
  rolling: "滚动"
};

const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

function envLabel(env: string) {
  return ENV_LABELS[env] || env;
}

// CMDB 资源标识值 → 中文名（部署区域 / 项目 / 系统）
const regionLabels = ref<Record<string, string>>({});
const projectLabels = ref<Record<string, string>>({});
const systemLabels = ref<Record<string, string>>({});

function pickLabel(map: Record<string, string>, value: string, fallback = "") {
  return map[value] || value || fallback;
}

function originLabel(origin: string) {
  return pickLabel(regionLabels.value, origin);
}

async function loadResourceLabels() {
  const jobs: Array<[string, typeof regionLabels]> = [
    ["region", regionLabels],
    ["project", projectLabels],
    ["system", systemLabels]
  ];
  await Promise.all(
    jobs.map(async ([key, target]) => {
      try {
        const r = await getResourceOptions(key);
        const map: Record<string, string> = {};
        for (const o of r.data || []) {
          map[o.value] = o.label && o.label !== o.value ? o.label : o.value;
        }
        target.value = map;
      } catch {
        // 映射未配置时按原值显示
      }
    })
  );
}

const show = ref(false);
const loading = ref(false);
const appId = ref<number | null>(null);
const detail = ref<AppConfigDetailType | null>(null);
const activeTab = ref<string>("");

const deployConfigs = computed(() => detail.value?.deploy_configs || []);

const activeConfig = computed(
  () => deployConfigs.value.find(dc => tabName(dc) === activeTab.value) || null
);

function tabName(dc: AppDeployConfig) {
  return `${dc.origin}/${dc.env}`;
}

function envVarsOf(dc: AppDeployConfig): AppEnvVar[] {
  return (detail.value?.env_vars || []).filter(
    v => v.origin === dc.origin && v.env === dc.env
  );
}

async function load(keepTab = true) {
  if (!appId.value) return;
  loading.value = true;
  try {
    const r = await getAppConfigDetail(appId.value);
    detail.value = r.data || null;
    const names = (detail.value?.deploy_configs || []).map(tabName);
    if (!keepTab || !names.includes(activeTab.value)) {
      activeTab.value = names[0] || "";
    }
  } catch (e: any) {
    message(e?.message || "加载配置详情失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function open(id: number) {
  appId.value = id;
  detail.value = null;
  activeTab.value = "";
  show.value = true;
  loadResourceLabels();
  load(false);
}

defineExpose({ open });

// ---------------- 编辑发布配置 ----------------

const modalRef = ref<InstanceType<typeof DeployConfigModal>>();

function openEdit() {
  if (activeConfig.value) modalRef.value?.openEdit(activeConfig.value);
}

async function onSaved() {
  await load();
}

// ---------------- 初始化面板（配置比对 / 配置回写 / 服务初始化） ----------------

const initPanelRef = ref<InstanceType<typeof InitPanel>>();

function openInit() {
  if (activeConfig.value) initPanelRef.value?.open(activeConfig.value);
}

// ---------------- 从模板创建 / 渲染、删除 ----------------

const applyModalRef = ref<InstanceType<typeof ApplyTemplateModal>>();

/** 创建新环境发布：不预填区域/环境（已有配置会被后端拒绝） */
function openApplyTemplate() {
  applyModalRef.value?.open();
}

/** 按模板重新渲染当前区域环境的发布配置（覆盖写，deploy_targets 保留） */
function openRerender() {
  const dc = activeConfig.value;
  if (dc) applyModalRef.value?.open(dc.origin, dc.env, true);
}

async function removeActive() {
  const dc = activeConfig.value;
  if (!dc) return;
  try {
    await deleteDeployConfig(dc.id);
    message("已删除", { type: "success" });
    activeTab.value = "";
    load(false);
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

function formatTime(v: string) {
  return v ? v.replace("T", " ").slice(0, 19) : "-";
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="card"
    title="配置详情"
    :bordered="false"
    style="width: 1100px; max-width: 94vw"
    :segmented="{ content: true }"
  >
    <n-spin :show="loading">
      <template v-if="detail">
        <n-descriptions
          bordered
          size="small"
          label-placement="left"
          :column="3"
        >
          <n-descriptions-item label="配置名称">
            {{ detail.name }}
          </n-descriptions-item>
          <n-descriptions-item label="项目">
            {{ pickLabel(projectLabels, detail.project) }}
          </n-descriptions-item>
          <n-descriptions-item label="系统">
            {{ pickLabel(systemLabels, detail.system) }}
          </n-descriptions-item>
          <n-descriptions-item label="Git 地址" :span="2">
            {{ detail.git_url }}
          </n-descriptions-item>
          <n-descriptions-item label="开发语言">
            {{ LANGUAGE_LABELS[detail.dev_language] || detail.dev_language }}
          </n-descriptions-item>
          <n-descriptions-item label="部署类型">
            {{ detail.release_type === "kube" ? "容器" : "服务器" }}
          </n-descriptions-item>
          <n-descriptions-item label="研发阶段">
            {{ detail.dev_stage === "PROD" ? "生产" : "测试" }}
          </n-descriptions-item>
          <n-descriptions-item label="构建环境">
            {{ detail.build_version || "-" }}
          </n-descriptions-item>
          <n-descriptions-item label="关联流水线">
            {{ detail.pipeline_name || "-" }}
          </n-descriptions-item>
          <n-descriptions-item label="Jenkins 同步">
            <SyncStatusTag
              :status="detail.sync_status"
              :message="detail.sync_message"
            />
          </n-descriptions-item>
          <n-descriptions-item label="灰度类型">
            {{ GRAY_TYPE_LABELS[detail.gray_type] || detail.gray_type }}
          </n-descriptions-item>
          <n-descriptions-item label="创建人">
            {{ detail.created_by_name || "-" }}
          </n-descriptions-item>
          <n-descriptions-item label="更新时间">
            {{ formatTime(detail.updated_at) }}
          </n-descriptions-item>
        </n-descriptions>

        <div class="section-header">
          <span class="section-title">步骤钩子</span>
        </div>

        <StepHooksPanel :app-config="detail" @saved="load()" />

        <div class="section-header">
          <span class="section-title">发布配置</span>
        </div>

        <div v-if="!deployConfigs.length" class="empty-create">
          <n-button type="primary" size="small" @click="openApplyTemplate()">
            从模板创建
          </n-button>
        </div>

        <n-tabs
          v-else
          v-model:value="activeTab"
          type="card"
          animated
          class="env-tabs"
        >
          <template #suffix>
            <n-space :size="8" style="margin-right: 4px">
              <n-button
                size="small"
                type="primary"
                @click="openApplyTemplate()"
              >
                创建
              </n-button>
              <n-button size="small" type="primary" secondary @click="openInit">
                初始化
              </n-button>
              <n-button size="small" type="primary" secondary @click="openEdit">
                编辑
              </n-button>
              <n-popconfirm @positive-click="removeActive">
                <template #trigger>
                  <n-button size="small" type="error" secondary>删除</n-button>
                </template>
                确认删除发布配置「{{
                  activeConfig
                    ? `${originLabel(activeConfig.origin)} / ${envLabel(activeConfig.env)}`
                    : ""
                }}」？
              </n-popconfirm>
            </n-space>
          </template>
          <n-tab-pane
            v-for="dc in deployConfigs"
            :key="dc.id"
            :name="tabName(dc)"
            :tab="`${originLabel(dc.origin)} / ${envLabel(dc.env)}`"
          >
            <DeployConfigView
              :app-config="detail"
              :deploy-config="dc"
              :env-vars="envVarsOf(dc)"
              @refresh="load()"
              @rerender="openRerender"
            />
          </n-tab-pane>
        </n-tabs>
      </template>
    </n-spin>

    <DeployConfigModal
      v-if="detail"
      ref="modalRef"
      :app-config="detail"
      @saved="onSaved"
    />
    <ApplyTemplateModal
      v-if="detail"
      ref="applyModalRef"
      :app-config="detail"
      @saved="onSaved"
    />
    <InitPanel
      v-if="detail"
      ref="initPanelRef"
      :app-config="detail"
      :region-labels="regionLabels"
      @refresh="load()"
    />
  </n-modal>
</template>

<style scoped>
.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 20px 0 12px;
}

.section-title {
  position: relative;
  padding-left: 10px;
  font-size: 15px;
  font-weight: 600;
}

.section-title::before {
  position: absolute;
  top: 50%;
  left: 0;
  width: 4px;
  height: 14px;
  content: "";
  background: var(--primary-color, #18a058);
  border-radius: 2px;
  transform: translateY(-50%);
}

.empty-create {
  display: flex;
  gap: 12px;
  justify-content: center;
  padding: 32px 0;
}
</style>
