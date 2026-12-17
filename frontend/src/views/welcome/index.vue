<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import {
  ArrowForwardOutline,
  CheckmarkCircleOutline,
  SearchOutline
} from "@vicons/ionicons5";
import { appModules, type AppModuleKey } from "@/config/modules";
import { IconifyIconOnline } from "@/components/ReIcon";
import { message } from "@/utils/message";

defineOptions({
  name: "Welcome"
});

type Status = "done" | "doing" | "todo";

interface ModuleFeature {
  name: string;
  status: Status;
  path?: string;
  note?: string;
}

interface PlatformModule {
  key: AppModuleKey;
  name: string;
  desc: string;
  path?: string;
  features: ModuleFeature[];
}

const router = useRouter();

const moduleMeta = Object.fromEntries(appModules.map(m => [m.key, m]));

const techStack = [
  "Vue 3",
  "TypeScript",
  "Vite",
  "Django",
  "PostgreSQL",
  "Jenkins"
];

const modules: PlatformModule[] = [
  {
    key: "cmdb",
    name: "CMDB 配置管理",
    desc: "可视化设计资产模型与字段，统一纳管资产实例、关系与权限",
    path: "/cmdb/models",
    features: [
      { name: "模型配置", status: "done", path: "/cmdb/models" },
      { name: "资产数据", status: "done", path: "/assets" },
      { name: "关系图谱", status: "done", path: "/cmdb/graph" },
      { name: "权限管理", status: "done", path: "/cmdb/permissions" },
      { name: "模型订阅", status: "done", path: "/cmdb/subscriptions" },
      { name: "数据回退", status: "done" }
    ]
  },
  {
    key: "cicd",
    name: "CI/CD 持续交付",
    desc: "流水线与服务编排、应用模板与发布，集成 Jenkins 构建部署",
    path: "/cicd/pipeline",
    features: [
      { name: "流水线", status: "done", path: "/cicd/pipeline" },
      { name: "服务编排", status: "todo" },
      { name: "应用模板", status: "done", path: "/cicd/templates" },
      { name: "应用配置", status: "done", path: "/cicd/app-config" },
      { name: "应用发布", status: "done", path: "/cicd/app-release" },
      {
        name: "部署记录",
        status: "doing",
        note: "Jenkins 构建回调与部署流水记录对接中，完成后可在发布记录中查看每次部署的完整日志。"
      },
      { name: "构建环境", status: "done", path: "/cicd/build-env" },
      { name: "平台接入", status: "done", path: "/cicd/resource-mapping" }
    ]
  },
  {
    key: "system",
    name: "系统管理",
    desc: "平台用户、角色、消息通知与操作审计的统一管理",
    features: [
      { name: "用户管理", status: "done", path: "/system/users" },
      { name: "角色管理", status: "done", path: "/system/roles" },
      { name: "通知管理", status: "done", path: "/system/notify/index" },
      {
        name: "操作审计",
        status: "doing",
        note: "CMDB 模型与实例变更的审计日志采集中，支持按操作人、模型与时间维度追溯。"
      }
    ]
  },
  {
    key: "monitor",
    name: "监控中心",
    desc: "指标接入、主机/中间件/服务监控与日志检索，告警规则配置与通知",
    features: [
      { name: "监控大盘", status: "todo" },
      { name: "指标接入", status: "todo" },
      { name: "服务器监控", status: "todo" },
      { name: "中间件监控", status: "todo" },
      { name: "服务监控", status: "todo" },
      { name: "告警管理", status: "todo" },
      { name: "日志查看", status: "todo" },
      { name: "日志监控", status: "todo" }
    ]
  },
  {
    key: "task",
    name: "任务中心",
    desc: "脚本库与批量执行，任务编排与定时调度，执行过程全程留痕",
    features: [
      { name: "任务列表", status: "doing" },
      { name: "定时任务", status: "doing" },
      { name: "批量执行", status: "doing" },
      { name: "脚本库", status: "doing" },
      { name: "任务模板", status: "doing" },
      { name: "任务编排", status: "doing" },
      { name: "执行记录", status: "doing" }
    ]
  },
  {
    key: "ticket",
    name: "工单系统",
    desc: "运维工单提交、审批与流转跟踪",
    path: "/ticket/create",
    features: [
      { name: "提交工单", status: "doing", path: "/ticket/create" },
      { name: "工单中心", status: "doing", path: "/ticket/list" },
      { name: "工单配置", status: "doing", path: "/ticket/config" },
      { name: "工单统计", status: "doing", path: "/ticket/stats" },
      { name: "审批中心", status: "doing", path: "/workflow/tasks" },
      { name: "流程管理", status: "doing", path: "/workflow/definitions" }
    ]
  }
];

const statusOrder: Record<Status, number> = { done: 0, doing: 1, todo: 2 };

const filterOptions: { value: Status | "all"; label: string }[] = [
  { value: "all", label: "全部" },
  { value: "done", label: "已完成" },
  { value: "doing", label: "进行中" },
  { value: "todo", label: "未开始" }
];

const keyword = ref("");
const filter = ref<Status | "all">("all");
const expanded = ref<Set<string>>(new Set());

const allFeatures = modules.flatMap(m => m.features);
const countOf = (status: Status) =>
  allFeatures.filter(f => f.status === status).length;

const stats = computed(() => [
  { label: "已完成", count: countOf("done"), cls: "num-done", dot: "dot-done" },
  {
    label: "进行中",
    count: countOf("doing"),
    cls: "num-doing",
    dot: "dot-doing"
  },
  { label: "未开始", count: countOf("todo"), cls: "num-todo", dot: "dot-todo" }
]);

const visibleModules = computed(() =>
  modules
    .map((m, index) => {
      const done = m.features.filter(f => f.status === "done").length;
      const doing = m.features.some(f => f.status === "doing");
      const tier = done === m.features.length ? 0 : doing || done > 0 ? 1 : 2;
      return { ...m, done, doing, tier, index };
    })
    .filter(m =>
      m.name.toLowerCase().includes(keyword.value.trim().toLowerCase())
    )
    .sort((a, b) => a.tier - b.tier || a.index - b.index)
);

function shownFeatures(m: PlatformModule) {
  const sorted = [...m.features].sort(
    (a, b) => statusOrder[a.status] - statusOrder[b.status]
  );
  return filter.value === "all"
    ? sorted
    : sorted.filter(f => f.status === filter.value);
}

const cardStyle = (key: AppModuleKey) => {
  const color = moduleMeta[key].color;
  return { "--accent": color, "--accent-soft": `${color}14` };
};

function toggleNote(key: string) {
  const next = new Set(expanded.value);
  if (next.has(key)) {
    next.delete(key);
  } else {
    next.add(key);
  }
  expanded.value = next;
}

function onFeature(m: PlatformModule, f: ModuleFeature) {
  if (f.status === "done" || f.path) {
    go(f.path);
    return;
  }
  if (f.status === "doing") {
    toggleNote(`${m.key}:${f.name}`);
    return;
  }
  message(`「${f.name}」功能规划中，敬请期待`, { type: "warning" });
}

function go(path?: string) {
  if (path) router.push(path);
}
</script>

<template>
  <div class="page welcome">
    <div class="hero">
      <div class="hero-links">
        <a
          class="hero-link"
          href="https://github.com/free799-max/free-ops"
          target="_blank"
          rel="noopener noreferrer"
          title="GitHub 项目仓库"
        >
          <IconifyIconOnline icon="simple-icons:github" width="15" />
          <span>GitHub</span>
        </a>
        <a
          class="hero-link"
          href="https://gitee.com/chengcuichao/free-ops"
          target="_blank"
          rel="noopener noreferrer"
          title="Gitee 项目仓库"
        >
          <IconifyIconOnline icon="simple-icons:gitee" width="15" />
          <span>Gitee</span>
        </a>
      </div>
      <h1 class="hero-title">FreeOps 运维平台</h1>
      <p class="hero-desc">
        以可配置 CMDB
        为核心，覆盖资产建模、持续交付、监控告警、任务调度、容器管理与工单流转等运维场景。支持可视化模型设计、细粒度权限管控与
        Jenkins
        流水线集成，帮助团队在一个平台内统一管理基础设施、应用发布与日常运维流程。
      </p>
      <div class="hero-tags">
        <span v-for="t in techStack" :key="t" class="hero-tag">{{ t }}</span>
      </div>
    </div>

    <div class="overview">
      <div class="overview-stats">
        <div v-for="s in stats" :key="s.label" class="stat">
          <span class="stat-num" :class="s.cls">{{ s.count }}</span>
          <span class="stat-label">
            <i class="dot" :class="s.dot" />{{ s.label }}
          </span>
        </div>
      </div>
      <div class="overview-side">
        <div class="legend">
          <span v-for="s in stats" :key="s.label" class="legend-item">
            <i class="dot" :class="s.dot" />{{ s.label }}
          </span>
        </div>
        <div class="controls">
          <div class="filter-seg">
            <button
              v-for="o in filterOptions"
              :key="o.value"
              class="seg-btn"
              :class="{ active: filter === o.value }"
              @click="filter = o.value"
            >
              {{ o.label }}
            </button>
          </div>
          <div class="search-box">
            <n-icon :size="14" class="search-icon">
              <SearchOutline />
            </n-icon>
            <input
              v-model="keyword"
              class="search-input"
              placeholder="搜索模块"
            />
          </div>
        </div>
      </div>
    </div>

    <div class="section-head">
      <span class="section-title">功能模块</span>
      <span class="section-tip">
        点击已完成功能可直接进入，进行中功能可查看开发备注
      </span>
    </div>

    <div v-if="visibleModules.length" class="module-grid">
      <div
        v-for="m in visibleModules"
        :key="m.key"
        class="module-card"
        :class="{ idle: m.tier === 2 }"
        :style="cardStyle(m.key)"
      >
        <div
          class="module-head"
          :class="{ clickable: m.path }"
          @click="go(m.path)"
        >
          <n-icon :size="20" class="module-icon">
            <component :is="moduleMeta[m.key].icon" />
          </n-icon>
          <span class="module-name">{{ m.name }}</span>
          <span
            v-if="m.tier <= 1"
            class="module-badge"
            :class="{ doing: m.doing }"
          >
            {{ m.doing ? "进行中" : "已上线" }}
          </span>
          <n-icon v-if="m.path" :size="14" class="head-arrow">
            <ArrowForwardOutline />
          </n-icon>
        </div>
        <p class="module-desc">{{ m.desc }}</p>
        <div class="feature-rows">
          <template v-for="f in shownFeatures(m)" :key="f.name">
            <div
              class="feature-row"
              :class="`row-${f.status}`"
              @click="onFeature(m, f)"
            >
              <n-icon
                v-if="f.status === 'done'"
                :size="15"
                class="row-icon-done"
              >
                <CheckmarkCircleOutline />
              </n-icon>
              <i
                v-else
                class="dot"
                :class="f.status === 'doing' ? 'dot-doing' : 'dot-hollow'"
              />
              <span class="row-name">{{ f.name }}</span>
              <n-icon v-if="f.path" :size="13" class="row-arrow">
                <ArrowForwardOutline />
              </n-icon>
            </div>
            <div
              v-if="f.status === 'doing' && expanded.has(`${m.key}:${f.name}`)"
              class="feature-note"
            >
              {{ f.note || "该功能正在开发中，敬请期待。" }}
            </div>
          </template>
          <p v-if="!shownFeatures(m).length" class="feature-empty">
            无该状态功能
          </p>
        </div>
      </div>
    </div>
    <div v-else class="modules-empty">没有匹配「{{ keyword }}」的模块</div>
  </div>
</template>

<style scoped>
@keyframes pulse {
  0%,
  100% {
    opacity: 1;
  }

  50% {
    opacity: 0.3;
  }
}

/* 响应式 */
@media (width <= 900px) {
  .overview-side {
    align-items: flex-start;
  }

  .overview-stats {
    gap: 32px;
  }
}

@media (width <= 640px) {
  .hero {
    padding: 24px;
  }

  .overview {
    padding: 18px 20px;
  }

  .stat-num {
    font-size: 28px;
  }

  .controls {
    flex-wrap: wrap;
  }

  .module-grid {
    grid-template-columns: 1fr;
  }
}

.welcome {
  min-height: calc(100vh - 120px);
}

/* 顶部介绍横幅 */
.hero {
  position: relative;
  padding: 28px 40px;
  overflow: hidden;
  color: #fff;
  background: linear-gradient(120deg, #4338ca 0%, #4f46e5 45%, #7c3aed 100%);
  border-radius: var(--db-radius-card);
  box-shadow: var(--db-shadow-hero);
}

.hero::before,
.hero::after {
  position: absolute;
  pointer-events: none;
  content: "";
  background: rgba(255, 255, 255, 0.08);
  border-radius: 50%;
}

.hero::before {
  top: -80px;
  right: -40px;
  width: 200px;
  height: 200px;
}

.hero::after {
  right: 130px;
  bottom: -100px;
  width: 140px;
  height: 140px;
  background: rgba(255, 255, 255, 0.05);
}

.hero-title {
  position: relative;
  z-index: 1;
  font-size: 24px;
  font-weight: 800;
  letter-spacing: -0.01em;
}

/* 右上角项目仓库入口 */
.hero-links {
  position: absolute;
  top: 20px;
  right: 24px;
  z-index: 2;
  display: flex;
  gap: 8px;
}

.hero-link {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 5px 12px;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.92);
  text-decoration: none;
  background: rgba(255, 255, 255, 0.12);
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 999px;
  transition:
    background 0.15s ease,
    transform 0.15s ease;
}

.hero-link:hover {
  color: #fff;
  background: rgba(255, 255, 255, 0.22);
  transform: translateY(-1px);
}

.hero-desc {
  position: relative;
  z-index: 1;
  max-width: 720px;
  margin-top: 8px;
  font-size: 13px;
  line-height: 1.8;
  color: rgba(255, 255, 255, 0.85);
}

.hero-tags {
  position: relative;
  z-index: 1;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.hero-tag {
  padding: 3px 10px;
  font-size: 12px;
  color: rgba(255, 255, 255, 0.9);
  background: rgba(255, 255, 255, 0.1);
  border: 1px solid rgba(255, 255, 255, 0.18);
  border-radius: 6px;
}

/* 项目总览区 */
.overview {
  display: flex;
  flex-wrap: wrap;
  gap: 24px;
  align-items: center;
  justify-content: space-between;
  padding: 22px 28px;
  margin-top: 16px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: var(--db-radius-card);
  box-shadow: var(--db-shadow-card);
}

.overview-stats {
  display: flex;
  gap: 48px;
}

.stat {
  display: flex;
  flex-direction: column;
}

.stat-num {
  font-size: 34px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
  line-height: 1.1;
  letter-spacing: -0.02em;
}

.num-done {
  color: var(--db-success);
}

.num-doing {
  color: var(--db-warning);
}

.num-todo {
  color: var(--db-text-muted);
}

.stat-label {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  margin-top: 4px;
  font-size: 13px;
  color: var(--text-secondary);
}

.overview-side {
  display: flex;
  flex-direction: column;
  gap: 12px;
  align-items: flex-end;
}

.legend {
  display: flex;
  gap: 16px;
}

.legend-item {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: var(--text-secondary);
}

.controls {
  display: flex;
  gap: 12px;
  align-items: center;
}

.filter-seg {
  display: flex;
  gap: 2px;
  padding: 3px;
  background: var(--db-bg-inset);
  border-radius: 8px;
}

.seg-btn {
  padding: 5px 12px;
  font-size: 12px;
  color: var(--text-secondary);
  cursor: pointer;
  background: transparent;
  border: none;
  border-radius: 6px;
  transition:
    background 0.15s ease,
    color 0.15s ease;
}

.seg-btn.active {
  font-weight: 600;
  color: var(--primary);
  background: var(--bg-card);
  box-shadow: var(--shadow-sm);
}

.search-box {
  display: flex;
  gap: 6px;
  align-items: center;
  height: 32px;
  padding: 0 12px;
  background: var(--bg-card);
  border: 1px solid var(--db-border);
  border-radius: 8px;
  transition: border-color 0.15s ease;
}

.search-box:focus-within {
  border-color: var(--db-primary-border);
}

.search-icon {
  color: var(--text-muted);
}

.search-input {
  width: 120px;
  font-size: 12px;
  color: var(--text-primary);
  outline: none;
  background: transparent;
  border: none;
}

.search-input::placeholder {
  color: var(--text-muted);
}

/* 状态圆点 */
.dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.dot-done {
  background: var(--db-success);
}

.dot-doing {
  background: var(--db-warning);
  animation: pulse 1.6s ease-in-out infinite;
}

.dot-todo {
  background: var(--db-text-muted);
}

.dot-hollow {
  width: 6px;
  height: 6px;
  background: transparent;
  border: 1.5px solid var(--db-text-muted);
}

/* 功能区标题 */
.section-head {
  display: flex;
  gap: 12px;
  align-items: baseline;
  margin: 24px 0 14px;
}

.section-title {
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);
}

.section-tip {
  font-size: 12px;
  color: var(--text-muted);
}

/* 模块卡片 */
.module-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 20px;
}

.module-card {
  --accent: var(--db-primary);
  --accent-soft: var(--db-primary-soft);

  position: relative;
  display: flex;
  flex-direction: column;
  padding: 22px 22px 16px;
  background: var(--bg-card);
  border: 1px solid var(--db-border-light);
  border-radius: var(--db-radius-card);
  box-shadow: var(--db-shadow-card);
  transition:
    transform 0.25s ease,
    box-shadow 0.25s ease,
    opacity 0.25s ease;
}

.module-card::before {
  position: absolute;
  top: 0;
  right: 26px;
  left: 26px;
  height: 3px;
  content: "";
  background: var(--accent);
  border-radius: 0 0 3px 3px;
  opacity: 0.9;
  transition:
    right 0.25s ease,
    left 0.25s ease;
}

.module-card:hover {
  box-shadow: var(--db-shadow-hover);
  transform: translateY(-3px);
}

.module-card:hover::before {
  right: 16px;
  left: 16px;
}

.module-card.idle {
  opacity: 0.72;
}

.module-card.idle:hover {
  box-shadow: var(--db-shadow-card);
  transform: none;
}

.module-card.idle::before {
  opacity: 0.35;
}

.module-head {
  display: flex;
  gap: 10px;
  align-items: center;
}

.module-head.clickable {
  cursor: pointer;
}

.module-icon {
  box-sizing: content-box;
  padding: 7px;
  color: var(--accent);
  background: var(--accent-soft);
  border-radius: 10px;
}

.module-card.idle .module-icon {
  filter: saturate(0.35);
}

.module-name {
  flex: 1;
  font-size: 15px;
  font-weight: 700;
  color: var(--text-primary);
  letter-spacing: -0.01em;
}

.module-badge {
  padding: 2px 9px;
  font-size: 11px;
  font-weight: 600;
  color: var(--db-success);
  background: var(--db-success-soft);
  border-radius: var(--db-radius-badge);
}

.module-badge.doing {
  color: var(--db-warning);
  background: var(--db-warning-soft);
}

.head-arrow {
  color: var(--text-muted);
  transition: transform 0.2s ease;
}

.module-head.clickable:hover .head-arrow {
  color: var(--accent);
  transform: translateX(3px);
}

.module-desc {
  min-height: 38px;
  margin-top: 12px;
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-secondary);
}

/* 功能点清单（两列） */
.feature-rows {
  display: grid;
  flex: 1;
  grid-template-columns: 1fr 1fr;
  gap: 2px 4px;
  align-content: start;
  margin-top: 12px;
}

.feature-row {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 8px;
  font-size: 13px;
  border-radius: 8px;
  transition: background 0.15s ease;
}

.row-done {
  color: var(--text-primary);
  cursor: pointer;
}

.row-done:hover {
  background: var(--db-bg-hover);
}

.row-doing {
  color: var(--text-primary);
  cursor: pointer;
}

.row-doing:hover {
  background: var(--db-bg-hover);
}

.row-todo {
  color: var(--text-muted);
}

.row-icon-done {
  color: var(--db-success);
}

.row-name {
  flex: 1;
}

.row-arrow {
  color: var(--accent);
  opacity: 0;
  transition:
    opacity 0.15s ease,
    transform 0.15s ease;
}

.feature-row:hover .row-arrow {
  opacity: 1;
  transform: translateX(2px);
}

.feature-note {
  grid-column: 1 / -1;
  padding: 8px 10px;
  margin: 2px 0 4px 8px;
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-secondary);
  background: var(--db-bg-inset);
  border-left: 2px solid var(--db-warning);
  border-radius: 6px;
}

.feature-empty {
  grid-column: 1 / -1;
  padding: 8px 0;
  font-size: 12px;
  color: var(--text-muted);
}

.modules-empty {
  padding: 48px 0;
  font-size: 13px;
  color: var(--text-muted);
  text-align: center;
}
</style>
