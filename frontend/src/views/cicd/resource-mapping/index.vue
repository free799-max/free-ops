<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  getResourceMappings,
  saveResourceMapping,
  type CmdbResourceMapping
} from "@/api/cicd";
import { getModels, type AssetModel } from "@/api/cmdb";

defineOptions({ name: "CicdResourceMapping" });

const loading = ref(false);
const rows = ref<CmdbResourceMapping[]>([]);
const models = ref<AssetModel[]>([]);

const modelOptions = ref<Array<{ label: string; value: number }>>([]);

/** 各资源类型显示名的编辑值（输入框内容，key -> 显示名） */
const editLabels = ref<Record<string, string>>({});
/** 已保存的自定义 label 快照，用于判断是否有改动 */
const savedLabels = ref<Record<string, string>>({});

const GROUP_ORDER = ["business", "container", "server"];
const GROUP_DESC: Record<string, string> = {
  business: "项目、系统、区域等业务维度资源",
  container: "镜像仓库、Kubernetes 集群等容器化发布资源",
  server: "虚拟机、物理机、云主机等主机资源"
};

/** 页面整体字号缩小一档 */
const themeOverrides = {
  common: {
    fontSize: "12px",
    fontSizeSmall: "12px",
    fontSizeTiny: "12px"
  },
  Card: {
    titleFontSizeSmall: "14px"
  }
};

const HelpIcon = useRenderIcon("ri:question-line");

interface Group {
  group: string;
  group_label: string;
  desc: string;
  rows: CmdbResourceMapping[];
}

const groups = computed<Group[]>(() => {
  const map = new Map<string, Group>();
  for (const row of rows.value) {
    if (!map.has(row.group)) {
      map.set(row.group, {
        group: row.group,
        group_label: row.group_label || row.group,
        desc: GROUP_DESC[row.group] || "",
        rows: []
      });
    }
    map.get(row.group)!.rows.push(row);
  }
  return [...map.values()].sort(
    (a, b) => GROUP_ORDER.indexOf(a.group) - GROUP_ORDER.indexOf(b.group)
  );
});

function fieldOptions(modelId: number | null) {
  const model = models.value.find(m => m.id === modelId);
  if (!model) return [];
  return (model.fields || [])
    .filter(f => f.is_active)
    .sort((a, b) => Number(b.unique_in_model) - Number(a.unique_in_model))
    .map(f => ({
      label: `${f.name}（${f.code}）${f.unique_in_model ? " · 唯一" : ""}`,
      value: f.id
    }));
}

/** 未配置模型时的兜底说明 */
function fallbackText(row: CmdbResourceMapping) {
  if (row.model) return "已配置";
  const hit = models.value.find(m => m.code === row.key);
  return hit ? `按编码兜底：${hit.name}（${hit.code}）` : "未配置且无兜底模型";
}

async function load() {
  loading.value = true;
  try {
    const [mappings, modelList] = await Promise.all([
      getResourceMappings(),
      getModels()
    ]);
    rows.value = mappings.data || [];
    models.value = modelList.data || [];
    modelOptions.value = models.value.map(m => ({
      label: `${m.name}（${m.code}）`,
      value: m.id
    }));
    editLabels.value = Object.fromEntries(
      rows.value.map(r => [r.key, r.key_label])
    );
    savedLabels.value = Object.fromEntries(
      rows.value.map(r => [r.key, r.label || ""])
    );
  } catch (e: any) {
    message(e?.message || "加载资源映射失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function save(row: CmdbResourceMapping) {
  try {
    const r = await saveResourceMapping(row.key, {
      model: row.model,
      value_field: row.value_field,
      name_field: row.name_field,
      label: row.label
    });
    Object.assign(row, r.data);
    savedLabels.value[row.key] = row.label || "";
    editLabels.value[row.key] = row.key_label;
    message(`「${row.key_label}」映射已保存`, { type: "success" });
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
    load();
  }
}

function onModelChange(row: CmdbResourceMapping, value: number | null) {
  row.model = value;
  row.value_field = null;
  row.name_field = null;
  save(row);
}

function onValueFieldChange(row: CmdbResourceMapping, value: number | null) {
  row.value_field = value;
  save(row);
}

function onNameFieldChange(row: CmdbResourceMapping, value: number | null) {
  row.name_field = value;
  save(row);
}

/** 提交显示名：与默认名相同则视为清除自定义 */
function onLabelCommit(row: CmdbResourceMapping, value: string) {
  const name = value.trim();
  const label = name === "" || name === row.default_label ? "" : name;
  editLabels.value[row.key] = name || row.default_label;
  if (label === (savedLabels.value[row.key] ?? "")) return;
  row.label = label;
  save(row);
}

onMounted(load);
</script>

<template>
  <div class="page">
    <n-config-provider abstract :theme-overrides="themeOverrides">
      <div class="rm-tip">
        <n-text depth="3">各资源类型均取自 CMDB，在此配置映射关系</n-text>
        <n-tooltip trigger="hover" :style="{ maxWidth: '360px' }">
          <template #trigger>
            <n-icon :component="HelpIcon" class="rm-tip-icon" />
          </template>
          标识字段用于存库取值（应唯一），名称字段用于下拉展示与搜索识别；模型留空时按「模型编码
          =
          资源类型」自动兜底；资源类型名称可直接在输入框中修改，清空或改回默认名即恢复默认。
        </n-tooltip>
      </div>

      <n-spin :show="loading">
        <n-card
          v-for="g in groups"
          :key="g.group"
          :title="g.group_label"
          size="small"
          style="margin-bottom: 16px"
        >
          <template #header-extra>
            <n-text depth="3" style="font-size: 12px">{{ g.desc }}</n-text>
          </template>

          <div class="rm-grid rm-head">
            <span>资源类型</span>
            <span>CMDB 模型</span>
            <span>名称字段</span>
            <span>标识字段</span>
            <span>说明</span>
            <span>操作</span>
          </div>
          <div v-for="row in g.rows" :key="row.key" class="rm-grid rm-row">
            <n-input
              :value="editLabels[row.key]"
              size="small"
              maxlength="32"
              @update:value="(v: string) => (editLabels[row.key] = v)"
              @blur="
                (e: FocusEvent) =>
                  onLabelCommit(row, (e.target as HTMLInputElement).value)
              "
              @keyup="
                (e: KeyboardEvent) =>
                  e.key === 'Enter' && (e.target as HTMLInputElement).blur()
              "
            />
            <n-select
              :value="row.model"
              :options="modelOptions"
              clearable
              filterable
              size="small"
              placeholder="留空按编码兜底"
              @update:value="(v: number | null) => onModelChange(row, v)"
            />
            <n-select
              :value="row.name_field"
              :options="fieldOptions(row.model)"
              clearable
              filterable
              size="small"
              :disabled="!row.model"
              :placeholder="row.model ? '留空取模型展示字段' : '请先选择模型'"
              @update:value="(v: number | null) => onNameFieldChange(row, v)"
            />
            <n-select
              :value="row.value_field"
              :options="fieldOptions(row.model)"
              clearable
              filterable
              size="small"
              :disabled="!row.model"
              :placeholder="row.model ? '留空取模型唯一字段' : '请先选择模型'"
              @update:value="(v: number | null) => onValueFieldChange(row, v)"
            />
            <n-text :depth="row.model ? 3 : 2" class="rm-note">
              {{ fallbackText(row) }}
            </n-text>
            <n-button size="tiny" type="primary" secondary @click="save(row)">
              保存
            </n-button>
          </div>
        </n-card>
      </n-spin>
    </n-config-provider>
  </div>
</template>

<style scoped>
/* 撑满视口剩余高度，内容超出时在卡片区域内滚动（60px 顶栏 + 12/16px 内容 padding） */
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.page :deep(.n-spin-container) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}

.page :deep(.n-spin-content) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.rm-tip {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-bottom: 12px;
  font-size: 12px;
}

.rm-tip-icon {
  cursor: help;
  color: var(--text-secondary, #999);
}

.rm-grid {
  display: grid;
  grid-template-columns: 1.1fr 1.4fr 1.3fr 1.3fr 1.1fr 64px;
  gap: 12px;
  align-items: center;
}

.rm-head {
  padding: 4px 0 8px;
  font-weight: 600;
  color: var(--text-secondary, #666);
  border-bottom: 1px solid var(--border-color, #eef0f5);
}

.rm-row {
  padding: 10px 0;
  border-bottom: 1px solid var(--border-color, #eef0f5);
}

.rm-row:last-child {
  border-bottom: none;
}

.rm-note {
  font-size: 12px;
}
</style>
