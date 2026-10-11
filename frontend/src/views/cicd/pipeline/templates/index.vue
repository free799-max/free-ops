<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { NButton, NPopconfirm, NTag } from "naive-ui";
import type { DataTableColumns } from "naive-ui";
import dayjs from "dayjs";

import { message } from "@/utils/message";
import {
  applyPipelineTemplate,
  deletePipelineTemplate,
  getPipelineTemplates,
  type PipelineTemplate
} from "@/api/cicd";
import { getNodeMeta, loadAtomicNodes } from "../config/nodeTypes";

defineOptions({ name: "CicdPipelineTemplates" });

const router = useRouter();

const templates = ref<PipelineTemplate[]>([]);
const loading = ref(false);

async function loadTemplates() {
  loading.value = true;
  try {
    const res = await getPipelineTemplates();
    templates.value = res.data || [];
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  loadTemplates();
  loadAtomicNodes();
});

const fmtTime = (v: string) =>
  v ? dayjs(v).format("YYYY-MM-DD HH:mm:ss") : "-";

// ---------------- 使用模板创建流水线 ----------------

const applyVisible = ref(false);
const applyForm = reactive({ name: "" });
const applyingTpl = ref<PipelineTemplate | null>(null);

function openApply(row: PipelineTemplate) {
  applyingTpl.value = row;
  applyForm.name = `${row.name}-副本`;
  applyVisible.value = true;
}

async function submitApply() {
  if (!applyingTpl.value) return;
  if (!applyForm.name.trim()) {
    message("请填写流水线名称", { type: "warning" });
    return;
  }
  await applyPipelineTemplate(applyingTpl.value.id, {
    name: applyForm.name.trim()
  });
  applyVisible.value = false;
  message("已创建流水线", { type: "success" });
  router.push("/cicd/pipeline");
}

async function removeTemplate(row: PipelineTemplate) {
  await deletePipelineTemplate(row.id);
  message("已删除", { type: "success" });
  await loadTemplates();
}

/** 模板包含的节点类型概览（按出现顺序去重） */
function tplNodeTags(row: PipelineTemplate): string[] {
  const seen: string[] = [];
  for (const n of row.graph?.nodes ?? []) {
    const meta = n.data?.nodeType ? getNodeMeta(n.data.nodeType) : null;
    // 未匹配到定义的兜底类型不计入概览
    if (meta && meta.code && !seen.includes(meta.name)) seen.push(meta.name);
  }
  return seen;
}

const columns: DataTableColumns<PipelineTemplate> = [
  {
    title: "模板名称",
    key: "name",
    minWidth: 160,
    render: row =>
      h("div", { class: "flex items-center gap-2" }, [
        h("span", null, row.name),
        row.is_builtin
          ? h(NTag, { size: "small", type: "info" }, () => "内置")
          : null
      ])
  },
  {
    title: "分类",
    key: "category",
    width: 100,
    render: row =>
      row.category ? h(NTag, { size: "small" }, () => row.category) : "-"
  },
  {
    title: "包含节点",
    key: "nodeTypes",
    minWidth: 260,
    render: row => {
      const tags = tplNodeTags(row);
      if (!tags.length) return "-";
      return h(
        "div",
        { class: "flex flex-wrap gap-1" },
        tags.map(t => h(NTag, { size: "small", bordered: false }, () => t))
      );
    }
  },
  {
    title: "描述",
    key: "description",
    minWidth: 200,
    ellipsis: { tooltip: true }
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => fmtTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 170,
    render: row =>
      h("div", { class: "flex gap-2" }, [
        h(
          NButton,
          { size: "small", type: "primary", onClick: () => openApply(row) },
          () => "使用模板"
        ),
        row.is_builtin
          ? null
          : h(
              NPopconfirm,
              { onPositiveClick: () => removeTemplate(row) },
              {
                trigger: () => h(NButton, { size: "small" }, () => "删除"),
                default: () => "确认删除该模板？"
              }
            )
      ])
  }
];
</script>

<template>
  <div class="page pipeline-templates">
    <div class="list-header">
      <h2>流水线模板</h2>
      <span class="header-tip">
        在「流水线」设计器中可将编排好的流水线存为模板
      </span>
    </div>
    <n-data-table
      size="small"
      :columns="columns"
      :data="templates"
      :loading="loading"
      :pagination="{ pageSize: 15 }"
    />

    <!-- 使用模板弹窗 -->
    <n-modal
      v-model:show="applyVisible"
      preset="card"
      title="使用模板创建流水线"
      style="width: 460px"
    >
      <n-form label-placement="top" :show-feedback="false">
        <n-form-item label="流水线名称" required>
          <n-input v-model:value="applyForm.name" placeholder="新流水线名称" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="applyVisible = false">取消</n-button>
          <n-button type="primary" @click="submitApply">创建</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
/* 撑满视口剩余高度，让表格紧贴底部（60px 顶栏 + 12/16px 内容 padding） */
.page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 60px - 28px);
}

.list-header {
  display: flex;
  gap: 12px;
  align-items: baseline;
  margin-bottom: 16px;
}

.list-header h2 {
  margin: 0;
}

.header-tip {
  font-size: 12px;
  color: var(--el-text-color-secondary, #909399);
}

.modal-footer {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}

/* 表格与 CMDB 模型数据页一致：small 尺寸 + 12px 字号，撑满卡片到底部 */
.page :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.page :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>
