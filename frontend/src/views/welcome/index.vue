<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  CubeOutline,
  FileTrayStackedOutline,
  StarOutline,
  GitNetworkOutline,
  LayersOutline,
  LockClosedOutline,
  ArrowForwardOutline
} from "@vicons/ionicons5";
import { message } from "@/utils/message";
import { getModels, type AssetModel } from "@/api/cmdb";
import { useUserStoreHook } from "@/store/modules/user";

defineOptions({
  name: "Welcome"
});

const router = useRouter();
const userStore = useUserStoreHook();

const loading = ref(false);
const models = ref<AssetModel[]>([]);

const modelCount = computed(() => models.value.length);
const instanceCount = computed(() =>
  models.value.reduce((sum, m) => sum + (m.instance_count || 0), 0)
);
const subscribedCount = computed(
  () => models.value.filter(m => m.subscribed).length
);

const greeting = computed(() => {
  const hour = new Date().getHours();
  if (hour < 6) return "夜深了";
  if (hour < 9) return "早上好";
  if (hour < 12) return "上午好";
  if (hour < 14) return "中午好";
  if (hour < 18) return "下午好";
  return "晚上好";
});

const nickname = computed(
  () => userStore?.nickname || userStore?.username || "访客"
);

const stats = computed(() => [
  { title: "资产模型", value: modelCount.value, icon: CubeOutline },
  {
    title: "资产实例",
    value: instanceCount.value,
    icon: FileTrayStackedOutline
  },
  { title: "我的订阅", value: subscribedCount.value, icon: StarOutline }
]);

const entries = [
  {
    title: "资产数据",
    desc: "浏览与管理各模型的资产实例",
    icon: FileTrayStackedOutline,
    path: "/assets"
  },
  {
    title: "模型配置",
    desc: "定义资产模型与字段结构",
    icon: LayersOutline,
    path: "/cmdb/models"
  },
  {
    title: "关系管理",
    desc: "维护模型之间的关联关系",
    icon: GitNetworkOutline,
    path: "/cmdb/relations"
  },
  {
    title: "权限管理",
    desc: "配置角色对模型与字段的权限",
    icon: LockClosedOutline,
    path: "/cmdb/permissions"
  }
];

async function load() {
  loading.value = true;
  try {
    const res = await getModels();
    models.value = res.data || [];
  } catch {
    message("加载概览数据失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function go(path: string) {
  router.push(path);
}

onMounted(load);
</script>

<template>
  <div class="page welcome">
    <div class="hero">
      <div class="hero-title">{{ greeting }}，{{ nickname }}</div>
      <p class="hero-desc">
        欢迎使用 Free-Ops 配置管理平台，这里是你的资产概览。
      </p>
    </div>

    <n-spin :show="loading">
      <div class="cards">
        <div v-for="s in stats" :key="s.title" class="card stat-card">
          <h3>{{ s.title }}</h3>
          <div class="stat-body">
            <span class="number">{{ s.value }}</span>
            <n-icon :size="28" class="stat-icon">
              <component :is="s.icon" />
            </n-icon>
          </div>
        </div>
      </div>
    </n-spin>

    <div class="section-title">快捷入口</div>
    <div class="entry-grid">
      <div
        v-for="e in entries"
        :key="e.path"
        class="card entry-card"
        @click="go(e.path)"
      >
        <div class="entry-head">
          <n-icon :size="20" class="entry-icon">
            <component :is="e.icon" />
          </n-icon>
          <span class="entry-title">{{ e.title }}</span>
          <n-icon :size="14" class="entry-arrow">
            <ArrowForwardOutline />
          </n-icon>
        </div>
        <p class="entry-desc">{{ e.desc }}</p>
      </div>
    </div>
  </div>
</template>

<style scoped>
.welcome {
  min-height: calc(100vh - 120px);
}

.hero {
  margin-bottom: 24px;
}

.hero-title {
  font-size: 22px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}

.hero-desc {
  margin-top: 8px;
  font-size: 13px;
  color: var(--text-secondary);
}

.stat-card .stat-body {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.stat-icon {
  box-sizing: content-box;
  padding: 6px;
  color: var(--primary);
  background: var(--primary-light);
  border-radius: 8px;
}

.section-title {
  margin: 28px 0 12px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.entry-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 16px;
}

.entry-card {
  padding: 18px 20px;
  cursor: pointer;
}

.entry-head {
  display: flex;
  gap: 8px;
  align-items: center;
}

.entry-icon {
  color: var(--primary);
}

.entry-title {
  flex: 1;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.entry-arrow {
  color: var(--text-muted);
  transition: transform 0.2s ease;
}

.entry-card:hover .entry-arrow {
  color: var(--primary);
  transform: translateX(3px);
}

.entry-desc {
  margin-top: 10px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}
</style>
