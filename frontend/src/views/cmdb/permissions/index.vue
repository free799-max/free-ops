<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from "vue";
import { NCheckbox, NSwitch, NTag } from "naive-ui";
import type { DataTableColumns } from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  getFieldPermissions,
  getModelPermissions,
  getModels,
  saveFieldPermissionsBulk,
  saveModelPermissionsBulk,
  type AssetModel
} from "@/api/cmdb";
import {
  createRole,
  deleteRole,
  getRoles,
  updateRole,
  type SysRole
} from "@/api/system";

defineOptions({ name: "CmdbPermissions" });

interface MatrixRow {
  model: AssetModel;
  can_view: boolean;
  can_add: boolean;
  can_change: boolean;
  can_delete: boolean;
}

type PermKey = "can_view" | "can_add" | "can_change" | "can_delete";

interface FieldRow {
  field: number;
  can_read: boolean;
  can_write: boolean;
}

// ---------------- 基础数据 ----------------

const roles = ref<SysRole[]>([]);
const models = ref<AssetModel[]>([]);
const modelPerms = ref<any[]>([]);
const fieldPerms = ref<any[]>([]);

const selectedRoleId = ref<number | null>(null);

const currentRole = computed(
  () => roles.value.find(r => r.id === selectedRoleId.value) || null
);

async function loadBase() {
  const [r, m, mp, fp] = await Promise.all([
    getRoles({ page_size: 500 }),
    getModels(),
    getModelPermissions(),
    getFieldPermissions()
  ]);
  roles.value = r.data?.list || [];
  models.value = m.data || [];
  modelPerms.value = mp.data || [];
  fieldPerms.value = fp.data || [];
  if (!selectedRoleId.value && roles.value.length)
    selectedRoleId.value = roles.value[0].id;
}

async function reloadRoles(keepId?: number) {
  const r = await getRoles({ page_size: 500 });
  roles.value = r.data?.list || [];
  const target = keepId ?? selectedRoleId.value;
  selectedRoleId.value = roles.value.some(x => x.id === target)
    ? target
    : (roles.value[0]?.id ?? null);
}

// ---------------- 角色增删改 ----------------

const roleModalShow = ref(false);
const roleModalMode = ref<"create" | "edit">("create");
const roleSaving = ref(false);
const roleForm = ref({ id: 0, code: "", name: "", description: "" });

function openRoleCreate() {
  roleModalMode.value = "create";
  roleForm.value = { id: 0, code: "", name: "", description: "" };
  roleModalShow.value = true;
}

function openRoleEdit(role: SysRole) {
  roleModalMode.value = "edit";
  roleForm.value = {
    id: role.id,
    code: role.code,
    name: role.name,
    description: role.description || ""
  };
  roleModalShow.value = true;
}

async function saveRole() {
  const { code, name } = roleForm.value;
  if (!code.trim() || !name.trim()) {
    message("角色编码和名称不能为空", { type: "warning" });
    return;
  }
  roleSaving.value = true;
  try {
    if (roleModalMode.value === "create") {
      const res = await createRole({
        code: code.trim(),
        name: name.trim(),
        description: roleForm.value.description.trim()
      });
      message("角色已创建", { type: "success" });
      roleModalShow.value = false;
      await reloadRoles(res.data?.id);
    } else {
      await updateRole(roleForm.value.id, {
        name: name.trim(),
        description: roleForm.value.description.trim()
      });
      message("角色已保存", { type: "success" });
      roleModalShow.value = false;
      await reloadRoles();
    }
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    roleSaving.value = false;
  }
}

async function removeRole(role: SysRole) {
  try {
    await deleteRole(role.id);
    message("角色已删除", { type: "success" });
    await reloadRoles();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

// ---------------- 操作权限矩阵 ----------------

const keyword = ref("");
const matrix = ref<MatrixRow[]>([]);
let matrixSnapshot = "[]";

function buildMatrix() {
  matrix.value = models.value.map(m => {
    const mp = modelPerms.value.find(
      p => p.role === selectedRoleId.value && p.model === m.id
    );
    return {
      model: m,
      can_view: mp?.can_view ?? false,
      can_add: mp?.can_add ?? false,
      can_change: mp?.can_change ?? false,
      can_delete: mp?.can_delete ?? false
    };
  });
  matrixSnapshot = JSON.stringify(
    matrix.value.map(({ model, ...rest }) => ({ id: model.id, ...rest }))
  );
}

watch([selectedRoleId, models, modelPerms], buildMatrix);

const matrixDirty = computed(
  () =>
    JSON.stringify(
      matrix.value.map(({ model, ...rest }) => ({ id: model.id, ...rest }))
    ) !== matrixSnapshot
);

const filteredMatrix = computed(() => {
  const kw = keyword.value.trim().toLowerCase();
  if (!kw) return matrix.value;
  return matrix.value.filter(
    r =>
      r.model.name.toLowerCase().includes(kw) ||
      r.model.code.toLowerCase().includes(kw) ||
      (r.model.group_name || "").toLowerCase().includes(kw)
  );
});

/** 某权限列在当前筛选结果下是否已全部开启 */
function columnAllOn(key: PermKey) {
  return (
    filteredMatrix.value.length > 0 && filteredMatrix.value.every(r => r[key])
  );
}

function toggleColumn(key: PermKey, on: boolean) {
  const ids = new Set(filteredMatrix.value.map(r => r.model.id));
  matrix.value.forEach(r => {
    if (ids.has(r.model.id)) r[key] = on;
  });
}

const savingMatrix = ref(false);

async function saveMatrix() {
  if (!selectedRoleId.value) return;
  savingMatrix.value = true;
  try {
    await saveModelPermissionsBulk({
      role: selectedRoleId.value,
      items: matrix.value.map(r => ({
        model: r.model.id,
        can_view: r.can_view,
        can_add: r.can_add,
        can_change: r.can_change,
        can_delete: r.can_delete
      }))
    });
    const mp = await getModelPermissions();
    modelPerms.value = mp.data || [];
    message("权限已保存", { type: "success" });
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    savingMatrix.value = false;
  }
}

function permHeader(title: string, key: PermKey) {
  return () =>
    h(
      "div",
      {
        style:
          "display: flex; gap: 6px; align-items: center; justify-content: center;"
      },
      [
        h("span", null, title),
        h(NCheckbox, {
          size: "small",
          checked: columnAllOn(key),
          "onUpdate:checked": (v: boolean) => toggleColumn(key, v)
        })
      ]
    );
}

function permSwitch(row: MatrixRow, key: PermKey) {
  return h(NSwitch, {
    size: "small",
    value: row[key],
    "onUpdate:value": (v: boolean) => {
      row[key] = v;
    }
  });
}

const matrixColumns: DataTableColumns<MatrixRow> = [
  {
    title: "模型",
    key: "model",
    minWidth: 180,
    render(row) {
      return h("span", null, [
        row.model.name,
        h(
          "span",
          {
            style:
              "font-size: 12px; color: var(--text-muted); margin-left: 6px;"
          },
          row.model.code
        )
      ]);
    }
  },
  {
    title: "分组",
    key: "group",
    width: 120,
    render(row) {
      return row.model.group_name
        ? h(
            NTag,
            { size: "small", bordered: false },
            { default: () => row.model.group_name }
          )
        : "-";
    }
  },
  {
    key: "can_view",
    width: 100,
    align: "center",
    title: permHeader("查看", "can_view"),
    render: row => permSwitch(row, "can_view")
  },
  {
    key: "can_add",
    width: 100,
    align: "center",
    title: permHeader("新增", "can_add"),
    render: row => permSwitch(row, "can_add")
  },
  {
    key: "can_change",
    width: 100,
    align: "center",
    title: permHeader("编辑", "can_change"),
    render: row => permSwitch(row, "can_change")
  },
  {
    key: "can_delete",
    width: 100,
    align: "center",
    title: permHeader("删除", "can_delete"),
    render: row => permSwitch(row, "can_delete")
  },
  {
    title: "字段权限",
    key: "actions",
    width: 100,
    align: "center",
    render(row) {
      return h(
        "a",
        {
          style: "color: var(--primary); cursor: pointer; font-size: 13px;",
          onClick: () => openFieldDrawer(row.model)
        },
        "配置"
      );
    }
  }
];

// ---------------- 字段权限抽屉 ----------------

const drawerShow = ref(false);
const drawerModel = ref<AssetModel | null>(null);
const fieldRows = ref<FieldRow[]>([]);
const savingFields = ref(false);

function openFieldDrawer(model: AssetModel) {
  drawerModel.value = model;
  fieldRows.value = (model.fields || []).map(f => {
    const fp = fieldPerms.value.find(
      p => p.role === selectedRoleId.value && p.field === f.id
    );
    return {
      field: f.id,
      can_read: fp ? fp.can_read : true, // 无配置默认可读
      can_write: fp ? fp.can_write : true // 无配置默认可写
    };
  });
  drawerShow.value = true;
}

function fieldMeta(id: number) {
  return drawerModel.value?.fields.find(f => f.id === id);
}

async function saveFields() {
  if (!selectedRoleId.value || !drawerModel.value) return;
  savingFields.value = true;
  try {
    await saveFieldPermissionsBulk({
      role: selectedRoleId.value,
      model: drawerModel.value.id,
      fields: fieldRows.value
    });
    const fp = await getFieldPermissions();
    fieldPerms.value = fp.data || [];
    message("字段权限已保存", { type: "success" });
    drawerShow.value = false;
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    savingFields.value = false;
  }
}

const fieldColumns: DataTableColumns<FieldRow> = [
  {
    title: "字段",
    key: "field",
    minWidth: 140,
    render(row) {
      const meta = fieldMeta(row.field);
      return h("span", null, [
        meta?.name ?? "",
        h(
          "span",
          {
            style:
              "font-size: 12px; color: var(--text-muted); margin-left: 4px;"
          },
          `(${meta?.code ?? ""})`
        )
      ]);
    }
  },
  {
    title: "类型",
    key: "field_type",
    width: 90,
    render(row) {
      return fieldMeta(row.field)?.field_type ?? "-";
    }
  },
  {
    title: "可读",
    key: "can_read",
    width: 80,
    align: "center",
    render(row) {
      return h(NSwitch, {
        size: "small",
        value: row.can_read,
        "onUpdate:value": (v: boolean) => {
          row.can_read = v;
        }
      });
    }
  },
  {
    title: "可写",
    key: "can_write",
    width: 80,
    align: "center",
    render(row) {
      return h(NSwitch, {
        size: "small",
        value: row.can_write,
        disabled: !row.can_read,
        "onUpdate:value": (v: boolean) => {
          row.can_write = v;
        }
      });
    }
  }
];

const AddIcon = useRenderIcon("ri:add-line");
const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");

onMounted(loadBase);
</script>

<template>
  <div class="page perm-page">
    <!-- 左侧：角色管理 -->
    <aside class="role-panel">
      <div class="role-panel-header">
        <span class="role-panel-title">角色</span>
        <n-button quaternary circle size="small" @click="openRoleCreate">
          <template #icon>
            <n-icon :component="AddIcon" />
          </template>
        </n-button>
      </div>

      <div class="role-list">
        <div
          v-for="role in roles"
          :key="role.id"
          class="role-item"
          :class="{ active: role.id === selectedRoleId }"
          @click="selectedRoleId = role.id"
        >
          <div class="role-item-main">
            <div class="role-item-name">
              <span class="ellipsis">{{ role.name }}</span>
              <n-tag v-if="role.is_builtin" size="tiny" type="info">内置</n-tag>
            </div>
            <div class="role-item-code ellipsis">{{ role.code }}</div>
          </div>
          <div class="role-item-actions" @click.stop>
            <n-button quaternary circle size="tiny" @click="openRoleEdit(role)">
              <template #icon>
                <n-icon :component="EditIcon" />
              </template>
            </n-button>
            <n-popconfirm @positive-click="removeRole(role)">
              <template #trigger>
                <n-button
                  quaternary
                  circle
                  size="tiny"
                  type="error"
                  :disabled="role.is_builtin"
                >
                  <template #icon>
                    <n-icon :component="DeleteIcon" />
                  </template>
                </n-button>
              </template>
              确认删除角色「{{ role.name }}」？
            </n-popconfirm>
          </div>
        </div>
        <n-empty v-if="!roles.length" description="暂无角色" size="small" />
      </div>

      <p class="role-panel-note">
        菜单权限请在
        <router-link to="/system/roles">系统管理 - 角色管理</router-link>
        中配置
      </p>
    </aside>

    <!-- 右侧：权限配置 -->
    <section class="perm-content">
      <template v-if="currentRole">
        <div class="page-header">
          <div class="perm-title">
            <h2>{{ currentRole.name }}</h2>
            <span class="perm-title-code">{{ currentRole.code }}</span>
          </div>
          <div class="perm-header-actions">
            <n-input
              v-model:value="keyword"
              size="small"
              clearable
              placeholder="搜索模型名称 / 编码 / 分组"
              style="width: 220px"
            />
            <n-button
              type="primary"
              size="small"
              :loading="savingMatrix"
              :disabled="!matrixDirty"
              @click="saveMatrix"
            >
              保存权限
            </n-button>
          </div>
        </div>
        <p class="note">
          「查看」决定该角色成员能否在「模型订阅」中订阅此模型（订阅后即可查看数据）；超级管理员拥有全部权限，无需配置。行内「字段权限」可逐模型配置字段读写。
        </p>

        <n-data-table
          :columns="matrixColumns"
          :data="filteredMatrix"
          :row-key="(row: MatrixRow) => row.model.id"
          striped
          flex-height
          class="matrix-table"
          size="small"
        />
      </template>
      <n-empty v-else description="请选择或创建一个角色" class="perm-empty" />
    </section>

    <!-- 角色新建/编辑弹窗 -->
    <n-modal
      v-model:show="roleModalShow"
      preset="card"
      :title="roleModalMode === 'create' ? '新建角色' : '编辑角色'"
      style="width: 380px"
    >
      <n-form label-placement="left" label-width="70">
        <n-form-item label="编码" required>
          <n-input
            v-model:value="roleForm.code"
            placeholder="如 ops"
            :disabled="roleModalMode === 'edit'"
            spellcheck="false"
          />
        </n-form-item>
        <n-form-item label="名称" required>
          <n-input v-model:value="roleForm.name" placeholder="如 运维" />
        </n-form-item>
        <n-form-item label="描述">
          <n-input
            v-model:value="roleForm.description"
            type="textarea"
            :rows="2"
            placeholder="选填"
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="roleModalShow = false">取消</n-button>
          <n-button type="primary" :loading="roleSaving" @click="saveRole">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>

    <!-- 字段权限抽屉 -->
    <n-drawer v-model:show="drawerShow" :width="440">
      <n-drawer-content :title="`字段权限 - ${drawerModel?.name ?? ''}`">
        <p class="drawer-note">
          控制角色「{{ currentRole?.name }}」对模型「{{
            drawerModel?.name
          }}」各字段的读写；无配置默认可读可写。
        </p>
        <n-data-table
          :columns="fieldColumns"
          :data="fieldRows"
          :row-key="(row: FieldRow) => row.field"
          :max-height="480"
          size="small"
        />
        <template #footer>
          <div class="dialog-footer">
            <n-button @click="drawerShow = false">取消</n-button>
            <n-button
              type="primary"
              :loading="savingFields"
              :disabled="!fieldRows.length"
              @click="saveFields"
            >
              保存字段权限
            </n-button>
          </div>
        </template>
      </n-drawer-content>
    </n-drawer>
  </div>
</template>

<style scoped>
.perm-page {
  display: flex;
  flex-direction: row;
  gap: 0;
  /* 60px 导航栏 + 内容区上下 padding，与其他页面一致底部留白 */
  height: calc(100vh - 60px - 28px);
  padding: 0;
  overflow: hidden;
}

/* 左侧角色面板 */
.role-panel {
  display: flex;
  flex-direction: column;
  width: 240px;
  min-width: 240px;
  border-right: 1px solid var(--border-color, #eef0f5);
}

.role-panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 12px 10px 16px;
}

.role-panel-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.role-list {
  flex: 1;
  padding: 0 8px;
  overflow-y: auto;
}

.role-item {
  position: relative;
  display: flex;
  align-items: center;
  padding: 8px 10px;
  margin-bottom: 2px;
  cursor: pointer;
  border-radius: 8px;
  transition: background 0.15s;
}

.role-item:hover {
  background: var(--primary-light);
}

.role-item.active {
  background: var(--primary-light);
  box-shadow: inset 2px 0 0 var(--primary);
}

.role-item-main {
  flex: 1;
  min-width: 0;
}

.role-item-name {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.role-item-code {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
}

.ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.role-item-actions {
  display: none;
  flex-shrink: 0;
}

.role-item:hover .role-item-actions {
  display: flex;
}

.role-panel-note {
  padding: 10px 16px;
  margin: 0;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
  border-top: 1px solid var(--border-color, #eef0f5);
}

.role-panel-note a {
  color: var(--primary);
  text-decoration: none;
}

/* 右侧权限区 */
.perm-content {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  padding: 14px 20px 20px;
  overflow: hidden;
}

.matrix-table {
  flex: 1;
  min-height: 0;
  margin-top: 10px;
}

.note {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--text-muted);
}

.drawer-note {
  margin: 0 0 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}

.perm-content .page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.perm-title {
  display: flex;
  gap: 8px;
  align-items: baseline;
}

.perm-title h2 {
  margin: 0;
}

.perm-title-code {
  font-size: 12px;
  color: var(--text-muted);
}

.perm-header-actions {
  display: flex;
  gap: 10px;
  align-items: center;
}

.perm-empty {
  margin-top: 120px;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>
