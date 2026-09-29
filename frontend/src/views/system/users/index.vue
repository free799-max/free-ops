<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createUser,
  deleteUser,
  getRoles,
  getUsers,
  updateUser,
  type SysRole,
  type SysUser
} from "@/api/system";

defineOptions({ name: "SystemUsers" });

interface UserForm {
  username: string;
  nickname: string;
  email: string;
  password: string;
  roles: number[];
  is_active: boolean;
}

const rows = ref<SysUser[]>([]);
const loading = ref(false);
const keyword = ref("");
const statusFilter = ref<string>("");

const roleList = ref<SysRole[]>([]);
const roleOptions = ref<Array<{ label: string; value: number }>>([]);

const dialog = ref(false);
const editing = ref<SysUser | null>(null);
const saving = ref(false);
const form = ref<UserForm>({
  username: "",
  nickname: "",
  email: "",
  password: "",
  roles: [],
  is_active: true
});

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
    const r = await getUsers({
      page: pagination.page,
      page_size: pagination.pageSize,
      search: keyword.value.trim() || undefined,
      is_active: statusFilter.value || undefined
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载用户列表失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadRoles() {
  try {
    const r = await getRoles({ page_size: 500 });
    roleList.value = r.data?.list || [];
    roleOptions.value = roleList.value.map(x => ({
      label: x.name,
      value: x.id
    }));
  } catch {
    message("加载角色列表失败", { type: "error" });
  }
}

function search() {
  pagination.page = 1;
  load();
}

function openCreate() {
  editing.value = null;
  form.value = {
    username: "",
    nickname: "",
    email: "",
    password: "",
    roles: [],
    is_active: true
  };
  dialog.value = true;
}

function openEdit(row: SysUser) {
  editing.value = row;
  form.value = {
    username: row.username,
    nickname: row.nickname,
    email: row.email,
    password: "",
    roles: [...(row.roles || [])],
    is_active: row.is_active
  };
  dialog.value = true;
}

async function save() {
  if (!form.value.username.trim()) {
    message("请填写用户名", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    if (editing.value) {
      const data: Record<string, any> = {
        nickname: form.value.nickname,
        email: form.value.email,
        roles: form.value.roles,
        is_active: form.value.is_active
      };
      // 密码留空则不修改
      if (form.value.password) data.password = form.value.password;
      await updateUser(editing.value.id, data);
    } else {
      await createUser({
        username: form.value.username.trim(),
        nickname: form.value.nickname,
        email: form.value.email,
        roles: form.value.roles,
        is_active: form.value.is_active,
        ...(form.value.password ? { password: form.value.password } : {})
      });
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

async function remove(row: SysUser) {
  try {
    await deleteUser(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

function formatTime(v: string) {
  return v ? v.replace("T", " ").slice(0, 19) : "-";
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

const columns: DataTableColumns<SysUser> = [
  { title: "用户名", key: "username", width: 140 },
  {
    title: "昵称",
    key: "nickname",
    width: 140,
    render: row => row.nickname || "-"
  },
  {
    title: "邮箱",
    key: "email",
    minWidth: 180,
    render: row => row.email || "-"
  },
  {
    title: "角色",
    key: "role_names",
    minWidth: 160,
    render: row =>
      row.is_superuser
        ? h(
            NTag,
            { size: "small", type: "warning" },
            { default: () => "超级管理员" }
          )
        : (row.role_names || []).length
          ? h(
              "div",
              { style: "display: flex; gap: 4px; flex-wrap: wrap;" },
              row.role_names.map(n =>
                h(NTag, { size: "small" }, { default: () => n })
              )
            )
          : "-"
  },
  {
    title: "状态",
    key: "is_active",
    width: 90,
    align: "center",
    render: row =>
      h(
        NTag,
        { size: "small", type: row.is_active ? "success" : "default" },
        { default: () => (row.is_active ? "启用" : "禁用") }
      )
  },
  {
    title: "注册时间",
    key: "date_joined",
    width: 170,
    render: row => formatTime(row.date_joined)
  },
  {
    title: "操作",
    key: "actions",
    width: 100,
    align: "center",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "编辑",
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
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => remove(row) },
          {
            default: () => `确认删除用户「${row.username}」？`,
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => "删除",
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "error",
                        disabled: row.is_superuser
                      },
                      { icon: () => h(DeleteIcon) }
                    )
                }
              )
          }
        )
      ])
  }
];

onMounted(() => {
  load();
  loadRoles();
});
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>用户管理</h2>
      <n-button type="primary" size="small" @click="openCreate">
        新建用户
      </n-button>
    </div>

    <div class="toolbar">
      <n-input
        v-model:value="keyword"
        clearable
        size="small"
        placeholder="搜索用户名 / 昵称"
        style="width: 220px"
        @keyup.enter="search"
        @clear="search"
      />
      <n-select
        v-model:value="statusFilter"
        clearable
        size="small"
        placeholder="状态"
        style="width: 120px"
        :options="[
          { label: '启用', value: 'true' },
          { label: '禁用', value: 'false' }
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

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑用户' : '新建用户'"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="用户名" :show-require-mark="true">
          <n-input
            v-model:value="form.username"
            :disabled="!!editing"
            placeholder="登录用户名"
          />
        </n-form-item>
        <n-form-item label="昵称">
          <n-input v-model:value="form.nickname" placeholder="展示名称" />
        </n-form-item>
        <n-form-item label="邮箱">
          <n-input v-model:value="form.email" placeholder="选填" />
        </n-form-item>
        <n-form-item label="角色">
          <n-select
            v-model:value="form.roles"
            multiple
            :options="roleOptions"
            placeholder="选择角色"
          />
        </n-form-item>
        <n-form-item label="状态">
          <n-switch v-model:value="form.is_active" />
        </n-form-item>
        <n-form-item :label="editing ? '重置密码' : '密码'">
          <n-input
            v-model:value="form.password"
            type="password"
            show-password-on="click"
            :placeholder="
              editing ? '留空则不修改' : '留空则使用默认密码 123456'
            "
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="dialog = false">取消</n-button>
          <n-button type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 20px;
}

.page-header h2 {
  margin-bottom: 0;
}

.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.dialog-footer {
  display: flex;
  gap: 12px;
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
