<script setup lang="ts">
import { computed, ref } from "vue";
import { message } from "@/utils/message";
import {
  createDeployConfig,
  deleteDeployConfig,
  getAppConfigDetail,
  type AppConfigDetail as AppConfigDetailType,
  type AppDeployConfig,
  type AppEnvVar
} from "@/api/cicd";
import DeployConfigForm from "./DeployConfigForm.vue";
import EnvVarPanel from "./EnvVarPanel.vue";
import CmdbResourceSelect from "../../components/CmdbResourceSelect.vue";

defineOptions({ name: "AppConfigDetail" });

const ADD_TAB = "__add__";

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

const show = ref(false);
const loading = ref(false);
const appId = ref<number | null>(null);
const detail = ref<AppConfigDetailType | null>(null);
const activeTab = ref<string>(ADD_TAB);

const addForm = ref({ origin: "", env: "" });
const adding = ref(false);

const deployConfigs = computed(() => detail.value?.deploy_configs || []);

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
      activeTab.value = names[0] || ADD_TAB;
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
  activeTab.value = ADD_TAB;
  addForm.value = { origin: "", env: "" };
  show.value = true;
  load(false);
}

defineExpose({ open });

async function addDeployConfig() {
  if (!appId.value) return;
  const origin = addForm.value.origin.trim();
  const env = addForm.value.env.trim();
  if (!origin || !env) {
    message("请填写部署区域和环境", { type: "warning" });
    return;
  }
  adding.value = true;
  try {
    const r = await createDeployConfig({ app: appId.value, origin, env });
    message("已创建环境配置", { type: "success" });
    addForm.value = { origin: "", env: "" };
    await load();
    if (r.data) activeTab.value = tabName(r.data);
  } catch (e: any) {
    message(e?.message || "创建失败", { type: "error" });
  } finally {
    adding.value = false;
  }
}

async function removeDeployConfig(dc: AppDeployConfig) {
  try {
    await deleteDeployConfig(dc.id);
    message("已删除", { type: "success" });
    activeTab.value = ADD_TAB;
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
  <n-drawer v-model:show="show" width="80%">
    <n-drawer-content title="配置详情" closable>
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
              {{ detail.project }}
            </n-descriptions-item>
            <n-descriptions-item label="系统">
              {{ detail.system }}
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
            <n-descriptions-item label="应用模板">
              {{ detail.template_name || "-" }}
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

          <n-tabs
            v-model:value="activeTab"
            type="card"
            style="margin-top: 16px"
          >
            <n-tab-pane
              v-for="dc in deployConfigs"
              :key="dc.id"
              :name="tabName(dc)"
              :tab="`${dc.origin} / ${dc.env}`"
            >
              <div class="env-header">
                <n-popconfirm @positive-click="removeDeployConfig(dc)">
                  <template #trigger>
                    <n-button size="small" type="error" secondary>
                      删除该环境配置
                    </n-button>
                  </template>
                  确认删除环境配置「{{ dc.origin }} / {{ dc.env }}」？
                </n-popconfirm>
              </div>
              <DeployConfigForm
                :app-config="detail"
                :deploy-config="dc"
                @saved="load()"
              />
              <EnvVarPanel
                :app-id="detail.id"
                :origin="dc.origin"
                :env="dc.env"
                :env-vars="envVarsOf(dc)"
                @refresh="load()"
              />
            </n-tab-pane>
            <n-tab-pane :name="ADD_TAB" tab="+ 新增环境配置">
              <div class="add-env">
                <CmdbResourceSelect
                  :value="addForm.origin"
                  resource-key="region"
                  placeholder="部署区域（取自 CMDB）"
                  style="width: 220px"
                  @update:value="v => (addForm.origin = (v as string) || '')"
                />
                <n-input
                  v-model:value="addForm.env"
                  placeholder="环境，如 test / prod"
                  style="width: 200px"
                />
                <n-button
                  type="primary"
                  size="small"
                  :loading="adding"
                  @click="addDeployConfig"
                >
                  创建
                </n-button>
              </div>
            </n-tab-pane>
          </n-tabs>
        </template>
      </n-spin>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.env-header {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 12px;
}

.add-env {
  display: flex;
  gap: 12px;
  align-items: center;
}
</style>
