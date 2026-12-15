<script setup lang="ts">
import { h, onMounted, ref } from "vue";
import { NButton, NPopconfirm, NSwitch, type DataTableColumns } from "naive-ui";
import { http } from "@/utils/http";
import { message } from "@/utils/message";

defineOptions({ name: "SystemProjects" });

type R<T = any> = { code: number; message: string; data: T };

interface Member {
  id: number;
  project: number;
  project_name: string;
  user: number;
  username: string;
  nickname: string;
  can_release: boolean;
  created_at: string;
}

interface Option {
  label: string;
  value: number;
}

const rows = ref<Member[]>([]);
const projects = ref<Option[]>([]);
const users = ref<Option[]>([]);
const loading = ref(false);
const saving = ref(false);
const projectFilter = ref<number | null>(null);
const projectToAdd = ref<number | null>(null);
const usersToAdd = ref<number[]>([]);

async function loadProjects() {
  try {
    const res = await http.get<R<{ total: number; list: any[] }>, any>(
      "/api/cmdb/instances/",
      { params: { model: "project", page_size: 200 } }
    );
    projects.value = (res.data?.list || []).map(row => ({
      label: row.display_name || row.name || `#${row.id}`,
      value: row.id
    }));
  } catch {
    projects.value = [];
  }
}

async function loadUsers() {
  try {
    const res = await http.get<R<{ total: number; list: any[] }>, any>(
      "/api/users/",
      { params: { page_size: 200 } }
    );
    users.value = (res.data?.list || []).map(row => ({
      label: row.nickname ? `${row.nickname}（${row.username}）` : row.username,
      value: row.id
    }));
  } catch {
    users.value = [];
  }
}

async function load() {
  loading.value = true;
  try {
    const params: Record<string, any> = { page_size: 200 };
    if (projectFilter.value) params.project = projectFilter.value;
    const res = await http.get<R<{ total: number; list: Member[] }>, any>(
      "/api/project-members/",
      { params }
    );
    rows.value = res.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载项目成员失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function addMembers() {
  if (!projectToAdd.value || !usersToAdd.value.length) {
    message("请选择项目和用户", { type: "warning" });
    return;
  }
  saving.value = true;
  let ok = 0;
  let failed = 0;
  for (const userId of usersToAdd.value) {
    try {
      await http.post("/api/project-members/", {
        data: {
          project: projectToAdd.value,
          user: userId,
          can_release: true
        }
      });
      ok += 1;
    } catch {
      failed += 1;
    }
  }
  saving.value = false;
  usersToAdd.value = [];
  if (ok) message(`已添加 ${ok} 位成员`, { type: "success" });
  if (failed) message(`${failed} 位成员已存在或添加失败`, { type: "warning" });
  load();
}

async function toggleRelease(row: Member, value: boolean) {
  try {
    await http.request("patch", `/api/project-members/${row.id}/`, {
      data: { can_release: value }
    });
    row.can_release = value;
    message("已更新", { type: "success" });
  } catch (e: any) {
    message(e?.message || "更新失败", { type: "error" });
  }
}

async function remove(row: Member) {
  try {
    await http.request("delete", `/api/project-members/${row.id}/`);
    message("已移除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "移除失败", { type: "error" });
  }
}

const columns: DataTableColumns<Member> = [
  {
    title: "项目",
    key: "project_name",
    minWidth: 180,
    render: row => row.project_name || `#${row.project}`
  },
  {
    title: "成员",
    key: "username",
    minWidth: 180,
    render: row =>
      h("span", `${row.nickname || row.username}（${row.username}）`)
  },
  {
    title: "可发布",
    key: "can_release",
    width: 100,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.can_release,
        "onUpdate:value": (value: boolean) => toggleRelease(row, value)
      })
  },
  {
    title: "加入时间",
    key: "created_at",
    width: 170,
    render: row =>
      row.created_at ? new Date(row.created_at).toLocaleString() : "-"
  },
  {
    title: "操作",
    key: "actions",
    width: 100,
    align: "center",
    render: row =>
      h(
        NPopconfirm,
        { onPositiveClick: () => remove(row) },
        {
          trigger: () =>
            h(
              NButton,
              { size: "tiny", quaternary: true, type: "error" },
              { default: () => "移除" }
            ),
          default: () => "移除该成员？移除后无法通过 Agent 发布该项目应用。"
        }
      )
  }
];

onMounted(async () => {
  await Promise.all([loadProjects(), loadUsers()]);
  load();
});
</script>

<template>
  <div class="page mon-page">
    <div class="mon-header">
      <div>
        <h2 class="mon-title">项目成员</h2>
        <div class="mon-sub">
          成员可对所属项目的应用执行发布/回退；管理员不受项目限制
        </div>
      </div>
      <div class="mon-toolbar">
        <n-button size="small" :loading="loading" @click="load">刷新</n-button>
      </div>
    </div>

    <div class="toolbar-row">
      <n-select
        v-model:value="projectFilter"
        clearable
        filterable
        size="small"
        placeholder="按项目筛选"
        style="width: 220px"
        :options="projects"
        @update:value="load"
      />
      <n-divider vertical />
      <n-select
        v-model:value="projectToAdd"
        filterable
        size="small"
        placeholder="选择项目"
        style="width: 200px"
        :options="projects"
      />
      <n-select
        v-model:value="usersToAdd"
        multiple
        filterable
        size="small"
        placeholder="选择用户（可多选）"
        style="width: 260px"
        :options="users"
        :max-tag-count="2"
      />
      <n-button
        size="small"
        type="primary"
        :loading="saving"
        @click="addMembers"
      >
        添加成员
      </n-button>
    </div>

    <n-data-table
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :bordered="false"
      :pagination="{ pageSize: 20 }"
    >
      <template #empty>
        <div class="table-empty">
          还没有项目成员。选择项目和用户后点击「添加成员」，成员即可发布该项目的应用。
        </div>
      </template>
    </n-data-table>

    <n-alert type="info" :bordered="false">
      项目来自 CMDB 的 project
      模型；成员判断以项目实例为锚，项目改名不影响授权。
    </n-alert>
  </div>
</template>

<style scoped src="../../monitor/monitor.css"></style>

<style scoped>
.toolbar-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
</style>
