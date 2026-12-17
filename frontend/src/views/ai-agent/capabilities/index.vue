<script setup lang="ts">
import { computed, ref } from "vue";
import { useRouter } from "vue-router";
import { useUserStoreHook } from "@/store/modules/user";
import Assistant from "~icons/ri/sparkling-2-line";
import Settings from "~icons/ri/settings-3-line";
import Database from "~icons/ri/database-2-line";
import Rocket from "~icons/ri/rocket-2-line";
import Model from "~icons/ri/box-3-line";
import Search from "~icons/ri/search-2-line";
import Links from "~icons/ri/node-tree";
import Graph from "~icons/ri/organization-chart";
import Apps from "~icons/ri/apps-2-line";
import Branch from "~icons/ri/git-branch-line";
import History from "~icons/ri/file-list-3-line";
import Release from "~icons/ri/upload-cloud-2-line";
import User from "~icons/ri/user-3-line";
import Team from "~icons/ri/team-line";
import Ask from "~icons/ri/chat-3-line";
import Arrow from "~icons/ri/arrow-right-up-line";
import Chevron from "~icons/ri/arrow-down-s-line";
import Ticket from "~icons/ri/coupon-3-line";
import Monitor from "~icons/ri/pulse-line";
import Shield from "~icons/ri/shield-check-line";

defineOptions({ name: "AiAgentCapabilities" });

const router = useRouter();
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));
const showTools = ref(false);

const domains = [
  {
    key: "cmdb",
    title: "CMDB 资产与关系",
    icon: Database,
    capabilities: [
      {
        name: "资产模型",
        icon: Model,
        tools: ["cmdb_list_models", "cmdb_describe_model"],
        description: "查看可访问的资产模型、字段含义和枚举值。",
        example: "虚拟机模型有哪些字段？"
      },
      {
        name: "资产查询",
        icon: Search,
        tools: ["cmdb_query_instances", "cmdb_get_instance"],
        description: "按模型和字段查实例，支持模糊匹配、组合筛选和分页。",
        example: "电商项目下有几台 CPU 超过 8 核的云主机？"
      },
      {
        name: "关联关系",
        icon: Links,
        tools: ["cmdb_instance_relations"],
        description: "查看资产之间的包含、运行和归属关系，区分关联方向。",
        example: "这台主机关联了哪些系统？"
      },
      {
        name: "关系图遍历",
        icon: Graph,
        tools: ["cmdb_relation_graph"],
        description: "追踪资产的 1 至 2 层关系，最多返回 30 个节点。",
        example: "这个项目下有哪些系统和主机？"
      }
    ]
  },
  {
    key: "cicd",
    title: "CI/CD 发布",
    icon: Rocket,
    capabilities: [
      {
        name: "应用与部署配置",
        icon: Apps,
        tools: ["cicd_list_apps", "cicd_get_app"],
        description: "查看应用部署、主机和流水线，环境变量仅显示键名。",
        example: "order-api 的测试环境有几台机器？"
      },
      {
        name: "分支与版本",
        icon: Branch,
        tools: ["cicd_list_git_refs"],
        description: "查询可发布的分支、标签和提交哈希的前 8 位。",
        example: "order-api 有哪些分支可以发布？"
      },
      {
        name: "发布单、历史与日志",
        icon: History,
        tools: [
          "cicd_list_release_plans",
          "cicd_release_history",
          "cicd_get_release",
          "cicd_release_log"
        ],
        description: "查询发布单和发布记录，按需读取 Jenkins 日志。",
        example: "查看 order-api 最近 5 次发布中失败的日志。"
      },
      {
        name: "发布预览与执行",
        icon: Release,
        tools: ["cicd_prepare_release"],
        membersOnly: true,
        description: "预检环境、主机和构建条件，确认预览后再发布。",
        example: "把 order-api 的 origin/master 分支发布到 test。"
      }
    ]
  }
].map(domain => ({
  ...domain,
  toolCount: domain.capabilities.reduce(
    (sum, item) => sum + item.tools.length,
    0
  )
}));

const toolCount = domains.reduce((sum, domain) => sum + domain.toolCount, 0);
const capabilityCount = domains.reduce(
  (sum, domain) => sum + domain.capabilities.length,
  0
);

const planned = [
  {
    title: "工单",
    icon: Ticket,
    capabilities: [
      {
        name: "工单提交",
        tools: ["create_ticket"],
        membersOnly: true,
        description: "按分类创建工单，提交前预览并二次确认。",
        example: "帮我提一个变更工单。"
      },
      {
        name: "工单查询",
        tools: ["my_tickets", "ticket_detail"],
        description: "查询我提交的工单、审批进度与处理人。",
        example: "我提交的工单到哪一步了？"
      }
    ]
  },
  {
    title: "监控",
    icon: Monitor,
    capabilities: [
      {
        name: "监控概览",
        tools: ["overview", "query_metric"],
        description: "查询基础设施、中间件和应用的关键指标与趋势。",
        example: "今天有哪些主机的 CPU 使用率超过 80%？"
      },
      {
        name: "告警与日志",
        tools: ["active_alerts", "query_logs"],
        description: "查询活跃告警，按应用与关键字检索日志。",
        example: "看一下最近的告警情况。"
      }
    ]
  }
];

function openChat(example?: string) {
  window.dispatchEvent(new CustomEvent("agent-chat:open", { detail: example }));
}
</script>

<template>
  <div class="capabilities">
    <header class="hero">
      <h1>AI Agent 接入能力</h1>
      <p class="overview">
        已接入 <strong>{{ domains.length }}</strong> 个业务域，提供
        <strong>{{ capabilityCount }}</strong> 项能力，共
        <strong>{{ toolCount }}</strong> 个工具
      </p>
      <div class="actions">
        <n-button type="primary" @click="openChat()">
          <template #icon><Assistant aria-hidden="true" /></template>
          打开 AI 助手
        </n-button>
        <n-button
          v-if="isAdmin"
          class="config"
          @click="router.push('/ai-agent/models')"
        >
          <template #icon><Settings aria-hidden="true" /></template>
          模型配置
        </n-button>
      </div>
    </header>

    <div class="toolbar">
      <h2>能力目录</h2>
      <div class="tool-toggle">
        显示工具名
        <n-switch
          v-model:value="showTools"
          size="small"
          aria-label="显示工具名"
        />
      </div>
    </div>

    <div class="domains">
      <section
        v-for="domain in domains"
        :key="domain.key"
        class="domain"
        :class="domain.key"
        :style="{ '--rows': domain.capabilities.length + 1 }"
      >
        <header class="domain-head">
          <span class="domain-icon"
            ><component :is="domain.icon" aria-hidden="true"
          /></span>
          <h3>{{ domain.title }}</h3>
          <span class="count">{{ domain.toolCount }} 个工具</span>
          <span class="status">已接入</span>
        </header>
        <article v-for="item in domain.capabilities" :key="item.name">
          <component :is="item.icon" class="item-icon" aria-hidden="true" />
          <div class="item-body">
            <div class="item-heading">
              <h4>{{ item.name }}</h4>
              <span v-if="item.membersOnly" class="access restricted"
                ><Team aria-hidden="true" />项目成员</span
              >
              <span v-else class="access"
                ><User aria-hidden="true" />登录用户</span
              >
            </div>
            <p>{{ item.description }}</p>
            <div v-if="showTools" class="tools">
              <code v-for="tool in item.tools" :key="tool">{{ tool }}</code>
            </div>
            <button
              type="button"
              class="example"
              title="在 AI 助手中编辑此问题"
              @click="openChat(item.example)"
            >
              <Ask aria-hidden="true" />
              <span>{{ item.example }}</span>
              <Arrow aria-hidden="true" />
            </button>
          </div>
        </article>
      </section>
    </div>

    <div class="domains upcoming">
      <details v-for="domain in planned" :key="domain.title" class="domain">
        <summary>
          <component :is="domain.icon" aria-hidden="true" />
          <h3>{{ domain.title }}</h3>
          <span>规划中</span>
          <Chevron class="chevron" aria-hidden="true" />
        </summary>
        <article v-for="item in domain.capabilities" :key="item.name">
          <div class="item-body">
            <div class="item-heading">
              <h4>{{ item.name }}</h4>
              <span class="access">{{
                item.membersOnly ? "项目成员" : "登录用户"
              }}</span>
            </div>
            <p>{{ item.description }}</p>
            <div v-if="showTools" class="tools">
              <code v-for="tool in item.tools" :key="tool">{{ tool }}</code>
            </div>
            <p>示例：{{ item.example }}</p>
          </div>
        </article>
      </details>
    </div>

    <footer>
      <Shield aria-hidden="true" />
      <span
        >工具调用遵循登录用户权限，审计记录包含调用参数和结果摘要。仅管理员或项目成员可发布，执行前需确认。</span
      >
    </footer>
  </div>
</template>

<style scoped>
.capabilities {
  max-width: 1440px;
  padding-bottom: 60px;
  margin: 0 auto;
  container-type: inline-size;
  color: var(--text-primary);
}

.hero {
  padding: 24px 32px;
  background:
    url("./agent-network.svg") right 6% center / min(49%, 480px) auto no-repeat,
    linear-gradient(110deg, white, #f1f2ff 48%, #e3e7ff 82%, #e6eeff);
  border: 1px solid var(--border);
  border-radius: var(--db-radius-card);
}

h1 {
  font-size: 25px;
  line-height: 1.4;
  letter-spacing: -0.02em;
}

.overview {
  margin: 6px 0 18px;
  font-size: 14px;
  color: var(--db-text-body);
  text-wrap: balance;
}

strong {
  font-size: 16px;
  color: var(--primary);
}

.actions,
.toolbar,
.tool-toggle,
.domain-head,
.domain-icon,
.status,
.item-heading,
.access,
.example,
summary,
footer {
  display: flex;
  gap: 10px;
  align-items: center;
}

.actions {
  flex-wrap: wrap;
}

.actions .n-button {
  --n-border-radius: 8px !important;
}

.config {
  background: var(--bg-card);
}

.toolbar {
  justify-content: space-between;
  margin: 20px 2px 12px;
}

h2 {
  font-size: 18px;
}

.tool-toggle {
  font-size: 13px;
  color: var(--db-text-body);
}

.domains {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 var(--db-gap-card);
}

.domain {
  --accent: #2464db;
  --tint: #eff6ff;

  overflow: hidden;
  background: var(--bg-card);
  border: 1px solid var(--border);
  border-radius: var(--db-radius-card);
  box-shadow: var(--db-shadow-card);
}

.cicd {
  --accent: var(--primary);
  --tint: #f2f1ff;
}

.domain-head {
  padding: 16px 20px;
  background: linear-gradient(105deg, var(--tint), var(--bg-card));
  border-bottom: 1px solid var(--db-border-light);
}

.domain-icon {
  flex-shrink: 0;
  justify-content: center;
  width: 36px;
  height: 36px;
  font-size: 21px;
  color: white;
  background: var(--accent);
  border-radius: 10px;
}

h3 {
  font-size: 16px;
  font-weight: 650;
}

.count,
.access,
summary span {
  font-size: 12px;
  color: var(--text-secondary);
}

.status {
  gap: 6px;
  padding: 3px 9px;
  margin-left: auto;
  font-size: 12px;
  font-weight: 500;
  color: #047857;
  white-space: nowrap;
  background: var(--db-success-soft);
  border-radius: 20px;
}

.status::before {
  width: 6px;
  height: 6px;
  content: "";
  background: var(--db-success);
  border-radius: 50%;
}

article {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  padding: 16px 0;
  margin: 0 20px;
}

article + article,
summary + article {
  border-top: 1px solid var(--db-border-light);
}

.item-icon {
  flex-shrink: 0;
  margin: 3px 0 0 8px;
  font-size: 20px;
  color: var(--accent);
}

.item-body {
  flex: 1;
  min-width: 0;
}

.item-heading {
  justify-content: space-between;
}

h4 {
  font-size: 15px;
  font-weight: 600;
}

.access {
  flex-shrink: 0;
  gap: 4px;
}

.restricted {
  color: #a15a08;
}

article p,
footer {
  font-size: 13px;
  line-height: 1.65;
  color: #526078;
}

article p {
  margin-top: 4px;
  text-wrap: pretty;
}

.example {
  gap: 6px;
  max-width: 100%;
  margin-top: 7px;
  font: inherit;
  font-size: 13px;
  line-height: 1.6;
  color: var(--accent);
  text-align: left;
  cursor: pointer;
  background: none;
  border: none;
  border-radius: 4px;
}

.example:hover span {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.tools {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 8px;
}

code {
  padding: 2px 6px;
  font-size: 12px;
  color: #475569;
  overflow-wrap: anywhere;
  background: var(--db-bg-hover);
  border-radius: 4px;
}

.upcoming {
  align-items: start;
  margin-top: 16px;
}

summary {
  padding: 16px 20px;
  color: var(--db-text-body);
  cursor: pointer;
  list-style: none;
}

summary::-webkit-details-marker {
  display: none;
}

summary h3 {
  font-size: 15px;
}

summary svg {
  font-size: 19px;
  color: var(--text-secondary);
}

.example:focus-visible,
summary:focus-visible {
  outline: 2px solid var(--primary);
  outline-offset: 3px;
}

summary:focus-visible {
  outline-offset: -3px;
}

summary:hover {
  background: var(--db-bg-inset);
}

.chevron {
  margin-left: auto;
}

details[open] .chevron {
  transform: rotate(180deg);
}

footer {
  align-items: flex-start;
  margin: 16px 4px 0;
}

footer svg {
  margin-top: 3px;
}

footer svg,
.example svg {
  flex-shrink: 0;
  font-size: 16px;
}

.access svg {
  font-size: 14px;
}

@container (width >= 860px) {
  section.domain {
    display: grid;
    grid-template-rows: subgrid;
    grid-row: span var(--rows);
    row-gap: 0;
  }
}

@container (width < 860px) {
  .domains {
    grid-template-columns: minmax(0, 1fr);
    row-gap: var(--db-gap-card);
  }

  .hero {
    background-position: right center;
  }
}

@container (width < 620px) {
  .hero {
    padding: 20px;
    background-size: 0, cover;
  }

  h1 {
    font-size: 22px;
  }

  .domain-head,
  summary {
    gap: 8px;
    padding: 14px;
  }

  article {
    gap: 8px;
    margin: 0 14px;
  }

  .item-icon {
    margin-left: 0;
  }

  .example {
    min-height: 44px;
    margin: 0 0 -8px;
  }
}

@container (width < 390px) {
  .hero {
    padding: 16px 12px;
  }

  .actions {
    gap: 6px;
  }

  .actions .n-button {
    padding: 0 10px;
  }

  .count,
  .item-icon {
    display: none;
  }
}
</style>
