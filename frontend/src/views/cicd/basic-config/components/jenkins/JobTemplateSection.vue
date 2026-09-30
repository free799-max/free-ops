<script setup lang="ts">
import { onMounted, ref } from "vue";
import type { FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import {
  createJenkinsJobTemplate,
  deleteJenkinsJobTemplate,
  getJenkinsJobTemplates,
  syncJenkinsJobTemplate,
  updateJenkinsJobTemplate,
  type JenkinsJobTemplate
} from "@/api/cicd";
import SyncStatusTag from "./SyncStatusTag.vue";

interface VariableRow {
  key: string;
  value: string;
}

interface JobTemplateForm {
  name: string;
  job_name: string;
  variables: VariableRow[];
  config_xml: string;
  is_active: boolean;
  description: string;
}

const CONFIG_XML_PLACEHOLDER = `<?xml version="1.0" encoding="UTF-8"?>
<project>
  <description></description>
  <keepDependencies>false</keepDependencies>
  <properties/>
  <scm class="hudson.scm.NullSCM"/>
  <canRoam>true</canRoam>
  <disabled>false</disabled>
  <builders>
    <hudson.tasks.Shell>
      <command>echo "{{GREETING}}"</command>
    </hudson.tasks.Shell>
  </builders>
  <publishers/>
  <buildWrappers/>
</project>
支持 {{变量名}} 占位符`;

const blankForm: JobTemplateForm = {
  name: "",
  job_name: "",
  variables: [],
  config_xml: "",
  is_active: true,
  description: ""
};

const props = defineProps<{ instanceId: number }>();

const rows = ref<JenkinsJobTemplate[]>([]);
const loading = ref(false);
const syncingId = ref<number | null>(null);

const dialog = ref(false);
const editing = ref<JenkinsJobTemplate | null>(null);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<JobTemplateForm>({ ...blankForm, variables: [] });

const rules: FormRules = {
  name: { required: true, message: "请填写模板名称", trigger: "blur" },
  config_xml: {
    required: true,
    message: "请填写 config.xml 模板",
    trigger: "blur"
  }
};

async function load() {
  loading.value = true;
  try {
    const r = await getJenkinsJobTemplates({
      page: 1,
      page_size: 100,
      instance: props.instanceId
    });
    rows.value = r.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载 Job 模板失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editing.value = null;
  form.value = { ...blankForm, variables: [] };
  dialog.value = true;
}

function openEdit(row: JenkinsJobTemplate) {
  editing.value = row;
  form.value = {
    name: row.name,
    job_name: row.job_name,
    variables: Object.entries(row.variables || {}).map(([key, value]) => ({
      key,
      value
    })),
    config_xml: row.config_xml,
    is_active: row.is_active,
    description: row.description
  };
  dialog.value = true;
}

function addVariable() {
  form.value.variables.push({ key: "", value: "" });
}

function removeVariable(index: number) {
  form.value.variables.splice(index, 1);
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  const keys = form.value.variables.map(v => v.key.trim()).filter(k => k);
  if (new Set(keys).size !== keys.length) {
    message("变量名不能重复", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const data: Partial<JenkinsJobTemplate> = {
      instance: props.instanceId,
      name: form.value.name.trim(),
      job_name: form.value.job_name.trim(),
      variables: Object.fromEntries(
        form.value.variables
          .filter(v => v.key.trim())
          .map(v => [v.key.trim(), v.value])
      ),
      config_xml: form.value.config_xml,
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (editing.value) {
      await updateJenkinsJobTemplate(editing.value.id, data);
    } else {
      await createJenkinsJobTemplate(data);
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

async function sync(row: JenkinsJobTemplate) {
  syncingId.value = row.id;
  try {
    await syncJenkinsJobTemplate(row.id);
    message("已同步到 Jenkins", { type: "success" });
  } catch (e: any) {
    message(e?.message || "同步失败", { type: "error" });
  } finally {
    syncingId.value = null;
    load();
  }
}

async function remove(row: JenkinsJobTemplate) {
  try {
    await deleteJenkinsJobTemplate(row.id);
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
      <span class="section-count">共 {{ rows.length }} 个模板</span>
      <n-button size="tiny" type="primary" secondary @click="openCreate">
        <template #icon>
          <IconifyIconOnline icon="ri:add-line" />
        </template>
        添加模板
      </n-button>
    </div>

    <n-spin :show="loading">
      <div v-if="rows.length" class="rows">
        <div v-for="row in rows" :key="row.id" class="row">
          <div class="row-main">
            <span class="row-name" :class="{ inactive: !row.is_active }">
              {{ row.name }}
            </span>
            <span class="row-sub">Job: {{ row.job_name || row.name }}</span>
          </div>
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
              确认删除模板「{{ row.name }}」？
            </n-popconfirm>
          </div>
        </div>
      </div>
      <div v-else-if="!loading" class="empty">暂无 Job 模板</div>
    </n-spin>

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑 Job 模板' : '添加 Job 模板'"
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
        <n-grid :cols="2" :x-gap="20">
          <n-form-item-gi label="名称" path="name">
            <n-input v-model:value="form.name" placeholder="模板名称" />
          </n-form-item-gi>
          <n-form-item-gi label="Job 名称">
            <n-input
              v-model:value="form.job_name"
              placeholder="Jenkins 上实际 job 名，留空用模板名"
            />
          </n-form-item-gi>
          <n-form-item-gi label="启用">
            <n-switch v-model:value="form.is_active" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="描述" :span="2">
            <n-input
              v-model:value="form.description"
              type="textarea"
              :rows="2"
              placeholder="选填"
            />
          </n-form-item-gi>
        </n-grid>

        <div class="vars-header">
          <span class="vars-title">变量</span>
          <n-button text size="tiny" type="primary" @click="addVariable">
            + 添加变量
          </n-button>
        </div>
        <div v-for="(v, i) in form.variables" :key="i" class="var-row">
          <n-input
            v-model:value="v.key"
            size="small"
            placeholder="变量名"
            class="var-key"
          />
          <n-input
            v-model:value="v.value"
            size="small"
            placeholder="变量值"
            class="var-value"
          />
          <n-button
            quaternary
            circle
            size="tiny"
            type="error"
            @click="removeVariable(i)"
          >
            <template #icon>
              <IconifyIconOnline icon="ri:delete-bin-6-line" />
            </template>
          </n-button>
        </div>

        <n-form-item
          label="config.xml"
          path="config_xml"
          class="xml-item"
          label-placement="top"
        >
          <n-input
            v-model:value="form.config_xml"
            type="textarea"
            :rows="12"
            class="xml-editor"
            spellcheck="false"
            :placeholder="CONFIG_XML_PLACEHOLDER"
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

.row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 10px 4px;
  border-bottom: 1px solid var(--border-color, #e5e7eb);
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

.vars-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 0 4px;
  border-top: 1px dashed var(--border-color, #e5e7eb);
}

.vars-title {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

.var-row {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}

.var-key {
  width: 200px;
}

.var-value {
  flex: 1;
}

.xml-item {
  margin-top: 16px;
}

.xml-editor :deep(textarea) {
  font-family: "JetBrains Mono", Consolas, Menlo, monospace;
  font-size: 12px;
  line-height: 1.6;
}
</style>
