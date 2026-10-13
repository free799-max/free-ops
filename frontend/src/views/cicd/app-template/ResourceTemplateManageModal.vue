<script setup lang="ts">
import { h, ref, watch } from "vue";
import {
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import dayjs from "dayjs";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import ShellEditor from "@/components/ShellEditor/index.vue";
import {
  getResourceTemplates,
  resetResourceTemplate,
  saveResourceTemplate,
  type AppResourceTemplate
} from "@/api/cicd";

defineOptions({ name: "ResourceTemplateManageModal" });

const props = defineProps<{ show: boolean }>();
const emit = defineEmits<{
  (e: "update:show", v: boolean): void;
  (e: "changed"): void;
}>();

const fmtTime = (v?: string | null) =>
  v ? dayjs(v).format("YYYY-MM-DD HH:mm:ss") : "-";

/** 模板写法说明（{{ }} 写在字符串里避免被 Vue 误判为插值） */
const USAGE_HELP =
  "资源模板是 6 种 K8s 资源的平台级默认模板（Jinja YAML），支持 ${VAR}、{{ VAR }} 与 CFG/IMAGE/ENV_VARS 等上下文变量；应用模板「资源清单」未单独自定义的资源按这里的模板渲染";

// ---------------- 列表 ----------------

const rows = ref<AppResourceTemplate[]>([]);
const loading = ref(false);

async function load() {
  loading.value = true;
  try {
    const r = await getResourceTemplates();
    rows.value = r.data || [];
  } catch (e: any) {
    message(e?.message || "加载资源模板失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.show,
  v => {
    if (v) load();
  }
);

// ---------------- 编辑 / 恢复默认 ----------------

const dialog = ref(false);
const editing = ref<AppResourceTemplate | null>(null);
const saving = ref(false);
const tplText = ref("");

function openEdit(row: AppResourceTemplate) {
  editing.value = row;
  tplText.value = row.template || "";
  dialog.value = true;
}

async function save() {
  if (!editing.value) return;
  if (!tplText.value.trim()) {
    message("模板内容不能为空", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    await saveResourceTemplate(editing.value.kind, tplText.value);
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
    emit("changed");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function reset(row: AppResourceTemplate) {
  try {
    await resetResourceTemplate(row.kind);
    message("已恢复内置默认模板", { type: "success" });
    if (editing.value?.kind === row.kind) dialog.value = false;
    load();
    emit("changed");
  } catch (e: any) {
    message(e?.message || "恢复默认失败", { type: "error" });
  }
}

// ---------------- 表格列 ----------------

const EditIcon = useRenderIcon("ri:edit-2-line");
const ResetIcon = useRenderIcon("ri:arrow-go-back-line");

const columns: DataTableColumns<AppResourceTemplate> = [
  {
    title: "资源类型",
    key: "kind",
    minWidth: 160,
    render: row =>
      h("div", [
        h("div", row.kind_label || row.kind),
        h("code", { style: "font-size: 12px; opacity: 0.6" }, row.kind)
      ])
  },
  {
    title: "来源",
    key: "is_custom",
    width: 110,
    align: "center",
    render: row =>
      row.is_custom
        ? h(
            NTag,
            { size: "small", type: "warning" },
            { default: () => "自定义" }
          )
        : h(NTag, { size: "small" }, { default: () => "内置默认" })
  },
  {
    title: "更新人",
    key: "updated_by_name",
    width: 100,
    align: "center",
    render: row => row.updated_by_name || "-"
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
    width: 100,
    align: "center",
    fixed: "right",
    render: row => {
      const editBtn = h(
        NTooltip,
        { trigger: "hover" },
        {
          default: () => "查看 / 修改",
          trigger: () =>
            h(
              NButton,
              {
                quaternary: true,
                circle: true,
                size: "small",
                type: "primary",
                onClick: () => openEdit(row)
              },
              { icon: () => h(EditIcon) }
            )
        }
      );
      const resetTrigger = () =>
        h(
          NButton,
          {
            quaternary: true,
            circle: true,
            size: "small",
            type: "error",
            disabled: !row.is_custom
          },
          { icon: () => h(ResetIcon) }
        );
      const resetBtn = !row.is_custom
        ? h(
            NTooltip,
            { trigger: "hover" },
            { default: () => "当前已是内置默认模板", trigger: resetTrigger }
          )
        : h(
            NPopconfirm,
            { onPositiveClick: () => reset(row) },
            {
              default: () =>
                `确认恢复「${row.kind_label || row.kind}」为内置默认模板？`,
              trigger: () =>
                h(
                  NTooltip,
                  { trigger: "hover" },
                  { default: () => "恢复默认", trigger: resetTrigger }
                )
            }
          );
      return h("div", { class: "action-cell" }, [editBtn, resetBtn]);
    }
  }
];
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    class="resource-template-manage-dialog"
    title="资源模板"
    style="width: 900px; max-width: 94vw"
    @update:show="emit('update:show', $event)"
  >
    <div class="toolbar">
      <span class="usage-help">{{ USAGE_HELP }}</span>
    </div>

    <n-data-table
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="false"
      :bordered="false"
      :scroll-x="680"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="`资源模板 - ${editing?.kind_label || editing?.kind || ''}`"
      style="width: 860px; max-width: 94vw"
    >
      <n-alert type="warning" :bordered="false" class="shared-alert">
        平台级资源模板被所有应用模板共享：应用模板「资源清单」中未单独自定义该资源的，都按这里的模板渲染
      </n-alert>
      <ShellEditor
        v-model="tplText"
        lang="yaml"
        :lint="false"
        label="YAML + JINJA"
        placeholder="Jinja YAML 模板，支持 ${VAR}、{{ VAR }} 与 CFG/IMAGE/ENV_VARS 等上下文变量"
        height="70vh"
      />
      <template #footer>
        <div class="dialog-footer">
          <n-popconfirm
            v-if="editing?.is_custom"
            @positive-click="editing && reset(editing)"
          >
            <template #trigger>
              <n-button size="small" type="error" quaternary>
                恢复默认
              </n-button>
            </template>
            确认恢复为内置默认模板？
          </n-popconfirm>
          <n-button size="small" @click="dialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </n-modal>
</template>

<style scoped>
.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.usage-help {
  font-size: 12px;
  line-height: 1.6;
  opacity: 0.6;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.shared-alert {
  margin-bottom: 12px;
  font-size: 12px;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.resource-template-manage-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}
</style>
