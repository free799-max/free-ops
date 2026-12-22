<script setup lang="ts">
import { computed, h, onMounted, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns,
  type TreeOption
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { usePermissionStoreHook } from "@/store/modules/permission";
import {
  createRole,
  deleteRole,
  getRoles,
  updateRole,
  type SysRole
} from "@/api/system";

defineOptions({ name: "SystemRoles" });

interface RoleForm {
  code: string;
  name: string;
  description: string;
}

const rows = ref<SysRole[]>([]);
const loading = ref(false);

const dialog = ref(false);
const editing = ref<SysRole | null>(null);
const saving = ref(false);
const form = ref<RoleForm>({ code: "", name: "", description: "" });

async function load() {
  loading.value = true;
  try {
    const r = await getRoles({ page_size: 500 });
    rows.value = r.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载角色列表失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function openCreate() {
  editing.value = null;
  form.value = { code: "", name: "", description: "" };
  dialog.value = true;
}

function openEdit(row: SysRole) {
  editing.value = row;
  form.value = {
    code: row.code,
    name: row.name,
    description: row.description || ""
  };
  dialog.value = true;
}

async function save() {
  if (!form.value.code.trim() || !form.value.name.trim()) {
    message("请填写角色编码与名称", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    if (editing.value) {
      await updateRole(editing.value.id, {
        name: form.value.name,
        description: form.value.description
      });
    } else {
      await createRole({
        code: form.value.code.trim(),
        name: form.value.name.trim(),
        description: form.value.description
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

async function remove(row: SysRole) {
  try {
    await deleteRole(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

// ---------------- 菜单权限 ----------------

const drawerShow = ref(false);
const drawerRole = ref<SysRole | null>(null);
const checkedKeys = ref<string[]>([]);
const savingMenus = ref(false);

/**
 * 由静态路由菜单递归构建权限树：
 * 跳过 showLink:false 与无 name 的节点（无 name 时子节点提升到上级），
 * key = 路由 name（即菜单权限码），label = meta.title
 */
function buildMenuTree(menus: any[]): TreeOption[] {
  const result: TreeOption[] = [];
  menus.forEach(m => {
    if (m.meta?.showLink === false) return;
    const children = m.children?.length ? buildMenuTree(m.children) : [];
    if (!m.name) {
      result.push(...children);
      return;
    }
    result.push({
      key: m.name as string,
      label: (m.meta?.title as string) ?? (m.name as string),
      ...(children.length ? { children } : {})
    });
  });
  return result;
}

const menuTree = computed<TreeOption[]>(() =>
  buildMenuTree(usePermissionStoreHook().constantMenus as any[])
);

/** 树中全部节点 key（用于 "*" 全选的回显与保存判断） */
const allMenuKeys = computed(() => {
  const keys: string[] = [];
  const collect = (list: TreeOption[]) => {
    list.forEach(n => {
      keys.push(n.key as string);
      if (n.children?.length) collect(n.children);
    });
  };
  collect(menuTree.value);
  return keys;
});

function openMenus(row: SysRole) {
  drawerRole.value = row;
  const codes = row.menu_codes || [];
  checkedKeys.value = codes.includes("*")
    ? [...allMenuKeys.value]
    : codes.filter(c => allMenuKeys.value.includes(c));
  drawerShow.value = true;
}

async function saveMenus() {
  if (!drawerRole.value) return;
  savingMenus.value = true;
  try {
    // 全选时存 ["*"]，否则存勾选的 key 列表
    const checked = checkedKeys.value;
    const isAll =
      allMenuKeys.value.length > 0 &&
      allMenuKeys.value.every(k => checked.includes(k));
    await updateRole(drawerRole.value.id, {
      menu_codes: isAll ? ["*"] : checked
    });
    message("菜单权限已保存", { type: "success" });
    drawerShow.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    savingMenus.value = false;
  }
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");
const MenuIcon = useRenderIcon("ri:menu-2-line");

const columns: DataTableColumns<SysRole> = [
  { title: "编码", key: "code", width: 160 },
  { title: "名称", key: "name", width: 160 },
  {
    title: "描述",
    key: "description",
    minWidth: 240,
    render: row => row.description || "-"
  },
  {
    title: "内置",
    key: "is_builtin",
    width: 80,
    align: "center",
    render: row =>
      row.is_builtin
        ? h(NTag, { size: "small", type: "info" }, { default: () => "内置" })
        : "-"
  },
  {
    title: "操作",
    key: "actions",
    width: 140,
    align: "center",
    render: row =>
      h("div", { class: "action-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "菜单权限",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "info",
                  onClick: () => openMenus(row)
                },
                { icon: () => h(MenuIcon) }
              )
          }
        ),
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
            default: () => `确认删除角色「${row.name}」？`,
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => (row.is_builtin ? "内置角色不可删除" : "删除"),
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "error",
                        disabled: row.is_builtin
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

onMounted(load);
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>角色管理</h2>
      <n-button type="primary" size="small" @click="openCreate">
        新建角色
      </n-button>
    </div>

    <n-data-table
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :bordered="false"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      :title="editing ? '编辑角色' : '新建角色'"
      style="width: 480px"
    >
      <n-form label-placement="left" label-width="90px">
        <n-form-item label="编码" :show-require-mark="true">
          <n-input
            v-model:value="form.code"
            :disabled="!!editing"
            placeholder="如 ops"
          />
        </n-form-item>
        <n-form-item label="名称" :show-require-mark="true">
          <n-input v-model:value="form.name" placeholder="如 运维" />
        </n-form-item>
        <n-form-item label="描述">
          <n-input v-model:value="form.description" placeholder="选填" />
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

    <n-drawer v-model:show="drawerShow" :width="400">
      <n-drawer-content closable>
        <template #header> 菜单权限 - {{ drawerRole?.name ?? "" }} </template>
        <p class="drawer-note">
          勾选该角色可见的菜单；全部勾选等同于「全部菜单」。
          「资产数据」页中可见的模型由订阅控制，不在此配置。
        </p>
        <n-tree
          v-model:checked-keys="checkedKeys"
          checkable
          cascade
          default-expand-all
          :data="menuTree"
        />
        <template #footer>
          <div class="dialog-footer">
            <n-button @click="drawerShow = false">取消</n-button>
            <n-button type="primary" :loading="savingMenus" @click="saveMenus">
              保存
            </n-button>
          </div>
        </template>
      </n-drawer-content>
    </n-drawer>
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

.drawer-note {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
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
