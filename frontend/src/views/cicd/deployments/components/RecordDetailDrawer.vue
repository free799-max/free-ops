<script setup lang="ts">
import { computed, ref, watch } from "vue";
import dayjs from "dayjs";
import type {
  DeployHost,
  ReleaseRecord,
  ReleaseRecordStatus
} from "@/api/cicd";

defineOptions({ name: "RecordDetailDrawer" });

const props = defineProps<{
  show: boolean;
  record: ReleaseRecord | null;
}>();

const emit = defineEmits<{
  (e: "update:show", v: boolean): void;
}>();

/** 记录状态 → 文案 + n-tag 类型 */
const RECORD_STATUS_MAP: Record<
  ReleaseRecordStatus,
  { label: string; type: any }
> = {
  pending: { label: "排队中", type: "warning" },
  running: { label: "执行中", type: "info" },
  success: { label: "成功", type: "success" },
  failed: { label: "失败", type: "error" },
  unknown: { label: "未知", type: "default" }
};

const ENV_LABELS: Record<string, string> = {
  dev: "开发",
  test: "测试",
  staging: "预发",
  prod: "生产"
};

const local = ref<ReleaseRecord | null>(null);

watch(
  () => props.record,
  v => {
    local.value = v ? { ...v } : null;
  },
  { immediate: true }
);

function formatTime(t: string | null) {
  return t ? dayjs(t).format("YYYY-MM-DD HH:mm:ss") : "-";
}

/** 耗时格式化：秒 / 分秒 / 小时分 */
function formatDuration(sec: number | null) {
  if (sec === null || sec === undefined) return "-";
  if (sec < 60) return `${sec} 秒`;
  if (sec < 3600)
    return `${Math.floor(sec / 60)} 分 ${String(sec % 60).padStart(2, "0")} 秒`;
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  return m ? `${h} 小时 ${m} 分` : `${h} 小时`;
}

/** 部署机器：优先记录快照，空则回退触发参数里的 DEPLOY_HOSTS */
function recordHosts(rec: ReleaseRecord): string[] {
  const hosts = rec.deploy_hosts || [];
  if (hosts.length) return hosts.map((h: DeployHost) => h.label || h.value);
  const raw = rec.params?.DEPLOY_HOSTS;
  return typeof raw === "string" ? raw.split(",").filter(Boolean) : [];
}

const paramsText = computed(() =>
  local.value ? JSON.stringify(local.value.params || {}, null, 2) : ""
);
</script>

<template>
  <n-drawer
    :show="show"
    :width="1080"
    @update:show="emit('update:show', $event)"
  >
    <n-drawer-content title="部署详情" closable>
      <template v-if="local">
        <div class="section-title">部署信息</div>
        <n-descriptions
          bordered
          size="small"
          :column="3"
          label-placement="left"
          :label-style="{ width: '90px' }"
        >
          <n-descriptions-item label="发布计划">
            {{ local.plan_name }}
          </n-descriptions-item>
          <n-descriptions-item label="项目">
            {{ local.project || "-" }}
          </n-descriptions-item>
          <n-descriptions-item label="系统">
            {{ local.system || "-" }}
          </n-descriptions-item>
          <n-descriptions-item label="部署区域">
            {{ local.origin || "-" }}
          </n-descriptions-item>
          <n-descriptions-item label="部署环境">
            {{ ENV_LABELS[local.env] || local.env || "-" }}
          </n-descriptions-item>
          <n-descriptions-item label="动作">
            {{ local.action_label }}
          </n-descriptions-item>
          <n-descriptions-item label="部署版本">
            <span class="version-text">{{ local.tag_branch || "-" }}</span>
          </n-descriptions-item>
          <n-descriptions-item label="状态">
            <n-tag
              size="small"
              :type="RECORD_STATUS_MAP[local.status].type"
              :bordered="false"
            >
              {{ RECORD_STATUS_MAP[local.status].label }}
            </n-tag>
          </n-descriptions-item>
          <n-descriptions-item label="操作人">
            {{ local.triggered_by_name || "-" }}
          </n-descriptions-item>
          <n-descriptions-item label="耗时">
            {{ formatDuration(local.duration) }}
          </n-descriptions-item>
          <n-descriptions-item label="触发时间">
            {{ formatTime(local.triggered_at) }}
          </n-descriptions-item>
          <n-descriptions-item label="完成时间">
            {{ formatTime(local.finished_at) }}
          </n-descriptions-item>
        </n-descriptions>

        <template v-if="local.message">
          <div class="section-title">备注信息</div>
          <n-descriptions
            bordered
            size="small"
            :column="1"
            label-placement="left"
            :label-style="{ width: '90px' }"
          >
            <n-descriptions-item label="说明">
              {{ local.message }}
            </n-descriptions-item>
          </n-descriptions>
        </template>

        <div class="section-title">
          部署机器
          <span class="section-count">{{ recordHosts(local).length }} 台</span>
        </div>
        <div class="hosts">
          <n-tag
            v-for="h in recordHosts(local)"
            :key="h"
            size="small"
            :bordered="false"
          >
            {{ h }}
          </n-tag>
          <span v-if="!recordHosts(local).length" class="hosts-empty">
            无（容器发布或未指定机器）
          </span>
        </div>

        <div class="section-title">触发参数</div>
        <n-collapse>
          <n-collapse-item title="展开查看参数快照" name="params">
            <pre class="params-json">{{ paramsText }}</pre>
          </n-collapse-item>
        </n-collapse>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.section-title {
  position: relative;
  padding-left: 10px;
  margin: 16px 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.section-title:first-child {
  margin-top: 0;
}

.section-title::before {
  position: absolute;
  top: 50%;
  left: 0;
  width: 3px;
  height: 14px;
  content: "";
  background: var(--primary);
  border-radius: 2px;
  transform: translateY(-50%);
}

.section-count {
  margin-left: 8px;
  font-size: 12px;
  font-weight: 400;
  color: var(--text-muted);
}

.version-text {
  font-family:
    "JetBrains Mono", "Fira Code", Consolas, Monaco, monospace;
  font-weight: 600;
  color: var(--primary);
}

.hosts {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.hosts-empty {
  font-size: 12px;
  color: var(--text-muted);
}

.params-json {
  max-height: 320px;
  padding: 10px 12px;
  margin: 0;
  overflow: auto;
  font-family:
    "JetBrains Mono", "Fira Code", Consolas, Monaco, monospace;
  font-size: 12px;
  line-height: 1.6;
  background: var(--bg-page);
  border-radius: 8px;
}
</style>
