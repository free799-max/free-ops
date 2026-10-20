<script setup lang="ts">
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import { IconifyIconOnline } from "@/components/ReIcon";
import {
  getSecretOptions,
  type SecretOption,
  type SecretType,
  type SecretUsage
} from "@/api/secret";
import { secretDetailLine, secretTypeMeta } from "../credentialMeta";

defineOptions({ name: "SecretPickerModal" });

const props = withDefaults(
  defineProps<{
    show: boolean;
    usage: SecretUsage;
    acceptedTypes: SecretType[];
    /** 当前已绑定的密钥 id，用于高亮「当前」 */
    selectedId?: number | null;
    /** 资源/实例名称，用于说明正在为谁选择 */
    targetLabel?: string;
    slotLabel?: string;
  }>(),
  {
    selectedId: null,
    targetLabel: "",
    slotLabel: "凭证"
  }
);

const emit = defineEmits<{
  (e: "update:show", value: boolean): void;
  (e: "select", secret: SecretOption): void;
  (e: "create", type: SecretType): void;
}>();

const options = ref<SecretOption[]>([]);
const loading = ref(false);
const search = ref("");
const onlyCompatible = ref(true);
const pickedId = ref<number | null>(null);

function isCompatible(option: SecretOption) {
  return props.acceptedTypes.includes(option.secret_type);
}

function load() {
  loading.value = true;
  getSecretOptions()
    .then(r => {
      options.value = r.data || [];
    })
    .catch(() => {
      options.value = [];
    })
    .finally(() => {
      loading.value = false;
    });
}

watch(
  () => props.show,
  show => {
    if (!show) return;
    search.value = "";
    onlyCompatible.value = true;
    pickedId.value = props.selectedId ?? null;
    load();
  }
);

const compatibleCount = computed(
  () => options.value.filter(isCompatible).length
);

const filtered = computed(() => {
  const kw = search.value.trim().toLowerCase();
  const list = options.value.filter(option => {
    if (onlyCompatible.value && !isCompatible(option)) return false;
    if (!kw) return true;
    const meta = option.metadata || {};
    const haystack = [
      option.name,
      option.username,
      option.description,
      option.secret_type_label,
      meta.access_key_id,
      meta.cluster
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return haystack.includes(kw);
  });
  // 兼容类型优先，其次按最近更新
  return [...list].sort((a, b) => {
    const ac = isCompatible(a) ? 0 : 1;
    const bc = isCompatible(b) ? 0 : 1;
    if (ac !== bc) return ac - bc;
    return (b.updated_at || "").localeCompare(a.updated_at || "");
  });
});

const picked = computed(
  () => options.value.find(o => o.id === pickedId.value) || null
);

const canBind = computed(() => !!picked.value && isCompatible(picked.value));

function pick(option: SecretOption) {
  if (!isCompatible(option)) return;
  pickedId.value = option.id;
}

function bind() {
  if (!picked.value || !canBind.value) return;
  emit("select", picked.value);
}

function createNew(type?: SecretType) {
  emit("create", type || props.acceptedTypes[0]);
}

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm") : "";
}

function metaOf(option: SecretOption) {
  return secretTypeMeta(option.secret_type);
}

const createTypeOptions = computed(() =>
  props.acceptedTypes.map(type => ({
    label: `新建${secretTypeMeta(type).label}`,
    key: type
  }))
);

function onCreateSelect(key: string) {
  createNew(key as SecretType);
}
</script>

<template>
  <n-modal
    :show="props.show"
    preset="card"
    class="secret-picker-modal"
    title="选择凭证"
    :style="{ width: 'min(760px, calc(100vw - 32px))' }"
    :bordered="false"
    @update:show="(v: boolean) => emit('update:show', v)"
  >
    <div class="picker-context">
      <span class="context-icon">
        <IconifyIconOnline icon="ri:key-2-line" width="18" />
      </span>
      <div class="context-text">
        为
        <strong v-if="props.targetLabel">{{ props.targetLabel }}</strong>
        <span v-if="props.targetLabel"> 的「{{ props.slotLabel }}」</span>
        <span v-else>「{{ props.slotLabel }}」</span>
        选择一条凭证。只会展示可用于该槽位的类型。
      </div>
    </div>

    <div class="picker-toolbar">
      <n-input
        v-model:value="search"
        clearable
        placeholder="搜索名称、账号、地址"
        class="picker-search"
      >
        <template #prefix>
          <IconifyIconOnline icon="ri:search-line" width="14" />
        </template>
      </n-input>
      <n-radio-group v-model:value="onlyCompatible" size="small">
        <n-radio-button :value="true">
          可用类型（{{ compatibleCount }}）
        </n-radio-button>
        <n-radio-button :value="false"
          >全部（{{ options.length }}）</n-radio-button
        >
      </n-radio-group>
    </div>

    <n-spin :show="loading">
      <div v-if="filtered.length" class="secret-options">
        <button
          v-for="option in filtered"
          :key="option.id"
          type="button"
          class="secret-option"
          :class="{
            selected: pickedId === option.id,
            disabled: !isCompatible(option),
            current: option.id === props.selectedId
          }"
          :disabled="!isCompatible(option)"
          @click="pick(option)"
        >
          <span class="radio-dot" :class="{ on: pickedId === option.id }" />
          <span
            class="option-icon"
            :style="{
              color: metaOf(option).color,
              background: `${metaOf(option).color}14`
            }"
          >
            <IconifyIconOnline :icon="metaOf(option).icon" width="20" />
          </span>
          <span class="option-body">
            <span class="option-title-row">
              <span class="option-name">{{ option.name }}</span>
              <n-tag
                size="tiny"
                :bordered="false"
                :type="isCompatible(option) ? 'info' : 'default'"
              >
                {{ option.secret_type_label || metaOf(option).label }}
              </n-tag>
              <n-tag
                v-if="option.id === props.selectedId"
                size="tiny"
                :bordered="false"
                type="success"
              >
                当前绑定
              </n-tag>
              <n-tag
                v-if="!isCompatible(option)"
                size="tiny"
                :bordered="false"
                type="warning"
              >
                类型不匹配
              </n-tag>
            </span>
            <span class="option-detail">{{ secretDetailLine(option) }}</span>
            <span v-if="option.description" class="option-desc">
              {{ option.description }}
            </span>
          </span>
          <span class="option-time">{{ formatTime(option.updated_at) }}</span>
        </button>
      </div>
      <n-empty
        v-else-if="!loading"
        class="picker-empty"
        :description="
          search
            ? '没有匹配的凭证'
            : onlyCompatible
              ? '还没有可用类型的凭证'
              : '凭证库还是空的'
        "
      >
        <template #extra>
          <n-button type="primary" size="small" @click="createNew()">
            新建{{ secretTypeMeta(props.acceptedTypes[0]).label }}
          </n-button>
        </template>
      </n-empty>
    </n-spin>

    <div class="picker-hint">
      <IconifyIconOnline icon="ri:information-line" width="14" />
      <span>
        绑定后执行任务时才会解密使用，并写入「使用」审计；同一资源同一槽位只保留一条绑定，换绑会自动覆盖。
      </span>
    </div>

    <template #footer>
      <div class="picker-footer">
        <n-dropdown
          v-if="acceptedTypes.length > 1"
          trigger="click"
          :options="createTypeOptions"
          @select="onCreateSelect"
        >
          <n-button quaternary type="primary">
            <template #icon>
              <IconifyIconOnline icon="ri:add-line" />
            </template>
            新建凭证
          </n-button>
        </n-dropdown>
        <n-button v-else quaternary type="primary" @click="createNew()">
          <template #icon>
            <IconifyIconOnline icon="ri:add-line" />
          </template>
          新建{{ secretTypeMeta(props.acceptedTypes[0]).label }}
        </n-button>
        <div class="footer-right">
          <n-button @click="emit('update:show', false)">取消</n-button>
          <n-button type="primary" :disabled="!canBind" @click="bind">
            {{ picked ? `绑定「${picked.name}」` : "绑定所选" }}
          </n-button>
        </div>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.secret-picker-modal :deep(.n-card__content) {
  padding-top: 4px;
}

.picker-context {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  margin-bottom: 12px;
  font-size: 13px;
  line-height: 1.6;
  color: #475569;
  background: #f8fafc;
  border: 1px solid #eef1f6;
  border-radius: 8px;
}

.context-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: #2563eb;
  background: #eff6ff;
  border-radius: 8px;
}

.picker-context strong {
  color: #111827;
}

.picker-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.picker-search {
  width: 280px;
  max-width: 100%;
}

.secret-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 400px;
  padding: 2px;
  overflow-y: auto;
}

.secret-option {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  width: 100%;
  padding: 11px 12px;
  font: inherit;
  text-align: left;
  cursor: pointer;
  background: #fff;
  border: 1px solid #eceef3;
  border-radius: 10px;
  transition:
    border-color 0.15s,
    background 0.15s,
    box-shadow 0.15s;
}

.secret-option:hover:not(.disabled) {
  border-color: #bfdbfe;
  box-shadow: 0 4px 14px rgb(15 23 42 / 6%);
}

.secret-option.selected {
  background: #f8fbff;
  border-color: #60a5fa;
}

.secret-option.current {
  background: #f0fdf4;
}

.secret-option.current.selected {
  background: #eff6ff;
}

.secret-option.disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.radio-dot {
  flex-shrink: 0;
  width: 14px;
  height: 14px;
  margin-top: 3px;
  background: #fff;
  border: 1.5px solid #cbd5e1;
  border-radius: 50%;
}

.radio-dot.on {
  background: #2563eb;
  border-color: #2563eb;
  box-shadow: inset 0 0 0 3px #fff;
}

.option-icon {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  border-radius: 10px;
}

.option-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  gap: 3px;
}

.option-title-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.option-name {
  font-size: 13px;
  font-weight: 600;
  color: #111827;
}

.option-detail {
  font-size: 12px;
  color: #64748b;
}

.option-desc {
  overflow: hidden;
  font-size: 12px;
  color: #94a3b8;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.option-time {
  flex-shrink: 0;
  padding-top: 2px;
  font-size: 11px;
  color: #b0b7c3;
}

.picker-empty {
  padding: 44px 0;
}

.picker-hint {
  display: flex;
  gap: 6px;
  align-items: flex-start;
  margin-top: 12px;
  font-size: 12px;
  line-height: 1.6;
  color: #94a3b8;
}

.picker-hint svg {
  flex-shrink: 0;
  margin-top: 2px;
}

.picker-footer {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
}

.footer-right {
  display: flex;
  gap: 10px;
  align-items: center;
}
</style>
