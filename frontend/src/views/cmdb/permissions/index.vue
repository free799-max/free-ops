<script setup lang="ts">
import { computed, h, onMounted, ref, watch } from "vue";
import { NSwitch } from "naive-ui";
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
const roleKeyword = ref("");

const currentRole = computed(
  () => roles.value.find(r => r.id === selectedRoleId.value) || null
);

const filteredRoles = computed(() => {
  const kw = roleKeyword.value.trim().toLowerCase();
  if (!kw) return roles.value;
  return roles.value.filter(r =>
    [r.name, r.code, r.description || ""].some(v =>
      v.toLowerCase().includes(kw)
    )
  );
});

function roleInitial(name: string) {
  return name.trim().slice(0, 1).toUpperCase() || "R";
}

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

const groupPalette = [
  { color: "#4f46e5", background: "rgba(79, 70, 229, 0.09)" },
  { color: "#0284c7", background: "rgba(2, 132, 199, 0.09)" },
  { color: "#059669", background: "rgba(5, 150, 105, 0.09)" },
  { color: "#d97706", background: "rgba(217, 119, 6, 0.1)" },
  { color: "#7c3aed", background: "rgba(124, 58, 237, 0.09)" },
  { color: "#db2777", background: "rgba(219, 39, 119, 0.09)" }
];

const groupOptions = computed(() => {
  const counts = new Map<string, number>();
  models.value.forEach(m => {
    const key = m.group_name || "未分组";
    counts.set(key, (counts.get(key) || 0) + 1);
  });
  return Array.from(counts.entries()).map(([key, count], index) => ({
    key,
    label: key,
    count,
    color: groupPalette[index % groupPalette.length]
  }));
});

const activeGroup = ref("all");

function groupStyle(name?: string) {
  const key = name || "未分组";
  return (
    groupOptions.value.find(g => g.key === key)?.color || groupPalette[0]
  );
}

const filteredMatrix = computed(() => {
  const kw = keyword.value.trim().toLowerCase();
  return matrix.value.filter(r => {
    const group = r.model.group_name || "未分组";
    if (activeGroup.value !== "all" && group !== activeGroup.value)
      return false;
    if (!kw) return true;
    return (
      r.model.name.toLowerCase().includes(kw) ||
      r.model.code.toLowerCase().includes(kw) ||
      group.toLowerCase().includes(kw)
    );
  });
});

const permissionDefs: { key: PermKey; label: string }[] = [
  { key: "can_view", label: "查看" },
  { key: "can_add", label: "新增" },
  { key: "can_change", label: "编辑" },
  { key: "can_delete", label: "删除" }
];

/** 某权限列在当前筛选结果下是否已全部开启 */
function columnAllOn(key: PermKey) {
  return (
    filteredMatrix.value.length > 0 &&
    filteredMatrix.value.every(r => r[key])
  );
}

function columnSome(key: PermKey) {
  return !columnAllOn(key) && filteredMatrix.value.some(r => r[key]);
}

function toggleColumn(key: PermKey, on: boolean) {
  const ids = new Set(filteredMatrix.value.map(r => r.model.id));
  matrix.value.forEach(r => {
    if (ids.has(r.model.id)) r[key] = on;
  });
}

function setPerm(row: MatrixRow, key: PermKey, value: boolean) {
  row[key] = value;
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
const SearchIcon = useRenderIcon("ri:search-line");
const SaveIcon = useRenderIcon("ri:save-3-line");
const SettingsIcon = useRenderIcon("ri:settings-4-line");
const InfoIcon = useRenderIcon("ri:information-line");

onMounted(loadBase);
</script>

<template>
  <div class="page perm-page">
    <!-- 左侧：角色管理 -->
    <aside class="role-panel">
      <div class="role-panel-header">
        <div class="role-panel-heading">
          <span class="role-panel-title">角色列表</span>
          <span class="role-panel-subtitle">共 {{ roles.length }} 个角色</span>
        </div>
        <n-button
          type="primary"
          secondary
          size="small"
          aria-label="新建角色"
          @click="openRoleCreate"
        >
          <template #icon>
            <n-icon :component="AddIcon" />
          </template>
          新建
        </n-button>
      </div>

      <div class="role-search">
        <n-input
          v-model:value="roleKeyword"
          size="small"
          clearable
          placeholder="搜索角色名称或编码"
          aria-label="搜索角色"
        >
          <template #prefix>
            <n-icon :component="SearchIcon" />
          </template>
        </n-input>
      </div>

      <div class="role-list">
        <div
          v-for="role in filteredRoles"
          :key="role.id"
          class="role-item"
          :class="{ active: role.id === selectedRoleId }"
        >
          <button
            type="button"
            class="role-item-main"
            :aria-pressed="role.id === selectedRoleId"
            @click="selectedRoleId = role.id"
          >
            <span class="role-avatar" :class="{ active: role.id === selectedRoleId }">
              {{ roleInitial(role.name) }}
            </span>
            <span class="role-item-text">
              <span class="role-item-name">
                <span class="ellipsis">{{ role.name }}</span>
                <n-tag
                  v-if="role.is_builtin"
                  size="tiny"
                  type="info"
                  :bordered="false"
                >
                  内置
                </n-tag>
              </span>
              <span class="role-item-code ellipsis">{{ role.code }}</span>
              <span v-if="role.description" class="role-item-desc ellipsis">
                {{ role.description }}
              </span>
            </span>
          </button>
          <div class="role-item-actions" @click.stop>
            <n-button
              quaternary
              circle
              size="tiny"
              title="编辑角色"
              aria-label="编辑角色"
              @click="openRoleEdit(role)"
            >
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
                  title="删除角色"
                  aria-label="删除角色"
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
        <n-empty
          v-if="!filteredRoles.length"
          :description="roleKeyword ? '没有匹配的角色' : '暂无角色'"
          size="small"
        />
      </div>

      <div class="role-panel-note">
        <n-icon :component="InfoIcon" :size="14" />
        <span>
          菜单权限请前往
          <router-link to="/system/roles">系统管理 · 角色管理</router-link>
          配置
        </span>
      </div>
    </aside>

    <!-- 右侧：权限配置 -->
    <section class="perm-content">
      <template v-if="currentRole">
        <div class="workspace-card">
          <header class="workspace-header">
            <div class="header-main">
              <div class="role-identity">
                <div class="role-hero-avatar">
                  {{ roleInitial(currentRole.name) }}
                </div>
                <div class="identity-text">
                  <div class="role-title-row">
                    <h2>{{ currentRole.name }}</h2>
                    <n-tag
                      v-if="currentRole.is_builtin"
                      size="small"
                      type="info"
                      :bordered="false"
                    >
                      内置角色
                    </n-tag>
                    <span v-if="matrixDirty" class="dirty-badge">
                      <i />未保存
                    </span>
                  </div>
                  <div class="role-meta-row">
                    <span class="role-code">{{ currentRole.code }}</span>
                    <span class="meta-sep" />
                    <span class="role-desc">
                      {{ currentRole.description || "暂无角色描述" }}
                    </span>
                  </div>
                </div>
              </div>

              <n-button
                type="primary"
                :loading="savingMatrix"
                :disabled="!matrixDirty"
                class="save-btn"
                @click="saveMatrix"
              >
                <template #icon>
                  <n-icon :component="SaveIcon" />
                </template>
                保存权限
              </n-button>
            </div>
          </header>

          <div class="matrix-toolbar">
            <div class="toolbar-left">
              <span class="matrix-title">模型权限</span>
              <div class="group-tabs" role="group" aria-label="按模型分组筛选">
                <button
                  type="button"
                  class="group-tab"
                  :class="{ active: activeGroup === 'all' }"
                  :aria-pressed="activeGroup === 'all'"
                  @click="activeGroup = 'all'"
                >
                  全部
                  <span>{{ matrix.length }}</span>
                </button>
                <button
                  v-for="group in groupOptions"
                  :key="group.key"
                  type="button"
                  class="group-tab"
                  :class="{ active: activeGroup === group.key }"
                  :aria-pressed="activeGroup === group.key"
                  @click="activeGroup = group.key"
                >
                  <i :style="{ background: group.color.color }" />
                  {{ group.label }}
                  <span>{{ group.count }}</span>
                </button>
              </div>
            </div>
            <div class="toolbar-right">
              <span class="matrix-count">
                {{ filteredMatrix.length }} / {{ matrix.length }} 个模型
              </span>
              <n-input
                v-model:value="keyword"
                size="small"
                clearable
                placeholder="搜索模型名称 / 编码 / 分组"
                aria-label="搜索模型"
                class="model-search"
              >
                <template #prefix>
                  <n-icon :component="SearchIcon" />
                </template>
              </n-input>
            </div>
          </div>

          <div class="table-scroll">
            <table class="perm-table">
              <colgroup>
                <col />
                <col class="col-group" />
                <col v-for="item in permissionDefs" :key="item.key" class="col-perm" />
                <col class="col-action" />
              </colgroup>
              <thead>
                <tr>
                  <th class="th-model">模型</th>
                  <th class="th-group">分组</th>
                  <th
                    v-for="item in permissionDefs"
                    :key="item.key"
                    class="th-perm"
                  >
                    <div class="perm-col-head">
                      <span>{{ item.label }}</span>
                      <n-checkbox
                        size="small"
                        :checked="columnAllOn(item.key)"
                        :indeterminate="columnSome(item.key)"
                        :aria-label="`全选当前筛选结果的${item.label}权限`"
                        @update:checked="v => toggleColumn(item.key, v)"
                      />
                    </div>
                  </th>
                  <th class="th-action">字段权限</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in filteredMatrix" :key="row.model.id">
                  <td>
                    <div class="model-cell">
                      <span
                        class="model-avatar"
                        :style="groupStyle(row.model.group_name)"
                      >
                        {{ row.model.name.slice(0, 1) }}
                      </span>
                      <div class="model-text">
                        <span class="model-name">{{ row.model.name }}</span>
                        <span class="model-code">{{ row.model.code }}</span>
                      </div>
                    </div>
                  </td>
                  <td>
                    <span
                      class="group-pill"
                      :style="groupStyle(row.model.group_name)"
                    >
                      {{ row.model.group_name || "未分组" }}
                    </span>
                  </td>
                  <td
                    v-for="item in permissionDefs"
                    :key="item.key"
                    class="perm-cell"
                  >
                    <n-switch
                      size="small"
                      :value="row[item.key]"
                      :aria-label="`${row.model.name}${item.label}权限`"
                      @update:value="v => setPerm(row, item.key, v)"
                    />
                  </td>
                  <td class="action-cell">
                    <n-button
                      size="small"
                      quaternary
                      type="primary"
                      class="field-btn"
                      @click="openFieldDrawer(row.model)"
                    >
                      <template #icon>
                        <n-icon :component="SettingsIcon" />
                      </template>
                      配置
                    </n-button>
                  </td>
                </tr>
                <tr v-if="!filteredMatrix.length">
                  <td colspan="7" class="empty-row">
                    <n-empty description="没有匹配的模型" size="small" />
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </template>
      <div v-else class="empty-state">
        <n-empty description="请选择或创建一个角色">
          <template #extra>
            <n-button type="primary" secondary size="small" @click="openRoleCreate">
              新建角色
            </n-button>
          </template>
        </n-empty>
      </div>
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
    <n-drawer v-model:show="drawerShow" :width="500">
      <n-drawer-content :title="`字段权限 · ${drawerModel?.name ?? ''}`">
        <div class="drawer-note">
          <n-icon :component="InfoIcon" :size="16" />
          <span>
            控制角色「{{ currentRole?.name }}」对模型「{{
              drawerModel?.name
            }}」各字段的读写权限；未单独配置时默认可读可写。
          </span>
        </div>
        <div class="field-table-wrap">
          <n-data-table
            :columns="fieldColumns"
            :data="fieldRows"
            :row-key="(row: FieldRow) => row.field"
            :bordered="false"
            :max-height="480"
            size="small"
          />
        </div>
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
  gap: 16px;
  /* 60px 导航栏 + 内容区上下 padding，与其他页面一致底部留白 */
  height: calc(100vh - 60px - 28px);
  padding: 0;
  overflow: hidden;
  background: transparent;
  border-radius: 0;
  box-shadow: none;
}

/* 左侧角色面板 */
.role-panel {
  display: flex;
  flex-direction: column;
  width: 272px;
  min-width: 272px;
  overflow: hidden;
  background: var(--db-bg-surface);
  border: 1px solid var(--db-border-light);
  border-radius: var(--db-radius-card);
  box-shadow: var(--db-shadow-card);
}

.role-panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 16px 12px;
}

.role-panel-heading {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.role-panel-title {
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}

.role-panel-subtitle {
  font-size: 11px;
  color: var(--text-muted);
}

.role-search {
  padding: 0 14px 12px;
}

.role-search :deep(.n-input) {
  background: var(--db-bg-inset);
  border-radius: 10px;
}

.role-list {
  flex: 1;
  padding: 2px 10px 10px;
  overflow-y: auto;
}

.role-item {
  position: relative;
  display: flex;
  align-items: center;
  margin-bottom: 4px;
  border: 1px solid transparent;
  border-radius: 12px;
  transition:
    background 0.15s ease,
    border-color 0.15s ease;
}

.role-item:hover {
  background: var(--db-bg-hover);
}

.role-item.active {
  background: var(--db-primary-mist);
}

.role-item-main {
  display: flex;
  flex: 1;
  gap: 10px;
  align-items: center;
  min-width: 0;
  padding: 10px 4px 10px 10px;
  font: inherit;
  color: inherit;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 10px;
}

.role-item-main:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: -2px;
}

.role-avatar {
  display: grid;
  flex-shrink: 0;
  width: 34px;
  height: 34px;
  font-size: 13px;
  font-weight: 700;
  color: var(--text-secondary);
  background: var(--db-bg-inset);
  border: 1px solid var(--db-border-light);
  border-radius: 10px;
  place-items: center;
  transition:
    color 0.15s ease,
    background 0.15s ease;
}

.role-avatar.active {
  color: #fff;
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  border-color: transparent;
}

.role-item-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.role-item-name {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.role-item-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px;
  color: var(--text-muted);
}

.role-item-desc {
  font-size: 11px;
  color: var(--text-secondary);
}

.ellipsis {
  display: block;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.role-item-actions {
  display: flex;
  flex-shrink: 0;
  gap: 0;
  padding-right: 4px;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.role-item:hover .role-item-actions,
.role-item:focus-within .role-item-actions,
.role-item.active .role-item-actions {
  opacity: 1;
}

.role-panel-note {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 12px 16px;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--text-muted);
  background: var(--db-bg-inset);
  border-top: 1px solid var(--db-border-light);
}

.role-panel-note .n-icon {
  flex-shrink: 0;
  margin-top: 2px;
  color: var(--text-secondary);
}

.role-panel-note a {
  font-weight: 600;
  color: var(--primary);
  text-decoration: none;
}

.role-panel-note a:hover {
  text-decoration: underline;
}

/* 右侧权限工作区 */
.perm-content {
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.workspace-card {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: var(--db-bg-surface);
  border: 1px solid var(--db-border-light);
  border-radius: var(--db-radius-card);
  box-shadow: var(--db-shadow-card);
}

.workspace-header {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding: 18px 22px 16px;
  background: linear-gradient(
    135deg,
    rgba(79, 70, 229, 0.075) 0%,
    rgba(124, 58, 237, 0.035) 44%,
    rgba(255, 255, 255, 0) 78%
  );
  border-bottom: 1px solid var(--db-border-light);
}

.header-main {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  align-items: center;
  justify-content: space-between;
}

.role-identity {
  display: flex;
  gap: 13px;
  align-items: center;
  min-width: 0;
}

.role-hero-avatar {
  display: grid;
  flex-shrink: 0;
  width: 46px;
  height: 46px;
  font-size: 19px;
  font-weight: 700;
  color: #fff;
  background: linear-gradient(135deg, #4f46e5, #7c3aed);
  border-radius: 13px;
  box-shadow: 0 6px 14px rgba(79, 70, 229, 0.2);
  place-items: center;
}

.identity-text {
  min-width: 0;
}

.role-title-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.perm-page .role-title-row h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--text-primary);
  letter-spacing: -0.02em;
}

.dirty-badge {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 2px 8px;
  font-size: 11px;
  font-weight: 600;
  color: #b45309;
  background: var(--db-warning-soft);
  border-radius: 999px;
}

.dirty-badge i {
  width: 6px;
  height: 6px;
  background: var(--db-warning);
  border-radius: 50%;
}

.role-meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-top: 4px;
  font-size: 12px;
  color: var(--text-secondary);
}

.role-code {
  padding: 2px 7px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 11px;
  font-weight: 600;
  color: var(--primary);
  background: rgba(255, 255, 255, 0.7);
  border: 1px solid var(--db-primary-border);
  border-radius: 6px;
}

.meta-sep {
  width: 3px;
  height: 3px;
  background: var(--text-muted);
  border-radius: 50%;
}

.role-desc {
  max-width: 520px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.save-btn {
  min-height: 34px;
  padding: 0 16px;
  border-radius: 10px;
}

/* 筛选工具栏 */
.matrix-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 11px 20px;
  border-bottom: 1px solid var(--db-border-light);
}

.toolbar-left {
  display: flex;
  flex: 1;
  gap: 13px;
  align-items: center;
  min-width: 0;
}

.matrix-title {
  flex-shrink: 0;
  font-size: 13.5px;
  font-weight: 700;
  color: var(--text-primary);
}

.group-tabs {
  display: flex;
  gap: 2px;
  padding: 3px;
  overflow-x: auto;
  background: #f2f4f8;
  border-radius: 10px;
}

.group-tab {
  display: inline-flex;
  flex-shrink: 0;
  gap: 5px;
  align-items: center;
  padding: 5px 9px;
  font: inherit;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 7px;
  transition:
    color 0.15s ease,
    background 0.15s ease,
    box-shadow 0.15s ease;
}

.group-tab:hover {
  color: var(--text-primary);
  background: rgba(255, 255, 255, 0.6);
}

.group-tab.active {
  font-weight: 600;
  color: var(--primary);
  background: var(--bg-card);
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.08);
}

.group-tab:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: 1px;
}

.group-tab i {
  width: 6px;
  height: 6px;
  border-radius: 50%;
}

.group-tab span {
  font-size: 10.5px;
  font-variant-numeric: tabular-nums;
  opacity: 0.65;
}

.toolbar-right {
  display: flex;
  flex-shrink: 0;
  gap: 10px;
  align-items: center;
}

.matrix-count {
  font-size: 11.5px;
  color: var(--text-muted);
  white-space: nowrap;
}

.model-search {
  width: 220px;
}

.model-search :deep(.n-input) {
  background: var(--db-bg-inset);
  border-radius: 9px;
}

/* 自定义权限矩阵表格 */
.table-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
}

.perm-table {
  width: 100%;
  min-width: 840px;
  table-layout: fixed;
  border-collapse: separate;
  border-spacing: 0;
}

.perm-table .col-group {
  width: 132px;
}

.perm-table .col-perm {
  width: 94px;
}

.perm-table .col-action {
  width: 112px;
}

.perm-table th {
  position: sticky;
  top: 0;
  z-index: 2;
  padding: 10px 16px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-secondary);
  text-align: left;
  white-space: nowrap;
  background: #f8fafc;
  border-bottom: 1px solid var(--db-border-light);
}

.perm-table .th-group {
  padding-left: 8px;
}

.perm-table .th-perm,
.perm-table .th-action {
  text-align: center;
}

.perm-table td {
  padding: 9px 16px;
  font-size: 13px;
  vertical-align: middle;
  background: var(--db-bg-surface);
  border-bottom: 1px solid #f4f6fa;
  transition: background 0.12s ease;
}

.perm-table tbody tr:hover td {
  background: #fafbff;
}

.perm-table tbody tr:last-child td {
  border-bottom: none;
}

.model-cell {
  display: flex;
  gap: 10px;
  align-items: center;
  min-width: 0;
}

.model-avatar {
  display: grid;
  flex-shrink: 0;
  width: 30px;
  height: 30px;
  font-size: 12px;
  font-weight: 700;
  border-radius: 9px;
  place-items: center;
}

.model-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.model-name {
  overflow: hidden;
  font-size: 13px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--text-primary);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.model-code {
  overflow: hidden;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 10.5px;
  line-height: 1.35;
  color: var(--text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.group-pill {
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  font-size: 11px;
  font-weight: 600;
  line-height: 1.5;
  white-space: nowrap;
  border-radius: 999px;
}

.perm-col-head {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  justify-content: center;
}

.perm-col-head :deep(.n-checkbox) {
  --n-size: 14px;
  opacity: 0.5;
  transition: opacity 0.15s ease;
}

.perm-col-head:hover :deep(.n-checkbox) {
  opacity: 1;
}

.perm-cell {
  padding-right: 4px !important;
  padding-left: 4px !important;
  text-align: center;
}

.action-cell {
  padding-right: 10px !important;
  padding-left: 10px !important;
  text-align: center;
}

.field-btn {
  font-size: 12px;
  border-radius: 8px;
}

.empty-row td {
  padding: 44px 0 !important;
}

/* 字段权限抽屉 */
.drawer-note {
  display: flex;
  gap: 9px;
  align-items: flex-start;
  padding: 11px 13px;
  margin-bottom: 14px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-secondary);
  background: var(--db-primary-mist);
  border: 1px solid var(--db-primary-border);
  border-radius: 12px;
}

.drawer-note .n-icon {
  flex-shrink: 0;
  margin-top: 3px;
  color: var(--primary);
}

.field-table-wrap {
  overflow: hidden;
  border: 1px solid var(--db-border-light);
  border-radius: 12px;
}

.empty-state {
  display: grid;
  flex: 1;
  background: var(--db-bg-surface);
  border: 1px solid var(--db-border-light);
  border-radius: var(--db-radius-card);
  box-shadow: var(--db-shadow-card);
  place-items: center;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

@media (width <= 1160px) {
  .role-panel {
    width: 236px;
    min-width: 236px;
  }

  .matrix-count {
    display: none;
  }

  .role-desc {
    max-width: 340px;
  }
}

@media (width <= 920px) {
  .perm-page {
    flex-direction: column;
    height: auto;
    overflow: visible;
  }

  .role-panel {
    width: 100%;
    min-width: 0;
    max-height: 320px;
  }

  .role-list {
    max-height: 180px;
  }

  .perm-content {
    overflow: visible;
  }

  .workspace-card {
    min-height: 480px;
  }

  .table-scroll {
    max-height: 560px;
  }
}

@media (width <= 620px) {
  .workspace-header {
    padding: 16px;
  }

  .matrix-toolbar {
    padding: 10px 14px;
  }

  .toolbar-left {
    flex-wrap: wrap;
  }

  .toolbar-right {
    width: 100%;
  }

  .model-search {
    flex: 1;
    width: auto;
  }

  .role-desc {
    max-width: 210px;
  }
}
</style>
