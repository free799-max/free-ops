<script setup lang="ts">
import { computed } from "vue";
import { useRouter } from "vue-router";
import { useUserStoreHook } from "@/store/modules/user";

defineOptions({ name: "AiAgentCapabilities" });

const router = useRouter();
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));

interface Capability {
  name: string;
  tool: string;
  description: string;
  example: string;
  permission: "登录用户" | "项目成员" | "管理员";
}

interface Domain {
  key: string;
  title: string;
  subtitle: string;
  status: "ready" | "planned";
  capabilities: Capability[];
}

const domains: Domain[] = [
  {
    key: "cmdb",
    title: "CMDB 资产与关系",
    subtitle: "模型、实例、字段权限、关系遍历",
    status: "ready",
    capabilities: [
      {
        name: "资产模型",
        tool: "cmdb_list_models / cmdb_describe_model",
        description:
          "列出可查询的模型与字段，确认有哪些资产类型、字段含义和枚举值",
        example: "平台里有哪些资产模型？虚拟机有哪些字段？",
        permission: "登录用户"
      },
      {
        name: "资产查询",
        tool: "cmdb_query_instances / cmdb_get_instance",
        description:
          "按模型 + 字段条件查询实例，支持模糊、比较、组合条件与分页",
        example: "电商项目下有哪些云主机，CPU 大于 8 核的有几台？",
        permission: "登录用户"
      },
      {
        name: "关联关系",
        tool: "cmdb_instance_relations",
        description: "查询实例的出入向关系，区分包含、运行于、属于等方向",
        example: "这台主机关联了哪些系统？",
        permission: "登录用户"
      },
      {
        name: "关系图遍历",
        tool: "cmdb_relation_graph",
        description: "从实例出发做 1~2 跳遍历，返回节点与边，最多 30 个节点",
        example: "这个项目下面有哪些系统和主机？",
        permission: "登录用户"
      }
    ]
  },
  {
    key: "cicd",
    title: "CI/CD 发布",
    subtitle: "应用、分支、发布历史、日志与发布确认",
    status: "ready",
    capabilities: [
      {
        name: "应用与部署配置",
        tool: "cicd_list_apps / cicd_get_app",
        description:
          "搜索应用，查看部署环境、目标主机、流水线；环境变量只读取 key",
        example: "order-api 部署在哪些环境？测试环境有几台机器？",
        permission: "登录用户"
      },
      {
        name: "分支与版本",
        tool: "cicd_list_git_refs",
        description: "查询可发布的分支、标签与 commit 前 8 位",
        example: "order-api 有哪些分支可以发？",
        permission: "登录用户"
      },
      {
        name: "发布历史与日志",
        tool: "cicd_release_history / cicd_get_release / cicd_release_log",
        description:
          "按应用、环境、状态、时间查发布记录，增量读取 Jenkins 日志",
        example: "order-api 最近 5 次发布结果如何？看一下失败那次日志",
        permission: "登录用户"
      },
      {
        name: "发布预览与执行",
        tool: "cicd_prepare_release + 确认接口",
        description:
          "只读预检环境、主机、生产构建前置条件，生成确认卡片；确认后才触发构建",
        example: "把 order-api 发布到 test，用 origin/master",
        permission: "项目成员"
      }
    ]
  },
  {
    key: "ticket",
    title: "工单",
    subtitle: "工单分类、提交与进度查询",
    status: "planned",
    capabilities: [
      {
        name: "工单提交",
        tool: "create_ticket（规划中）",
        description: "按分类创建工单，提交前预览并二次确认",
        example: "帮我提一个变更工单",
        permission: "项目成员"
      },
      {
        name: "工单查询",
        tool: "my_tickets / ticket_detail（规划中）",
        description: "查询我提交的工单、审批进度与处理人",
        example: "我提交的工单到哪一步了？",
        permission: "登录用户"
      }
    ]
  },
  {
    key: "monitor",
    title: "监控",
    subtitle: "指标、告警与日志检索",
    status: "planned",
    capabilities: [
      {
        name: "监控概览",
        tool: "overview / query_metric（规划中）",
        description: "查询基础、中间件、应用监控的关键指标与趋势",
        example: "今天有哪些主机 CPU 超过 80%？",
        permission: "登录用户"
      },
      {
        name: "告警与日志",
        tool: "active_alerts / query_logs（规划中）",
        description: "查询活跃告警，按应用与关键字检索日志",
        example: "现在有哪些告警？order-api 最近有什么报错？",
        permission: "登录用户"
      }
    ]
  }
];

const readyCount = computed(() =>
  domains
    .filter(domain => domain.status === "ready")
    .reduce((total, domain) => total + domain.capabilities.length, 0)
);
const toolCount = computed(() => 13);

function openChat() {
  window.dispatchEvent(new Event("agent-chat:open"));
}
</script>

<template>
  <div class="page mon-page">
    <div class="mon-header">
      <div>
        <h2 class="mon-title">AI Agent 接入能力</h2>
        <div class="mon-sub">
          当前已接入 CMDB 与 CI/CD 两个域，共
          {{ toolCount }} 个工具；工具调用受登录身份与
          项目权限约束，全部记录审计
        </div>
      </div>
      <div class="mon-toolbar">
        <n-button
          v-if="isAdmin"
          size="small"
          @click="router.push('/ai-agent/models')"
        >
          模型配置
        </n-button>
        <n-button size="small" type="primary" @click="openChat">
          打开 AI 助手
        </n-button>
      </div>
    </div>

    <div class="summary-grid">
      <div class="summary-card">
        <div class="summary-label">已接入工具</div>
        <div class="summary-value">{{ toolCount }}</div>
        <div class="summary-hint">CMDB 6 · CI/CD 7</div>
      </div>
      <div class="summary-card">
        <div class="summary-label">覆盖业务域</div>
        <div class="summary-value">2 / 4</div>
        <div class="summary-hint">工单、监控规划中</div>
      </div>
      <div class="summary-card">
        <div class="summary-label">发布权限</div>
        <div class="summary-value">按项目</div>
        <div class="summary-hint">管理员或项目成员</div>
      </div>
      <div class="summary-card">
        <div class="summary-label">审计</div>
        <div class="summary-value">全量</div>
        <div class="summary-hint">工具参数与结果摘要</div>
      </div>
    </div>

    <div class="domain-list">
      <section v-for="domain in domains" :key="domain.key" class="domain-card">
        <div class="domain-head">
          <div>
            <div class="domain-title">
              {{ domain.title }}
              <n-tag
                v-if="domain.status === 'ready'"
                size="tiny"
                type="success"
                :bordered="false"
              >
                已接入
              </n-tag>
              <n-tag v-else size="tiny" :bordered="false">规划中</n-tag>
            </div>
            <div class="domain-sub">{{ domain.subtitle }}</div>
          </div>
          <span class="domain-count">{{ domain.capabilities.length }} 项</span>
        </div>

        <div class="capability-grid">
          <div
            v-for="capability in domain.capabilities"
            :key="capability.name"
            class="capability"
          >
            <div class="capability-head">
              <span class="capability-name">{{ capability.name }}</span>
              <n-tag size="tiny" :bordered="false">{{
                capability.permission
              }}</n-tag>
            </div>
            <div class="capability-desc">{{ capability.description }}</div>
            <div class="capability-tool">{{ capability.tool }}</div>
            <div class="capability-example">
              <span class="quote">"</span>{{ capability.example
              }}<span class="quote">"</span>
            </div>
          </div>
        </div>
      </section>
    </div>

    <n-alert type="info" :bordered="false">
      想接入更多能力？工具层按「一个 Python 函数 =
      一个工具」扩展，新增工单、监控只需
      增加工具描述与权限校验，无需改前端。发布类工具一律走「预览 → 用户确认 →
      执行」。
    </n-alert>
  </div>
</template>

<style scoped src="../../monitor/monitor.css"></style>

<style scoped>
.summary-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
}
.summary-card {
  padding: 14px 16px;
  background: #fafbfc;
  border: 1px solid #e9ecf2;
  border-radius: 10px;
}
.summary-label {
  font-size: 12px;
  color: #8a8a8a;
}
.summary-value {
  margin-top: 4px;
  font-size: 20px;
  font-weight: 600;
  color: #222;
}
.summary-hint {
  margin-top: 2px;
  font-size: 11px;
  color: #a0a4ad;
}
.domain-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.domain-card {
  padding: 16px;
  background: #fff;
  border: 1px solid #e9ecf2;
  border-radius: 10px;
}
.domain-head {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 12px;
}
.domain-title {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 14px;
  font-weight: 600;
  color: #333;
}
.domain-sub {
  margin-top: 2px;
  font-size: 12px;
  color: #8a8a8a;
}
.domain-count {
  font-size: 12px;
  color: #a0a4ad;
}
.capability-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 12px;
}
.capability {
  padding: 12px;
  background: #fafbfc;
  border: 1px solid #eef0f4;
  border-radius: 8px;
}
.capability-head {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
}
.capability-name {
  font-size: 13px;
  font-weight: 600;
  color: #333;
}
.capability-desc {
  margin-top: 6px;
  font-size: 12px;
  line-height: 1.6;
  color: #555;
}
.capability-tool {
  margin-top: 6px;
  font-family: Consolas, "JetBrains Mono", Menlo, monospace;
  font-size: 11px;
  color: #8a8a8a;
}
.capability-example {
  margin-top: 6px;
  font-size: 12px;
  color: #4f46e5;
}
.quote {
  color: #b9bbf3;
}
</style>
