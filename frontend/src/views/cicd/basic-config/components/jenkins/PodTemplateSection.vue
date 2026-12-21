<script setup lang="ts">
import { onMounted, ref } from "vue";
import type { FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import {
  createJenkinsPodTemplate,
  deleteJenkinsPodTemplate,
  getJenkinsPodTemplates,
  syncJenkinsPodTemplate,
  updateJenkinsPodTemplate,
  type JenkinsPodTemplate,
  type JenkinsPodTemplateCategory,
  type JenkinsPodTemplateConfig,
  type JenkinsPodTemplateContainer,
  type JenkinsPodTemplateResult,
  type JenkinsPodTemplateVolume
} from "@/api/cicd";
import SyncStatusTag from "./SyncStatusTag.vue";

interface PodTemplateForm {
  name: string;
  categories: JenkinsPodTemplateCategory[];
  namespace: string;
  labels: string;
  containers: JenkinsPodTemplateContainer[];
  volumes: JenkinsPodTemplateVolume[];
  usage: "NORMAL" | "EXCLUSIVE";
  retention: "Always" | "OnFailure" | "Never";
  idle_minutes: number | null;
  instance_cap: number | null;
  connect_timeout: number | null;
  workspace_host_path: string;
  image_pull_secrets: string[];
  run_as_user: string;
  run_as_group: string;
  service_account: string;
  node_selector: string;
  scheduler_name: string;
  inherit_from: string;
  raw_yaml: string;
  /** variables 的 JSON 文本，提交前 parse */
  variablesText: string;
  is_active: boolean;
  description: string;
}

const DEFAULT_VARIABLES = JSON.stringify(
  { workspace_host_path: "/opt/jenkins/workspace" },
  null,
  2
);

const VARIABLE_GROUPS = [
  {
    title: "构建信息",
    items: [
      {
        variables: ["{{region_code}}"],
        description: "构建区域编码，来自所属 Cloud 的构建区域"
      },
      {
        variables: ["{{runtime_code}}"],
        description: "构建环境编码，标识语言及构建版本，同时作为 Pod 模板名"
      },
      {
        variables: ["{{region_name}}"],
        description: "构建区域名称"
      },
      { variables: ["{{image}}"], description: "构建镜像" },
      { variables: ["{{version}}"], description: "构建版本" },
      { variables: ["{{category}}"], description: "构建类型" }
    ]
  },
  {
    title: "缓存目录",
    items: [
      {
        variables: ["{{cache_host_path}}", "{{cache_mount_path}}"],
        description:
          "构建环境中配置的宿主机缓存目录与容器挂载目录；留空时该卷自动丢弃"
      }
    ]
  }
];

/** 工作空间目录占位符（模板里直接写字面 {{ }} 会被 Vue 误判为插值） */
const WS_PLACEHOLDER = "{{workspace_host_path}}";

const CATEGORY_OPTIONS = [
  { label: "Java", value: "java" },
  { label: "Node.js", value: "node" },
  { label: "Go", value: "go" },
  { label: "Python", value: "python" },
  { label: "自定义", value: "custom" }
];

const CATEGORY_LABELS: Record<string, string> = Object.fromEntries(
  CATEGORY_OPTIONS.map(o => [o.value, o.label])
);

const USAGE_OPTIONS = [
  { label: "尽可能使用这个节点", value: "NORMAL" },
  { label: "只允许运行绑定到这台机器的 Job", value: "EXCLUSIVE" }
];

const RETENTION_OPTIONS = [
  { label: "Always", value: "Always" },
  { label: "OnFailure", value: "OnFailure" },
  { label: "Never", value: "Never" }
];

const props = defineProps<{ cloudId: number }>();

const rows = ref<JenkinsPodTemplate[]>([]);
const loading = ref(false);
const syncingId = ref<number | null>(null);

const dialog = ref(false);
const editing = ref<JenkinsPodTemplate | null>(null);
const saving = ref(false);
const showAdvanced = ref(false);
const variableHelpExpanded = ref<string[]>([]);
const formRef = ref<FormInst | null>(null);
const form = ref<PodTemplateForm>(blankForm());

const resultsDialog = ref(false);
const syncResults = ref<JenkinsPodTemplateResult[]>([]);

const rules: FormRules = {
  name: { required: true, message: "请填写模板名称", trigger: "blur" }
};

function defaultContainer(): JenkinsPodTemplateContainer {
  return {
    name: "release",
    image: "{{image}}",
    always_pull_image: true,
    working_dir: "/home/jenkins/agent",
    command: "sleep",
    args: "9999999"
  };
}

function defaultVolume(): JenkinsPodTemplateVolume {
  return {
    host_path: "{{cache_host_path}}",
    mount_path: "{{cache_mount_path}}",
    read_only: false
  };
}

function blankForm(): PodTemplateForm {
  return {
    name: "",
    categories: [],
    namespace: "jenkins",
    labels: "{{region_code}}_{{runtime_code}}",
    containers: [defaultContainer()],
    volumes: [defaultVolume()],
    usage: "EXCLUSIVE",
    retention: "OnFailure",
    idle_minutes: null,
    instance_cap: null,
    connect_timeout: 60,
    workspace_host_path: "{{workspace_host_path}}",
    image_pull_secrets: ["registry-secret"],
    run_as_user: "0",
    run_as_group: "0",
    service_account: "",
    node_selector: "",
    scheduler_name: "",
    inherit_from: "",
    raw_yaml: "",
    variablesText: DEFAULT_VARIABLES,
    is_active: true,
    description: ""
  };
}

function categoriesLabel(categories: string[]) {
  return categories.length
    ? categories.map(c => CATEGORY_LABELS[c] ?? c).join(" / ")
    : "全部";
}

async function load() {
  loading.value = true;
  try {
    const r = await getJenkinsPodTemplates({ page: 1, page_size: 100 });
    rows.value = (r.data?.list || []).filter(x => x.cloud === props.cloudId);
  } catch (e: any) {
    message(e?.message || "加载 Pod 模板失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editing.value = null;
  form.value = blankForm();
  showAdvanced.value = false;
  variableHelpExpanded.value = [];
  dialog.value = true;
}

function openEdit(row: JenkinsPodTemplate) {
  editing.value = row;
  const c = row.config ?? ({} as Partial<JenkinsPodTemplateConfig>);
  const blank = blankForm();
  form.value = {
    ...blank,
    name: row.name,
    categories: [...(row.categories || [])],
    namespace: c.namespace ?? blank.namespace,
    labels: c.labels ?? blank.labels,
    containers: c.containers?.length
      ? c.containers.map(x => ({ ...defaultContainer(), ...x }))
      : blank.containers,
    volumes: Array.isArray(c.volumes)
      ? c.volumes.map(x => ({ read_only: false, ...x }))
      : blank.volumes,
    usage: c.usage ?? blank.usage,
    retention: c.retention ?? blank.retention,
    idle_minutes: c.idle_minutes ?? null,
    instance_cap: c.instance_cap ?? null,
    connect_timeout: c.connect_timeout ?? blank.connect_timeout,
    workspace_host_path: c.workspace_host_path ?? blank.workspace_host_path,
    image_pull_secrets: Array.isArray(c.image_pull_secrets)
      ? [...c.image_pull_secrets]
      : blank.image_pull_secrets,
    run_as_user: c.run_as_user ?? blank.run_as_user,
    run_as_group: c.run_as_group ?? blank.run_as_group,
    service_account: c.service_account ?? "",
    node_selector: c.node_selector ?? "",
    scheduler_name: c.scheduler_name ?? "",
    inherit_from: c.inherit_from ?? "",
    raw_yaml: c.raw_yaml ?? "",
    variablesText: JSON.stringify(row.variables || {}, null, 2),
    is_active: row.is_active,
    description: row.description
  };
  showAdvanced.value = false;
  variableHelpExpanded.value = [];
  dialog.value = true;
}

function addContainer() {
  form.value.containers.push({
    name: "",
    image: "",
    always_pull_image: true,
    working_dir: "/home/jenkins/agent",
    command: "sleep",
    args: "9999999"
  });
}

function removeContainer(index: number) {
  form.value.containers.splice(index, 1);
}

function addVolume() {
  form.value.volumes.push({ host_path: "", mount_path: "", read_only: false });
}

function removeVolume(index: number) {
  form.value.volumes.splice(index, 1);
}

function addPullSecret() {
  form.value.image_pull_secrets.push("");
}

function removePullSecret(index: number) {
  form.value.image_pull_secrets.splice(index, 1);
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  if (!form.value.containers.length) {
    message("至少需要一个容器", { type: "warning" });
    return;
  }
  if (form.value.containers.some(c => !c.name.trim() || !c.image.trim())) {
    message("请填写每个容器的名称和镜像", { type: "warning" });
    return;
  }
  let variables: Record<string, string>;
  try {
    const parsed = form.value.variablesText.trim()
      ? JSON.parse(form.value.variablesText)
      : {};
    if (
      typeof parsed !== "object" ||
      parsed === null ||
      Array.isArray(parsed)
    ) {
      throw new Error("not object");
    }
    variables = parsed;
  } catch {
    message("模板变量必须是合法的 JSON 对象", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const config: JenkinsPodTemplateConfig = {
      namespace: form.value.namespace.trim() || "jenkins",
      labels: form.value.labels.trim(),
      usage: form.value.usage,
      retention: form.value.retention,
      idle_minutes: form.value.idle_minutes,
      instance_cap: form.value.instance_cap,
      connect_timeout: form.value.connect_timeout,
      service_account: form.value.service_account.trim(),
      scheduler_name: form.value.scheduler_name.trim(),
      node_selector: form.value.node_selector.trim(),
      inherit_from: form.value.inherit_from.trim(),
      run_as_user: form.value.run_as_user.trim(),
      run_as_group: form.value.run_as_group.trim(),
      workspace_host_path: form.value.workspace_host_path.trim(),
      image_pull_secrets: form.value.image_pull_secrets
        .map(s => s.trim())
        .filter(Boolean),
      containers: form.value.containers.map(c => ({
        name: c.name.trim(),
        image: c.image.trim(),
        always_pull_image: c.always_pull_image,
        working_dir: c.working_dir.trim(),
        command: c.command.trim(),
        args: c.args.trim()
      })),
      volumes: form.value.volumes
        .filter(v => v.host_path.trim() || v.mount_path.trim())
        .map(v => ({
          host_path: v.host_path.trim(),
          mount_path: v.mount_path.trim(),
          read_only: v.read_only
        })),
      raw_yaml: form.value.raw_yaml
    };
    const data: Partial<JenkinsPodTemplate> = {
      cloud: props.cloudId,
      name: form.value.name.trim(),
      categories: form.value.categories,
      config,
      variables,
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (editing.value) {
      await updateJenkinsPodTemplate(editing.value.id, data);
    } else {
      await createJenkinsPodTemplate(data);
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

function showResults(results?: JenkinsPodTemplateResult[] | null) {
  if (results?.length) {
    syncResults.value = results;
    resultsDialog.value = true;
  }
}

async function sync(row: JenkinsPodTemplate) {
  syncingId.value = row.id;
  try {
    const r = await syncJenkinsPodTemplate(row.id);
    message(r.message || "已同步到 Jenkins", { type: "success" });
    showResults(r.data?.last_results);
  } catch (e: any) {
    message(e?.message || "同步失败", { type: "error" });
    showResults(e?.response?.data?.data?.last_results);
  } finally {
    syncingId.value = null;
    load();
  }
}

async function remove(row: JenkinsPodTemplate) {
  try {
    await deleteJenkinsPodTemplate(row.id);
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
        <span class="section-title">Pod 模板</span>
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
            <span class="row-sub">{{ categoriesLabel(row.categories) }}</span>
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
              确认删除 Pod 模板「{{ row.name }}」？
            </n-popconfirm>
          </div>
        </div>
      </div>
      <div v-else-if="!loading" class="empty">暂无 Pod 模板</div>
    </n-spin>

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑 Pod 模板' : '添加 Pod 模板'"
      style="width: 860px"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="100px"
      >
        <n-collapse
          v-model:expanded-names="variableHelpExpanded"
          arrow-placement="right"
          class="variable-help"
        >
          <n-collapse-item name="help">
            <template #header>
              <span class="variable-help-header">
                <IconifyIconOnline
                  icon="ri:file-list-3-line"
                  class="variable-help-icon"
                />
                参数说明
                <span class="variable-help-summary">占位符与填写规则</span>
              </span>
            </template>
            <div class="variable-help-content">
              <div
                v-for="group in VARIABLE_GROUPS"
                :key="group.title"
                class="variable-help-group"
              >
                <div class="variable-help-group-title">{{ group.title }}</div>
                <div class="variable-help-list">
                  <div
                    v-for="item in group.items"
                    :key="item.variables.join('-')"
                    class="variable-help-row"
                  >
                    <div class="variable-help-names">
                      <code v-for="variable in item.variables" :key="variable">
                        {{ variable }}
                      </code>
                    </div>
                    <span class="variable-help-description">
                      {{ item.description }}
                    </span>
                  </div>
                </div>
              </div>
              <div class="variable-help-notes">
                <div class="variable-help-note">
                  <span class="variable-help-note-title">自定义变量</span>
                  <p>
                    可在「高级配置 → 模板变量」中定义 JSON
                    key，并在表单中使用同名占位符。
                  </p>
                </div>
                <div class="variable-help-note">
                  <span class="variable-help-note-title">Jenkins 标签</span>
                  <p>允许字母、数字、中横线、下划线和点，不允许空格。</p>
                </div>
              </div>
            </div>
          </n-collapse-item>
        </n-collapse>

        <div class="cfg-group">
          <div class="group-title">
            <IconifyIconOnline icon="ri:information-line" class="group-icon" />
            基本信息
          </div>
          <n-grid :cols="2" :x-gap="20">
            <n-form-item-gi label="名称" path="name">
              <n-input v-model:value="form.name" placeholder="模板名称" />
            </n-form-item-gi>
            <n-form-item-gi label="适用类型">
              <n-select
                v-model:value="form.categories"
                multiple
                clearable
                :options="CATEGORY_OPTIONS"
                placeholder="清空 = 全部类型"
              />
            </n-form-item-gi>
            <n-form-item-gi label="命名空间">
              <n-input v-model:value="form.namespace" placeholder="jenkins" />
            </n-form-item-gi>
            <n-form-item-gi label="标签">
              <n-input
                v-model:value="form.labels"
                placeholder="空格分隔，作为 Pod 模板 label"
              />
            </n-form-item-gi>
          </n-grid>
        </div>

        <div class="cfg-group">
          <div class="group-title">
            <IconifyIconOnline icon="ri:stack-line" class="group-icon" />
            容器配置
            <n-button
              text
              size="tiny"
              type="primary"
              class="group-action"
              @click="addContainer"
            >
              + 添加容器
            </n-button>
          </div>
          <div v-for="(c, i) in form.containers" :key="i" class="item-card">
            <div class="item-card-header">
              <span class="item-card-title">容器 {{ i + 1 }}</span>
              <n-button
                quaternary
                circle
                size="tiny"
                type="error"
                :disabled="form.containers.length <= 1"
                @click="removeContainer(i)"
              >
                <template #icon>
                  <IconifyIconOnline icon="ri:delete-bin-6-line" />
                </template>
              </n-button>
            </div>
            <n-grid :cols="2" :x-gap="20">
              <n-form-item-gi label="名称">
                <n-input v-model:value="c.name" placeholder="如 release" />
              </n-form-item-gi>
              <n-form-item-gi label="镜像">
                <n-input
                  v-model:value="c.image"
                  placeholder="构建镜像，支持 {{image}} 占位符"
                />
              </n-form-item-gi>
              <n-form-item-gi label="工作目录">
                <n-input
                  v-model:value="c.working_dir"
                  placeholder="/home/jenkins/agent"
                />
              </n-form-item-gi>
              <n-form-item-gi label="命令">
                <n-input v-model:value="c.command" placeholder="sleep" />
              </n-form-item-gi>
              <n-form-item-gi label="参数">
                <n-input v-model:value="c.args" placeholder="9999999" />
              </n-form-item-gi>
              <n-form-item-gi label="拉取镜像">
                <n-space align="center" size="small">
                  <n-switch v-model:value="c.always_pull_image" size="small" />
                  <span class="switch-label">总是拉取最新镜像</span>
                </n-space>
              </n-form-item-gi>
            </n-grid>
          </div>
        </div>

        <div class="cfg-group">
          <div class="group-title">
            <IconifyIconOnline icon="ri:database-2-line" class="group-icon" />
            卷挂载
            <n-button
              text
              size="tiny"
              type="primary"
              class="group-action"
              @click="addVolume"
            >
              + 添加卷
            </n-button>
          </div>
          <p class="group-help">
            宿主机路径留空，或构建环境未配置缓存目录时，该卷自动不挂载
          </p>
          <div v-for="(v, i) in form.volumes" :key="i" class="item-card">
            <div class="item-card-header">
              <span class="item-card-title">卷 {{ i + 1 }}</span>
              <n-button
                quaternary
                circle
                size="tiny"
                type="error"
                @click="removeVolume(i)"
              >
                <template #icon>
                  <IconifyIconOnline icon="ri:delete-bin-6-line" />
                </template>
              </n-button>
            </div>
            <n-grid :cols="2" :x-gap="20">
              <n-form-item-gi label="宿主机路径">
                <n-input
                  v-model:value="v.host_path"
                  placeholder="如 {{cache_host_path}} 或 /opt/jenkins/maven"
                />
              </n-form-item-gi>
              <n-form-item-gi label="挂载路径">
                <n-input
                  v-model:value="v.mount_path"
                  placeholder="如 {{cache_mount_path}} 或 /root/.m2"
                />
              </n-form-item-gi>
              <n-form-item-gi label="只读">
                <n-switch v-model:value="v.read_only" size="small" />
              </n-form-item-gi>
            </n-grid>
          </div>
        </div>

        <div class="cfg-group">
          <div class="group-title">
            <IconifyIconOnline icon="ri:time-line" class="group-icon" />
            调度与保留
          </div>
          <n-grid :cols="2" :x-gap="20">
            <n-form-item-gi label="使用模式">
              <n-select v-model:value="form.usage" :options="USAGE_OPTIONS" />
            </n-form-item-gi>
            <n-form-item-gi label="保留策略">
              <n-select
                v-model:value="form.retention"
                :options="RETENTION_OPTIONS"
              />
            </n-form-item-gi>
            <n-form-item-gi label="空闲分钟">
              <n-input-number
                v-model:value="form.idle_minutes"
                :min="0"
                clearable
                placeholder="不限"
                style="width: 100%"
              />
            </n-form-item-gi>
            <n-form-item-gi label="实例数上限">
              <n-input-number
                v-model:value="form.instance_cap"
                :min="1"
                clearable
                placeholder="不限"
                style="width: 100%"
              />
            </n-form-item-gi>
            <n-form-item-gi label="连接超时">
              <n-input-number
                v-model:value="form.connect_timeout"
                :min="1"
                placeholder="秒"
                style="width: 100%"
              />
            </n-form-item-gi>
          </n-grid>
        </div>

        <div class="cfg-group">
          <div class="group-title">
            <IconifyIconOnline icon="ri:folder-line" class="group-icon" />
            工作空间与镜像
          </div>
          <n-grid :cols="2" :x-gap="20">
            <n-form-item-gi label="工作空间目录" :span="2">
              <n-input
                v-model:value="form.workspace_host_path"
                placeholder="宿主机工作空间目录"
              />
            </n-form-item-gi>
          </n-grid>
          <p class="group-help">
            默认 {{ WS_PLACEHOLDER }}，该变量在下方「高级配置 → 模板变量」里定义
          </p>
          <n-grid :cols="2" :x-gap="20">
            <n-form-item-gi label="镜像拉取密钥" :span="2">
              <div class="secret-rows">
                <div
                  v-for="(s, i) in form.image_pull_secrets"
                  :key="i"
                  class="secret-row"
                >
                  <n-input
                    v-model:value="form.image_pull_secrets[i]"
                    placeholder="Secret 名称"
                    class="cell-flex"
                  />
                  <n-button
                    quaternary
                    circle
                    size="tiny"
                    type="error"
                    @click="removePullSecret(i)"
                  >
                    <template #icon>
                      <IconifyIconOnline icon="ri:delete-bin-6-line" />
                    </template>
                  </n-button>
                </div>
                <n-button
                  text
                  size="tiny"
                  type="primary"
                  @click="addPullSecret"
                >
                  + 添加密钥
                </n-button>
              </div>
            </n-form-item-gi>
          </n-grid>
        </div>

        <div class="cfg-group">
          <div
            class="group-title clickable"
            @click="showAdvanced = !showAdvanced"
          >
            <IconifyIconOnline icon="ri:settings-3-line" class="group-icon" />
            高级配置
            <IconifyIconOnline
              icon="ri:arrow-down-s-line"
              class="group-chevron"
              :class="{ open: showAdvanced }"
            />
          </div>
          <template v-if="showAdvanced">
            <n-grid :cols="2" :x-gap="20">
              <n-form-item-gi label="运行用户">
                <n-input v-model:value="form.run_as_user" placeholder="0" />
              </n-form-item-gi>
              <n-form-item-gi label="运行用户组">
                <n-input v-model:value="form.run_as_group" placeholder="0" />
              </n-form-item-gi>
              <n-form-item-gi label="ServiceAccount">
                <n-input
                  v-model:value="form.service_account"
                  placeholder="选填"
                />
              </n-form-item-gi>
              <n-form-item-gi label="节点选择器">
                <n-input
                  v-model:value="form.node_selector"
                  placeholder="如 disktype=ssd"
                />
              </n-form-item-gi>
              <n-form-item-gi label="调度器">
                <n-input
                  v-model:value="form.scheduler_name"
                  placeholder="选填"
                />
              </n-form-item-gi>
              <n-form-item-gi label="继承自">
                <n-input
                  v-model:value="form.inherit_from"
                  placeholder="父 Pod 模板名，选填"
                />
              </n-form-item-gi>
              <n-form-item-gi label="Raw YAML" :span="2">
                <n-input
                  v-model:value="form.raw_yaml"
                  type="textarea"
                  :rows="6"
                  class="code-editor"
                  spellcheck="false"
                  placeholder="高级：追加的 Pod spec YAML，留空不启用"
                />
              </n-form-item-gi>
              <n-form-item-gi label="模板变量" :span="2">
                <n-input
                  v-model:value="form.variablesText"
                  type="textarea"
                  :rows="4"
                  class="code-editor"
                  spellcheck="false"
                  placeholder='JSON 对象，如 {"workspace_host_path": "/opt/jenkins/workspace"}'
                />
              </n-form-item-gi>
            </n-grid>
          </template>
        </div>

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

    <n-modal
      v-model:show="resultsDialog"
      preset="card"
      title="同步结果"
      style="width: 560px"
    >
      <div class="result-rows">
        <div v-for="(r, i) in syncResults" :key="i" class="result-row">
          <div class="result-main">
            <span class="result-name">{{ r.runtime }}</span>
            <span class="result-sub">{{ r.template }}</span>
            <span
              v-if="r.message"
              class="result-msg"
              :class="{ failed: r.status === 'failed' }"
            >
              {{ r.message }}
            </span>
          </div>
          <n-tag
            size="small"
            :type="r.status === 'success' ? 'success' : 'error'"
            :bordered="false"
          >
            {{ r.status === "success" ? "成功" : "失败" }}
          </n-tag>
        </div>
      </div>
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

.cfg-group {
  padding-bottom: 4px;
  margin-bottom: 4px;
  border-bottom: 1px dashed var(--border-color, #e5e7eb);
}

.cfg-group:last-of-type {
  border-bottom: none;
}

.group-title {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 6px 0;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.group-title.clickable {
  cursor: pointer;
  user-select: none;
}

.group-icon {
  font-size: 15px;
  color: var(--primary);
}

.group-action {
  margin-left: auto;
}

.group-chevron {
  margin-left: auto;
  font-size: 16px;
  color: var(--text-muted);
  transition: transform 0.15s;
}

.group-chevron.open {
  transform: rotate(180deg);
}

.group-help {
  margin: 0 0 6px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}

.item-card {
  margin-top: 8px;
}

.item-card + .item-card {
  padding-top: 8px;
  border-top: 1px dashed var(--border-color, #e5e7eb);
}

.item-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.item-card-title {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

.cell-flex {
  flex: 1;
}

.switch-label {
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
}

.secret-rows {
  width: 100%;
}

.secret-row {
  display: flex;
  gap: 8px;
  align-items: center;
  max-width: 480px;
  margin-top: 6px;
}

.code-editor :deep(textarea) {
  font-family: "JetBrains Mono", Consolas, Menlo, monospace;
  font-size: 12px;
  line-height: 1.6;
}

.variable-help {
  margin-bottom: 12px;
  overflow: hidden;
  background: var(--bg-page, #f5f6fa);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 6px;
}

.variable-help :deep(.n-collapse-item__header) {
  min-height: 44px;
  padding: 0 12px;
}

.variable-help :deep(.n-collapse-item__header-main) {
  flex: 1;
  align-items: center;
  min-width: 0;
  min-height: 44px;
}

.variable-help :deep(.n-collapse-item__content-inner) {
  padding: 0 12px 12px;
}

.variable-help-header {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  height: 24px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.variable-help-icon {
  display: inline-flex;
  align-items: center;
  font-size: 15px;
  line-height: 1;
  color: var(--primary);
}

.variable-help-summary {
  margin-left: 4px;
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted);
}

.variable-help-content {
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.variable-help-group + .variable-help-group {
  margin-top: 12px;
}

.variable-help-group-title {
  margin-bottom: 4px;
  font-weight: 600;
  color: var(--text-primary);
}

.variable-help-list {
  overflow: hidden;
  background: var(--bg-card, #fff);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 4px;
}

.variable-help-row {
  display: grid;
  grid-template-columns: minmax(220px, 0.9fr) minmax(0, 1.1fr);
  gap: 16px;
  align-items: start;
  padding: 7px 10px;
  border-bottom: 1px solid var(--border-color, #e5e7eb);
}

.variable-help-row:last-child {
  border-bottom: none;
}

.variable-help-names {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  min-width: 0;
}

.variable-help-names code {
  padding: 1px 4px;
  font-family: "JetBrains Mono", Consolas, Menlo, monospace;
  font-size: 11px;
  color: var(--primary);
  overflow-wrap: anywhere;
  background: var(--primary-light);
  border-radius: 3px;
}

.variable-help-description {
  min-width: 0;
}

.variable-help-notes {
  display: grid;
  grid-template-columns: 1fr;
  gap: 8px;
  padding-top: 12px;
}

.variable-help-note p {
  margin: 2px 0 0;
}

.variable-help-note-title {
  font-weight: 600;
  color: var(--text-primary);
}

@media (max-width: 640px) {
  .variable-help-row,
  .variable-help-notes {
    grid-template-columns: 1fr;
    gap: 4px;
  }

  .variable-help-summary {
    display: none;
  }
}

.result-rows {
  display: flex;
  flex-direction: column;
}

.result-row {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 8px 0;
  border-bottom: 1px solid var(--border-color, #e5e7eb);
}

.result-row:last-child {
  border-bottom: none;
}

.result-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.result-name {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.result-sub {
  font-size: 12px;
  color: var(--text-secondary);
}

.result-msg {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
  word-break: break-all;
}

.result-msg.failed {
  color: var(--error-color, #d03050);
}
</style>
