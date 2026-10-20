<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { NAlert } from "naive-ui";
import { message } from "@/utils/message";
import { IconifyIconOnline } from "@/components/ReIcon";
import { getModels, type AssetModel } from "@/api/cmdb";
import {
  createResource,
  deleteResource,
  getResources,
  type SecretResource
} from "@/api/secret";
import { resourceMeta } from "../resourceMeta";

defineOptions({ name: "SecretResourcePanel" });

/** 密钥列表「关联资源」跳转进来时提示正在为哪个密钥接入模型 */
const props = defineProps<{
  presetSecretId?: number | null;
  presetSecretName?: string;
}>();

const router = useRouter();

// ---------------- 数据 ----------------

const models = ref<AssetModel[]>([]);
const modelsLoading = ref(false);
/** 模型 id → 已接入的资源记录 */
const resourceMap = ref<Record<number, SecretResource>>({});

async function loadModels() {
  modelsLoading.value = true;
  try {
    const r = await getModels();
    models.value = r.data || [];
  } catch {
    models.value = [];
  } finally {
    modelsLoading.value = false;
  }
}

async function loadResources() {
  try {
    const r = await getResources({ page_size: 500 });
    const map: Record<number, SecretResource> = {};
    (r.data?.list || []).forEach(res => {
      map[res.model] = res;
    });
    resourceMap.value = map;
  } catch {
    resourceMap.value = {};
  }
}

// ---------------- 筛选 ----------------

const groupFilter = ref<string>("all");
const search = ref("");
const statusFilter = ref<"all" | "onboarded" | "pending">("all");

/** 模型分组选项（来自模型自身的 group/group_name） */
const groups = computed(() => {
  const map = new Map<number, string>();
  models.value.forEach(m => {
    if (m.group != null && m.group_name) map.set(m.group, m.group_name);
  });
  return [...map.entries()].map(([id, name]) => ({ id, name }));
});

const filteredModels = computed(() => {
  const kw = search.value.trim().toLowerCase();
  return models.value.filter(m => {
    if (groupFilter.value !== "all" && String(m.group) !== groupFilter.value)
      return false;
    if (statusFilter.value !== "all") {
      const on = !!resourceMap.value[m.id];
      if (statusFilter.value === "onboarded" && !on) return false;
      if (statusFilter.value === "pending" && on) return false;
    }
    if (
      kw &&
      !m.name.toLowerCase().includes(kw) &&
      !m.code.toLowerCase().includes(kw)
    )
      return false;
    return true;
  });
});

// ---------------- 接入 / 移出 / 配置跳转 ----------------

const actingId = ref<number | null>(null);

async function onboard(m: AssetModel) {
  actingId.value = m.id;
  try {
    await createResource(m.id);
    message(`已接入「${m.name}」，可到凭证列表配置凭证`, { type: "success" });
    loadResources();
  } catch (e: any) {
    message(e?.message || "接入失败", { type: "error" });
  } finally {
    actingId.value = null;
  }
}

/** 有凭证绑定时的强制移出确认 */
const forceModal = ref(false);
const forceTarget = ref<SecretResource | null>(null);
const forceError = ref("");
const removing = ref(false);

async function removeResource(row: SecretResource, force = false) {
  removing.value = true;
  try {
    await deleteResource(row.id, force);
    message("已移出", { type: "success" });
    forceModal.value = false;
    loadResources();
  } catch (e: any) {
    const msg = e?.message || "移出失败";
    if (!force) {
      // 有凭证绑定等场景：透出后端提示并给出强制移出确认
      forceTarget.value = row;
      forceError.value = msg;
      forceModal.value = true;
    } else {
      message(msg, { type: "error" });
    }
  } finally {
    removing.value = false;
  }
}

/**
 * 跳密钥列表并激活对应模型页签；
 * 预选值暂存 sessionStorage（与密钥列表页约定同一 key），避免带 query 产生重复页签
 */
function gotoConfig(m: AssetModel) {
  sessionStorage.setItem(
    "secret-list-preset",
    JSON.stringify({ model_id: m.id })
  );
  router.push("/secret/list");
}

onMounted(() => {
  loadModels();
  loadResources();
});
</script>

<template>
  <div class="resource-panel">
    <n-alert
      v-if="props.presetSecretId"
      type="info"
      :show-icon="true"
      class="preset-tip"
    >
      正在为凭证「{{
        props.presetSecretName || `#${props.presetSecretId}`
      }}」接入模型：在此接入模型后，到「凭证列表」对应模型页签配置凭证。
    </n-alert>

    <!-- 筛选工具条 -->
    <div class="filter-bar">
      <n-tabs
        v-model:value="groupFilter"
        type="line"
        size="small"
        class="group-tabs"
      >
        <n-tab name="all" tab="全部" />
        <n-tab
          v-for="g in groups"
          :key="g.id"
          :name="String(g.id)"
          :tab="g.name"
        />
      </n-tabs>
      <div class="filter-right">
        <n-input
          v-model:value="search"
          clearable
          size="small"
          placeholder="搜索模型名称 / 标识"
          class="f-search"
        >
          <template #prefix>
            <IconifyIconOnline icon="ri:search-line" width="14" />
          </template>
        </n-input>
        <n-radio-group v-model:value="statusFilter" size="small">
          <n-radio-button value="all">全部</n-radio-button>
          <n-radio-button value="onboarded">已接入</n-radio-button>
          <n-radio-button value="pending">未接入</n-radio-button>
        </n-radio-group>
      </div>
    </div>

    <!-- 卡片网格：右上角小按钮操作 -->
    <n-spin :show="modelsLoading" class="grid-spin">
      <div v-if="filteredModels.length" class="card-grid">
        <div
          v-for="m in filteredModels"
          :key="m.id"
          class="model-card"
          :class="{ onboarded: resourceMap[m.id], acting: actingId === m.id }"
        >
          <div class="card-status" :class="{ on: resourceMap[m.id] }">
            <span class="status-dot" />
            {{ resourceMap[m.id] ? "已接入" : "未接入" }}
          </div>

          <div class="card-head">
            <div
              class="card-icon"
              :style="{
                background: resourceMeta(m.code).bg,
                color: resourceMeta(m.code).color
              }"
            >
              <IconifyIconOnline :icon="resourceMeta(m.code).icon" width="24" />
            </div>
            <div class="card-titles">
              <div class="card-title" :title="m.name">{{ m.name }}</div>
              <div class="card-sub">
                {{ m.code
                }}<template v-if="m.group_name"> · {{ m.group_name }}</template>
              </div>
            </div>
          </div>

          <div class="card-stats">
            <span class="card-stat">
              <IconifyIconOnline icon="ri:stack-line" width="13" />
              {{ m.instance_count ?? 0 }} 实例
            </span>
            <span class="card-stat">
              <IconifyIconOnline icon="ri:key-2-line" width="13" />
              {{ resourceMap[m.id]?.binding_count ?? 0 }} 凭证
            </span>
            <!-- 操作图标：与 CMDB 订阅页模型卡片同一套写法 -->
            <div class="card-actions">
              <n-tooltip v-if="!resourceMap[m.id]">
                <template #trigger>
                  <n-button
                    quaternary
                    circle
                    size="small"
                    type="primary"
                    :loading="actingId === m.id"
                    @click="onboard(m)"
                  >
                    <n-icon>
                      <IconifyIconOnline icon="ri:link" />
                    </n-icon>
                  </n-button>
                </template>
                接入凭证管理
              </n-tooltip>
              <template v-else>
                <n-tooltip>
                  <template #trigger>
                    <n-button
                      quaternary
                      circle
                      size="small"
                      type="primary"
                      @click="gotoConfig(m)"
                    >
                      <n-icon>
                        <IconifyIconOnline icon="ri:key-2-line" />
                      </n-icon>
                    </n-button>
                  </template>
                  配置凭证
                </n-tooltip>
                <n-tooltip>
                  <template #trigger>
                    <n-button
                      quaternary
                      circle
                      size="small"
                      type="error"
                      @click="removeResource(resourceMap[m.id])"
                    >
                      <n-icon>
                        <IconifyIconOnline icon="ri:delete-bin-6-line" />
                      </n-icon>
                    </n-button>
                  </template>
                  移出凭证管理
                </n-tooltip>
              </template>
            </div>
          </div>
        </div>
      </div>
      <n-empty
        v-else-if="!modelsLoading"
        description="没有匹配的模型"
        class="empty"
      />
    </n-spin>

    <!-- 强制移出确认 -->
    <n-modal
      v-model:show="forceModal"
      preset="card"
      title="移出确认"
      style="width: 480px"
    >
      <n-alert type="warning" :show-icon="true" class="force-tip">
        {{ forceError }}
      </n-alert>
      <p class="force-text">
        强制移出将一并清除模型「{{
          forceTarget?.model_name || `#${forceTarget?.model}`
        }}」的全部凭证绑定，是否继续？
      </p>
      <template #footer>
        <div class="dialog-footer">
          <n-button @click="forceModal = false">取消</n-button>
          <n-button
            type="error"
            :loading="removing"
            @click="forceTarget && removeResource(forceTarget, true)"
          >
            强制移出
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.resource-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
}

.preset-tip {
  flex-shrink: 0;
  margin-bottom: 12px;
}

/* ---------------- 筛选条 ---------------- */

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.group-tabs {
  flex: 1;
  min-width: 0;
}

.group-tabs :deep(.n-tabs-nav) {
  line-height: 1.5;
}

.filter-right {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
}

.f-search {
  width: 220px;
}

/* ---------------- 卡片网格 ---------------- */

.grid-spin {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.grid-spin :deep(.n-spin-content) {
  height: 100%;
}

.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 16px;
  padding-bottom: 8px;
}

.model-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  background: var(--el-bg-color, #fff);
  border: 1px solid #efeff5;
  border-radius: 8px;
  transition:
    box-shadow 0.2s,
    transform 0.2s,
    border-color 0.2s;
}

/* hover 不用深色描边：仅阴影 + 浮起 */
.model-card:hover {
  box-shadow: 0 4px 16px rgb(0 0 0 / 8%);
  transform: translateY(-2px);
}

/* 已接入卡片：主题色的浅色描边 */
.model-card.onboarded {
  border-color: var(--el-color-primary-light-5, #a0c4ff);
}

/* 接入中：弱化显示 */
.model-card.acting {
  opacity: 0.6;
}

/* 接入状态：卡片右上角 */
.card-status {
  position: absolute;
  top: 12px;
  right: 14px;
  display: flex;
  gap: 5px;
  align-items: center;
  font-size: 12px;
  color: #a8abb2;
}

.status-dot {
  width: 6px;
  height: 6px;
  background: #c9cdd4;
  border-radius: 50%;
}

.card-status.on {
  color: #18a058;
}

.card-status.on .status-dot {
  background: #18a058;
}

.card-head {
  display: flex;
  gap: 12px;
  align-items: center;
  min-width: 0;
  /* 给右上角状态标识留出空间 */
  padding-right: 56px;
}

.card-icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 48px;
  height: 48px;
  border-radius: 12px;
}

.card-titles {
  min-width: 0;
}

.card-title {
  overflow: hidden;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-sub {
  margin-top: 2px;
  overflow: hidden;
  font-size: 12px;
  color: #a8abb2;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.card-stats {
  display: flex;
  gap: 16px;
  align-items: center;
  font-size: 12px;
  color: #606266;
}

.card-stat {
  display: flex;
  gap: 4px;
  align-items: center;
}

/* 操作图标按钮：统计行右侧，与 CMDB 订阅页模型卡片一致 */
.card-actions {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-left: auto;
}

.card-actions .n-icon {
  font-size: 17px;
}

.empty {
  padding: 64px 0;
}

/* ---------------- 弹窗 ---------------- */

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

.force-tip {
  margin-bottom: 12px;
}

.force-text {
  margin: 0;
  font-size: 13px;
}

@media (width <= 640px) {
  .card-grid {
    grid-template-columns: 1fr;
  }
}
</style>
