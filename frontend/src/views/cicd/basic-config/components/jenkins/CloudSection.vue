<script setup lang="ts">
import { onMounted, ref } from "vue";
import type { FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import {
  createJenkinsCloud,
  deleteJenkinsCloud,
  getBuildRegions,
  getJenkinsClouds,
  syncJenkinsCloud,
  updateJenkinsCloud,
  type JenkinsCloud
} from "@/api/cicd";
import SyncStatusTag from "./SyncStatusTag.vue";
import PodTemplateSection from "./PodTemplateSection.vue";

interface CloudForm {
  name: string;
  build_region: number | null;
  server_url: string;
  namespace: string;
  jenkins_url: string;
  credentials_id: string;
  credential_type: "" | "kubeconfig" | "token";
  credential_content: string;
  container_cap: number;
  skip_tls_verify: boolean;
  pod_retention: "Default" | "Always" | "Never" | "OnFailure";
  connect_mode: "default" | "websocket" | "direct";
  is_active: boolean;
  description: string;
}

const CREDENTIAL_TYPE_OPTIONS = [
  { label: "使用已有凭证 ID", value: "" },
  { label: "kubeconfig 文件", value: "kubeconfig" },
  { label: "Token", value: "token" }
];

const POD_RETENTION_OPTIONS = [
  { label: "Default（插件默认）", value: "Default" },
  { label: "Always（总是保留）", value: "Always" },
  { label: "Never（总是删除）", value: "Never" },
  { label: "OnFailure（失败时保留）", value: "OnFailure" }
];

/** WebSocket 与 Direct Connection 互斥，合成一个单选项 */
const CONNECT_MODE_OPTIONS = [
  { label: "默认（HTTP 回连）", value: "default" },
  { label: "WebSocket（替代 TCP 端口回连）", value: "websocket" },
  { label: "Direct Connection（直连 TCP 端口）", value: "direct" }
];

const blankForm: CloudForm = {
  name: "",
  build_region: null,
  server_url: "",
  namespace: "jenkins",
  jenkins_url: "",
  credentials_id: "",
  credential_type: "",
  credential_content: "",
  container_cap: 10,
  skip_tls_verify: false,
  pod_retention: "Default",
  connect_mode: "default",
  is_active: true,
  description: ""
};

const props = defineProps<{ instanceId: number }>();

const rows = ref<JenkinsCloud[]>([]);
const loading = ref(false);
const syncingId = ref<number | null>(null);

/** 已展开 Pod 模板的 Cloud id */
const expandedIds = ref<number[]>([]);
/** 展开过的 Cloud（懒挂载，展开一次后保持挂载不丢状态） */
const mountedIds = ref<number[]>([]);

function togglePods(id: number) {
  if (!mountedIds.value.includes(id)) {
    mountedIds.value.push(id);
  }
  const i = expandedIds.value.indexOf(id);
  if (i >= 0) {
    expandedIds.value.splice(i, 1);
  } else {
    expandedIds.value.push(id);
  }
}

const dialog = ref(false);
const editing = ref<JenkinsCloud | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<CloudForm>({ ...blankForm });

/** 构建区域选项（来自构建环境 → 构建区域） */
const regionOptions = ref<{ label: string; value: number }[]>([]);

async function loadRegions() {
  try {
    const r = await getBuildRegions({ page: 1, page_size: 200 });
    regionOptions.value = (r.data?.list || [])
      .filter(x => x.is_active)
      .map(x => ({ label: `${x.name}（${x.code}）`, value: x.id }));
  } catch {
    regionOptions.value = [];
  }
}

const rules: FormRules = {
  name: { required: true, message: "请填写 Cloud 名称", trigger: "blur" },
  build_region: {
    required: true,
    type: "number",
    message: "请选择构建区域",
    trigger: ["blur", "change"]
  },
  server_url: {
    required: true,
    message: "请填写 K8s API 地址",
    trigger: "blur"
  },
  jenkins_url: {
    required: true,
    message: "请填写 Jenkins 地址",
    trigger: "blur"
  }
};

async function load() {
  loading.value = true;
  try {
    const r = await getJenkinsClouds({
      page: 1,
      page_size: 100,
      instance: props.instanceId
    });
    rows.value = r.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载 Clouds 配置失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editing.value = null;
  form.value = { ...blankForm };
  dialog.value = true;
}

function openEdit(row: JenkinsCloud) {
  editing.value = row;
  form.value = {
    name: row.name,
    build_region: row.build_region ?? null,
    server_url: row.server_url,
    namespace: row.namespace,
    jenkins_url: row.jenkins_url,
    credentials_id: row.credentials_id,
    credential_type: row.credential_type || "",
    credential_content: "",
    container_cap: row.container_cap,
    skip_tls_verify: row.skip_tls_verify,
    pod_retention: row.pod_retention || "Default",
    connect_mode: row.websocket
      ? "websocket"
      : row.direct_connection
        ? "direct"
        : "default",
    is_active: row.is_active,
    description: row.description
  };
  dialog.value = true;
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  const hadCredential = !!editing.value?.credential_type;
  if (
    form.value.credential_type &&
    !form.value.credential_content.trim() &&
    !hadCredential
  ) {
    message("请填写凭证内容", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const data: Partial<JenkinsCloud> = {
      instance: props.instanceId,
      name: form.value.name.trim(),
      build_region: form.value.build_region,
      server_url: form.value.server_url.trim(),
      namespace: form.value.namespace.trim() || "jenkins",
      jenkins_url: form.value.jenkins_url.trim(),
      credentials_id:
        form.value.credential_type === ""
          ? form.value.credentials_id.trim()
          : "",
      credential_type: form.value.credential_type,
      container_cap: form.value.container_cap,
      skip_tls_verify: form.value.skip_tls_verify,
      pod_retention: form.value.pod_retention,
      websocket: form.value.connect_mode === "websocket",
      direct_connection: form.value.connect_mode === "direct",
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (form.value.credential_type && form.value.credential_content.trim()) {
      data.credential_content = form.value.credential_content;
    }
    if (editing.value) {
      await updateJenkinsCloud(editing.value.id, data);
    } else {
      await createJenkinsCloud(data);
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function sync(row: JenkinsCloud) {
  syncingId.value = row.id;
  try {
    await syncJenkinsCloud(row.id);
    message("已同步到 Jenkins", { type: "success" });
  } catch (e: any) {
    message(e?.message || "同步失败", { type: "error" });
  } finally {
    syncingId.value = null;
    load();
  }
}

async function remove(row: JenkinsCloud) {
  try {
    await deleteJenkinsCloud(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

onMounted(() => {
  load();
  loadRegions();
});
</script>

<template>
  <div class="section">
    <div class="section-header">
      <span class="section-count">共 {{ rows.length }} 个 Cloud</span>
      <n-button size="tiny" type="primary" secondary @click="openCreate">
        <template #icon>
          <IconifyIconOnline icon="ri:add-line" />
        </template>
        添加 Cloud
      </n-button>
    </div>

    <n-spin :show="loading">
      <div v-if="rows.length" class="rows">
        <div v-for="row in rows" :key="row.id" class="cloud-item">
          <div class="row">
            <n-button
              text
              size="small"
              class="expand-btn"
              title="Pod 模板"
              @click="togglePods(row.id)"
            >
              <IconifyIconOnline
                icon="ri:arrow-right-s-line"
                class="expand-chevron"
                :class="{ open: expandedIds.includes(row.id) }"
              />
            </n-button>
            <div class="row-main">
              <span class="row-name" :class="{ inactive: !row.is_active }">
                {{ row.name }}
              </span>
              <span class="row-sub" :title="row.server_url">
                {{ row.server_url }}
              </span>
            </div>
            <span v-if="row.build_region_name" class="row-meta">
              {{ row.build_region_name }}
            </span>
            <span class="row-meta">ns: {{ row.namespace || "default" }}</span>
            <SyncStatusTag
              :status="row.sync_status"
              :message="row.sync_message"
              :synced-at="row.synced_at"
            />
            <div class="row-actions">
              <n-button
                text
                size="small"
                type="primary"
                :loading="syncingId === row.id"
                @click="sync(row)"
              >
                同步
              </n-button>
              <n-button text size="small" @click="openEdit(row)">编辑</n-button>
              <n-popconfirm @positive-click="remove(row)">
                <template #trigger>
                  <n-button text size="small" type="error">删除</n-button>
                </template>
                确认删除 Cloud「{{ row.name }}」？
              </n-popconfirm>
            </div>
          </div>
          <div
            v-if="mountedIds.includes(row.id)"
            v-show="expandedIds.includes(row.id)"
            class="pod-area"
          >
            <PodTemplateSection :cloud-id="row.id" />
          </div>
        </div>
      </div>
      <div v-else-if="!loading" class="empty">暂无 Cloud 配置</div>
    </n-spin>

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑 Cloud' : '添加 Cloud'"
      style="width: 720px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="100px"
      >
        <n-grid :cols="6" :x-gap="20">
          <n-form-item-gi label="名称" path="name" :span="3">
            <n-input v-model:value="form.name" placeholder="如 kubernetes" />
          </n-form-item-gi>
          <n-form-item-gi label="构建区域" path="build_region" :span="3">
            <n-select
              v-model:value="form.build_region"
              :options="regionOptions"
              clearable
              placeholder="选择构建区域"
            />
          </n-form-item-gi>
          <n-form-item-gi label="K8s API 地址" path="server_url" :span="6">
            <n-input
              v-model:value="form.server_url"
              placeholder="https://kubernetes.default.svc"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Jenkins 地址" path="jenkins_url" :span="6">
            <n-input
              v-model:value="form.jenkins_url"
              placeholder="K8s 内 agent 回连 Jenkins 的地址"
            />
          </n-form-item-gi>
          <n-form-item-gi label="凭证类型" :span="6">
            <n-select
              v-model:value="form.credential_type"
              :options="CREDENTIAL_TYPE_OPTIONS"
            />
          </n-form-item-gi>
          <n-form-item-gi
            v-if="form.credential_type === ''"
            label="凭证 ID"
            :span="6"
          >
            <n-input
              v-model:value="form.credentials_id"
              placeholder="Jenkins 中已有的凭证 ID，留空用 ServiceAccount"
            />
          </n-form-item-gi>
          <n-form-item-gi v-else label="凭证内容" :span="6">
            <n-input
              v-model:value="form.credential_content"
              type="textarea"
              :rows="form.credential_type === 'kubeconfig' ? 6 : 2"
              spellcheck="false"
              class="code-editor"
              :placeholder="
                editing && editing.credential_type
                  ? '留空则不修改'
                  : form.credential_type === 'kubeconfig'
                    ? '粘贴 kubeconfig 文件内容，同步时自动创建 Jenkins 凭证'
                    : '粘贴 K8s API Token，同步时自动创建 Jenkins 凭证'
              "
            />
          </n-form-item-gi>
          <n-form-item-gi label="容器上限" :span="3">
            <n-input-number
              v-model:value="form.container_cap"
              :min="1"
              style="width: 100%"
            />
          </n-form-item-gi>
          <n-form-item-gi label="Pod 保留策略" :span="3">
            <n-select
              v-model:value="form.pod_retention"
              :options="POD_RETENTION_OPTIONS"
            />
          </n-form-item-gi>
          <n-form-item-gi label="命名空间" :span="2">
            <n-input v-model:value="form.namespace" placeholder="jenkins" />
          </n-form-item-gi>
          <n-form-item-gi label="跳过 TLS" :span="2">
            <n-switch v-model:value="form.skip_tls_verify" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="启用" :span="2">
            <n-switch v-model:value="form.is_active" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="Agent 连接" :span="6">
            <n-radio-group v-model:value="form.connect_mode">
              <n-space>
                <n-radio
                  v-for="o in CONNECT_MODE_OPTIONS"
                  :key="o.value"
                  :value="o.value"
                >
                  {{ o.label }}
                </n-radio>
              </n-space>
            </n-radio-group>
          </n-form-item-gi>
          <n-form-item-gi label="描述" :span="6">
            <n-input
              v-model:value="form.description"
              type="textarea"
              :rows="2"
              placeholder="选填"
            />
          </n-form-item-gi>
        </n-grid>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="dialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.section-count {
  font-size: 12px;
  color: var(--text-muted);
}

.rows {
  border-top: 1px solid var(--border-color, #e5e7eb);
}

.cloud-item {
  border-bottom: 1px solid var(--border-color, #e5e7eb);
}

.row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 10px 4px;
}

.expand-btn {
  flex-shrink: 0;
  width: 20px;
  height: 20px;
  color: var(--text-muted);
}

.expand-chevron {
  font-size: 16px;
  transition: transform 0.15s;
}

.expand-chevron.open {
  color: var(--primary);
  transform: rotate(90deg);
}

.pod-area {
  padding: 4px 8px 12px 32px;
  background: var(--bg-page, #fafafa);
  border-top: 1px dashed var(--border-color, #e5e7eb);
}

.row-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.row-name {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
  white-space: nowrap;
}

.row-name.inactive {
  color: var(--text-muted);
  text-decoration: line-through;
}

.row-sub {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
}

.row-meta {
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-muted);
}

.row-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
}

.empty {
  padding: 24px 0;
  font-size: 12px;
  color: var(--text-muted);
  text-align: center;
}

.dialog-footer {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}

.code-editor :deep(textarea) {
  font-family: "JetBrains Mono", Consolas, Menlo, monospace;
  font-size: 12px;
  line-height: 1.6;
}
</style>
