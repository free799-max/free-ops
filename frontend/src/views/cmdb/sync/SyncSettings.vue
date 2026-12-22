<script setup lang="ts">
import { computed, onMounted, ref, type Component } from "vue";
import { assetSyncInputs, taskSchedules } from "@/api/task";
import { kinds, type Source } from "@/api/cmdbSync";
import Resources from "~icons/ri/stack-line";
import Schedule from "~icons/ri/time-line";
import Manual from "~icons/ri/cursor-line";
import Cron from "~icons/ri/calendar-schedule-line";
import CloudVm from "~icons/ri/computer-line";
import Vpc from "~icons/ri/global-line";
import Subnet from "~icons/ri/node-tree";
import SecurityGroup from "~icons/ri/shield-keyhole-line";
import PhysicalMachine from "~icons/ri/server-line";
import Check from "~icons/ri/check-line";
import Info from "~icons/ri/information-line";

const props = defineProps<{ available: string[]; busy: boolean }>();
const source = defineModel<Source>({ required: true });
const scheduled = defineModel<boolean>("scheduled", { required: true });
const scheduleId = ref<number | null>(null);
const loadingSchedule = ref(false);
const loadError = ref("");

async function loadSchedule() {
  if (!source.value.id) return;
  loadingSchedule.value = true;
  loadError.value = "";
  try {
    const res = await taskSchedules.list({
      source_id: source.value.id,
      page: 1,
      page_size: 1,
      ordering: "id"
    });
    const row = res.data?.list?.[0];
    scheduleId.value = row?.id || null;
    scheduled.value = !!row?.enabled;
    if (row?.cron) source.value.cron = row.cron;
  } catch (e) {
    loadError.value = (e as Error).message || "加载定时任务失败";
  } finally {
    loadingSchedule.value = false;
  }
}
onMounted(loadSchedule);
async function saveSchedule(sourceId: number, templateId: number) {
  if (loadError.value) throw new Error(loadError.value);
  const cron = (source.value.cron || "").trim();
  if (scheduleId.value) {
    await taskSchedules.update(scheduleId.value, {
      ...(scheduled.value ? { cron, timezone: "Asia/Shanghai" } : {}),
      enabled: scheduled.value
    });
    return;
  }
  if (!scheduled.value) return;
  const res = await taskSchedules.create({
    template: templateId,
    name: source.value.name,
    cron,
    timezone: "Asia/Shanghai",
    enabled: true,
    overlap_policy: "skip",
    input_overrides: assetSyncInputs(sourceId),
    target_hosts: []
  });
  scheduleId.value = res.data.id;
}
defineExpose({ saveSchedule });
const resourceMeta: Record<string, { icon: Component; description: string }> = {
  cloud_vm: { icon: CloudVm, description: "实例、规格、镜像与网络信息" },
  vpc: { icon: Vpc, description: "网络、网段与路由信息" },
  subnet: { icon: Subnet, description: "子网、网关与可用地址" },
  security_group: {
    icon: SecurityGroup,
    description: "访问规则与实例关联关系"
  },
  physical_machine: {
    icon: PhysicalMachine,
    description: "序列号、厂商与带外管理信息"
  }
};
const provider = computed(() => source.value.provider);
const netbox = computed(() => provider.value === "netbox");
const inventory = computed(
  () => provider.value === "inventory" || netbox.value
);
const resourceOptions = computed(() =>
  props.available.map(value => ({
    value,
    label: kinds[value] || value,
    ...resourceMeta[value]
  }))
);
function setSchedule(enabled: boolean) {
  if (scheduled.value === enabled) return;
  scheduled.value = enabled;
  if (enabled) {
    if (!source.value.cron) source.value.cron = "0 3 * * *";
    return;
  }
  source.value.auto_update = false;
}
function toggleKind(value: string) {
  const current = source.value.kinds;
  source.value.kinds = current.includes(value)
    ? current.filter(kind => kind !== value)
    : [...current, value];
}
</script>
<template>
  <section class="form-section">
    <div class="section-title">
      <span class="section-icon"><Resources aria-hidden="true" /></span>
      <span>同步范围</span>
      <small>{{
        inventory ? "该数据源使用固定资源类型" : "可选择一种或多种资源"
      }}</small>
    </div>
    <div class="choice-grid" :class="{ single: resourceOptions.length === 1 }">
      <button
        v-for="resource in resourceOptions"
        :key="resource.value"
        type="button"
        role="checkbox"
        class="choice-card"
        :class="{ selected: source.kinds.includes(resource.value) }"
        :aria-checked="source.kinds.includes(resource.value)"
        :disabled="inventory || busy"
        @click="toggleKind(resource.value)"
      >
        <span class="choice-icon">
          <component :is="resource.icon || Resources" aria-hidden="true" />
        </span>
        <span class="choice-copy">
          <strong>{{ resource.label }}</strong>
          <small>{{ resource.description }}</small>
        </span>
        <span class="choice-check"><Check aria-hidden="true" /></span>
      </button>
    </div>
    <div v-if="inventory && !netbox" class="scope-note">
      在数据源卡片或「资产发现」导入清单。依据序列号匹配物理机：已建档资产自动更新，新设备进入「资产发现」等待导入。
    </div>
    <div v-else-if="netbox" class="scope-note">
      拉取站点登记的带外管理地址：已建档物理机自动更新，新设备进入「资产发现」等待导入。
    </div>
    <div
      v-else-if="provider === 'openstack' && source.kinds.includes('vpc')"
      class="scope-note warning"
    >
      Neutron 网络将映射至 VPC 模型，请核对网络语义。
    </div>
  </section>

  <section class="form-section schedule-section">
    <div class="section-title">
      <span class="section-icon"><Schedule aria-hidden="true" /></span>
      <span>执行方式</span>
      <small v-if="provider !== 'inventory'">上海时区（UTC+8）</small>
    </div>
    <div class="scope-note">
      与任务平台「定时任务」维护同一个定时计划，修改后两边同步生效。
    </div>
    <div
      v-if="source.id && !source.template_enabled"
      class="scope-note warning"
    >
      内部任务模板已停用，定时计划不会自动执行。
    </div>
    <n-alert
      v-if="loadError"
      type="error"
      class="schedule-alert"
      :bordered="false"
    >
      <div class="alert-row">
        <span>{{ loadError }}</span>
        <n-button size="tiny" tertiary @click="loadSchedule">重试</n-button>
      </div>
    </n-alert>
    <div
      v-if="provider !== 'inventory'"
      class="choice-grid schedule-mode"
      role="radiogroup"
      aria-label="执行方式"
    >
      <button
        type="button"
        role="radio"
        class="choice-card"
        :class="{ selected: !scheduled }"
        :aria-checked="!scheduled"
        :disabled="busy || loadingSchedule"
        @click="setSchedule(false)"
      >
        <span class="choice-icon"><Manual aria-hidden="true" /></span>
        <span class="choice-copy">
          <strong>手动执行</strong>
          <small>按需调用共享模板</small>
        </span>
        <span class="choice-check"><Check aria-hidden="true" /></span>
      </button>
      <button
        type="button"
        role="radio"
        class="choice-card"
        :class="{ selected: scheduled }"
        :aria-checked="scheduled"
        :disabled="busy || loadingSchedule"
        @click="setSchedule(true)"
      >
        <span class="choice-icon"><Cron aria-hidden="true" /></span>
        <span class="choice-copy">
          <strong>定时采集</strong>
          <small>使用共享模板创建计划</small>
        </span>
        <span class="choice-check"><Check aria-hidden="true" /></span>
      </button>
    </div>
    <div v-if="scheduled" class="cron-config">
      <div class="cron-field">
        <label for="source-cron" class="cron-label">Cron 表达式</label>
        <n-input
          id="source-cron"
          v-model:value="source.cron"
          class="cron-input"
          maxlength="100"
          placeholder="如 0 3 * * *（每天 03:00）"
          :disabled="busy"
        >
          <template #prefix><Schedule aria-hidden="true" /></template>
          <template #suffix>
            <n-tooltip trigger="hover">
              <template #trigger>
                <span class="hint-icon" tabindex="0" aria-label="Cron 格式说明">
                  <Info aria-hidden="true" />
                </span>
              </template>
              五段格式：分、时、日、月、周。例如 0 3 * * * 表示每天 03:00。
            </n-tooltip>
          </template>
        </n-input>
      </div>
      <div v-if="!netbox" class="auto-update">
        <strong>已存在资产自动更新</strong>
        <n-tooltip trigger="hover">
          <template #trigger>
            <span class="hint-icon" tabindex="0" aria-label="资产发现说明">
              <Info aria-hidden="true" />
            </span>
          </template>
          开启后同步时自动更新已建档资产；关闭则只采集比对、不改动已有资产。新资源始终在「资产发现」确认导入。
        </n-tooltip>
        <n-switch
          v-model:value="source.auto_update"
          size="small"
          :disabled="busy"
          aria-label="已存在资产自动更新"
        />
      </div>
    </div>
  </section>
</template>
<style scoped>
.form-section + .form-section {
  padding-top: 18px;
  margin-top: 18px;
  border-top: 1px solid var(--db-border-light);
}

.section-title {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
  font-size: 14px;
  font-weight: 600;
  color: var(--db-text-title);
}

.section-icon {
  display: grid;
  place-items: center;
  width: 24px;
  height: 24px;
  font-size: 15px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 7px;
}

.section-title small {
  margin-left: auto;
  font-size: 12px;
  font-weight: 400;
  color: var(--text-secondary);
}

.choice-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

.choice-grid.single {
  grid-template-columns: 1fr;
}

.choice-card {
  position: relative;
  display: flex;
  gap: 11px;
  align-items: center;
  min-width: 0;
  padding: 11px 12px;
  font: inherit;
  text-align: left;
  cursor: pointer;
  background: var(--bg-card);
  border: 1px solid var(--db-border);
  border-radius: 9px;
  transition:
    border-color 0.16s,
    background-color 0.16s,
    box-shadow 0.16s;
}

.choice-card:disabled {
  cursor: default;
  opacity: 1;
}

.choice-card:hover:not(:disabled) {
  border-color: var(--primary-mid);
}

.choice-card.selected {
  background: var(--primary-light);
  border-color: var(--primary);
  box-shadow: 0 0 0 1px var(--primary-mid);
}

.choice-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 32px;
  height: 32px;
  font-size: 17px;
  color: var(--db-text-secondary);
  background: var(--db-bg-inset);
  border-radius: 8px;
  transition:
    color 0.16s,
    background-color 0.16s;
}

.choice-card.selected .choice-icon {
  color: var(--primary);
  background: var(--bg-card);
}

.choice-copy {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.choice-copy strong {
  font-size: 13px;
  font-weight: 500;
  color: var(--db-text-body);
}

.choice-copy small {
  margin-top: 3px;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
}

.choice-check {
  position: absolute;
  top: 8px;
  right: 8px;
  display: grid;
  visibility: hidden;
  place-items: center;
  width: 17px;
  height: 17px;
  font-size: 11px;
  color: white;
  background: var(--primary);
  border-radius: 50%;
}

.choice-card.selected .choice-check {
  visibility: visible;
}

.scope-note {
  padding: 9px 11px;
  margin-top: 10px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--db-text-secondary);
  background: var(--db-bg-inset);
  border-radius: 7px;
}

.scope-note.warning {
  color: #a16207;
  background: #fffbeb;
}

.schedule-mode,
.cron-config {
  margin-top: 10px;
}

.schedule-alert {
  margin-top: 10px;
}

.alert-row {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
}

.cron-config {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  margin-top: 10px;
  overflow: hidden;
  background: var(--db-bg-inset);
  border: 1px solid var(--db-border-light);
  border-radius: 9px;
}

.cron-field,
.auto-update {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
  min-height: 52px;
  padding: 9px 12px;
}

.cron-field {
  border-right: 1px solid var(--db-border-light);
}

.cron-label {
  flex: none;
  font-size: 12px;
  color: var(--db-text-secondary);
  white-space: nowrap;
}

.cron-input {
  flex: 1;
  min-width: 120px;
}

.cron-input :deep(.n-input__input-el),
.cron-input :deep(.n-input__placeholder) {
  font-variant-numeric: tabular-nums;
}

.hint-icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 18px;
  height: 18px;
  font-size: 15px;
  color: var(--text-muted);
  cursor: help;
  border-radius: 50%;
}

.hint-icon:hover,
.hint-icon:focus-visible {
  color: var(--primary);
  outline: none;
}

.auto-update strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 500;
  color: var(--db-text-body);
  white-space: nowrap;
}

.auto-update .n-switch {
  flex: none;
  margin-left: auto;
}

@media (width < 680px) {
  .choice-grid,
  .cron-config {
    grid-template-columns: 1fr;
  }

  .cron-field {
    border-right: 0;
    border-bottom: 1px solid var(--db-border-light);
  }

  .section-title small {
    display: none;
  }
}
</style>
