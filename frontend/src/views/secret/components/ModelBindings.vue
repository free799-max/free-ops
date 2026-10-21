<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import { NButton, NTag, type DataTableColumns } from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { useConfirm } from "@/utils/confirm";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  getInstances,
  getModels,
  type AssetModel,
  type InstanceRow
} from "@/api/cmdb";
import {
  createBinding,
  deleteBinding,
  getBindings,
  getCredentialTemplates,
  getSecret,
  SECRET_TYPE_TAG_TYPE,
  updateBinding,
  type CredentialTemplate,
  type Secret,
  type SecretBinding,
  type SecretType,
  type SecretUsage
} from "@/api/secret";
import {
  buildCredentialSlots,
  detectResourceKind,
  type CredentialSlot
} from "../credentialMeta";
import SecretEditorModal from "./SecretEditorModal.vue";

defineOptions({ name: "SecretModelBindings" });

/** 密钥列表页的模型页签：展示该模型的 CMDB 实例及其凭证配置 */
const props = defineProps<{
  modelId: number;
  modelCode: string;
  modelName: string;
}>();

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm") : "-";
}

const confirm = useConfirm();

// ---------------- 模型信息与凭证槽位 ----------------

const models = ref<AssetModel[]>([]);

const modelInfo = computed(
  () => models.value.find(m => m.id === props.modelId) || null
);

const resourceKind = computed(() =>
  detectResourceKind(
    props.modelCode,
    (modelInfo.value?.fields || []).map(f => f.code)
  )
);

const slots = computed(() => buildCredentialSlots(resourceKind.value));

function slotLabel(usage: SecretUsage) {
  return slots.value.find(s => s.usage === usage)?.label || usage;
}

async function loadModels() {
  try {
    const r = await getModels();
    models.value = r.data || [];
  } catch {
    models.value = [];
  }
}

// ---------------- 实例列表与绑定 ----------------

const rows = ref<InstanceRow[]>([]);
const loading = ref(false);
const search = ref("");
/** 实例 id → 该实例的凭证绑定 */
const bindingsMap = ref<Record<number, SecretBinding[]>>({});
/** 模型关联的凭证模板：usage → 适配后的绑定结构 */
const defaults = ref<Partial<Record<SecretUsage, SecretBinding>>>({});
/** 凭证模板原始记录：usage → 模板，用于直接编辑模板 */
const templatesRaw = ref<Partial<Record<SecretUsage, CredentialTemplate>>>({});

/** 模板适配成绑定结构，复用表格/槽位的展示逻辑 */
function templateAsBinding(t: CredentialTemplate): SecretBinding {
  return {
    id: -t.id,
    scope: "default",
    secret: -t.id,
    secret_name: t.name,
    secret_type: t.secret_type,
    secret_username: t.username,
    secret_metadata: t.metadata,
    model: props.modelId,
    model_code: props.modelCode,
    model_name: props.modelName,
    instance: null,
    instance_display: null,
    usage: t.usage,
    usage_label: t.usage_label,
    remark: "",
    created_by: t.created_by,
    created_by_name: t.created_by_name || "",
    created_at: t.created_at,
    updated_at: t.updated_at
  };
}

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
  onUpdatePage(p: number) {
    pagination.page = p;
    load();
  },
  onUpdatePageSize(s: number) {
    pagination.pageSize = s;
    pagination.page = 1;
    load();
  }
});

async function load() {
  loading.value = true;
  try {
    const r = await getInstances(props.modelCode, {
      page: pagination.page,
      page_size: pagination.pageSize,
      search: search.value.trim() || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch {
    rows.value = [];
    pagination.itemCount = 0;
  } finally {
    loading.value = false;
  }
}

function doSearch() {
  pagination.page = 1;
  load();
}

async function loadBindings() {
  try {
    const r = await getBindings({
      model_id: props.modelId,
      scope: "instance",
      all: 1,
      page_size: 500
    });
    const map: Record<number, SecretBinding[]> = {};
    (r.data?.list || []).forEach(b => {
      if (b.instance == null) return;
      (map[b.instance] ||= []).push(b);
    });
    bindingsMap.value = map;
  } catch {
    bindingsMap.value = {};
  }
}

async function loadDefaults() {
  try {
    const r = await getCredentialTemplates({
      model_id: props.modelId,
      page_size: 200
    });
    const map: Partial<Record<SecretUsage, SecretBinding>> = {};
    const raw: Partial<Record<SecretUsage, CredentialTemplate>> = {};
    (r.data?.list || []).forEach(t => {
      map[t.usage] = templateAsBinding(t);
      raw[t.usage] = t;
    });
    defaults.value = map;
    templatesRaw.value = raw;
  } catch {
    defaults.value = {};
    templatesRaw.value = {};
  }
}

/** 主机登录方式：CMDB 未显式配置时，按是否已绑定密钥推断 */
function hostAuthType(row: InstanceRow): "password" | "key" {
  if (row.ssh_auth_type === "key" || row.ssh_auth_type === "password") {
    return row.ssh_auth_type;
  }
  const instanceKey = (bindingsMap.value[row.id] || []).some(
    b => b.usage === "ssh_key"
  );
  return instanceKey || defaults.value.ssh_key ? "key" : "password";
}

function authTypeText(row: InstanceRow) {
  return hostAuthType(row) === "key" ? "SSH 私钥" : "账号密码";
}

/**
 * 实例的已配置凭证：实例绑定在前，未覆盖的槽位展示凭证模板（灰色「继承」）。
 * 表格里把两种来源都展示出来，避免用户以为「未配置」。
 */
function rowBindings(row: InstanceRow) {
  const own = bindingsMap.value[row.id] || [];
  const inherited = slots.value
    .filter(
      slot =>
        !own.some(b => b.usage === slot.usage) && defaults.value[slot.usage]
    )
    .map(slot => ({ ...defaults.value[slot.usage]!, inherited: true }));
  return [...own.map(b => ({ ...b, inherited: false })), ...inherited] as Array<
    SecretBinding & { inherited: boolean }
  >;
}

const columns: DataTableColumns<InstanceRow> = [
  {
    title: "实例",
    key: "display_name",
    minWidth: 170,
    ellipsis: { tooltip: true },
    render: row => row.display_name || `#${row.id}`
  },
  {
    title: "登录方式",
    key: "auth_type",
    width: 96,
    render: row =>
      resourceKind.value === "host"
        ? h(
            NTag,
            {
              size: "small",
              type: hostAuthType(row) === "key" ? "warning" : "info",
              bordered: false
            },
            { default: () => authTypeText(row) }
          )
        : h("span", { class: "muted" }, "—")
  },
  {
    title: "已配置凭证",
    key: "bindings",
    minWidth: 280,
    render: row => {
      const list = rowBindings(row);
      if (!list.length) {
        return h("span", { class: "no-binding" }, "未配置");
      }
      return h(
        "div",
        { class: "binding-tags" },
        list.map(b =>
          h(
            NTag,
            {
              size: "small",
              type: b.inherited
                ? "default"
                : SECRET_TYPE_TAG_TYPE[b.secret_type] || "default",
              bordered: false
            },
            {
              default: () =>
                `${b.inherited ? "继承 " : ""}${slotLabel(b.usage)}：${
                  b.secret_name
                }`
            }
          )
        )
      );
    }
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 150,
    render: row => formatTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 116,
    align: "center",
    fixed: "right",
    render: row =>
      h(
        NButton,
        {
          size: "tiny",
          type: "primary",
          class: "config-btn",
          onClick: () => openConfig(row)
        },
        { default: () => "配置凭证" }
      )
  }
];

// ---------------- 配置凭证弹窗 ----------------

const configModal = ref(false);
const configTarget = ref<InstanceRow | null>(null);
const configBindings = ref<SecretBinding[]>([]);
const configLoading = ref(false);
const bindingUsage = ref<SecretUsage | null>(null);
const unbindingUsage = ref<SecretUsage | null>(null);

function instanceBindingOf(usage: SecretUsage) {
  return configBindings.value.find(b => b.usage === usage) || null;
}

function defaultBindingOf(usage: SecretUsage) {
  return defaults.value[usage] || null;
}

function effectiveBindingOf(usage: SecretUsage) {
  return instanceBindingOf(usage) || defaultBindingOf(usage);
}

async function loadConfigBindings() {
  if (!configTarget.value) return;
  configLoading.value = true;
  try {
    const r = await getBindings({
      model_id: props.modelId,
      instance_id: configTarget.value.id,
      scope: "instance",
      all: 1,
      page_size: 50
    });
    configBindings.value = r.data?.list || [];
    await loadDefaults();
  } catch {
    configBindings.value = [];
  } finally {
    configLoading.value = false;
  }
}

async function openConfig(row: InstanceRow) {
  configTarget.value = row;
  configBindings.value = [];
  bindingUsage.value = null;
  unbindingUsage.value = null;
  editor.show = false;
  configModal.value = true;
  await loadConfigBindings();
}

function closeConfig() {
  configModal.value = false;
  editor.show = false;
}

const configuredCount = computed(
  () => slots.value.filter(slot => !!effectiveBindingOf(slot.usage)).length
);

function isSlotActive(slot: CredentialSlot) {
  if (slot.authGroup === "host" && configTarget.value) {
    const auth = hostAuthType(configTarget.value);
    return slot.usage === (auth === "key" ? "ssh_key" : "password");
  }
  if (slot.authGroup === "k8s") {
    const hasKubeconfig = !!effectiveBindingOf("kubeconfig");
    if (slot.usage === "kubeconfig") return hasKubeconfig;
    return !hasKubeconfig && !!effectiveBindingOf("api_token");
  }
  return false;
}

/** 槽位存在绑定但当前不会生效时的解释文案 */
function inactiveReason(slot: CredentialSlot) {
  if (!effectiveBindingOf(slot.usage)) return "";
  if (!configTarget.value) return "";
  if (slot.authGroup === "host") {
    if (isSlotActive(slot)) return "";
    return `CMDB 登录方式为「${authTypeText(
      configTarget.value
    )}」，此凭证不会生效。如需切换，请先修改实例的 ssh_auth_type。`;
  }
  if (slot.authGroup === "k8s" && slot.usage === "api_token") {
    if (effectiveBindingOf("kubeconfig")) {
      return "已配置 Kubeconfig，令牌会作为备选保留，不会优先使用。";
    }
  }
  return "";
}

function slotBadge(slot: CredentialSlot) {
  if (!configTarget.value) return null;
  // 没配凭证就谈不上生效
  if (!effectiveBindingOf(slot.usage)) return null;
  if (slot.authGroup === "host") {
    return isSlotActive(slot)
      ? { label: "生效中", type: "success" as const }
      : null;
  }
  if (slot.authGroup === "k8s") {
    return isSlotActive(slot)
      ? {
          label: slot.usage === "kubeconfig" ? "优先使用" : "生效中",
          type: "success" as const
        }
      : null;
  }
  return null;
}

async function bindSecret(usage: SecretUsage, secretId: number) {
  if (!configTarget.value) return false;
  bindingUsage.value = usage;
  try {
    const existing = instanceBindingOf(usage);
    if (existing) {
      await updateBinding(existing.id, { secret_id: secretId });
      message("已换绑", { type: "success" });
    } else {
      await createBinding({
        secret_id: secretId,
        model_id: props.modelId,
        usage,
        instance_id: configTarget.value.id
      });
      message("已绑定", { type: "success" });
    }
    await loadConfigBindings();
    await loadBindings();
    return true;
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
    return false;
  } finally {
    bindingUsage.value = null;
  }
}

function askUnbind(slot: CredentialSlot) {
  const restore = !!defaultBindingOf(slot.usage);
  confirm({
    title: restore ? "恢复模板" : "解绑凭证",
    content: restore
      ? "解除实例绑定后将改用凭证模板，确认继续？"
      : "确认解绑该凭证？",
    positiveText: restore ? "恢复" : "解绑",
    danger: !restore,
    onConfirm: () => unbindUsage(slot.usage)
  });
}

async function unbindUsage(usage: SecretUsage) {
  const existing = instanceBindingOf(usage);
  if (!existing) return;
  unbindingUsage.value = usage;
  try {
    await deleteBinding(existing.id);
    message(defaultBindingOf(usage) ? "已恢复为凭证模板" : "已解绑", {
      type: "success"
    });
    await loadConfigBindings();
    await loadBindings();
  } catch (e: any) {
    message(e?.message || "解绑失败", { type: "error" });
  } finally {
    unbindingUsage.value = null;
  }
}

// ---------------- 更新 / 新建弹窗 ----------------

const editor = reactive({
  show: false,
  mode: "secret" as "secret" | "template",
  editing: null as Secret | CredentialTemplate | null,
  presetType: null as SecretType | null,
  presetUsage: null as SecretUsage | null,
  presetName: ""
});

function resetEditor() {
  editor.mode = "secret";
  editor.editing = null;
  editor.presetType = null;
  editor.presetUsage = null;
  editor.presetName = "";
}

function openEditorForSlot(slot: CredentialSlot) {
  resetEditor();
  editor.presetType = slot.primaryType;
  editor.presetUsage = slot.usage;
  editor.presetName = configTarget.value
    ? `${configTarget.value.display_name} ${slot.label}`
    : "";
  editor.show = true;
}

/** 已配置则打开编辑弹窗更新凭证本身，未配置则新建 */
async function pickOrCreate(slot: CredentialSlot) {
  const inst = instanceBindingOf(slot.usage);
  if (inst) {
    bindingUsage.value = slot.usage;
    try {
      const r = await getSecret(inst.secret);
      resetEditor();
      editor.editing = r.data;
      editor.show = true;
    } catch (e: any) {
      message(e?.message || "获取凭证详情失败", { type: "error" });
    } finally {
      bindingUsage.value = null;
    }
    return;
  }
  const tpl = templatesRaw.value[slot.usage];
  if (tpl) {
    resetEditor();
    editor.mode = "template";
    editor.editing = tpl;
    editor.show = true;
    return;
  }
  openEditorForSlot(slot);
}

async function onSecretSaved(secret: { id: number }) {
  const usage = editor.presetUsage;
  const wasEditing = !!editor.editing;
  editor.show = false;
  if (wasEditing) {
    // 编辑场景凭证/模板本身已更新，刷新列表即可
    await loadConfigBindings();
    await loadBindings();
    return;
  }
  if (usage) {
    await bindSecret(usage, secret.id);
  }
}

onMounted(async () => {
  await loadModels();
  load();
  loadBindings();
  loadDefaults();
});
</script>

<template>
  <div class="model-bindings">
    <div class="toolbar">
      <n-input
        v-model:value="search"
        clearable
        size="small"
        placeholder="搜索实例"
        class="f-search"
        @keyup.enter="doSearch"
        @clear="doSearch"
      />
      <n-button size="small" @click="doSearch">查询</n-button>
    </div>

    <n-data-table
      remote
      size="small"
      class="instances-table"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      :scroll-x="860"
      striped
      flex-height
    />

    <!-- 配置凭证 -->
    <n-modal
      v-model:show="configModal"
      preset="card"
      :bordered="false"
      :title="`配置凭证：${configTarget?.display_name || ''}`"
      class="config-modal"
      :style="{ width: 'min(600px, calc(100vw - 32px))' }"
      @update:show="value => !value && closeConfig()"
    >
      <n-spin :show="configLoading">
        <div v-if="configTarget" class="config-body">
          <div class="config-summary">
            <span>{{ props.modelName }}</span>
            <span class="summary-dot">·</span>
            <span>已配置 {{ configuredCount }}/{{ slots.length }}</span>
          </div>

          <div class="slot-list">
            <div v-for="slot in slots" :key="slot.usage" class="slot-row">
              <span
                class="slot-icon"
                :style="{ color: slot.color, background: `${slot.color}14` }"
              >
                <IconifyIconOnline :icon="slot.icon" width="18" />
              </span>

              <div class="slot-main">
                <div class="slot-line">
                  <span class="slot-label">{{ slot.label }}</span>
                  <n-tag
                    v-if="slotBadge(slot)"
                    size="tiny"
                    :bordered="false"
                    :type="slotBadge(slot)!.type"
                  >
                    {{ slotBadge(slot)!.label }}
                  </n-tag>
                  <n-tooltip v-if="inactiveReason(slot)" trigger="hover">
                    <template #trigger>
                      <span class="slot-inactive">当前不生效</span>
                    </template>
                    {{ inactiveReason(slot) }}
                  </n-tooltip>
                </div>

                <div class="slot-sub">
                  <template v-if="effectiveBindingOf(slot.usage)">
                    <span class="slot-secret">
                      {{ effectiveBindingOf(slot.usage)!.secret_name }}
                    </span>
                    <span
                      v-if="effectiveBindingOf(slot.usage)!.secret_username"
                      class="slot-meta"
                    >
                      账号
                      {{ effectiveBindingOf(slot.usage)!.secret_username }}
                    </span>
                    <span class="slot-meta">
                      {{
                        instanceBindingOf(slot.usage)
                          ? "实例绑定"
                          : "来自凭证模板"
                      }}
                    </span>
                  </template>
                  <span v-else class="slot-none">未配置</span>
                </div>
              </div>

              <div class="slot-actions">
                <n-tooltip trigger="hover" :delay="300">
                  <template #trigger>
                    <n-button
                      size="small"
                      type="primary"
                      circle
                      secondary
                      :loading="bindingUsage === slot.usage"
                      @click="pickOrCreate(slot)"
                    >
                      <template #icon>
                        <IconifyIconOnline
                          :icon="
                            effectiveBindingOf(slot.usage)
                              ? 'ri:edit-line'
                              : 'ri:add-line'
                          "
                          width="16"
                        />
                      </template>
                    </n-button>
                  </template>
                  {{ effectiveBindingOf(slot.usage) ? "更新凭证" : "创建凭证" }}
                </n-tooltip>

                <n-tooltip
                  v-if="instanceBindingOf(slot.usage)"
                  trigger="hover"
                  :delay="300"
                >
                  <template #trigger>
                    <n-button
                      size="small"
                      type="error"
                      circle
                      secondary
                      :loading="unbindingUsage === slot.usage"
                      @click="askUnbind(slot)"
                    >
                      <template #icon>
                        <IconifyIconOnline
                          :icon="
                            defaultBindingOf(slot.usage)
                              ? 'ri:arrow-go-back-line'
                              : 'ri:link-unlink'
                          "
                          width="16"
                        />
                      </template>
                    </n-button>
                  </template>
                  {{ defaultBindingOf(slot.usage) ? "恢复模板" : "解绑" }}
                </n-tooltip>
              </div>
            </div>
          </div>
        </div>
      </n-spin>

      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" type="primary" @click="closeConfig">
            完成
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 新建 / 更新凭证 -->
    <SecretEditorModal
      v-model:show="editor.show"
      :mode="editor.mode"
      :editing="editor.editing"
      :rotate-secret="true"
      :preset-type="editor.presetType"
      :preset-usage="editor.presetUsage"
      :preset-name="editor.presetName"
      @saved="onSecretSaved"
    />
  </div>
</template>

<style scoped>
.model-bindings {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.model-bindings :deep(.n-data-table) {
  font-size: 12px;
}

.toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
  padding-bottom: 12px;
}

.f-search {
  width: 200px;
}

.instances-table {
  flex: 1;
  min-height: 0;
  font-size: 12px;
}

.instances-table :deep(.config-btn) {
  font-size: 12px;
}

.no-binding {
  color: #a8abb2;
}

.muted {
  color: #a8abb2;
}

.binding-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

/* ---------------- 配置弹窗 ---------------- */

.config-modal :deep(.n-card-header) {
  padding: 16px 20px 2px;
}

.config-modal :deep(.n-card-header__main) {
  font-size: 15px;
  font-weight: 600;
  line-height: 22px;
  color: #1f2937;
}

.config-modal :deep(.n-card__content) {
  max-height: 66vh;
  padding: 4px 20px 14px;
  overflow-y: auto;
}

.config-modal :deep(.n-card__footer) {
  padding: 0 20px 16px;
}

.config-body {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.config-summary {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 0 2px 10px;
  font-size: 12px;
  color: #909399;
}

.summary-dot {
  color: #c0c4cc;
}

.slot-list {
  overflow: hidden;
  border: 1px solid #f0f1f5;
  border-radius: 8px;
}

.slot-row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 12px 14px;
}

.slot-row + .slot-row {
  border-top: 1px solid #f4f5f9;
}

.slot-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 8px;
}

.slot-main {
  flex: 1;
  min-width: 0;
}

.slot-line {
  display: flex;
  gap: 8px;
  align-items: center;
}

.slot-label {
  font-size: 13px;
  font-weight: 500;
  color: #111827;
}

.slot-inactive {
  font-size: 12px;
  color: #b45309;
  cursor: help;
}

.slot-sub {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 8px;
  align-items: center;
  margin-top: 3px;
  font-size: 12px;
  color: #909399;
}

.slot-secret {
  overflow: hidden;
  text-overflow: ellipsis;
  color: #303133;
  white-space: nowrap;
}

.slot-meta {
  flex-shrink: 0;
}

.slot-none {
  color: #c0c4cc;
}

.slot-actions {
  display: flex;
  flex-shrink: 0;
  gap: 6px;
  align-items: center;
}

.dialog-footer {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: flex-end;
}
</style>
