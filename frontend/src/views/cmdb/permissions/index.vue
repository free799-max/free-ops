<script setup lang="ts">
import { computed, h, nextTick, onMounted, ref, watch } from "vue";
import { NSwitch } from "naive-ui";
import type { DataTableColumns, FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import { IconifyIconOffline } from "@/components/ReIcon";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import { modelIconColor } from "../models/modelIcons";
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
const roleFormRef = ref<FormInst | null>(null);
const roleForm = ref({ id: 0, code: "", name: "", description: "" });

const roleRules: FormRules = {
  code: [
    {
      required: true,
      trigger: ["input", "blur"],
      validator: (_, value: string) => !!value && !!value.trim(),
      message: "请输入角色编码"
    },
    {
      pattern: /^[A-Za-z0-9_-]+$/,
      trigger: ["input", "blur"],
      message: "仅支持字母、数字、下划线或中划线"
    }
  ],
  name: [
    {
      required: true,
      trigger: ["input", "blur"],
      validator: (_, value: string) => !!value && !!value.trim(),
      message: "请输入角色名称"
    }
  ]
};

function openRoleCreate() {
  roleModalMode.value = "create";
  roleForm.value = { id: 0, code: "", name: "", description: "" };
  roleModalShow.value = true;
  nextTick(() => roleFormRef.value?.restoreValidation());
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
  nextTick(() => roleFormRef.value?.restoreValidation());
}

async function saveRole() {
  try {
    await roleFormRef.value?.validate();
  } catch {
    return;
  }
  const { code, name } = roleForm.value;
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

const groupOptions = computed(() => {
  const counts = new Map<string, number>();
  models.value.forEach(m => {
    const key = m.group_name || "未分组";
    counts.set(key, (counts.get(key) || 0) + 1);
  });
  return Array.from(counts.entries()).map(([key, count]) => ({
    key,
    label: key,
    count
  }));
});

const activeGroup = ref("all");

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
    filteredMatrix.value.length > 0 && filteredMatrix.value.every(r => r[key])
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
          <span class="role-panel-subtitle">共 {{ roles.length }} 个</span>
        </div>
        <n-button
          type="primary"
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
            :title="role.description || role.code"
            @click="selectedRoleId = role.id"
          >
            <span class="role-item-text">
              <span class="role-item-name">
                <span class="ellipsis">{{ role.name }}</span>
                <n-tag v-if="role.is_builtin" size="tiny" :bordered="false">
                  内置
                </n-tag>
              </span>
              <span class="role-item-code ellipsis">
                {{ role.code
                }}<template v-if="role.description">
                  · {{ role.description }}
                </template>
              </span>
            </span>
          </button>
          <div class="role-item-actions" @click.stop>
            <n-button
              quaternary
              circle
              size="small"
              class="role-action-btn edit-btn"
              title="编辑角色"
              aria-label="编辑角色"
              @click="openRoleEdit(role)"
            >
              <template #icon>
                <n-icon :component="EditIcon" />
              </template>
            </n-button>
            <n-popconfirm
              :positive-button-props="{ size: 'tiny' }"
              :negative-button-props="{ size: 'tiny' }"
              @positive-click="removeRole(role)"
            >
              <template #trigger>
                <n-button
                  quaternary
                  circle
                  size="small"
                  class="role-action-btn delete-btn"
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
            <div class="role-identity">
              <div class="role-title-row">
                <h2>{{ currentRole.name }}</h2>
                <span class="role-code">{{ currentRole.code }}</span>
                <span v-if="matrixDirty" class="dirty-tip">未保存更改</span>
              </div>
              <p class="role-desc" :title="currentRole.description">
                {{ currentRole.description || "暂无角色描述" }}
              </p>
            </div>

            <n-button
              type="primary"
              size="small"
              :loading="savingMatrix"
              :disabled="!matrixDirty"
              @click="saveMatrix"
            >
              <template #icon>
                <n-icon :component="SaveIcon" />
              </template>
              保存权限
            </n-button>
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
                  {{ group.label }}
                  <span>{{ group.count }}</span>
                </button>
              </div>
            </div>
            <div class="toolbar-right">
              <span class="matrix-count"
                >共 {{ filteredMatrix.length }} 个模型</span
              >
              <n-input
                v-model:value="keyword"
                size="small"
                clearable
                placeholder="搜索名称 / 编码 / 分组"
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
                <col
                  v-for="item in permissionDefs"
                  :key="item.key"
                  class="col-perm"
                />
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
                      <n-checkbox
                        :checked="columnAllOn(item.key)"
                        :indeterminate="columnSome(item.key)"
                        :aria-label="`全选当前筛选结果的${item.label}权限`"
                        @update:checked="v => toggleColumn(item.key, v)"
                      />
                      <span class="perm-col-label">{{ item.label }}</span>
                    </div>
                  </th>
                  <th class="th-action">字段权限</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in filteredMatrix" :key="row.model.id">
                  <td>
                    <div class="model-cell">
                      <IconifyIconOffline
                        class="model-icon"
                        :icon="row.model.icon || 'ri:database-2-line'"
                        :style="{
                          color: modelIconColor(row.model.icon)
                        }"
                      />
                      <span class="model-name" :title="row.model.name">
                        {{ row.model.name }}
                      </span>
                      <span class="model-code" :title="row.model.code">
                        {{ row.model.code }}
                      </span>
                    </div>
                  </td>
                  <td class="group-cell">
                    {{ row.model.group_name || "未分组" }}
                  </td>
                  <td
                    v-for="item in permissionDefs"
                    :key="item.key"
                    class="perm-cell"
                  >
                    <n-checkbox
                      :checked="row[item.key]"
                      :aria-label="`${row.model.name}${item.label}权限`"
                      @update:checked="v => setPerm(row, item.key, v)"
                    />
                  </td>
                  <td class="action-cell">
                    <n-button
                      text
                      type="primary"
                      size="small"
                      @click="openFieldDrawer(row.model)"
                    >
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
            <n-button
              type="primary"
              secondary
              size="small"
              @click="openRoleCreate"
            >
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
      class="role-dialog"
      :title="roleModalMode === 'create' ? '新建角色' : '编辑角色'"
      :bordered="false"
      style="width: 420px"
      :mask-closable="false"
    >
      <n-form
        ref="roleFormRef"
        :model="roleForm"
        :rules="roleRules"
        label-placement="left"
        label-width="56"
        require-mark-placement="left"
        size="small"
      >
        <n-form-item label="编码" path="code">
          <n-input
            v-model:value="roleForm.code"
            placeholder="如 ops，创建后不可修改"
            :disabled="roleModalMode === 'edit'"
            :maxlength="64"
            spellcheck="false"
          />
        </n-form-item>
        <n-form-item label="名称" path="name">
          <n-input
            v-model:value="roleForm.name"
            placeholder="如 运维"
            :maxlength="64"
          />
        </n-form-item>
        <n-form-item label="描述" path="description">
          <n-input
            v-model:value="roleForm.description"
            type="textarea"
            :autosize="{ minRows: 3, maxRows: 5 }"
            placeholder="请输入角色职责说明（选填）"
            :maxlength="255"
            show-count
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="dialog-footer">
          <n-button size="small" @click="roleModalShow = false">
            取消
          </n-button>
          <n-button
            type="primary"
            size="small"
            :loading="roleSaving"
            @click="saveRole"
          >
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
@media (width <= 1160px) {
  .role-panel {
    width: 216px;
    min-width: 216px;
  }

  .matrix-count {
    display: none;
  }

  .role-desc {
    max-width: 420px;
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
    padding: 12px 14px;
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
    max-width: 240px;
  }
}

.perm-page {
  display: flex;
  flex-direction: row;
  gap: 14px;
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
  width: 240px;
  min-width: 240px;
  overflow: hidden;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.role-panel-header {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 14px 10px;
}

.role-panel-heading {
  display: flex;
  gap: 8px;
  align-items: baseline;
  min-width: 0;
}

.role-panel-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.role-panel-subtitle {
  font-size: 12px;
  color: var(--text-muted);
}

.role-search {
  padding: 0 12px 10px;
}

.role-list {
  flex: 1;
  padding: 0 8px 8px;
  overflow-y: auto;
}

.role-item {
  position: relative;
  display: flex;
  align-items: center;
  margin-bottom: 2px;
  border-radius: 8px;
  transition: background 0.15s;
}

.role-item:hover {
  background: var(--bg-page);
}

.role-item.active {
  background: var(--primary-light);
}

.role-item-main {
  display: flex;
  flex: 1;
  min-width: 0;
  padding: 8px 8px;
  font: inherit;
  color: inherit;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 8px;
}

.role-item-main:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: -2px;
}

.role-item-text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}

.role-item-name {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.role-item.active .role-item-name {
  font-weight: 600;
  color: var(--primary);
}

.role-item-code {
  font-size: 12px;
  color: var(--text-muted);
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
  gap: 2px;
  align-items: center;
  padding-right: 8px;
}

.role-action-btn.n-button {
  --n-width: 28px !important;
  --n-height: 28px !important;
  --n-icon-size: 17px !important;
  --n-color: transparent !important;
  --n-color-hover: transparent !important;
  --n-color-focus: transparent !important;
  --n-color-pressed: transparent !important;
  --n-color-disabled: transparent !important;
  --n-border-color: transparent !important;
  --n-border-color-hover: transparent !important;
  --n-border-color-focus: transparent !important;
  --n-border-color-pressed: transparent !important;

  width: 28px;
  height: 28px;
}

.edit-btn.n-button {
  --n-text-color: var(--primary) !important;
  --n-text-color-hover: var(--primary) !important;
  --n-text-color-focus: var(--primary) !important;
  --n-text-color-pressed: var(--primary) !important;
}

.delete-btn.n-button:not(:disabled) {
  --n-text-color: #dc2626 !important;
  --n-text-color-hover: #dc2626 !important;
  --n-text-color-focus: #dc2626 !important;
  --n-text-color-pressed: #dc2626 !important;
}

.delete-btn.n-button:disabled {
  --n-text-color-disabled: #d1d5db !important;
}

.role-panel-note {
  display: flex;
  flex-shrink: 0;
  gap: 6px;
  align-items: flex-start;
  padding: 10px 14px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
  border-top: 1px solid #eef0f4;
}

.role-panel-note .n-icon {
  flex-shrink: 0;
  margin-top: 3px;
}

.role-panel-note a {
  color: var(--primary);
  white-space: nowrap;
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
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.workspace-header {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  border-bottom: 1px solid #eef0f4;
}

.role-identity {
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
  font-size: 16px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text-primary);
}

.role-code {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 12px;
  color: var(--text-muted);
}

.dirty-tip {
  font-size: 12px;
  color: #d97706;
}

.role-desc {
  max-width: 640px;
  margin: 4px 0 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
}

/* 筛选工具栏 */
.matrix-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 18px;
  border-bottom: 1px solid #eef0f4;
}

.toolbar-left {
  display: flex;
  flex: 1;
  gap: 12px;
  align-items: center;
  min-width: 0;
}

.matrix-title {
  flex-shrink: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}

.group-tabs {
  display: flex;
  gap: 4px;
  overflow-x: auto;
}

.group-tab {
  display: inline-flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  padding: 5px 10px;
  font: inherit;
  font-size: 12px;
  color: var(--text-secondary);
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 6px;
  transition:
    color 0.15s ease,
    background 0.15s ease;
}

.group-tab:hover {
  color: var(--primary);
  background: var(--primary-light);
}

.group-tab.active {
  font-weight: 500;
  color: var(--primary);
  background: var(--primary-light);
}

.group-tab:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: 1px;
}

.group-tab span {
  font-size: 12px;
  color: var(--text-muted);
}

.group-tab.active span {
  color: var(--primary);
}

.toolbar-right {
  display: flex;
  flex-shrink: 0;
  gap: 10px;
  align-items: center;
}

.matrix-count {
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
}

.model-search {
  width: 220px;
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
  max-width: 1080px;
  margin: 0 auto;
  table-layout: fixed;
  border-spacing: 0;
  border-collapse: separate;
}

.perm-table .col-group {
  width: 120px;
}

.perm-table .col-perm {
  width: 92px;
}

.perm-table .col-action {
  width: 108px;
}

.perm-table th {
  position: sticky;
  top: 0;
  z-index: 2;
  padding: 10px 14px;
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
  text-align: left;
  white-space: nowrap;
  background: #fafbfc;
  border-bottom: 1px solid #eef0f4;
}

.perm-table .th-group,
.perm-table .th-perm,
.perm-table .th-action {
  text-align: center;
}

.perm-table td {
  height: 42px;
  padding: 8px 14px;
  font-size: 13px;
  vertical-align: middle;
  background: var(--bg-card);
  border-bottom: 1px solid #f2f4f7;
}

.empty-row td {
  padding: 44px 0 !important;
}

.perm-table tbody tr:hover td {
  background: #fafbff;
}

.perm-table tbody tr:last-child td {
  border-bottom: none;
}

.model-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}

.model-icon {
  flex-shrink: 0;
  font-size: 16px;
}

.model-name {
  flex-shrink: 0;
  max-width: 60%;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
  white-space: nowrap;
}

.model-code {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--text-muted);
  white-space: nowrap;
}

.group-cell {
  font-size: 12px;
  color: var(--text-secondary);
  text-align: center;
  white-space: nowrap;
}

.perm-col-head {
  position: relative;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.perm-col-head :deep(.n-checkbox) {
  margin-left: 0 !important;
}

.perm-col-label {
  position: absolute;
  top: 50%;
  left: calc(100% + 6px);
  white-space: nowrap;
  transform: translateY(-50%);
}

.perm-cell {
  padding-right: 4px !important;
  padding-left: 4px !important;
  text-align: center;
}

.perm-cell :deep(.n-checkbox) {
  margin-left: 0 !important;
}

.action-cell {
  text-align: center;
}

/* 字段权限抽屉 */
.drawer-note {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 10px 12px;
  margin-bottom: 12px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
  background: var(--bg-page);
  border-radius: 8px;
}

.drawer-note .n-icon {
  flex-shrink: 0;
  margin-top: 2px;
}

.field-table-wrap {
  overflow: hidden;
  border: 1px solid #eef0f4;
  border-radius: 8px;
}

.empty-state {
  display: grid;
  flex: 1;
  place-items: center;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.dialog-footer {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: flex-end;
}

:global(.role-dialog) {
  overflow: hidden;
  border-radius: 10px;
  box-shadow: var(--shadow-md);
}

:global(.role-dialog .n-card-header) {
  padding: 14px 20px;
  border-bottom: 1px solid #f2f4f7;
}

:global(.role-dialog .n-card-header__main) {
  font-size: 15px;
  font-weight: 600;
  line-height: 1.4;
  color: var(--text-primary);
}

:global(.role-dialog .n-card__content) {
  padding: 20px 20px 4px;
}

:global(.role-dialog .n-card__footer) {
  padding: 12px 20px;
  border-top: 1px solid #f2f4f7;
}

:global(.role-dialog .n-form-item-label) {
  font-size: 13px;
}
</style>
