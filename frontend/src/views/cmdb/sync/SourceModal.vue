<script setup lang="ts">
import { computed, ref } from "vue";
import Add from "~icons/ri/add-line";
import Lock from "~icons/ri/lock-line";
import { syncApi, type Catalog, type Source } from "@/api/cmdbSync";
import { message } from "@/utils/message";
import SecretEditorModal from "@/views/secret/components/SecretEditorModal.vue";
import SyncSettings from "./SyncSettings.vue";
import RegionPicker from "./RegionPicker.vue";
import { categoryOf } from "./filters";
import { platforms } from "./platforms";

const props = defineProps<{
  catalog: Catalog;
  defaultProvider?: string | null;
}>();
const emit = defineEmits<{ saved: []; "refresh-catalog": [] }>();
const show = ref(false);
const saving = ref(false);
const tab = ref<"connection" | "sync">("connection");
const scheduled = ref(true);
const openSeq = ref(0);
const syncSettingsRef = ref<InstanceType<typeof SyncSettings> | null>(null);
const secretEditorShow = ref(false);
function emptySource(provider: string): Source {
  return {
    id: 0,
    name: "",
    provider,
    account: "",
    region: "",
    endpoint: "",
    secret: null,
    networks: [],
    excluded: [],
    enabled: true,
    kinds: [
      categoryOf(provider) === "physical" ? "physical_machine" : "cloud_vm"
    ],
    cron: provider === "inventory" ? "" : "0 3 * * *",
    auto_update: provider !== "inventory" && provider !== "netbox"
  };
}
const src = ref(emptySource("aliyun"));
const providers = computed(() =>
  Object.entries(props.catalog.providers).map(([value, label]) => ({
    value,
    label
  }))
);
const platform = computed(() => platforms[src.value.provider]);
const physical = computed(() => categoryOf(src.value.provider) === "physical");
const netbox = computed(() => src.value.provider === "netbox");
const needsEndpoint = computed(
  () => netbox.value || src.value.provider === "openstack"
);
const credentials = computed(() =>
  props.catalog.secrets
    .filter(s => s.secret_type === (netbox.value ? "api_token" : "access_key"))
    .map(s => ({ value: s.id, label: s.name }))
);
const accountLabels: Record<string, string> = {
  huawei: "IAM 项目 ID",
  openstack: "项目 ID",
  inventory: "机房标识",
  netbox: "站点标识（slug）",
  tencent: "主账号 UIN"
};
const accountLabel = computed(
  () => accountLabels[src.value.provider] || "云账号 ID"
);
const credentialHint = computed(() =>
  netbox.value
    ? "使用只读 API 令牌，支持自定义 HTTPS 服务地址。"
    : src.value.provider === "openstack"
      ? "使用应用凭证 ID 和密钥，支持自定义 HTTPS 服务地址。"
      : "建议使用仅有资源读取权限的云访问密钥。"
);
function parseRegions(value: string) {
  return value
    .split(",")
    .map(r => r.trim())
    .filter(Boolean);
}
const syncError = computed(() => {
  if (!src.value.kinds.length) return "请至少选择一种同步资源";
  if (
    scheduled.value &&
    (src.value.cron || "").trim().split(/\s+/).length !== 5
  )
    return "请输入五段 Cron 表达式";
  return "";
});
const validation = computed(() => {
  const s = src.value;
  if (!s.name.trim()) return "请输入数据源名称";
  if (!s.account.trim()) return "请填写" + accountLabel.value;
  if (!/^[\w-]{1,100}$/.test(s.account.trim()))
    return accountLabel.value + " 仅支持字母、数字、下划线和短横线";
  if (needsEndpoint.value && !s.endpoint.trim()) return "请输入服务地址";
  if (s.enabled && s.provider !== "inventory" && !s.secret)
    return "请选择访问凭证";
  if (physical.value && !s.networks.length) return "请添加授权管理网段";
  const regions = parseRegions(s.region);
  const regionLabel = physical.value ? "网络域" : "地域 ID";
  if (!regions.length) return physical.value ? "请输入网络域" : "请选择地域 ID";
  if (regions.some(r => !/^[\w-]{1,64}$/.test(r)))
    return (
      regionLabel + " 仅支持字母、数字、下划线和短横线，多个用英文逗号分隔"
    );
  if (new Set(regions).size !== regions.length) return regionLabel + " 重复";
  return syncError.value;
});
const submitted = ref(false);
function open(item?: Source, pane: "connection" | "sync" = "connection") {
  tab.value = pane;
  submitted.value = false;
  openSeq.value += 1;
  src.value = item
    ? {
        ...item,
        kinds: [...item.kinds],
        networks: [...item.networks],
        excluded: [...item.excluded]
      }
    : emptySource(props.defaultProvider || "aliyun");
  scheduled.value = !!src.value.cron;
  show.value = true;
}
defineExpose({ open });

function changeProvider(provider: string) {
  const { name, enabled } = src.value;
  src.value = { ...emptySource(provider), name, enabled };
  scheduled.value = !!src.value.cron;
  submitted.value = false;
}
function onSecretSaved(record: { id: number }) {
  secretEditorShow.value = false;
  src.value.secret = record.id;
  emit("refresh-catalog");
  message("凭证已创建并选中", { type: "success" });
}
async function save() {
  submitted.value = true;
  if (validation.value) {
    tab.value = validation.value === syncError.value ? "sync" : "connection";
    return;
  }
  saving.value = true;
  try {
    const s = src.value;
    const payload: Source = {
      ...s,
      name: s.name.trim(),
      account: s.account.trim(),
      region: parseRegions(s.region).join(","),
      endpoint: needsEndpoint.value ? s.endpoint.trim() : "",
      secret: s.provider === "inventory" ? null : s.secret,
      networks: physical.value ? s.networks : [],
      excluded: physical.value ? s.excluded : []
    };
    if (s.provider === "inventory" || s.provider === "netbox") {
      delete payload.auto_update;
    } else {
      payload.auto_update = scheduled.value ? !!s.auto_update : false;
    }
    if (s.id) {
      delete payload.cron;
      try {
        if (!s.task_template) throw new Error("内部任务模板不可用");
        await syncSettingsRef.value?.saveSchedule(s.id, s.task_template);
      } catch (e) {
        message("定时计划保存失败：" + (e as Error).message, { type: "error" });
        return;
      }
    } else {
      payload.cron = scheduled.value ? (s.cron || "").trim() : "";
    }
    const saved = await syncApi.save(payload);
    show.value = false;
    message(
      s.id
        ? "数据源已保存"
        : `数据源已保存，使用模板 ${saved.project_name} / ${saved.template_name}`,
      { type: "success" }
    );
    emit("saved");
  } catch (e) {
    message((e as Error).message, { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="card"
    class="source-modal"
    :style="{
      width: 'min(800px, calc(100vw - 24px))',
      maxHeight: 'calc(100dvh - 32px)'
    }"
    :bordered="false"
    :mask-closable="false"
    :closable="!saving"
    :close-on-esc="!saving && !secretEditorShow"
    :content-style="{
      minHeight: '0',
      display: 'flex',
      flexDirection: 'column',
      padding: '0'
    }"
    :segmented="{ footer: true }"
  >
    <template #header>
      <div class="title">
        <span v-if="platform" class="brand" :style="{ color: platform.color }">
          <component :is="platform.icon" aria-hidden="true" />
        </span>
        {{ src.id ? "编辑数据源" : "新建数据源" }}
        <span
          class="context"
          :title="src.id ? src.name : catalog.providers[src.provider]"
          >{{ src.id ? src.name : catalog.providers[src.provider] }}</span
        >
      </div>
    </template>
    <n-tabs v-model:value="tab" type="line" class="tabs">
      <n-tab name="connection" tab="接入配置" />
      <n-tab name="sync" tab="同步设置" />
    </n-tabs>
    <div v-show="tab === 'connection'" class="body">
      <n-form
        label-placement="top"
        :show-feedback="false"
        class="source-form"
        @submit.prevent
      >
        <div class="fields">
          <n-form-item label="数据源名称" required>
            <n-input
              v-model:value="src.name"
              maxlength="80"
              placeholder="如 生产环境 · 华东"
            />
          </n-form-item>
          <n-form-item label="接入平台" required>
            <n-select
              :value="src.provider"
              :disabled="!!src.id"
              :options="providers"
              @update:value="changeProvider"
            />
          </n-form-item>
          <n-form-item :label="accountLabel" required>
            <n-input
              v-model:value="src.account"
              maxlength="100"
              :placeholder="'输入' + accountLabel"
            />
          </n-form-item>
          <n-form-item v-if="physical" label="网络域" required>
            <n-input
              v-model:value="src.region"
              maxlength="64"
              placeholder="如 mgmt-vlan"
            />
          </n-form-item>
          <n-form-item
            v-if="needsEndpoint"
            :label="netbox ? 'NetBox 根地址' : 'Keystone 地址'"
            required
            :class="{ wide: !physical }"
          >
            <n-input
              v-model:value="src.endpoint"
              :placeholder="
                netbox
                  ? 'https://netbox.example.com'
                  : 'https://identity.example.com/v3'
              "
            />
          </n-form-item>
          <n-form-item
            v-if="src.provider !== 'inventory'"
            :label="netbox ? 'API 令牌' : '云访问密钥'"
            :required="src.enabled"
          >
            <div class="secret-field">
              <n-select
                v-model:value="src.secret"
                filterable
                clearable
                :placeholder="
                  credentials.length ? '选择已有凭证' : '暂无可用凭证'
                "
                :options="credentials"
              />
              <n-button
                secondary
                type="primary"
                @click="secretEditorShow = true"
                ><template #icon><Add /></template>新建凭证</n-button
              >
            </div>
          </n-form-item>
        </div>
        <div v-if="src.provider !== 'inventory'" class="hint">
          <Lock aria-hidden="true" />
          <span
            >{{ credentialHint }}
            <router-link to="/secret/list" target="_blank"
              >管理凭证</router-link
            ></span
          >
        </div>
        <div v-if="src.id" class="hint">
          修改账号、{{
            physical ? "网络域" : "地域"
          }}或服务地址后，历史资源绑定将按新范围迁移；被移除{{
            physical ? "网络域" : "地域"
          }}的资源绑定会解除，资产本身保留。
        </div>
        <template v-if="physical">
          <div class="fields">
            <n-form-item label="授权管理网段" required
              ><n-dynamic-tags v-model:value="src.networks"
            /></n-form-item>
            <n-form-item label="排除网段"
              ><n-dynamic-tags v-model:value="src.excluded"
            /></n-form-item>
          </div>
          <div class="hint">
            使用 CIDR 格式，如
            10.1.0.0/24。只接收授权范围内的管理平台清单，不主动探测网络。
          </div>
        </template>
        <RegionPicker
          v-else
          :key="src.provider + ':' + (src.id || 'new')"
          v-model="src.region"
          :provider="src.provider"
        />
      </n-form>
    </div>
    <div v-show="tab === 'sync'" class="body">
      <SyncSettings
        :key="openSeq"
        ref="syncSettingsRef"
        v-model="src"
        v-model:scheduled="scheduled"
        :available="Object.keys(catalog.provider_fields[src.provider] || {})"
        :busy="saving"
      />
    </div>
    <template #footer>
      <div v-if="submitted && validation" role="alert" class="validation">
        {{ validation }}
      </div>
      <div class="actions">
        <label
          ><n-switch
            v-model:value="src.enabled"
            size="small"
            aria-label="启用数据源同步"
            :disabled="saving"
          />启用同步
          <span class="schedule-hint">{{
            !src.enabled
              ? "已暂停"
              : src.provider === "inventory"
                ? "手动导入"
                : !scheduled
                  ? "手动执行"
                  : src.cron === "0 3 * * *"
                    ? "每天 03:00 采集"
                    : "定时采集"
          }}</span>
        </label>
        <n-button :disabled="saving" @click="show = false">取消</n-button>
        <n-button type="primary" :loading="saving" @click="save">保存</n-button>
      </div>
    </template>
  </n-modal>
  <SecretEditorModal
    v-model:show="secretEditorShow"
    :preset-type="netbox ? 'api_token' : 'access_key'"
    :preset-name="catalog.providers[src.provider] + '只读凭证'"
    @saved="onSecretSaved"
  />
</template>

<style scoped>
:global(.n-card.source-modal) {
  --inset: 24px;
  overflow: hidden;
  border-radius: 14px;
}

:global(.source-modal .n-card-header) {
  padding: 18px var(--inset) 6px;
}

:global(.source-modal .n-card-header__main) {
  min-width: 0;
}

:global(.source-modal .n-card__footer) {
  padding: 14px var(--inset);
}

.title,
.actions,
.actions label,
.secret-field,
.hint {
  display: flex;
  gap: 10px;
  align-items: center;
}

.title {
  font-size: 17px;
  font-weight: 600;
  white-space: nowrap;
}

.brand {
  display: grid;
  flex: none;
  place-items: center;
  width: 36px;
  height: 36px;
  font-size: 23px;
  background: color-mix(in srgb, currentcolor 9%, white);
  border-radius: 10px;
}

.context {
  padding-left: 10px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 400;
  line-height: 16px;
  color: var(--text-secondary);
  border-left: 1px solid var(--db-border);
}

.tabs {
  flex: none;
  padding-inline: var(--inset);
}

.schedule-hint {
  font-size: 12px;
  color: var(--db-text-secondary);
}

.body {
  min-height: 0;
  padding: 18px var(--inset) 22px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.source-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
}

.fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 20px;
}

.wide {
  grid-column: 1 / -1;
  order: 1;
}

.secret-field {
  width: 100%;
}

.secret-field .n-select {
  flex: 1;
  min-width: 0;
}

.hint {
  gap: 6px;
  margin-top: -6px;
  font-size: 12px;
  color: var(--text-secondary);
}

.hint svg {
  flex: none;
  font-size: 14px;
}

.hint a {
  margin-left: 4px;
  color: var(--primary);
}

.actions {
  flex-wrap: wrap;
  justify-content: flex-end;
}

.actions label {
  gap: 8px;
  margin-right: auto;
  font-size: 13px;
}

.validation {
  margin-bottom: 8px;
  font-size: 13px;
  color: var(--db-error);
}
@media (width < 700px) {
  :global(.n-card.source-modal) {
    --inset: 14px;
  }

  .schedule-hint {
    display: none;
  }

  .fields {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
