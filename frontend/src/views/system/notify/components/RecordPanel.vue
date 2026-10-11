<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import { NEllipsis, NTag, type DataTableColumns } from "naive-ui";
import { message } from "@/utils/message";
import {
  getNotifyChannels,
  getNotifyRecords,
  type NotifyRecord
} from "@/api/notify";

defineOptions({ name: "SystemNotifyRecordPanel" });

const rows = ref<NotifyRecord[]>([]);
const loading = ref(false);

const channelFilter = ref<number | null>(null);
const statusFilter = ref<string | null>(null);
const channelOptions = ref<Array<{ label: string; value: number }>>([]);

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
  onUpdatePage(p: number) {
    pagination.page = p;
    load();
  },
  onUpdatePageSize(s: number) {
    pagination.pageSize = s;
    pagination.page = 1;
    load();
  }
});

async function load() {
  loading.value = true;
  try {
    const r = await getNotifyRecords({
      page: pagination.page,
      page_size: pagination.pageSize,
      channel: channelFilter.value || undefined,
      status: statusFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载发送记录失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadChannels() {
  try {
    const r = await getNotifyChannels({ page_size: 500 });
    channelOptions.value = (r.data?.list || []).map(x => ({
      label: x.name,
      value: x.id
    }));
  } catch {
    message("加载渠道列表失败", { type: "error" });
  }
}

function search() {
  pagination.page = 1;
  load();
}

function formatTime(v: string) {
  return v ? v.replace("T", " ").slice(0, 19) : "-";
}

const columns: DataTableColumns<NotifyRecord> = [
  {
    title: "渠道",
    key: "channel_name",
    width: 140,
    render: row => row.channel_name || "-"
  },
  {
    title: "标题",
    key: "title",
    minWidth: 200,
    render: row =>
      h(
        NEllipsis,
        { tooltip: { trigger: "hover" } },
        { default: () => row.title || "-" }
      )
  },
  {
    title: "状态",
    key: "status",
    width: 90,
    align: "center",
    render: row =>
      h(
        NTag,
        {
          size: "small",
          type: row.status === "success" ? "success" : "error"
        },
        { default: () => (row.status === "success" ? "成功" : "失败") }
      )
  },
  {
    title: "错误信息",
    key: "error",
    minWidth: 200,
    render: row =>
      row.error
        ? h(
            NEllipsis,
            { tooltip: { trigger: "hover" } },
            { default: () => row.error }
          )
        : "-"
  },
  {
    title: "来源",
    key: "source",
    width: 140,
    render: row => row.source || "-"
  },
  {
    title: "时间",
    key: "created_at",
    width: 170,
    render: row => formatTime(row.created_at)
  }
];

onMounted(() => {
  load();
  loadChannels();
});
</script>

<template>
  <div class="panel">
    <div class="toolbar">
      <n-select
        v-model:value="channelFilter"
        clearable
        filterable
        size="small"
        placeholder="渠道"
        style="width: 180px"
        :options="channelOptions"
        @update:value="search"
      />
      <n-select
        v-model:value="statusFilter"
        clearable
        size="small"
        placeholder="状态"
        style="width: 120px"
        :options="[
          { label: '成功', value: 'success' },
          { label: '失败', value: 'failed' }
        ]"
        @update:value="search"
      />
      <n-button size="small" @click="search">查询</n-button>
    </div>

    <n-data-table
      remote
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      striped
    />
  </div>
</template>

<style scoped>
.panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

/* 表格与系统用户页一致：small 尺寸 + 12px 字号，撑满卡片到底部 */
.panel :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.panel :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>
