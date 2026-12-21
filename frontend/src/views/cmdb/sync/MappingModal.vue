<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { SelectOption } from "naive-ui";
import Delete from "~icons/ri/delete-bin-line";
import MappingFieldModal from "./MappingFieldModal.vue";
import Arrow from "~icons/ri/arrow-right-line";
import Search from "~icons/ri/search-line";
import Add from "~icons/ri/add-line";
import {
  kinds,
  syncApi,
  type Catalog,
  type PlatformMapping
} from "@/api/cmdbSync";
import { message } from "@/utils/message";
import { useConfirm } from "@/utils/confirm";
import { platforms } from "./platforms";
import { categoryOf } from "./filters";

const props = defineProps<{ catalog: Catalog }>();
const emit = defineEmits<{ saved: [] }>();
const confirm = useConfirm();
const show = ref(false);
const saving = ref(false);
const completing = ref(false);
const busy = computed(() => saving.value || completing.value);
const provider = ref("");
const kind = ref("");
const keyword = ref("");
const filter = ref("all");
const draft = ref<PlatformMapping>({});
const saved = ref<PlatformMapping>({});
const fieldModal = ref<InstanceType<typeof MappingFieldModal>>();
const targetModels = ref<Record<string, string>>({});
const savedModels = ref<Record<string, string>>({});
const modelFor = (resource: string) => targetModels.value[resource] || resource;
const targetModel = computed(() => modelFor(kind.value));
const modelOptions = computed(() =>
  props.catalog.model_groups.map(group => ({
    type: "group" as const,
    key: `group:${group.id}`,
    label: group.name,
    children: group.models.map(value => ({
      value,
      label: props.catalog.kind_names[value] + " · " + value,
      groupName: group.name
    }))
  }))
);
const dirty = computed(
  () =>
    JSON.stringify(draft.value) !== JSON.stringify(saved.value) ||
    JSON.stringify(targetModels.value) !== JSON.stringify(savedModels.value)
);
const platform = computed(() => platforms[provider.value]);
const providerName = computed(
  () => props.catalog.providers[provider.value] || provider.value
);
const physical = computed(() => categoryOf(provider.value) === "physical");
const providerOptions = computed(() =>
  Object.entries(props.catalog.providers)
    .filter(
      ([key]) => Object.keys(props.catalog.provider_fields[key] || {}).length
    )
    .map(([value, label]) => ({ value, label }))
);
function matchOption(pattern: string, option: SelectOption) {
  return [option.label, option.value, option.groupName ?? ""].some(v =>
    String(v).toLowerCase().includes(pattern.trim().toLowerCase())
  );
}
function kindName(key: string) {
  return kinds[key] || props.catalog.kind_names[key] || key;
}
const supported = computed(
  () => props.catalog.provider_fields[provider.value] || {}
);
const labels = {
  identity: "匹配标识",
  mapped: "已映射",
  custom: "自定义",
  skip: "已跳过",
  missing: "待配置",
  conflict: "目标重复"
};
function rowsFor(resource: string) {
  const rules = draft.value[resource] || {};
  const identityCode = props.catalog.keys[resource];
  const fields = [...(supported.value[resource] || [])];
  fields.splice(
    1,
    0,
    ...Object.keys(rules).filter(k => k.startsWith("extra:"))
  );
  const model = modelFor(resource);
  const targets = props.catalog.targets[model] || {};

  const destinations = fields.map(code => rules[code] ?? code);
  return fields.map((code, i) => {
    const target = destinations[i];
    const extra = code.startsWith("extra:");
    const name = extra
      ? code.slice(6)
      : props.catalog.field_labels[code] || code;
    const identity = code === identityCode;
    const wrongType =
      identity &&
      !["char", "text"].includes(props.catalog.target_types[model]?.[target]);
    const status: keyof typeof labels = !target
      ? "skip"
      : !targets[target] || wrongType
        ? "missing"
        : destinations.indexOf(target) !== destinations.lastIndexOf(target)
          ? "conflict"
          : identity
            ? "identity"
            : target === code
              ? "mapped"
              : "custom";
    return {
      code,
      name,
      target,
      identity,
      extra,
      status,
      targetName: targets[target]
    };
  });
}
const resources = computed(() =>
  Object.keys(supported.value)
    .filter(key => supported.value[key].length)
    .map(key => {
      const rows = rowsFor(key);
      const mapped = rows.filter(r =>
        ["identity", "mapped", "custom"].includes(r.status)
      ).length;
      const name = kindName(key);
      return {
        key,
        rows,
        name,
        label: name + " · " + mapped + "/" + rows.length,
        value: key
      };
    })
);
const rows = computed(
  () => resources.value.find(r => r.key === kind.value)?.rows ?? []
);
const filters = computed(() => [
  { value: "all", label: "全部字段" },
  ...Object.entries(labels)
    .filter(([status]) => rows.value.some(r => r.status === status))
    .map(([value, label]) => ({ value, label }))
]);
const visibleRows = computed(() => {
  const q = keyword.value.toLowerCase().trim();
  return rows.value.filter(
    row =>
      (filter.value === "all" || row.status === filter.value) &&
      [row.code, row.name, row.target, row.targetName].some(v =>
        v?.toLowerCase().includes(q)
      )
  );
});
const missing = computed(() =>
  rows.value.filter(
    r =>
      targetModel.value === kind.value &&
      r.status === "missing" &&
      r.target === r.code &&
      props.catalog.missing_fields[kind.value]?.[r.code]
  )
);
const invalid = computed(() =>
  resources.value.find(
    r =>
      (targetModels.value[r.key] &&
        !props.catalog.model_ids[modelFor(r.key)]) ||
      r.rows.some(
        row =>
          row.status === "conflict" ||
          (row.status === "missing" &&
            (row.target !== row.code ||
              (row.identity &&
                (!!targetModels.value[r.key] || !!draft.value[r.key]))))
      )
  )
);
const options = computed(() =>
  Object.entries(props.catalog.targets[targetModel.value] || {}).map(
    ([value, name]) => ({ value, label: name + " · " + value })
  )
);
function availableOptions(code: string) {
  const textOnly =
    code === props.catalog.keys[kind.value] ||
    (physical.value && code === "bmc_ip");
  return options.value.filter(o => {
    if (
      textOnly &&
      !["char", "text"].includes(
        props.catalog.target_types[targetModel.value]?.[o.value]
      )
    )
      return false;
    if (physical.value && o.value === "bmc_ip" && code !== "bmc_ip")
      return false;
    return (
      !rows.value.some(row => row.code !== code && row.target === o.value) ||
      draft.value[kind.value]?.[code] === o.value
    );
  });
}
function fieldOptions(code: string) {
  const available = availableOptions(code);
  if (
    code === props.catalog.keys[kind.value] ||
    code.startsWith("extra:") ||
    (physical.value && code === "bmc_ip")
  )
    return available;
  if (
    !props.catalog.targets[targetModel.value]?.[code] &&
    draft.value[kind.value]?.[code] !== undefined
  )
    available.unshift({ value: code, label: "恢复同名映射（待配置）" });
  return [{ value: "", label: "跳过此字段" }, ...available];
}
function selectModel(value: string) {
  if (value === targetModel.value) return;
  const resource = kind.value;
  const change = () => {
    const next = { ...targetModels.value };
    if (value === resource) delete next[resource];
    else next[resource] = value;
    targetModels.value = next;
    const rules = { ...draft.value };
    delete rules[resource];
    draft.value = rules;
    resetFilters();
  };
  if (!draft.value[resource]) return change();
  confirm({
    title: "更换 CMDB 模型",
    content:
      "将清除当前资源类型的自定义映射，按新模型重新匹配同名字段。保存前可以撤销。",
    positiveText: "更换模型",
    onConfirm: change
  });
}
function resetAll() {
  draft.value = {};
  targetModels.value = {};
}
function undo() {
  draft.value = saved.value;
  targetModels.value = savedModels.value;
}
function addField(code: string, target: string) {
  setTarget(code, target);
  resetFilters();
  table.value?.scrollTo({ top: 0 });
}
const table = ref<HTMLElement>();
function setTarget(code: string, target: string) {
  const rules = { ...draft.value[kind.value] };
  if (target === code) delete rules[code];
  else rules[code] = target;
  const next = { ...draft.value };
  if (Object.keys(rules).length) next[kind.value] = rules;
  else delete next[kind.value];
  draft.value = next;
}
function resetFilters() {
  keyword.value = "";
  filter.value = "all";
}
watch(kind, resetFilters);
watch(filters, values => {
  if (!values.some(v => v.value === filter.value)) filter.value = "all";
});
function selectPlatform(value: string) {
  provider.value = value;
  kind.value =
    Object.keys(supported.value).find(key => supported.value[key].length) || "";
  targetModels.value = savedModels.value = {
    ...props.catalog.platform_targets[value]
  };
  // 历史配置可能包含其他平台字段，只编辑当前平台支持的规则。
  const mapping: PlatformMapping = {};
  for (const [key, rules] of Object.entries(
    props.catalog.platform_mappings[value] || {}
  )) {
    const entries = Object.entries(rules).filter(
      ([code, target]) =>
        (supported.value[key]?.includes(code) || code.startsWith("extra:")) &&
        target !== code
    );
    if (entries.length) mapping[key] = Object.fromEntries(entries);
  }
  draft.value = saved.value = mapping;
  resetFilters();
}
function open(preferred?: string | null) {
  const options = providerOptions.value;
  const initial =
    options.find(o => o.value === preferred) ??
    options.find(o => o.value === provider.value) ??
    options[0];
  if (!initial) return;
  selectPlatform(initial.value);
  show.value = true;
}
defineExpose({ open });
function discard(action: () => void) {
  if (busy.value) return;
  if (!dirty.value) return action();
  confirm({
    title: "放弃未保存的映射？",
    content: "所有资源类型的未保存修改都会丢失。",
    positiveText: "放弃修改",
    onConfirm: action
  });
}
function completeFields() {
  const current = provider.value;
  if (!current || !missing.value.length) return;
  const resource = kind.value;
  const codes = missing.value.map(r => r.code);
  const names = missing.value.map(r => r.name).join("、");
  confirm({
    title: "补齐" + kindName(resource) + "模型字段",
    content:
      "将在共享 CMDB 模型中立即新增" +
      names +
      "，所有使用该模型的数据源均可使用。已有字段和资产值保持不变。此操作独立于保存映射。",
    positiveText: "确认补齐",
    danger: false,
    async onConfirm() {
      completing.value = true;
      try {
        await syncApi.completeFields(current, resource, codes);
        emit("saved");
        message("模型字段已补齐，请重新同步并预览差异", { type: "success" });
      } catch (e) {
        message((e as Error).message, { type: "error" });
      } finally {
        completing.value = false;
      }
    }
  });
}
async function save() {
  if (!provider.value || invalid.value || busy.value) return;
  saving.value = true;
  try {
    await syncApi.saveMapping(provider.value, draft.value, targetModels.value);
    savedModels.value = targetModels.value;
    saved.value = draft.value;
    message(providerName.value + "映射已保存，该平台未确认的批次需重新预览", {
      type: "success"
    });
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
    :show="show"
    preset="card"
    class="mapping-modal"
    :style="{
      width: 'min(930px, calc(100vw - 24px))',
      maxHeight: 'calc(100dvh - 32px)'
    }"
    :bordered="false"
    :mask-closable="false"
    :closable="!busy"
    :close-on-esc="!busy"
    :content-style="{
      minHeight: '0',
      display: 'flex',
      flexDirection: 'column',
      padding: '0'
    }"
    :segmented="{ footer: true }"
    @update:show="
      v => {
        if (!v) discard(() => (show = false));
      }
    "
  >
    <template #header>
      <div class="title">
        <span v-if="platform" class="brand" :style="{ color: platform.color }"
          ><component :is="platform.icon" aria-hidden="true"
        /></span>
        字段映射
        <div class="scope">
          <label>接入平台</label>
          <n-select
            :value="provider"
            filterable
            size="small"
            class="platform-select"
            aria-label="接入平台"
            placeholder="选择接入平台"
            :disabled="busy"
            :options="providerOptions"
            :filter="matchOption"
            @update:value="value => discard(() => selectPlatform(value))"
          />
        </div>
      </div>
    </template>
    <template v-if="provider">
      <div class="controls">
        <div class="model-line">
          <label>来源资源</label>
          <n-select
            v-model:value="kind"
            filterable
            size="small"
            class="kind-select"
            aria-label="资源类型"
            placeholder="搜索资源类型"
            :filter="matchOption"
            :options="resources"
            :disabled="busy"
          />
          <Arrow aria-hidden="true" />
          <label>CMDB 模型</label>
          <n-select
            :value="catalog.model_ids[targetModel] ? targetModel : null"
            size="small"
            class="model-select"
            filterable
            :virtual-scroll="false"
            aria-label="目标 CMDB 模型"
            placeholder="搜索分组、模型名称或编码"
            :options="modelOptions"
            :menu-props="{ class: 'sync-model-menu' }"
            :theme-overrides="{
              peers: { InternalSelectMenu: { height: 'min(380px, 46dvh)' } }
            }"
            :filter="matchOption"
            :disabled="busy"
            @update:value="selectModel"
          />
          <n-button
            text
            type="primary"
            size="small"
            :disabled="busy || !catalog.model_ids[targetModel]"
            @click="fieldModal?.open('field')"
            >新建 CMDB 字段</n-button
          >
        </div>
        <div class="tools">
          <n-input
            v-model:value="keyword"
            size="small"
            clearable
            placeholder="搜索字段名称或编码"
          >
            <template #prefix><Search aria-hidden="true" /></template>
          </n-input>
          <n-select
            v-model:value="filter"
            size="small"
            :options="filters"
            aria-label="映射状态"
          />
          <n-button
            v-if="missing.length"
            secondary
            type="primary"
            size="small"
            :loading="completing"
            :disabled="busy"
            @click="completeFields"
          >
            <template #icon><Add /></template>补齐模型字段 ({{
              missing.length
            }})
          </n-button>
          <n-button
            type="primary"
            size="small"
            :disabled="busy || !catalog.model_ids[targetModel]"
            @click="fieldModal?.open('mapping')"
          >
            新增映射
          </n-button>
        </div>
      </div>
      <div
        ref="table"
        :key="kind + targetModel"
        class="mapping-table"
        :class="{ physical }"
      >
        <div class="row heading">
          <span>来源字段 · {{ providerName }}</span
          ><span /><span>CMDB 字段</span><span>映射状态</span>
        </div>
        <div
          v-for="row in visibleRows"
          :key="row.code"
          class="row"
          :class="row.status"
        >
          <div class="origin">
            {{ row.name }}<code v-if="!row.extra">{{ row.code }}</code>
            <n-button
              v-else
              text
              type="error"
              :aria-label="'删除映射 ' + row.name"
              :disabled="busy"
              @click="setTarget(row.code, row.code)"
              ><Delete
            /></n-button>
          </div>
          <Arrow class="arrow" aria-hidden="true" />
          <n-select
            filterable
            size="small"
            :disabled="busy"
            :aria-label="row.name + ' 对应的 CMDB 字段'"
            :value="row.status === 'missing' ? null : row.target"
            :placeholder="
              row.target === row.code
                ? row.identity
                  ? '选择文本匹配字段'
                  : '选择目标字段'
                : row.target + ' 已不可用'
            "
            :status="
              row.status === 'conflict'
                ? 'error'
                : row.status === 'missing'
                  ? 'warning'
                  : undefined
            "
            :options="fieldOptions(row.code)"
            @update:value="value => setTarget(row.code, value)"
          />
          <span class="state">{{ labels[row.status] }}</span>
        </div>
        <n-empty
          v-if="!visibleRows.length"
          class="empty"
          description="没有匹配的字段"
        >
          <template #extra
            ><n-button text type="primary" @click="resetFilters"
              >清空筛选</n-button
            ></template
          >
        </n-empty>
      </div>
    </template>
    <n-empty v-else class="empty" description="暂无可配置的接入平台" />
    <template #footer>
      <div class="footer">
        <span class="hint" :class="{ error: invalid }">{{
          invalid
            ? invalid.name + "的匹配标识缺失、目标不可用或重复，请调整。"
            : physical
              ? "物理机按序列号匹配，带外管理地址与业务 IP 分开保存。"
              : providerName + "的所有账号和地域共用映射，保存后需重新预览。"
        }}</span>
        <div class="actions">
          <n-button
            size="small"
            :disabled="
              busy ||
              (!Object.keys(draft).length && !Object.keys(targetModels).length)
            "
            @click="resetAll"
            >恢复全部默认</n-button
          >
          <n-button size="small" :disabled="busy || !dirty" @click="undo"
            >撤销修改</n-button
          >
          <n-button
            size="small"
            :disabled="busy"
            @click="discard(() => (show = false))"
            >关闭</n-button
          >
          <n-button
            type="primary"
            size="small"
            :loading="saving"
            :disabled="!dirty || !!invalid || completing"
            @click="save"
            >保存映射</n-button
          >
        </div>
      </div>
    </template>
  </n-modal>
  <MappingFieldModal
    ref="fieldModal"
    :provider="provider"
    :model="targetModel"
    :catalog="catalog"
    :kind="kind"
    :existing="rows.map(r => r.code)"
    :options="availableOptions('')"
    @added="addField"
    @created="emit('saved')"
  />
</template>
<style scoped>
:global(.n-card.mapping-modal) {
  --inset: 24px;
  overflow: hidden;
  border-radius: 14px;
}

:global(.mapping-modal .n-card-header) {
  padding: 18px var(--inset);
}

:global(.mapping-modal .n-card-header__main) {
  min-width: 0;
}

:global(.mapping-modal .n-card__footer) {
  padding: 15px var(--inset);
}

.title,
.tools,
.scope,
.state,
.actions,
.footer,
.model-line,
.origin {
  display: flex;
  gap: 10px;
  align-items: center;
}

.title {
  margin-right: 20px;
  font-size: 17px;
  font-weight: 600;
  white-space: nowrap;
}

.brand {
  display: grid;
  flex: none;
  place-items: center;
  width: 34px;
  height: 34px;
  font-size: 20px;
  background: color-mix(in srgb, currentcolor 9%, white);
  border-radius: 9px;
}

.scope {
  min-width: 0;
  margin-left: auto;
  font-size: 13px;
  font-weight: 400;
  color: var(--db-text-secondary);
}

.platform-select {
  width: 150px;
}

.kind-select {
  width: 195px;
}

.model-line {
  padding: 12px 14px;
  margin-bottom: 14px;
  font-size: 13px;
  color: var(--db-text-secondary);
  white-space: nowrap;
  background: var(--db-bg-inset);
  border-radius: 8px;
}

.model-line > svg {
  flex: none;
  font-size: 17px;
  color: var(--primary);
}

.model-line .n-select {
  flex: 1;
  min-width: 0;
}

.model-line .n-button {
  margin-left: 6px;
}

.model-select {
  width: 230px;
}

:global(.sync-model-menu .n-base-select-group-header) {
  font-size: 12px;
  font-weight: 600;
  color: var(--db-text-body);
  background: var(--db-bg-hover);
}

.controls {
  padding: 0 var(--inset) 14px;
}

.tools .n-input {
  width: 245px;
}

.tools .n-select {
  width: 125px;
}

.tools > .n-select {
  margin-right: auto;
}

.mapping-table {
  height: min(490px, 55dvh);
  min-height: 0;
  margin: 0 var(--inset) 16px;
  overflow: auto;
  overscroll-behavior: contain;
  border: 1px solid var(--db-border);
  border-radius: 9px;
}

.mapping-table.physical {
  height: auto;
  max-height: 55dvh;
}

.row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 25px minmax(0, 1.35fr) 78px;
  gap: 14px;
  align-items: center;
  min-height: 50px;
  padding: 8px 16px;
  font-size: 13px;
  color: var(--db-text-body);
  overflow-wrap: anywhere;
  border-bottom: 1px solid var(--db-border-light);
}

.row:last-child {
  border-bottom: 0;
}

.row:hover {
  background: var(--db-bg-inset);
}

.heading {
  position: sticky;
  top: 0;
  z-index: 2;
  min-height: 38px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
  background: var(--db-bg-inset);
}

.origin {
  flex-wrap: wrap;
  gap: 0 10px;
  font-weight: 500;
}

.origin code {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-secondary);
}

.arrow {
  flex: none;
  font-size: 15px;
  color: var(--db-text-muted);
}

.state {
  gap: 6px;
  font-size: 12px;
  color: var(--text-secondary);
}

.state::before {
  width: 6px;
  height: 6px;
  content: "";
  background: var(--db-success);
  border-radius: 50%;
}

.identity .state,
.custom .state {
  color: var(--primary);
}

.identity .state::before,
.custom .state::before,
.skip .state::before,
.conflict .state::before,
.missing .state::before {
  background: currentcolor;
}

.missing .state {
  color: #b76008;
}

.conflict .state,
.hint.error {
  color: var(--db-error);
}

.empty {
  padding: 60px 0;
}

.footer {
  justify-content: space-between;
}

.hint {
  font-size: 12px;
  color: var(--text-secondary);
}

.actions {
  flex: none;
  gap: 14px;
}

.actions .n-button {
  height: 28px;
  margin: 0;
  font-size: 13px;
}

.actions :deep(.n-button__content) {
  display: inline-flex;
  align-items: center;
  line-height: 1;
}
@media (max-width: 800px) {
  :global(.n-card.mapping-modal) {
    --inset: 14px;
  }

  .scope label {
    display: none;
  }

  .platform-select {
    width: 132px;
  }

  .kind-select {
    width: 165px;
  }

  .footer {
    flex-wrap: wrap;
  }

  .actions {
    margin-left: auto;
  }

  .row {
    grid-template-columns: minmax(0, 1fr) 16px minmax(0, 1.4fr) 64px;
    gap: 8px;
    padding: 8px 10px;
  }
}
@media (max-width: 620px) {
  :global(.mapping-modal .n-card-header),
  :global(.mapping-modal .n-card__footer) {
    padding: 10px var(--inset);
  }

  .scope {
    display: flex;
    flex: 1;

    gap: 6px;
    justify-content: flex-end;
  }

  .scope .n-select {
    width: min(155px, 42vw);
    min-width: 0;
  }

  .scope label + .platform-select {
    margin-right: 0;
  }

  .title {
    flex-wrap: wrap;
    gap: 6px;
    margin-right: 6px;
    font-size: 15px;
  }

  .brand {
    width: 26px;
    height: 26px;
    font-size: 16px;
  }

  .model-line {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    gap: 8px;
    padding: 8px;
    margin-bottom: 10px;
  }

  .model-line .n-select {
    width: 100%;
  }

  .model-line .n-button {
    grid-column: 2;
    justify-self: end;
  }

  .model-line > svg {
    display: none;
  }

  .tools {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 108px;
    gap: 8px;
  }

  .tools .n-input,
  .tools .n-select {
    width: 100%;
  }

  .tools .n-button {
    grid-column: auto;
    width: 100%;
  }

  .tools .n-button:where(:only-of-type) {
    grid-column: 1/-1;
  }

  .controls {
    padding-bottom: 10px;
  }

  .mapping-table {
    margin-bottom: 10px;
  }

  .row {
    grid-template-columns: minmax(0, 1fr) auto;
    gap: 4px;
  }

  .heading,
  .arrow {
    display: none;
  }

  .state {
    grid-area: 1 / 2;
  }

  .row .n-select {
    grid-column: 1/-1;
    min-width: 0;
    padding-left: 0;
  }

  .actions {
    gap: 6px;
    justify-content: space-between;
    width: 100%;
  }

  .actions .n-button {
    font-size: 12px;
  }

  .actions .n-button:not(.n-button--text-type) {
    padding: 0 8px;
  }
}
@media (max-width: 480px) {
  .title {
    margin-right: 0;
  }

  :global(.mapping-modal .n-card-header) {
    align-items: flex-start;
  }
}
@media (max-height: 550px), (max-width: 620px) and (max-height: 660px) {
  :global(.mapping-modal .n-card__content) {
    overflow: auto;
  }

  .mapping-table {
    flex: none;
    height: auto;
    overflow: visible;
  }
}
</style>
