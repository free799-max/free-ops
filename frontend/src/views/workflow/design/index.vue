<script setup lang="ts">
import { computed, onMounted, provide, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  NAlert,
  NButton,
  NIcon,
  NSpace,
  NSpin,
  NTag
} from "naive-ui";
import { message } from "@/utils/message";
import IconArrowLeft from "~icons/ri/arrow-left-line";
import IconAdd from "~icons/ri/add-line";
import IconSubtract from "~icons/ri/subtract-line";
import {
  cloneWorkflow,
  getOptionGroups,
  getOptionRoles,
  getOptionUsers,
  publishWorkflow,
  workflowDefinitions,
  workflowForms,
  type FormSchema,
  type GroupOption,
  type RoleOption,
  type UserOption,
  type WorkflowDefinition
} from "@/api/workflow";
import FlowNodeTree from "./components/FlowNodeTree.vue";
import NodeConfigDrawer from "./components/NodeConfigDrawer.vue";
import {
  createDefaultTree,
  flowModelToTree,
  treeToFlowModel,
  type FlowNode
} from "./flowModel";

defineOptions({ name: "WorkflowDesign" });

const route = useRoute();
const router = useRouter();
const definitionId = Number(route.params.id);

const loading = ref(true);
const saving = ref(false);
const publishing = ref(false);
const definition = ref<WorkflowDefinition | null>(null);
const schema = ref<FormSchema>({ fields: [] });
const users = ref<UserOption[]>([]);
const roles = ref<RoleOption[]>([]);
const groups = ref<GroupOption[]>([]);
const root = ref<FlowNode>(createDefaultTree());
const scale = ref(100);
const configShow = ref(false);
const currentNode = ref<FlowNode | null>(null);

const readonly = computed(() => definition.value?.status !== "draft");
const statusLabel = computed(() => {
  const map: Record<string, string> = {
    draft: "草稿",
    published: "已发布",
    disabled: "已停用",
    archived: "已归档"
  };
  return map[definition.value?.status || "draft"] || definition.value?.status || "";
});
const statusType = computed(() => {
  if (definition.value?.status === "published") return "success";
  if (definition.value?.status === "draft") return "warning";
  return "default";
});

function flattenNodes(node?: FlowNode): FlowNode[] {
  if (!node) return [];
  const result: FlowNode[] = [node];
  if (node.childNode) result.push(...flattenNodes(node.childNode));
  (node.conditionNodes || []).forEach(cond => {
    result.push(...flattenNodes(cond));
  });
  return result;
}

const allNodes = computed(() => flattenNodes(root.value));

provide("flowDesigner", {
  readonly,
  users,
  roles,
  groups,
  fields: computed(() => schema.value.fields || []),
  openConfig(node: FlowNode) {
    currentNode.value = node;
    configShow.value = true;
  }
});

async function load() {
  loading.value = true;
  try {
    const [defRes, userRes, roleRes, groupRes] = await Promise.all([
      workflowDefinitions.get(definitionId),
      getOptionUsers({ limit: 200 }),
      getOptionRoles(),
      getOptionGroups()
    ]);
    const def = defRes.data;
    definition.value = def;
    users.value = userRes.data || [];
    roles.value = roleRes.data || [];
    groups.value = groupRes.data || [];
    if (def.form) {
      try {
        const formRes = await workflowForms.get(def.form);
        schema.value = formRes.data.schema || { fields: [] };
      } catch {
        schema.value = def.form_schema_snapshot || { fields: [] };
      }
    } else if (def.form_schema_snapshot?.fields?.length) {
      schema.value = def.form_schema_snapshot;
    }
    root.value = flowModelToTree(def.flow_model);
  } catch (e: any) {
    message(e?.message || "加载流程失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

function validateNode(node: FlowNode, errors: Array<{ node: FlowNode; text: string }>) {
  if (node.type === "approval" || node.type === "cc") {
    const strategy = node.candidateStrategy || "USER";
    const param = node.candidateParam || {};
    const name = node.name || "未命名节点";
    if (strategy === "USER" && !(param.user_ids || []).length) {
      errors.push({ node, text: `「${name}」未选择成员` });
    } else if (
      strategy === "ROLE" &&
      !(param.role_codes || param.role_ids || []).length
    ) {
      errors.push({ node, text: `「${name}」未选择角色` });
    } else if (
      (strategy === "USER_GROUP" || strategy === "GROUP_LEADER") &&
      !(param.group_ids || []).length
    ) {
      errors.push({ node, text: `「${name}」未选择用户组` });
    } else if (strategy === "FORM_USER" && !param.field) {
      errors.push({ node, text: `「${name}」未选择表单用户字段` });
    } else if (strategy === "EXPRESSION" && !param.variable) {
      errors.push({ node, text: `「${name}」未配置流程变量` });
    }
    if (node.type === "approval") {
      if (node.rejectPolicyType === "return_node" && !node.rejectTarget) {
        errors.push({ node, text: `「${name}」未选择驳回退回节点` });
      }
      if (node.emptyStrategy === "USER" && !(node.emptyParam?.user_ids || []).length) {
        errors.push({ node, text: `「${name}」未选择兜底审批人` });
      }
    }
  }
  if (node.type === "delay" && !(Number(node.seconds) > 0)) {
    errors.push({ node, text: `「${node.name || "延迟器"}」延迟时间必须大于 0` });
  }
  if (node.type === "condition_branch") {
    const list = node.conditionNodes || [];
    if (list.length < 2) {
      errors.push({ node, text: "条件分支至少需要一个条件和一个默认分支" });
    }
    if (!list.some(cond => cond.defaultFlow)) {
      errors.push({ node, text: "条件分支缺少默认分支" });
    }
    list.forEach(cond => {
      if (cond.defaultFlow) return;
      const rules = (cond.condition?.rules || []).filter(rule => rule.field);
      if (!rules.length) {
        errors.push({ node: cond, text: `条件「${cond.name}」未配置条件规则` });
      }
    });
  }
  if (node.childNode) validateNode(node.childNode, errors);
  (node.conditionNodes || []).forEach(cond => validateNode(cond, errors));
}

function validateTree() {
  const errors: Array<{ node: FlowNode; text: string }> = [];
  validateNode(root.value, errors);
  return errors;
}

async function save(showMessage = true) {
  if (!definition.value) return false;
  if (readonly.value) {
    message("当前流程不是草稿状态，请复制新版本后编辑", { type: "warning" });
    return false;
  }
  const errors = validateTree();
  if (errors.length) {
    message(errors[0].text, { type: "error" });
    currentNode.value = errors[0].node;
    configShow.value = true;
    return false;
  }
  saving.value = true;
  try {
    const flowModel = treeToFlowModel(root.value);
    const res = await workflowDefinitions.update(definition.value.id, {
      flow_model: flowModel
    });
    definition.value = res.data;
    if (showMessage) message("流程已保存", { type: "success" });
    return true;
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
    return false;
  } finally {
    saving.value = false;
  }
}

async function publish() {
  if (!definition.value) return;
  const ok = await save(false);
  if (!ok) return;
  publishing.value = true;
  try {
    const res = await publishWorkflow(definition.value.id);
    definition.value = res.data;
    configShow.value = false;
    message("流程已发布，可在工单类型中绑定使用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "发布失败", { type: "error" });
  } finally {
    publishing.value = false;
  }
}

async function clone() {
  if (!definition.value) return;
  try {
    const res = await cloneWorkflow(definition.value.id);
    message("已复制为新版本草稿", { type: "success" });
    router.push(`/workflow/design/${res.data.id}`);
  } catch (e: any) {
    message(e?.message || "复制失败", { type: "error" });
  }
}

function zoom(delta: number) {
  scale.value = Math.min(150, Math.max(50, scale.value + delta));
}

onMounted(load);
</script>

<template>
  <div class="design-page">
    <div class="design-header">
      <div class="header-left">
        <n-button quaternary circle size="small" @click="router.push('/workflow/definitions')">
          <template #icon>
            <n-icon><IconArrowLeft /></n-icon>
          </template>
        </n-button>
        <div class="header-title">
          <span class="title-text">{{ definition?.name || "流程设计" }}</span>
          <n-tag v-if="definition" size="small" :type="statusType">{{ statusLabel }}</n-tag>
          <n-tag v-if="definition" size="small">v{{ definition.version }}</n-tag>
          <span v-if="definition?.form_name" class="header-sub">
            表单：{{ definition.form_name }}
          </span>
        </div>
      </div>
      <div class="header-right">
        <n-space size="small" align="center">
          <n-button size="small" @click="router.push('/workflow/forms')">表单管理</n-button>
          <template v-if="!readonly">
            <n-button size="small" :loading="saving" @click="save()">保存</n-button>
            <n-button
              size="small"
              type="primary"
              :loading="publishing"
              @click="publish"
            >
              发布流程
            </n-button>
          </template>
          <template v-else>
            <n-button size="small" type="primary" @click="clone">复制为新版本</n-button>
          </template>
        </n-space>
      </div>
    </div>

    <n-alert
      v-if="!loading && readonly && definition"
      type="info"
      :bordered="false"
      class="design-alert"
    >
      当前流程为{{ statusLabel }}状态，只能查看。如需修改，请点击「复制为新版本」生成草稿后编辑。
    </n-alert>

    <div v-if="loading" class="design-loading">
      <n-spin size="large" />
    </div>
    <div v-else class="design-body">
      <div class="canvas-toolbar">
        <span class="canvas-tip">点击节点可配置审批人、字段权限与条件；点击节点之间的 + 添加节点</span>
        <div class="zoom-controls">
          <n-button size="tiny" quaternary circle @click="zoom(-10)">
            <template #icon>
              <n-icon><IconSubtract /></n-icon>
            </template>
          </n-button>
          <span class="zoom-value">{{ scale }}%</span>
          <n-button size="tiny" quaternary circle @click="zoom(10)">
            <template #icon>
              <n-icon><IconAdd /></n-icon>
            </template>
          </n-button>
          <n-button size="tiny" quaternary @click="scale = 100">重置</n-button>
        </div>
      </div>
      <div class="canvas-scroll">
        <div class="canvas-inner" :style="{ transform: `scale(${scale / 100})` }">
          <FlowNodeTree
            :node="root"
            @edit="node => { currentNode = node; configShow = true; }"
          />
        </div>
      </div>
    </div>

    <NodeConfigDrawer
      v-model:show="configShow"
      :node="currentNode"
      :schema="schema"
      :users="users"
      :roles="roles"
      :groups="groups"
      :all-nodes="allNodes"
    />
  </div>
</template>

<style scoped>
.design-page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 140px);
  min-height: 560px;
  overflow: hidden;
  background: var(--n-color, #fff);
  border-radius: 10px;
}
.design-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-bottom: 1px solid rgba(128, 128, 128, 0.16);
}
.header-left {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}
.header-title {
  display: flex;
  gap: 8px;
  align-items: center;
  min-width: 0;
}
.title-text {
  overflow: hidden;
  font-size: 15px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.header-sub {
  font-size: 12px;
  color: #8a8f99;
  white-space: nowrap;
}
.design-alert {
  margin: 10px 16px 0;
}
.design-loading {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: center;
}
.design-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
}
.canvas-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 16px;
  font-size: 12px;
  color: #8a8f99;
  border-bottom: 1px solid rgba(128, 128, 128, 0.1);
}
.zoom-controls {
  display: flex;
  gap: 4px;
  align-items: center;
}
.zoom-value {
  width: 42px;
  text-align: center;
}
.canvas-scroll {
  flex: 1;
  min-height: 0;
  overflow: auto;
  background-color: #f7f8fa;
  background-image: radial-gradient(#d8dee9 1px, transparent 1px);
  background-size: 18px 18px;
}
.canvas-inner {
  display: flex;
  justify-content: center;
  min-width: fit-content;
  padding: 32px 48px 80px;
  transform-origin: top center;
  transition: transform 0.12s;
}
</style>
