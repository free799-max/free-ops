<script setup lang="ts">
import { computed, h, ref, watch } from "vue";
import { message } from "@/utils/message";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  type DataTableColumns
} from "naive-ui";
import {
  deleteModelHook,
  getModelHooks,
  testModelHook,
  updateModelHook,
  type AssetModel,
  type ModelHook,
  type ModelHookEvent
} from "@/api/cmdb";
import HookLogsTable from "@/views/cmdb/components/HookLogsTable.vue";
import {
  HOOK_EVENT_LABELS,
  HOOK_EVENT_OPTIONS,
  HOOK_EVENT_TAG_TYPE,
  HOOK_SOURCE_LABELS
} from "@/views/cmdb/hookMeta";
import HookEditModal from "./HookEditModal.vue";

defineOptions({ name: "CmdbModelHookPanel" });

const props = defineProps<{
  model: AssetModel;
  models?: AssetModel[];
}>();

const rows = ref<ModelHook[]>([]);
const loading = ref(false);
const loadError = ref("");

const editShow = ref(false);
const editingHook = ref<ModelHook | null>(null);

const logDrawerShow = ref(false);
const logHookId = ref<number | null>(null);
const logTitle = ref("执行记录");
const logDrawerKey = ref(0);

const testShow = ref(false);
const testing = ref(false);
const testTarget = ref<ModelHook | null>(null);
const testForm = ref<{
  event: ModelHookEvent;
  instance_id: number | null;
}>({ event: "create", instance_id: null });

async function load() {
  loading.value = true;
  loadError.value = "";
  try {
    const res = await getModelHooks({ model: props.model.id });
    rows.value = res.data || [];
  } catch (e: any) {
    rows.value = [];
    loadError.value = e?.message || "加载触发器失败";
  } finally {
    loading.value = false;
  }
}

watch(() => props.model.id, load, { immediate: true });

const logHooksSummary = computed(() => {
  return (hook: ModelHook) => {
    const parts: string[] = [];
    if (hook.watch_fields?.length) {
      parts.push(`监听 ${hook.watch_fields.length} 个字段`);
    }
    if (hook.conditions?.length) {
      parts.push(`${hook.conditions.length} 条条件`);
    }
    return parts.length ? parts.join("、") : "—";
  };
});

function openCreate() {
  editingHook.value = null;
  editShow.value = true;
}

function openEdit(row: ModelHook) {
  editingHook.value = row;
  editShow.value = true;
}

async function toggleActive(row: ModelHook, val: boolean) {
  row.is_active = val;
  try {
    await updateModelHook(row.id, { is_active: val });
    message(val ? "已启用" : "已停用", { type: "success" });
  } catch (e: any) {
    row.is_active = !val;
    message(e?.message || "更新状态失败", { type: "error" });
  }
}

async function onDelete(row: ModelHook) {
  try {
    await deleteModelHook(row.id);
    message("已删除触发器（历史执行记录保留）", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

function openLogs(row?: ModelHook) {
  logHookId.value = row?.id ?? null;
  logTitle.value = row
    ? `触发记录 · ${row.name}`
    : `触发记录 · ${props.model.name}`;
  logDrawerKey.value += 1;
  logDrawerShow.value = true;
}

function openTest(row: ModelHook) {
  testTarget.value = row;
  testForm.value = {
    event: row.events[0] || "create",
    instance_id: null
  };
  testShow.value = true;
}

async function submitTest() {
  const hook = testTarget.value;
  if (!hook) return;
  testing.value = true;
  try {
    await testModelHook(hook.id, {
      event: testForm.value.event,
      instance_id: testForm.value.instance_id || undefined
    });
    message("测试已触发，下面展示实时执行结果", { type: "success" });
    testShow.value = false;
    openLogs(hook);
  } catch (e: any) {
    message(e?.message || "测试触发失败", { type: "error" });
  } finally {
    testing.value = false;
  }
}

const columns = computed<DataTableColumns<ModelHook>>(() => [
  {
    title: "名称",
    key: "name",
    minWidth: 140,
    render: row =>
      h("div", { class: "name-cell" }, [
        h("b", null, row.name),
        row.order ? h("span", { class: "muted" }, `排序 ${row.order}`) : null
      ])
  },
  {
    title: "动作",
    key: "action",
    minWidth: 220,
    ellipsis: { tooltip: true },
    render: row => {
      const tag = h(
        NTag,
        {
          size: "small",
          type: row.action_type === "http" ? "info" : "warning",
          bordered: false
        },
        { default: () => (row.action_type === "http" ? "接口" : "任务") }
      );
      const text =
        row.action_type === "http"
          ? `${row.action_config?.method || "POST"} ${row.action_config?.url || ""}`
          : `${row.project_name ? row.project_name + " / " : ""}${row.template_name || "模板已删除"}`;
      return h("div", { class: "action-cell" }, [
        tag,
        h("span", { class: "action-text" }, text)
      ]);
    }
  },
  {
    title: "触发事件",
    key: "events",
    width: 175,
    render: row =>
      h(
        "div",
        { class: "tag-wrap" },
        (row.events || []).map(ev =>
          h(
            NTag,
            {
              size: "tiny",
              type: HOOK_EVENT_TAG_TYPE[ev] || "default",
              bordered: false
            },
            { default: () => HOOK_EVENT_LABELS[ev] || ev }
          )
        )
      )
  },
  {
    title: "来源",
    key: "sources",
    width: 125,
    render: row =>
      (row.sources || []).map(s => HOOK_SOURCE_LABELS[s] || s).join("、")
  },
  {
    title: "过滤",
    key: "filter",
    width: 145,
    ellipsis: { tooltip: true },
    render: row => logHooksSummary.value(row)
  },
  {
    title: "启用",
    key: "is_active",
    width: 70,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.is_active,
        "onUpdate:value": (val: boolean) => toggleActive(row, val)
      })
  },
  {
    title: "操作",
    key: "ops",
    width: 210,
    align: "center",
    render: row =>
      h("div", { class: "ops-cell" }, [
        h(
          NButton,
          {
            size: "tiny",
            text: true,
            type: "primary",
            onClick: () => openEdit(row)
          },
          { default: () => "编辑" }
        ),
        h(
          NButton,
          {
            size: "tiny",
            text: true,
            type: "info",
            onClick: () => openTest(row)
          },
          { default: () => "测试" }
        ),
        h(
          NButton,
          { size: "tiny", text: true, onClick: () => openLogs(row) },
          { default: () => "日志" }
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => onDelete(row) },
          {
            trigger: () =>
              h(
                NButton,
                { size: "tiny", text: true, type: "error" },
                { default: () => "删除" }
              ),
            default: () => `确定删除触发器「${row.name}」？历史执行记录会保留。`
          }
        )
      ])
  }
]);
</script>

<template>
  <div class="hook-panel">
    <div class="panel-header">
      <span class="desc">
        「{{
          model.name
        }}」的触发器：实例新增、更新、删除后异步触发接口或任务模板
      </span>
      <n-space :size="8">
        <n-button size="small" @click="openLogs()">执行记录</n-button>
        <n-button size="small" type="primary" @click="openCreate">
          新建触发器
        </n-button>
      </n-space>
    </div>

    <n-alert
      v-if="loadError"
      type="warning"
      :title="loadError"
      style="margin-bottom: 12px"
    >
      触发器配置仅管理员可操作，请使用管理员账号登录后查看。
      <n-button size="tiny" text type="primary" @click="load">重试</n-button>
    </n-alert>

    <template v-else>
      <n-empty
        v-if="!loading && !rows.length"
        description="暂无触发器，点击右上角「新建触发器」配置触发动作"
        class="empty-state"
      />
      <n-data-table
        v-else
        size="small"
        striped
        :columns="columns"
        :data="rows"
        :loading="loading"
        :row-key="row => row.id"
        :scroll-x="1100"
      />
    </template>

    <HookEditModal
      v-model:show="editShow"
      :model="model"
      :hook="editingHook"
      @saved="load"
    />

    <n-drawer v-model:show="logDrawerShow" placement="right" width="86%">
      <n-drawer-content
        :title="logTitle"
        closable
        body-content-style="padding: 16px 20px"
      >
        <HookLogsTable
          :key="logDrawerKey"
          :model="model"
          :model-id="model.id"
          :hook-id="logHookId"
        />
      </n-drawer-content>
    </n-drawer>

    <n-modal
      v-model:show="testShow"
      preset="card"
      style="width: 460px"
      title="测试触发器"
      :bordered="false"
    >
      <div class="test-tip">
        测试会直接执行该触发器的动作（发请求 / 入队任务），但不会修改或删除 CMDB
        资产数据，并忽略监听字段、触发条件与来源过滤。
      </div>
      <n-form label-placement="left" label-width="90px" size="small">
        <n-form-item label="模拟事件">
          <n-select
            v-model:value="testForm.event"
            :options="HOOK_EVENT_OPTIONS"
          />
        </n-form-item>
        <n-form-item label="实例 ID">
          <n-input-number
            v-model:value="testForm.instance_id"
            clearable
            :min="1"
            placeholder="留空自动取该模型最新一条实例"
            style="width: 100%"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="testShow = false">取消</n-button>
          <n-button type="primary" :loading="testing" @click="submitTest">
            立即测试
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.hook-panel {
  font-size: 12px;
}

.panel-header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.desc {
  font-size: 12px;
  color: #64748b;
}

.empty-state {
  padding: 48px 0;
}

.hook-panel :deep(.name-cell) {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.hook-panel :deep(.muted) {
  font-size: 11px;
  color: #94a3b8;
}

.hook-panel :deep(.action-cell) {
  display: flex;
  gap: 6px;
  align-items: center;
}

.hook-panel :deep(.action-text) {
  overflow: hidden;
  text-overflow: ellipsis;
  font-family: monospace;
  font-size: 12px;
  white-space: nowrap;
}

.hook-panel :deep(.tag-wrap) {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.hook-panel :deep(.ops-cell) {
  display: flex;
  gap: 10px;
  justify-content: center;
}

.test-tip {
  margin-bottom: 14px;
  font-size: 12px;
  line-height: 1.7;
  color: #64748b;
}

.modal-footer {
  display: flex;
  gap: 10px;
  justify-content: flex-end;
}
</style>
