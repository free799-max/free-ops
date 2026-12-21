<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import type { FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import {
  createJenkinsJobTemplate,
  deleteJenkinsJobTemplate,
  getJenkinsJobTemplates,
  updateJenkinsJobTemplate,
  type JenkinsJobTemplate,
  type JenkinsJobTemplateVariable
} from "@/api/cicd";

interface JobTemplateForm {
  name: string;
  variables: JenkinsJobTemplateVariable[];
  trigger_variables: JenkinsJobTemplateVariable[];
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
支持 {{变量名}} 占位符，占位符必须在上方「变量」中声明`;

const blankForm: JobTemplateForm = {
  name: "",
  variables: [],
  trigger_variables: [],
  config_xml: "",
  is_active: true,
  description: ""
};

const props = defineProps<{ instanceId: number }>();

const rows = ref<JenkinsJobTemplate[]>([]);
const loading = ref(false);

const dialog = ref(false);
const editing = ref<JenkinsJobTemplate | null>(null);
/** 复制模式：复用添加对话框，标题区分 */
const copying = ref(false);
const saving = ref(false);
const formRef = ref<FormInst | null>(null);
const form = ref<JobTemplateForm>({
  ...blankForm,
  variables: [],
  trigger_variables: []
});

const rules: FormRules = {
  name: { required: true, message: "请填写模板名称", trigger: "blur" },
  config_xml: {
    required: true,
    message: "请填写 config.xml 模板",
    trigger: "blur"
  }
};

// config.xml 中引用了但未在变量里声明的占位符
const undeclaredVars = computed(() => {
  const used = new Set(
    [...form.value.config_xml.matchAll(/\{\{\s*([A-Za-z_]\w*)\s*\}\}/g)].map(
      m => m[1]
    )
  );
  const declared = new Set(
    form.value.variables.map(v => v.name.trim()).filter(Boolean)
  );
  return [...used].filter(n => !declared.has(n));
});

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
  copying.value = false;
  form.value = { ...blankForm, variables: [], trigger_variables: [] };
  dialog.value = true;
}

function openEdit(row: JenkinsJobTemplate) {
  editing.value = row;
  copying.value = false;
  form.value = {
    name: row.name,
    variables: (row.variables || []).map(v => ({ ...v })),
    trigger_variables: (row.trigger_variables || []).map(v => ({ ...v })),
    config_xml: row.config_xml,
    is_active: row.is_active,
    description: row.description
  };
  dialog.value = true;
}

/** 复制模板：预填源模板内容，名称自动追加 -副本（撞名再加序号，
 *  (instance, name) 有唯一约束），保存时走新建 */
function openCopy(row: JenkinsJobTemplate) {
  editing.value = null;
  copying.value = true;
  const names = new Set(rows.value.map(r => r.name));
  let name = `${row.name}-副本`;
  for (let i = 2; names.has(name); i++) name = `${row.name}-副本${i}`;
  form.value = {
    name,
    variables: (row.variables || []).map(v => ({ ...v })),
    trigger_variables: (row.trigger_variables || []).map(v => ({ ...v })),
    config_xml: row.config_xml,
    is_active: row.is_active,
    description: row.description
  };
  dialog.value = true;
}

function addVariable() {
  form.value.variables.push({
    name: "",
    label: "",
    default: "",
    required: false
  });
}

function removeVariable(index: number) {
  form.value.variables.splice(index, 1);
}

function addTriggerVariable() {
  form.value.trigger_variables.push({
    name: "",
    label: "",
    default: "",
    required: false
  });
}

function removeTriggerVariable(index: number) {
  form.value.trigger_variables.splice(index, 1);
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  const names = form.value.variables.map(v => v.name.trim()).filter(n => n);
  if (new Set(names).size !== names.length) {
    message("变量名不能重复", { type: "warning" });
    return;
  }
  const triggerNames = form.value.trigger_variables
    .map(v => v.name.trim())
    .filter(n => n);
  if (new Set(triggerNames).size !== triggerNames.length) {
    message("触发参数名不能重复", { type: "warning" });
    return;
  }
  if (undeclaredVars.value.length) {
    message(
      `config.xml 中引用了未声明的变量：${undeclaredVars.value.join(", ")}`,
      {
        type: "warning"
      }
    );
    return;
  }
  saving.value = true;
  try {
    const data: Partial<JenkinsJobTemplate> = {
      instance: props.instanceId,
      name: form.value.name.trim(),
      variables: form.value.variables
        .filter(v => v.name.trim())
        .map(v => ({
          name: v.name.trim(),
          label: v.label,
          default: v.default,
          required: v.required
        })),
      trigger_variables: form.value.trigger_variables
        .filter(v => v.name.trim())
        .map(v => ({
          name: v.name.trim(),
          label: v.label,
          default: v.default,
          required: v.required
        })),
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
      <div class="section-heading">
        <span class="section-title">模板列表</span>
        <span class="section-count">{{ rows.length }}</span>
      </div>
      <n-button size="small" type="primary" secondary @click="openCreate">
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
            <span class="row-sub">
              {{ (row.variables || []).length }} 个变量 ·
              {{ (row.trigger_variables || []).length }} 个触发参数
            </span>
          </div>
          <div class="row-actions">
            <n-button text size="small" @click="openEdit(row)">编辑</n-button>
            <n-button text size="small" @click="openCopy(row)">复制</n-button>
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
      class="job-template-dialog"
      :title="
        editing ? '编辑 Job 模板' : copying ? '复制 Job 模板' : '添加 Job 模板'
      "
      style="width: 720px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="72px"
      >
        <n-grid :cols="6" :x-gap="16">
          <n-form-item-gi label="名称" path="name" :span="5">
            <n-input v-model:value="form.name" placeholder="模板名称" />
          </n-form-item-gi>
          <n-form-item-gi label="启用" :span="1" label-width="44px">
            <n-switch v-model:value="form.is_active" size="small" />
          </n-form-item-gi>
          <n-form-item-gi label="描述" :span="6">
            <n-input v-model:value="form.description" placeholder="选填" />
          </n-form-item-gi>
        </n-grid>

        <div class="vars-header">
          <span class="vars-title">
            变量（创建 Jenkins Job 时才取值，此处维护定义）
          </span>
          <n-button text size="tiny" type="primary" @click="addVariable">
            + 添加变量
          </n-button>
        </div>
        <div v-if="form.variables.length" class="var-row var-head">
          <span>变量名</span>
          <span>说明</span>
          <span>默认值</span>
          <span class="var-required">必填</span>
          <span />
        </div>
        <div v-for="(v, i) in form.variables" :key="i" class="var-row">
          <n-input v-model:value="v.name" size="small" placeholder="git_url" />
          <n-input
            v-model:value="v.label"
            size="small"
            placeholder="变量用途说明"
          />
          <n-input
            v-model:value="v.default"
            size="small"
            placeholder="创建时未提供则用此值"
          />
          <n-switch
            v-model:value="v.required"
            size="small"
            class="var-required"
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
        <div v-if="!form.variables.length" class="vars-empty">
          暂无变量，点击右上角「添加变量」
        </div>
        <div v-if="undeclaredVars.length" class="var-warn">
          config.xml 中引用了未声明的变量：{{ undeclaredVars.join(", ") }}
        </div>

        <div class="vars-header">
          <span class="vars-title">触发参数（发布时传给 Jenkins 的参数）</span>
          <n-button text size="tiny" type="primary" @click="addTriggerVariable">
            + 添加触发参数
          </n-button>
        </div>
        <div v-if="form.trigger_variables.length" class="var-row var-head">
          <span>参数名</span>
          <span>说明</span>
          <span>默认值</span>
          <span class="var-required">必填</span>
          <span />
        </div>
        <div v-for="(v, i) in form.trigger_variables" :key="i" class="var-row">
          <n-input
            v-model:value="v.name"
            size="small"
            placeholder="BUILD_VERSION"
          />
          <n-input
            v-model:value="v.label"
            size="small"
            placeholder="参数用途说明"
          />
          <n-input
            v-model:value="v.default"
            size="small"
            placeholder="发布时未填写则用此值"
          />
          <n-switch
            v-model:value="v.required"
            size="small"
            class="var-required"
          />
          <n-button
            quaternary
            circle
            size="tiny"
            type="error"
            @click="removeTriggerVariable(i)"
          >
            <template #icon>
              <IconifyIconOnline icon="ri:delete-bin-6-line" />
            </template>
          </n-button>
        </div>
        <div v-if="!form.trigger_variables.length" class="vars-empty">
          暂无触发参数，点击右上角「添加触发参数」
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

.vars-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 0 8px;
  margin-top: 4px;
  border-top: 1px dashed var(--border-color, #e5e7eb);
}

.vars-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

/* 变量/触发参数行：grid 定列，表头与输入框严格对齐 */
.var-row {
  display: grid;
  grid-template-columns: 150px minmax(0, 1fr) 180px 52px 28px;
  gap: 8px;
  align-items: center;
  margin-top: 8px;
}

.var-row.var-head {
  margin-top: 0;
  font-size: 12px;
  color: var(--text-muted);
}

.var-required {
  justify-self: center;
}

.vars-empty {
  padding: 12px 0;
  margin-top: 8px;
  font-size: 12px;
  color: var(--text-muted);
  text-align: center;
  background: var(--fill-color, #fafafa);
  border-radius: 4px;
}

.var-warn {
  margin-top: 8px;
  font-size: 12px;
  color: var(--warning-color, #f0a020);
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

<style>
.job-template-dialog .n-card-header__main {
  font-size: 15px;
}

/* 窄列里的短标签（启用）不允许折行 */
.job-template-dialog .n-form-item-label__text {
  white-space: nowrap;
}
</style>
