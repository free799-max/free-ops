<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { IconifyIconOnline } from "@/components/ReIcon";
import { message } from "@/utils/message";
import { useUserStoreHook } from "@/store/modules/user";
import {
  createSubscription,
  deleteSubscription,
  getModels,
  getSubscriptions,
  subscribeModel,
  unsubscribeModel,
  type AssetModel
} from "@/api/cmdb";
import { getRoles } from "@/api/system";
import { refreshAssetMenus } from "@/router/assetsMenu";
import { modelIconColor } from "../models/modelIcons";

defineOptions({ name: "CmdbSubscriptions" });

const router = useRouter();
const models = ref<AssetModel[]>([]);
const loading = ref(false);
const actingId = ref<number | null>(null);

const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

const subscribedModels = computed(() => models.value.filter(m => m.subscribed));

/** 已订阅模型按分组展示 */
const groupedSubscribed = computed(() => {
  const groups: Array<{ name: string; items: AssetModel[] }> = [];
  for (const m of subscribedModels.value) {
    const name = m.group_name || "未分组";
    let g = groups.find(x => x.name === name);
    if (!g) {
      g = { name, items: [] };
      groups.push(g);
    }
    g.items.push(m);
  }
  return groups;
});

/** 全部模型按分组展示 */
const groupedModels = computed(() => {
  const groups: Array<{ name: string; items: AssetModel[] }> = [];
  for (const m of models.value) {
    const name = m.group_name || "未分组";
    let g = groups.find(x => x.name === name);
    if (!g) {
      g = { name, items: [] };
      groups.push(g);
    }
    g.items.push(m);
  }
  return groups;
});

async function load() {
  loading.value = true;
  try {
    const res = await getModels();
    models.value = res.data || [];
  } catch {
    message("加载模型列表失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function subscribe(m: AssetModel) {
  actingId.value = m.id;
  try {
    await subscribeModel(m.id);
    message(`已订阅「${m.name}」`, { type: "success" });
    await load();
    await refreshAssetMenus();
  } catch (e: any) {
    message(e?.message || "订阅失败", { type: "error" });
  } finally {
    actingId.value = null;
  }
}

async function unsubscribe(m: AssetModel) {
  actingId.value = m.id;
  try {
    await unsubscribeModel(m.id);
    message(`已取消订阅「${m.name}」`, { type: "success" });
    await load();
    await refreshAssetMenus();
  } catch (e: any) {
    message(e?.message || "取消订阅失败", { type: "error" });
  } finally {
    actingId.value = null;
  }
}

function goModel(m: AssetModel) {
  router.push(`/assets/model/${m.code}`);
}

/** 取消订阅按钮的悬浮提示：本人订阅可取消，其余说明原因 */
function unsubscribeTip(m: AssetModel) {
  if (m.subscribe_source === "self") return "取消订阅";
  if (m.subscribe_source === "role")
    return "角色订阅，由管理员分配，无法自行取消";
  return "超级管理员默认可见全部模型";
}

// ---------------- 管理员：按模型管理角色订阅 ----------------

const drawerShow = ref(false);
const drawerModel = ref<AssetModel | null>(null);
const drawerLoading = ref(false);
const drawerDirty = ref(false);
const subRows = ref<any[]>([]);
const roleList = ref<any[]>([]);
const roleKeyword = ref("");
const roleToggling = ref<number | null>(null);

function roleSubRow(roleId: number) {
  return subRows.value.find(r => r.role === roleId);
}

/** 已订阅角色排前面，支持按名称/编码搜索，角色再多也能快速定位 */
const filteredRoles = computed(() => {
  const kw = roleKeyword.value.trim().toLowerCase();
  const list = kw
    ? roleList.value.filter(
        r =>
          r.name?.toLowerCase().includes(kw) ||
          r.code?.toLowerCase().includes(kw)
      )
    : roleList.value;
  return [...list].sort(
    (a, b) => Number(!!roleSubRow(b.id)) - Number(!!roleSubRow(a.id))
  );
});

const subscribedRoleCount = computed(
  () => subRows.value.filter(r => r.role).length
);

async function loadSubs() {
  const res = await getSubscriptions({ model: drawerModel.value!.id });
  subRows.value = res.data || [];
}

async function openManage(m: AssetModel) {
  drawerModel.value = m;
  drawerShow.value = true;
  drawerDirty.value = false;
  roleKeyword.value = "";
  drawerLoading.value = true;
  try {
    if (!roleList.value.length) {
      const r = await getRoles({ page_size: 500 });
      roleList.value = r.data?.list || [];
    }
    await loadSubs();
  } catch {
    message("加载订阅信息失败", { type: "error" });
  } finally {
    drawerLoading.value = false;
  }
}

/** 变更后刷新抽屉与卡片；改动可能影响当前用户菜单，统一刷新 */
async function afterMutation() {
  drawerDirty.value = true;
  await Promise.all([loadSubs(), load()]);
}

async function toggleRole(role: any, val: boolean) {
  roleToggling.value = role.id;
  try {
    if (val) {
      await createSubscription({ model: drawerModel.value!.id, role: role.id });
      message(`已为角色「${role.name}」订阅`, { type: "success" });
    } else {
      const row = roleSubRow(role.id);
      if (row) await deleteSubscription(row.id);
      message(`已取消角色「${role.name}」的订阅`, { type: "success" });
    }
    await afterMutation();
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  } finally {
    roleToggling.value = null;
  }
}

function onDrawerClose() {
  // 管理员可能改动了自己所在角色的订阅，关闭时统一刷新动态菜单
  if (drawerDirty.value) refreshAssetMenus();
}

onMounted(load);
</script>

<template>
  <div class="subs-layout">
    <div class="panel subs-panel">
      <div class="panel-header">
        <b>已订阅的模型</b>
        <span class="subs-count">{{ subscribedModels.length }}</span>
      </div>
      <div class="subs-list">
        <template v-if="subscribedModels.length">
          <div v-for="g in groupedSubscribed" :key="g.name" class="subs-group">
            <div class="subs-group-name">{{ g.name }}</div>
            <div
              v-for="m in g.items"
              :key="m.code"
              class="subs-item"
              @click="goModel(m)"
            >
              <div class="subs-icon-box">
                <IconifyIconOnline
                  :icon="m.icon || 'ri:database-2-line'"
                  class="subs-icon"
                  :style="{ color: modelIconColor(m.icon) }"
                />
              </div>
              <div class="subs-info">
                <div class="subs-name">{{ m.name }}</div>
                <div class="subs-meta">实例 {{ m.instance_count }}</div>
              </div>
            </div>
          </div>
        </template>
        <n-empty v-else description="暂未订阅任何模型" class="empty" />
      </div>
    </div>

    <div class="panel cards-panel">
      <div class="panel-header">
        <b>全部模型</b>
      </div>
      <div class="cards-body">
        <div v-for="g in groupedModels" :key="g.name" class="model-group">
          <div class="group-name">{{ g.name }}</div>
          <div class="card-grid">
            <n-card
              v-for="m in g.items"
              :key="m.code"
              class="model-card"
              size="small"
              hoverable
              :content-style="{ padding: '8px 10px' }"
            >
              <div class="card-head">
                <div class="card-icon-box">
                  <IconifyIconOnline
                    :icon="m.icon || 'ri:database-2-line'"
                    class="card-icon"
                    :style="{ color: modelIconColor(m.icon) }"
                  />
                </div>
                <div class="card-titles">
                  <div class="card-name">{{ m.name }}</div>
                  <div class="card-code">{{ m.code }}</div>
                </div>
              </div>
              <div class="card-foot">
                <span class="card-count">实例 {{ m.instance_count }}</span>
                <div class="card-actions">
                  <n-tooltip v-if="!m.subscribed">
                    <template #trigger>
                      <n-button
                        quaternary
                        circle
                        size="small"
                        type="primary"
                        :disabled="!m.view_grant"
                        :loading="actingId === m.id"
                        @click="subscribe(m)"
                      >
                        <n-icon>
                          <IconifyIconOnline icon="ri:add-line" />
                        </n-icon>
                      </n-button>
                    </template>
                    {{
                      m.view_grant
                        ? "订阅"
                        : "无查看权限，请联系管理员在「权限管理」中授予"
                    }}
                  </n-tooltip>
                  <n-tooltip v-else>
                    <template #trigger>
                      <n-popconfirm
                        :disabled="m.subscribe_source !== 'self'"
                        @positive-click="unsubscribe(m)"
                      >
                        <template #trigger>
                          <n-button
                            quaternary
                            circle
                            size="small"
                            type="error"
                            :disabled="m.subscribe_source !== 'self'"
                          >
                            <n-icon>
                              <IconifyIconOnline icon="ri:subtract-line" />
                            </n-icon>
                          </n-button>
                        </template>
                        确认取消订阅「{{ m.name }}」？
                      </n-popconfirm>
                    </template>
                    {{ unsubscribeTip(m) }}
                  </n-tooltip>
                  <n-tooltip v-if="isAdmin">
                    <template #trigger>
                      <n-button
                        quaternary
                        circle
                        size="small"
                        type="info"
                        @click="openManage(m)"
                      >
                        <n-icon>
                          <IconifyIconOnline icon="ri:settings-3-line" />
                        </n-icon>
                      </n-button>
                    </template>
                    管理订阅
                  </n-tooltip>
                </div>
              </div>
            </n-card>
          </div>
        </div>
        <n-empty
          v-if="!models.length && !loading"
          description="暂无模型"
          class="empty"
        />
      </div>
    </div>

    <n-drawer
      v-model:show="drawerShow"
      :width="440"
      @after-leave="onDrawerClose"
    >
      <n-drawer-content closable>
        <template #header> 订阅管理 - {{ drawerModel?.name ?? "" }} </template>

        <div class="drawer-toolbar">
          <n-tooltip :style="{ maxWidth: '320px' }">
            <template #trigger>
              <n-icon class="drawer-help-icon">
                <IconifyIconOnline icon="ri:information-line" />
              </n-icon>
            </template>
            为角色订阅「{{
              drawerModel?.name
            }}」后，该角色下的所有用户都能查看此模型的数据，模型会出现在他们的「资产数据」菜单中。用户个人的订阅由用户自己在模型订阅页操作，无需在此管理。
          </n-tooltip>
          <n-input
            v-model:value="roleKeyword"
            size="small"
            clearable
            placeholder="搜索角色名称 / 编码"
          />
          <span class="drawer-count">
            已订阅 {{ subscribedRoleCount }} / {{ roleList.length }}
          </span>
        </div>

        <n-spin :show="drawerLoading">
          <div class="role-list">
            <template v-if="filteredRoles.length">
              <div
                v-for="role in filteredRoles"
                :key="role.id"
                class="drawer-row"
                :class="{ 'is-subbed': !!roleSubRow(role.id) }"
              >
                <div class="drawer-row-info">
                  <div class="drawer-row-name">{{ role.name }}</div>
                  <div class="drawer-row-code">{{ role.code }}</div>
                </div>
                <n-switch
                  size="small"
                  :value="!!roleSubRow(role.id)"
                  :loading="roleToggling === role.id"
                  @update:value="v => toggleRole(role, v)"
                />
              </div>
            </template>
            <n-empty
              v-else
              :description="roleKeyword ? '没有匹配的角色' : '暂无角色'"
              size="small"
              class="empty"
            />
          </div>
        </n-spin>
      </n-drawer-content>
    </n-drawer>
  </div>
</template>

<style scoped>
.subs-layout {
  display: flex;
  gap: 16px;
  /* 60px 导航栏 + 内容区上下 padding，底部留出 16px 空间 */
  height: calc(100vh - 60px - 28px);
}

.panel {
  display: flex;
  flex-direction: column;
  padding: 20px;
  background: var(--bg-card);
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.subs-panel {
  flex-shrink: 0;
  width: 240px;
}

.cards-panel {
  flex: 1;
  min-width: 0;
}

.panel-header {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
  color: var(--text-primary);
}

.subs-count {
  font-size: 12px;
  color: #909399;
}

/* 负外边距抵消面板的 20px 内边距，滚动条就贴到面板右边缘；
   再用等量 padding 把内容推回原位，内容宽度和原来完全一致 */
.subs-list {
  flex: 1;
  min-height: 0;
  padding-right: 20px;
  margin-right: -20px;
  overflow-y: auto;
}

.subs-group {
  margin-bottom: 8px;
}

.subs-group-name {
  margin: 4px 4px 6px;
  font-size: 12px;
  font-weight: 600;
  color: #909399;
}

.subs-item {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 6px 12px;
  margin-bottom: 2px;
  cursor: pointer;
  border-radius: 8px;
  transition: background 0.15s;
}

.subs-item:hover {
  background: var(--primary-light);
}

.subs-icon-box {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  background: #f4f5f9;
  border-radius: 8px;
}

.subs-icon {
  font-size: 18px;
}

.subs-info {
  flex: 1;
  min-width: 0;
}

.subs-name {
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 600;
  white-space: nowrap;
}

.subs-meta {
  font-size: 12px;
  color: #909399;
}

/* 同 .subs-list：滚动条贴到面板右边缘（右侧面板一起改，避免两个面板滚动条位置不一致） */
.cards-body {
  flex: 1;
  min-height: 0;
  padding-right: 20px;
  margin-right: -20px;
  overflow-y: auto;
}

.model-group {
  margin-bottom: 12px;
}

.group-name {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 700;
}

.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: 8px;
}

.card-head {
  display: flex;
  gap: 8px;
  align-items: center;
}

.card-icon-box {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  background: #f4f5f9;
  border-radius: 8px;
}

.card-icon {
  font-size: 18px;
}

.card-name {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}

.card-code {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: #909399;
  white-space: nowrap;
}

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
}

.card-actions {
  display: flex;
  gap: 6px;
  align-items: center;
}

.card-actions .n-icon {
  font-size: 17px;
}

.card-count {
  font-size: 12px;
  color: #909399;
}

.empty {
  padding: 60px 0;
}

.drawer-help-icon {
  flex-shrink: 0;
  font-size: 16px;
  color: #909399;
  cursor: help;
}

.drawer-toolbar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 8px;
}

.drawer-count {
  flex-shrink: 0;
  font-size: 12px;
  color: #909399;
}

.role-list {
  max-height: calc(100vh - 260px);
  overflow-y: auto;
}

.drawer-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 6px;
  border-bottom: 1px solid #f2f3f7;
}

.drawer-row.is-subbed {
  background: var(--primary-light);
}

.drawer-row-info {
  min-width: 0;
}

.drawer-row-name {
  overflow: hidden;
  text-overflow: ellipsis;
  font-weight: 600;
  white-space: nowrap;
}

.drawer-row-code {
  font-size: 12px;
  color: #909399;
}
</style>
