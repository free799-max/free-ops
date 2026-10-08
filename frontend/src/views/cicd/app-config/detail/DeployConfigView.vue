<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import ShellEditor from "@/components/ShellEditor/index.vue";
import EnvVarPanel from "./EnvVarPanel.vue";
import {
  manageConfigExample,
  manageConfigLangLabel,
  manageConfigPlaceholder
} from "../../manageConfigExamples";
import {
  getAppServers,
  getResourceOptions,
  updateDeployConfig,
  type AppConfig,
  type AppDeployConfig,
  type AppEnvVar,
  type AppServerGroup
} from "@/api/cicd";

defineOptions({ name: "DeployConfigView" });

const props = defineProps<{
  appConfig: AppConfig;
  deployConfig: AppDeployConfig;
  envVars: AppEnvVar[];
}>();

const emit = defineEmits<{
  refresh: [];
}>();

const isKube = computed(() => props.appConfig.release_type === "kube");

const HelpIcon = useRenderIcon("ri:question-line");
const EditIcon = useRenderIcon("ri:edit-line");
const FileIcon = useRenderIcon("ri:file-text-line");

const tipOverrides = { padding: "4px 8px" };

// CMDB 资源标识值 → 中文名（镜像仓库 / 容器集群）
const resourceLabels = ref<Record<string, string>>({});

function resourceLabel(value: string) {
  return resourceLabels.value[value] || value || "-";
}

onMounted(async () => {
  if (isKube.value) {
    const map: Record<string, string> = {};
    await Promise.all(
      ["image_registry", "k8s_cluster"].map(async key => {
        try {
          const r = await getResourceOptions(key);
          for (const o of r.data || []) {
            map[o.value] = o.label && o.label !== o.value ? o.label : o.value;
          }
        } catch {
          // 映射未配置时按原值显示
        }
      })
    );
    resourceLabels.value = map;
    return;
  }
  // server 型：加载按 CMDB 系统关联推导的主机分组
  serversLoading.value = true;
  try {
    const r = await getAppServers(props.appConfig.id);
    serverGroups.value = r.data || [];
  } catch {
    serverGroups.value = [];
  } finally {
    serversLoading.value = false;
  }
});

const container = computed<any>(() => props.deployConfig.container || {});

// ---------------- 部署主机（server 型，按 CMDB 关联自动推导） ----------------

const serverGroups = ref<AppServerGroup[]>([]);
const serversLoading = ref(false);

function groupColumns(group: AppServerGroup) {
  return group.columns.map(c => ({
    title: c.name,
    key: c.code,
    ellipsis: { tooltip: true }
  }));
}

function groupRows(group: AppServerGroup) {
  return group.rows.map(r => ({ _id: r.id, ...r.values }));
}

// ---------------- 构建命令：折叠展示 + 直接编辑 ----------------

/** 展示超过该行数时默认折叠 */
const BUILD_CMD_PREVIEW_LINES = 6;

const buildCmdExpanded = ref(false);

const buildCmdLines = computed(
  () => (props.deployConfig.build_command || "").split("\n").length
);
const buildCmdCollapsible = computed(
  () => buildCmdLines.value > BUILD_CMD_PREVIEW_LINES
);
const buildCmdClamped = computed(
  () => buildCmdCollapsible.value && !buildCmdExpanded.value
);

const buildCmdShow = ref(false);
const buildCmdValue = ref("");
const buildCmdSaving = ref(false);

function openBuildCmdEditor() {
  buildCmdValue.value = props.deployConfig.build_command || "";
  buildCmdShow.value = true;
}

async function saveBuildCmd() {
  buildCmdSaving.value = true;
  try {
    await updateDeployConfig(props.deployConfig.id, {
      build_command: buildCmdValue.value
    });
    message("已保存", { type: "success" });
    buildCmdShow.value = false;
    emit("refresh");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    buildCmdSaving.value = false;
  }
}

const volumesText = computed(() => {
  const list = container.value.volumes || [];
  if (!list.length) return "-";
  return list
    .map(
      (v: any) =>
        `${v.mountPath}（${v.storage || "大小未指定"}${v.shared ? "，共享" : ""}）`
    )
    .join("；");
});

interface IngressViewRow {
  host: string;
  path: string;
  service: string;
  port: string | number;
}

const ingressRows = computed<IngressViewRow[]>(() => {
  const rows: IngressViewRow[] = [];
  for (const r of props.deployConfig.ingress?.spec?.rules || []) {
    for (const p of r?.http?.paths || []) {
      const svc = p?.backend?.service;
      rows.push({
        host: r.host || "-",
        path: p.path || "/",
        service: svc?.name || "-",
        port: svc?.port?.number ?? p?.backend?.servicePort ?? "-"
      });
    }
  }
  return rows;
});

function joinList(list: any[]) {
  return list?.length ? list.join(" ") : "-";
}

// ---------------- 长文本字段编辑 ----------------

interface LongField {
  key: string;
  label: string;
  kind: "text" | "json";
}

const manageConfigField = computed<LongField>(() => ({
  key: "manage_config",
  label: `配置文件（${props.deployConfig.manage_type || "systemd"}）`,
  kind: "text"
}));

const dockerfileField: LongField = {
  key: "dockerfile",
  label: "Dockerfile",
  kind: "text"
};

const longFields = computed<LongField[]>(() => {
  if (isKube.value) {
    return [
      { key: "deployment", label: "Deployment", kind: "json" },
      { key: "service_yaml", label: "Service", kind: "json" },
      { key: "ingress", label: "Ingress", kind: "json" }
    ];
  }
  return [];
});

const editorShow = ref(false);
const editorField = ref<LongField | null>(null);
const editorValue = ref("");
const editorSaving = ref(false);

function hasLongValue(field: LongField) {
  const raw = (props.deployConfig as any)[field.key];
  if (field.kind === "json") return !!raw && Object.keys(raw).length > 0;
  return !!raw;
}

function openEditor(field: LongField) {
  const raw = (props.deployConfig as any)[field.key];
  editorValue.value =
    field.kind === "json"
      ? raw && Object.keys(raw).length
        ? JSON.stringify(raw, null, 2)
        : ""
      : raw || "";
  editorField.value = field;
  editorShow.value = true;
}

async function saveEditor() {
  const field = editorField.value;
  if (!field) return;
  let value: any = editorValue.value;
  if (field.kind === "json") {
    const t = editorValue.value.trim();
    if (!t) {
      value = null;
    } else {
      try {
        value = JSON.parse(t);
      } catch {
        message(`${field.label} 不是合法的 JSON`, { type: "error" });
        return;
      }
    }
  }
  editorSaving.value = true;
  try {
    await updateDeployConfig(props.deployConfig.id, { [field.key]: value });
    message("已保存", { type: "success" });
    editorShow.value = false;
    emit("refresh");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    editorSaving.value = false;
  }
}
</script>

<template>
  <div class="deploy-config-view">
    <n-descriptions bordered size="small" label-placement="left" :column="2">
      <template v-if="isKube">
        <n-descriptions-item label="镜像仓库">
          {{ resourceLabel(deployConfig.image_registry) }}
        </n-descriptions-item>
        <n-descriptions-item label="容器集群">
          {{ resourceLabel(deployConfig.kube_cluster) }}
        </n-descriptions-item>
        <n-descriptions-item v-if="deployConfig.base_image" label="基础镜像">
          {{ deployConfig.base_image }}
        </n-descriptions-item>
        <n-descriptions-item label="Dockerfile">
          <span class="cfg-value">
            <n-tooltip :theme-overrides="tipOverrides">
              <template #trigger>
                <n-button
                  text
                  size="tiny"
                  type="primary"
                  @click="openEditor(dockerfileField)"
                >
                  <n-icon :component="FileIcon" size="16" />
                </n-button>
              </template>
              <span class="tip-text">查看 / 编辑</span>
            </n-tooltip>
            <span v-if="hasLongValue(dockerfileField)">已配置</span>
            <span v-else class="build-cmd-empty">未配置</span>
          </span>
        </n-descriptions-item>
        <n-descriptions-item
          v-if="container.command?.length"
          label="启动命令"
          :span="2"
        >
          {{ joinList(container.command) }}
        </n-descriptions-item>
        <n-descriptions-item
          v-if="container.args?.length"
          label="启动参数"
          :span="2"
        >
          {{ joinList(container.args) }}
        </n-descriptions-item>
        <n-descriptions-item v-if="container.volumes?.length" label="数据卷">
          {{ volumesText }}
        </n-descriptions-item>
        <n-descriptions-item
          v-if="ingressRows.length"
          label="Ingress 规则"
          :span="2"
        >
          <div class="ingress-table">
            <div class="ingress-row ingress-head">
              <span>域名</span>
              <span>路径</span>
              <span>转发到</span>
            </div>
            <div v-for="(r, i) in ingressRows" :key="i" class="ingress-row">
              <span class="ingress-host">{{ r.host }}</span>
              <span>{{ r.path }}</span>
              <span class="ingress-target">{{ r.service }}:{{ r.port }}</span>
            </div>
          </div>
        </n-descriptions-item>
      </template>
      <template v-else>
        <n-descriptions-item label="部署包路径">
          {{ deployConfig.packet_path || "-" }}
        </n-descriptions-item>
        <n-descriptions-item label="程序路径">
          {{ deployConfig.release_path || "-" }}
        </n-descriptions-item>
        <n-descriptions-item label="构建命令" :span="2">
          <div class="build-cmd">
            <pre
              v-if="deployConfig.build_command"
              class="mono-pre"
              :class="{ clamped: buildCmdClamped }"
              >{{ deployConfig.build_command }}</pre
            >
            <span v-else class="build-cmd-empty">未配置</span>
            <div class="build-cmd-actions">
              <n-button
                v-if="buildCmdCollapsible"
                text
                size="tiny"
                @click="buildCmdExpanded = !buildCmdExpanded"
              >
                {{
                  buildCmdExpanded ? "收起" : `展开（共 ${buildCmdLines} 行）`
                }}
              </n-button>
              <n-tooltip :theme-overrides="tipOverrides">
                <template #trigger>
                  <n-button
                    text
                    size="tiny"
                    type="primary"
                    @click="openBuildCmdEditor"
                  >
                    <n-icon :component="EditIcon" size="16" />
                  </n-button>
                </template>
                <span class="tip-text">编辑构建命令</span>
              </n-tooltip>
            </div>
          </div>
        </n-descriptions-item>
        <n-descriptions-item label="管理方式">
          {{ deployConfig.manage_type || "systemd" }}
        </n-descriptions-item>
        <n-descriptions-item label="重启命令">
          {{ deployConfig.restart_command || "-" }}
        </n-descriptions-item>
        <n-descriptions-item :label="manageConfigField.label" :span="2">
          <span class="cfg-value">
            <n-tooltip :theme-overrides="tipOverrides">
              <template #trigger>
                <n-button
                  text
                  size="tiny"
                  type="primary"
                  @click="openEditor(manageConfigField)"
                >
                  <n-icon :component="FileIcon" size="18" />
                </n-button>
              </template>
              <span class="tip-text">查看 / 编辑</span>
            </n-tooltip>
            <span v-if="hasLongValue(manageConfigField)">已配置</span>
            <span v-else class="build-cmd-empty">未配置</span>
          </span>
        </n-descriptions-item>
      </template>
      <n-descriptions-item
        v-if="isKube && deployConfig.build_command"
        label="构建命令"
        :span="2"
      >
        <div class="build-cmd">
          <pre class="mono-pre" :class="{ clamped: buildCmdClamped }">{{
            deployConfig.build_command
          }}</pre>
          <div class="build-cmd-actions">
            <n-button
              v-if="buildCmdCollapsible"
              text
              size="tiny"
              @click="buildCmdExpanded = !buildCmdExpanded"
            >
              {{ buildCmdExpanded ? "收起" : `展开（共 ${buildCmdLines} 行）` }}
            </n-button>
            <n-tooltip :theme-overrides="tipOverrides">
              <template #trigger>
                <n-button
                  text
                  size="tiny"
                  type="primary"
                  @click="openBuildCmdEditor"
                >
                  <n-icon :component="EditIcon" size="16" />
                </n-button>
              </template>
              <span class="tip-text">编辑构建命令</span>
            </n-tooltip>
          </div>
        </div>
      </n-descriptions-item>
    </n-descriptions>

    <n-descriptions
      v-if="isKube && longFields.length"
      bordered
      size="small"
      label-placement="left"
      :column="longFields.length"
      style="margin-top: -1px"
    >
      <n-descriptions-item
        v-for="f in longFields"
        :key="f.key"
        :label="f.label"
      >
        <n-tooltip :theme-overrides="tipOverrides">
          <template #trigger>
            <n-button text size="tiny" type="primary" @click="openEditor(f)">
              <n-icon :component="FileIcon" size="16" />
            </n-button>
          </template>
          <span class="tip-text">查看 / 编辑</span>
        </n-tooltip>
      </n-descriptions-item>
    </n-descriptions>

    <EnvVarPanel
      :app-id="appConfig.id"
      :origin="deployConfig.origin"
      :env="deployConfig.env"
      :env-vars="envVars"
      @refresh="emit('refresh')"
    />

    <div v-if="!isKube" class="server-tables">
      <div class="server-tables-head">
        <span class="server-tables-title">部署主机</span>
        <span class="server-tables-hint">
          按 CMDB 关联自动获取
          <n-tooltip>
            <template #trigger>
              <n-icon :component="HelpIcon" class="hint-icon" />
            </template>
            取自 CMDB 中系统「{{ appConfig.system }}」与虚拟机 / 物理机 /
            云主机的关联关系，调整请前往 CMDB 维护关联
          </n-tooltip>
        </span>
      </div>
      <n-spin :show="serversLoading">
        <template v-if="serverGroups.length">
          <div
            v-for="group in serverGroups"
            :key="group.resource"
            class="server-group"
          >
            <div class="server-group-title">
              {{ group.resource_label }}（{{ group.rows.length }}）
            </div>
            <n-data-table
              size="small"
              :columns="groupColumns(group)"
              :data="groupRows(group)"
              :row-key="(row: any) => row._id"
              :bordered="true"
              :single-line="false"
            />
          </div>
        </template>
        <n-empty v-else description="暂无关联主机" class="server-empty" />
      </n-spin>
    </div>

    <n-modal
      v-model:show="buildCmdShow"
      preset="card"
      title="构建命令"
      :bordered="false"
      style="width: 860px; max-width: 92vw"
    >
      <ShellEditor v-model="buildCmdValue" height="380px" />
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="buildCmdShow = false">取消</n-button>
          <n-button
            size="small"
            type="primary"
            :loading="buildCmdSaving"
            @click="saveBuildCmd"
          >
            保存
          </n-button>
        </div>
      </template>
    </n-modal>

    <n-modal
      v-model:show="editorShow"
      preset="card"
      :title="editorField?.label"
      :bordered="false"
      style="width: 860px; max-width: 92vw"
    >
      <ShellEditor
        v-if="editorField?.key === 'manage_config'"
        v-model="editorValue"
        lang="ini"
        :label="manageConfigLangLabel(deployConfig.manage_type || 'systemd')"
        :placeholder="
          manageConfigPlaceholder(deployConfig.manage_type || 'systemd')
        "
        :example="manageConfigExample(deployConfig.manage_type || 'systemd')"
        height="380px"
      />
      <ShellEditor
        v-else-if="editorField?.kind === 'text'"
        v-model="editorValue"
        label="DOCKERFILE"
        placeholder="Dockerfile 内容，如 FROM / COPY / RUN ..."
        height="380px"
      />
      <ShellEditor
        v-else
        v-model="editorValue"
        lang="json"
        :label="editorField?.label"
        placeholder="JSON 格式，留空则不配置"
        height="380px"
      />
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="editorShow = false">取消</n-button>
          <n-button
            size="small"
            type="primary"
            :loading="editorSaving"
            @click="saveEditor"
          >
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.mono-pre {
  margin: 0;
  font-family: monospace;
  font-size: 12px;
  line-height: 1.6;
  word-break: break-all;
  white-space: pre-wrap;
}

.mono-pre.clamped {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 6;
}

.build-cmd {
  display: flex;
  gap: 8px;
  align-items: center;
}

.build-cmd .mono-pre {
  flex: 1;
  min-width: 0;
}

.build-cmd-empty {
  flex: 1;
  color: var(--n-text-color-disabled, #999);
}

.build-cmd-actions {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
}

.build-cmd-actions :deep(.n-button) {
  display: inline-flex;
  align-items: center;
}

.build-cmd-actions :deep(.n-icon) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  vertical-align: middle;
}

.tip-text {
  display: block;
  font-size: 12px;
  line-height: 16px;
}

.cfg-value {
  display: inline-flex;
  gap: 8px;
  align-items: center;
}

.cfg-value :deep(.n-button) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: auto;
  padding: 0;
}

.cfg-value :deep(.n-icon) {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  vertical-align: middle;
}

.server-tables {
  margin-top: 20px;
}

.server-tables-head {
  display: flex;
  align-items: center;
  margin-bottom: 12px;
}

.server-tables-title {
  position: relative;
  padding-left: 10px;
  font-size: 15px;
  font-weight: 600;
}

.server-tables-title::before {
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

.server-tables-hint {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  margin-left: 12px;
  font-size: 12px;
  color: var(--n-text-color-disabled, #999);
}

.hint-icon {
  font-size: 14px;
  cursor: help;
}

.server-group + .server-group {
  margin-top: 12px;
}

.server-group-title {
  margin-bottom: 6px;
  font-size: 13px;
  font-weight: 500;
}

.server-empty {
  padding: 24px 0;
}

.ingress-table {
  width: 100%;
  overflow: hidden;
  font-size: 13px;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.ingress-row {
  display: grid;
  grid-template-columns: 1.2fr 1fr 1fr;
  gap: 12px;
  align-items: center;
  padding: 6px 12px;
}

.ingress-row + .ingress-row {
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.ingress-head {
  font-size: 12px;
  color: var(--n-text-color-disabled, #999);
  background: rgba(250, 250, 252, 0.8);
}

.ingress-host {
  font-weight: 500;
  color: #2563eb;
}

.ingress-target {
  font-family: monospace;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>
