<script setup lang="ts">
import { h, onMounted, ref } from "vue";
import { NSelect, NText, type DataTableColumns } from "naive-ui";
import { message } from "@/utils/message";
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

function fieldOptions(modelId: number | null) {
  const model = models.value.find(m => m.id === modelId);
  if (!model) return [];
  return (model.fields || [])
    .filter(f => f.is_active && ["char", "int"].includes(f.field_type))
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
      value_field: row.value_field
    });
    Object.assign(row, r.data);
    message(`「${row.key_label}」映射已保存`, { type: "success" });
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
    load();
  }
}

function onModelChange(row: CmdbResourceMapping, value: number | null) {
  row.model = value;
  row.value_field = null;
  save(row);
}

function onFieldChange(row: CmdbResourceMapping, value: number | null) {
  row.value_field = value;
  save(row);
}

const columns: DataTableColumns<CmdbResourceMapping> = [
  { title: "资源类型", key: "key_label", width: 150 },
  {
    title: "CMDB 模型",
    key: "model",
    width: 280,
    render: row =>
      h(NSelect, {
        value: row.model,
        options: modelOptions.value,
        clearable: true,
        filterable: true,
        size: "small",
        placeholder: "留空按编码兜底",
        "onUpdate:value": (v: number | null) => onModelChange(row, v)
      })
  },
  {
    title: "标识字段",
    key: "value_field",
    width: 280,
    render: row =>
      h(NSelect, {
        value: row.value_field,
        options: fieldOptions(row.model),
        clearable: true,
        filterable: true,
        size: "small",
        disabled: !row.model,
        placeholder: row.model ? "留空取模型唯一字段" : "请先选择模型",
        "onUpdate:value": (v: number | null) => onFieldChange(row, v)
      })
  },
  {
    title: "说明",
    key: "note",
    render: row =>
      h(
        NText,
        { depth: row.model ? 3 : 2 },
        { default: () => fallbackText(row) }
      )
  }
];

onMounted(load);
</script>

<template>
  <div class="page">
    <n-alert type="info" :bordered="false" style="margin-bottom: 16px">
      CI/CD 中项目、系统、区域、镜像仓库、K8s 集群与各类主机均取自
      CMDB；在此配置各资源类型对应的 CMDB
      模型与标识字段（存库取该字段的值）。模型留空时按「模型编码 =
      资源类型」自动兜底，标识字段留空时取模型的唯一字段。
    </n-alert>

    <n-data-table
      size="small"
      :loading="loading"
      :data="rows"
      :columns="columns"
      :bordered="false"
      striped
    />
  </div>
</template>
