<script setup lang="ts">
import { onMounted, ref } from "vue";
import type { FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import {
  createJenkinsAgent,
  deleteJenkinsAgent,
  getJenkinsAgents,
  syncJenkinsAgent,
  updateJenkinsAgent,
  type JenkinsAgent
} from "@/api/cicd";
import SyncStatusTag from "./SyncStatusTag.vue";

interface AgentForm {
  name: string;
  remote_fs: string;
  num_executors: number;
  labels: string;
  mode: "NORMAL" | "EXCLUSIVE";
  is_active: boolean;
  description: string;
}

const blankForm: AgentForm = {
  name: "",
  remote_fs: "/home/jenkins/agent",
  num_executors: 1,
  labels: "",
  mode: "NORMAL",
  is_active: true,
  description: ""
};

const props = defineProps<{ instanceId: number }>();

const rows = ref<JenkinsAgent[]>([]);
const loading = ref(false);
const syncingId = ref<number | null>(null);

const dialog = ref(false);
const editing = ref<JenkinsAgent | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<AgentForm>({ ...blankForm });

const rules: FormRules = {
  name: { required: true, message: "请填写节点名称", trigger: "blur" }
};

async function load() {
  loading.value = true;
  try {
    const r = await getJenkinsAgents({
      page: 1,
      page_size: 100,
      instance: props.instanceId
    });
    rows.value = r.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载节点配置失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editing.value = null;
  form.value = { ...blankForm };
  dialog.value = true;
}

function openEdit(row: JenkinsAgent) {
  editing.value = row;
  form.value = {
    name: row.name,
    remote_fs: row.remote_fs,
    num_executors: row.num_executors,
    labels: row.labels,
    mode: row.mode,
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
  saving.value = true;
  try {
    const data: Partial<JenkinsAgent> = {
      instance: props.instanceId,
      name: form.value.name.trim(),
      remote_fs: form.value.remote_fs.trim() || "/home/jenkins/agent",
      num_executors: form.value.num_executors,
      labels: form.value.labels.trim(),
      mode: form.value.mode,
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (editing.value) {
      await updateJenkinsAgent(editing.value.id, data);
    } else {
      await createJenkinsAgent(data);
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

async function sync(row: JenkinsAgent) {
  syncingId.value = row.id;
  try {
    await syncJenkinsAgent(row.id);
    message("已同步到 Jenkins", { type: "success" });
  } catch (e: any) {
    message(e?.message || "同步失败", { type: "error" });
  } finally {
    syncingId.value = null;
    load();
  }
}

async function remove(row: JenkinsAgent) {
  try {
    await deleteJenkinsAgent(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

onMounted(load);
</script>

<template>
  <div class="section">
    <div class="section-header">
      <div class="section-heading">
        <span class="section-title">节点列表</span>
        <span class="section-count">{{ rows.length }}</span>
      </div>
      <n-button size="small" type="primary" secondary @click="openCreate">
        <template #icon>
          <IconifyIconOnline icon="ri:add-line" />
        </template>
        添加节点
      </n-button>
    </div>

    <n-spin :show="loading">
      <div v-if="rows.length" class="rows">
        <div v-for="row in rows" :key="row.id" class="row">
          <div class="row-main">
            <span class="row-name" :class="{ inactive: !row.is_active }">
              {{ row.name }}
            </span>
            <span class="row-sub">{{ row.labels || "无标签" }}</span>
          </div>
          <span class="row-meta">执行器 x{{ row.num_executors }}</span>
          <span class="row-meta">{{ row.mode_label || row.mode }}</span>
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
              确认删除节点「{{ row.name }}」？
            </n-popconfirm>
          </div>
        </div>
      </div>
      <div v-else-if="!loading" class="empty">暂无节点配置</div>
    </n-spin>

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑节点' : '添加节点'"
      style="width: 560px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="100px"
      >
        <n-form-item label="名称" path="name">
          <n-input v-model:value="form.name" placeholder="如 agent-01" />
        </n-form-item>
        <n-form-item label="远程工作目录">
          <n-input
            v-model:value="form.remote_fs"
            placeholder="/home/jenkins/agent"
          />
        </n-form-item>
        <n-form-item label="执行器数">
          <n-input-number
            v-model:value="form.num_executors"
            :min="1"
            style="width: 100%"
          />
        </n-form-item>
        <n-form-item label="标签">
          <n-input
            v-model:value="form.labels"
            placeholder="空格分隔，如 linux docker"
          />
        </n-form-item>
        <n-form-item label="使用模式">
          <n-radio-group v-model:value="form.mode">
            <n-radio-button value="NORMAL">尽量使用</n-radio-button>
            <n-radio-button value="EXCLUSIVE">仅绑定任务</n-radio-button>
          </n-radio-group>
        </n-form-item>
        <n-form-item label="启用">
          <n-switch v-model:value="form.is_active" size="small" />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :rows="2"
            placeholder="选填"
          />
        </n-form-item>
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
.section {
  overflow: hidden;
  background: var(--bg-card, #fff);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 8px;
}

.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 44px;
  padding: 8px 12px;
  background: var(--bg-page, #f5f6fa);
  border-bottom: 1px solid var(--border-color, #e5e7eb);
}

.section-header :deep(.n-button) {
  font-size: 12px;
}

.section-heading {
  display: flex;
  gap: 8px;
  align-items: center;
}

.section-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.section-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 22px;
  height: 20px;
  padding: 0 6px;
  font-size: 12px;
  font-weight: 600;
  line-height: 1;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 10px;
}

.row {
  display: flex;
  gap: 12px;
  align-items: center;
  min-height: 56px;
  padding: 10px 12px;
  border-bottom: 1px solid var(--border-color, #e5e7eb);
  transition: background 0.15s;
}

.row:last-child {
  border-bottom: none;
}

.row:hover {
  background: var(--bg-page, #f5f6fa);
}

.row-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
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
  line-height: 18px;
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
  padding: 32px 16px;
  font-size: 12px;
  color: var(--text-muted);
  text-align: center;
}

.dialog-footer {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}
</style>
