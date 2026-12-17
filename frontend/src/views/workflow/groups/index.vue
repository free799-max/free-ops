<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NDataTable,
  NForm,
  NFormItem,
  NInput,
  NModal,
  NPopconfirm,
  NSelect,
  NSpace,
  NSwitch,
  NTag,
  type DataTableColumns,
  type FormInst,
  type FormRules
} from "naive-ui";
import { message } from "@/utils/message";
import {
  getOptionUsers,
  workflowUserGroups,
  type UserGroup,
  type UserOption
} from "@/api/workflow";
import { formatTime, userLabel } from "@/views/ticket/helpers";

defineOptions({ name: "WorkflowGroups" });

const rows = ref<UserGroup[]>([]);
const loading = ref(false);
const keyword = ref("");
const userOptions = ref<Array<{ label: string; value: number }>>([]);
const rawUsers = ref<UserOption[]>([]);
const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  onUpdatePage(page: number) {
    pagination.page = page;
    load();
  },
  onUpdatePageSize(size: number) {
    pagination.pageSize = size;
    pagination.page = 1;
    load();
  }
});

const dialog = ref(false);
const saving = ref(false);
const editing = ref<UserGroup | null>(null);
const formRef = ref<FormInst | null>(null);
const form = reactive({
  name: "",
  code: "",
  description: "",
  enabled: true,
  memberIds: [] as number[],
  leaderIds: [] as number[]
});
const rules: FormRules = {
  name: { required: true, message: "请填写名称", trigger: "blur" },
  code: { required: true, message: "请填写编码", trigger: "blur" }
};

async function load() {
  loading.value = true;
  try {
    const res = await workflowUserGroups.list({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      ordering: "id"
    });
    rows.value = res.data?.list || [];
    pagination.itemCount = res.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载用户组失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadUsers() {
  try {
    const res = await getOptionUsers({ limit: 200 });
    rawUsers.value = res.data || [];
    userOptions.value = rawUsers.value.map(user => ({
      label: user.label,
      value: user.id
    }));
  } catch {
    userOptions.value = [];
  }
}

function search() {
  pagination.page = 1;
  load();
}

function openCreate() {
  editing.value = null;
  form.name = "";
  form.code = "";
  form.description = "";
  form.enabled = true;
  form.memberIds = [];
  form.leaderIds = [];
  dialog.value = true;
}

function openEdit(row: UserGroup) {
  editing.value = row;
  form.name = row.name;
  form.code = row.code;
  form.description = row.description || "";
  form.enabled = row.enabled;
  const members = row.members || [];
  form.leaderIds = members.filter(m => m.is_leader).map(m => m.user_id);
  form.memberIds = Array.from(
    new Set([...members.map(m => m.user_id), ...form.leaderIds])
  );
  dialog.value = true;
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  saving.value = true;
  try {
    const leaderSet = new Set(form.leaderIds);
    const memberSet = new Set([...form.memberIds, ...form.leaderIds]);
    const members = Array.from(memberSet).map(userId => ({
      user_id: userId,
      is_leader: leaderSet.has(userId)
    }));
    const payload = {
      name: form.name.trim(),
      code: form.code.trim(),
      description: form.description.trim(),
      enabled: form.enabled,
      members
    };
    if (editing.value) {
      await workflowUserGroups.update(editing.value.id, payload);
    } else {
      await workflowUserGroups.create(payload);
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function remove(row: UserGroup) {
  try {
    await workflowUserGroups.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const columns: DataTableColumns<UserGroup> = [
  { title: "名称", key: "name", minWidth: 140 },
  { title: "编码", key: "code", width: 140 },
  {
    title: "成员",
    key: "members",
    minWidth: 240,
    render: row =>
      (row.members || [])
        .map(m => `${m.label || userLabel(m as any)}${m.is_leader ? "(负责人)" : ""}`)
        .join("、") || "-"
  },
  {
    title: "状态",
    key: "enabled",
    width: 90,
    render: row =>
      h(
        NTag,
        { size: "small", type: row.enabled ? "success" : "default" },
        { default: () => (row.enabled ? "启用" : "停用") }
      )
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => formatTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 150,
    align: "center",
    render: row =>
      h(NSpace, { size: "small", justify: "center" }, {
        default: () => [
          h(
            NButton,
            { size: "small", quaternary: true, type: "primary", onClick: () => openEdit(row) },
            { default: () => "编辑" }
          ),
          h(
            NPopconfirm,
            { onPositiveClick: () => remove(row) },
            {
              default: () => `确认删除用户组「${row.name}」？`,
              trigger: () =>
                h(
                  NButton,
                  { size: "small", quaternary: true, type: "error" },
                  { default: () => "删除" }
                )
            }
          )
        ]
      })
  }
];

onMounted(async () => {
  await Promise.all([load(), loadUsers()]);
});
</script>

<template>
  <div class="page">
    <div class="page-header">
      <div>
        <div class="page-title">用户组</div>
        <div class="page-sub">将成员组织为用户组，作为审批人、抄送人以及工单处理组使用</div>
      </div>
      <n-space size="small">
        <n-input
          v-model:value="keyword"
          clearable
          size="small"
          placeholder="搜索用户组"
          style="width: 200px"
          @keyup.enter="search"
          @clear="search"
        />
        <n-button size="small" @click="search">查询</n-button>
        <n-button type="primary" size="small" @click="openCreate">新建用户组</n-button>
      </n-space>
    </div>

    <div class="panel">
      <n-data-table
        remote
        size="small"
        :columns="columns"
        :data="rows"
        :loading="loading"
        :pagination="pagination"
        :bordered="false"
      />
    </div>

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑用户组' : '新建用户组'"
      style="width: 600px; max-width: 95vw"
    >
      <n-form
        ref="formRef"
        :model="form"
        :rules="rules"
        size="small"
        label-placement="left"
        label-width="90px"
      >
        <n-form-item label="名称" path="name">
          <n-input v-model:value="form.name" />
        </n-form-item>
        <n-form-item label="编码" path="code">
          <n-input v-model:value="form.code" />
        </n-form-item>
        <n-form-item label="说明">
          <n-input v-model:value="form.description" />
        </n-form-item>
        <n-form-item label="成员">
          <n-select
            v-model:value="form.memberIds"
            multiple
            filterable
            :options="userOptions"
            placeholder="选择成员"
          />
        </n-form-item>
        <n-form-item label="负责人">
          <n-select
            v-model:value="form.leaderIds"
            multiple
            filterable
            :options="userOptions"
            placeholder="选择负责人（自动加入成员）"
          />
        </n-form-item>
        <n-form-item label="启用">
          <n-switch v-model:value="form.enabled" />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space justify="end">
          <n-button @click="dialog = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save">保存</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 12px;
}
.page-title {
  font-size: 18px;
  font-weight: 600;
}
.page-sub {
  margin-top: 4px;
  font-size: 12px;
  color: #8a8f99;
}
.panel {
  padding: 10px 14px;
  background: var(--n-color, #fff);
  border: 1px solid rgba(128, 128, 128, 0.14);
  border-radius: 10px;
}
</style>
