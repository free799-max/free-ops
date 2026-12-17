import type { FormField, FormSchema, GroupOption, RoleOption, UserOption } from "@/api/workflow";

export type FlowNodeType =
  | "start"
  | "end"
  | "approval"
  | "cc"
  | "delay"
  | "condition_branch"
  | "condition";

export interface ConditionRule {
  field: string;
  op: string;
  value: any;
}

export interface ConditionGroup {
  logic: "and" | "or";
  rules: ConditionRule[];
}

export interface FlowNode {
  id: string;
  type: FlowNodeType;
  name: string;
  showText?: string;
  childNode?: FlowNode;
  conditionNodes?: FlowNode[];
  candidateStrategy?: string;
  candidateParam?: Record<string, any>;
  approvalMode?: "any" | "all" | "sequential";
  formPermissions?: Record<string, "edit" | "read" | "hidden">;
  skipStartUser?: boolean;
  emptyStrategy?: string;
  emptyParam?: Record<string, any>;
  rejectPolicyType?: string;
  rejectTarget?: string;
  condition?: ConditionGroup;
  defaultFlow?: boolean;
  seconds?: number;
}

export interface FlowModel {
  nodes: any[];
  [key: string]: any;
}

export const NODE_TYPE_LABEL: Record<string, string> = {
  start: "发起人",
  end: "结束",
  approval: "审批人",
  cc: "抄送人",
  delay: "延迟器",
  condition_branch: "条件分支",
  condition: "条件"
};

export const APPROVAL_MODE_OPTIONS = [
  { label: "或签（一人通过即可）", value: "any" },
  { label: "会签（需全部通过）", value: "all" },
  { label: "依次审批", value: "sequential" }
];

export const REJECT_POLICY_OPTIONS = [
  { label: "驳回并结束流程", value: "terminate" },
  { label: "退回发起人重新提交", value: "return_start" },
  { label: "退回到指定节点", value: "return_node" }
];

export const EMPTY_POLICY_OPTIONS = [
  { label: "按管理员兜底", value: "" },
  { label: "自动通过", value: "AUTO_APPROVE" },
  { label: "自动驳回", value: "AUTO_REJECT" },
  { label: "转交指定成员", value: "USER" }
];

export const CONDITION_OPERATORS = [
  { label: "等于", value: "eq" },
  { label: "不等于", value: "ne" },
  { label: "包含", value: "contains" },
  { label: "不包含", value: "not_contains" },
  { label: "大于", value: "gt" },
  { label: "大于等于", value: "gte" },
  { label: "小于", value: "lt" },
  { label: "小于等于", value: "lte" },
  { label: "在列表中", value: "in" },
  { label: "不在列表中", value: "not_in" },
  { label: "为空", value: "is_empty" },
  { label: "不为空", value: "exists" }
];

export const SYSTEM_CONDITION_FIELDS = [
  { key: "priority", label: "优先级", type: "select", options: [
    { label: "紧急", value: "urgent" },
    { label: "高", value: "high" },
    { label: "中", value: "medium" },
    { label: "低", value: "low" }
  ] },
  { key: "type_code", label: "工单类型编码", type: "input" },
  { key: "title", label: "工单标题", type: "input" },
  { key: "reporter_id", label: "上报人 ID", type: "number" }
];

const STRATEGY_LABELS: Record<string, string> = {
  USER: "指定成员",
  ROLE: "角色",
  USER_GROUP: "用户组",
  GROUP_LEADER: "用户组负责人",
  PROJECT_MEMBER: "项目成员",
  FORM_USER: "表单内用户",
  START_USER: "发起人本人",
  START_USER_SELECT: "发起人自选",
  APPROVE_USER_SELECT: "审批人自选",
  EXPRESSION: "流程变量"
};

export function strategyLabel(code?: string) {
  return STRATEGY_LABELS[code || "USER"] || code || "指定成员";
}

export interface StrategyEditorMeta {
  code: string;
  label: string;
  description?: string;
}

export const APPROVAL_STRATEGIES: StrategyEditorMeta[] = Object.entries(STRATEGY_LABELS).map(
  ([code, label]) => ({ code, label })
);

export function generateId(prefix = "Activity") {
  return `${prefix}_${Math.random().toString(36).slice(2, 10)}${Date.now().toString(36).slice(-4)}`;
}

export function createDefaultTree(): FlowNode {
  return {
    id: "StartUserNode",
    type: "start",
    name: "发起人",
    childNode: {
      id: "EndEvent",
      type: "end",
      name: "结束"
    }
  };
}

export function createEmptyNode(type: FlowNodeType, childNode?: FlowNode): FlowNode {
  if (type === "approval") {
    return {
      id: generateId("Activity"),
      type,
      name: "审批人",
      approvalMode: "any",
      candidateStrategy: "USER",
      candidateParam: { user_ids: [] },
      formPermissions: {},
      rejectPolicyType: "terminate",
      childNode
    };
  }
  if (type === "cc") {
    return {
      id: generateId("Activity"),
      type,
      name: "抄送人",
      candidateStrategy: "USER",
      candidateParam: { user_ids: [] },
      childNode
    };
  }
  if (type === "delay") {
    return {
      id: generateId("Delay"),
      type,
      name: "延迟器",
      seconds: 3600,
      childNode
    };
  }
  if (type === "condition_branch") {
    return {
      id: generateId("Gateway"),
      type,
      name: "条件分支",
      conditionNodes: [
        {
          id: generateId("Flow"),
          type: "condition",
          name: "条件1",
          defaultFlow: false,
          condition: { logic: "and", rules: [{ field: "", op: "eq", value: "" }] }
        },
        {
          id: generateId("Flow"),
          type: "condition",
          name: "其他情况",
          defaultFlow: true,
          condition: { logic: "and", rules: [] }
        }
      ],
      childNode
    };
  }
  return { id: generateId("Node"), type, name: NODE_TYPE_LABEL[type] || type, childNode };
}

function groupToWhen(group?: ConditionGroup) {
  const rules = (group?.rules || []).filter(rule => rule.field);
  if (!rules.length) return { always: true };
  const mapped = rules.map(rule => {
    const item: Record<string, any> = { field: rule.field, op: rule.op || "eq" };
    if (rule.op === "is_empty" || rule.op === "exists") {
      item.value = true;
    } else if (rule.op === "in" || rule.op === "not_in") {
      const raw = rule.value;
      if (Array.isArray(raw)) item.value = raw;
      else {
        item.value = String(raw ?? "")
          .split(/[,，\n]/)
          .map(part => part.trim())
          .filter(Boolean);
      }
    } else {
      item.value = rule.value ?? "";
    }
    return item;
  });
  if (mapped.length === 1) return mapped[0];
  return group?.logic === "or" ? { any: mapped } : { all: mapped };
}

function whenToGroup(when: any): ConditionGroup {
  if (!when) return { logic: "and", rules: [] };
  if (typeof when === "object" && Array.isArray(when.all)) {
    return { logic: "and", rules: when.all.map(ruleToUi) };
  }
  if (typeof when === "object" && Array.isArray(when.any)) {
    return { logic: "or", rules: when.any.map(ruleToUi) };
  }
  if (typeof when === "object" && when.field) {
    return { logic: "and", rules: [ruleToUi(when)] };
  }
  return { logic: "and", rules: [] };
}

function ruleToUi(rule: any): ConditionRule {
  if (!rule || typeof rule !== "object") {
    return { field: "", op: "eq", value: "" };
  }
  let value = rule.value;
  if (rule.op === "in" || rule.op === "not_in") {
    value = Array.isArray(value) ? value.join(",") : value ?? "";
  } else if (rule.op === "is_empty" || rule.op === "exists") {
    value = "";
  }
  return { field: rule.field || "", op: rule.op || "eq", value: value ?? "" };
}

function normalizePermissions(raw: any): Record<string, "edit" | "read" | "hidden"> {
  const result: Record<string, "edit" | "read" | "hidden"> = {};
  if (!raw || typeof raw !== "object") return result;
  Object.keys(raw).forEach(key => {
    const value = raw[key];
    if (key === "*" && (value === "edit" || value === "read" || value === "hidden")) return;
    if (value === "edit" || value === "read" || value === "hidden") result[key] = value;
  });
  return result;
}

function findMergeNode(branchEntries: string[], map: Record<string, any>): string | undefined {
  if (branchEntries.length < 2) return undefined;
  const reachable = (startId: string, seen = new Set<string>()): Set<string> => {
    if (!startId || seen.has(startId)) return new Set();
    seen.add(startId);
    const result = new Set<string>([startId]);
    const node = map[startId];
    if (!node) return result;
    if (node.type !== "end" && node.next) {
      reachable(node.next, seen).forEach(id => result.add(id));
    }
    if (node.type === "condition") {
      (node.branches || []).forEach((branch: any) => {
        if (branch?.next) reachable(branch.next, seen).forEach(id => result.add(id));
      });
    }
    return result;
  };
  const sets = branchEntries.map(id => reachable(id));
  const firstPath: string[] = [];
  let cursor = branchEntries[0];
  const visited = new Set<string>();
  while (cursor && map[cursor] && !visited.has(cursor)) {
    visited.add(cursor);
    firstPath.push(cursor);
    const node = map[cursor];
    if (node.type === "end" || !node.next) break;
    cursor = node.next;
  }
  for (const candidate of firstPath) {
    if (sets.every(set => set.has(candidate))) return candidate;
  }
  return undefined;
}

export function flowModelToTree(model?: FlowModel | null): FlowNode {
  const nodesArray = model?.nodes || [];
  if (!nodesArray.length) return createDefaultTree();
  const map: Record<string, any> = {};
  nodesArray.forEach(node => {
    if (node?.id) map[node.id] = node;
  });
  const start = nodesArray.find(node => node.type === "start");
  if (!start) return createDefaultTree();

  const build = (
    nodeId: string | undefined,
    stopId: string | undefined,
    ancestors: Set<string>
  ): FlowNode | undefined => {
    if (!nodeId || nodeId === stopId) return undefined;
    const node = map[nodeId];
    if (!node || ancestors.has(nodeId)) return undefined;
    const nextAncestors = new Set(ancestors);
    nextAncestors.add(nodeId);

    if (node.type === "end") {
      return { id: node.id, type: "end", name: node.name || "结束" };
    }
    if (node.type === "approval") {
      const reject = node.reject_policy;
      const rejectType =
        typeof reject === "string" ? reject : reject?.type || "terminate";
      const isEmptyPolicy = !!node.empty_policy?.strategy;
      return {
        id: node.id,
        type: "approval",
        name: node.name || "审批人",
        childNode: build(node.next, stopId, nextAncestors),
        approvalMode: node.approval_mode || "any",
        candidateStrategy: node.candidate?.strategy || "USER",
        candidateParam: { ...(node.candidate?.param || {}) },
        formPermissions: normalizePermissions(node.form_permissions),
        skipStartUser: !!node.skip_start_user,
        emptyStrategy: isEmptyPolicy ? node.empty_policy.strategy : "",
        emptyParam: isEmptyPolicy ? { ...(node.empty_policy.param || {}) } : {},
        rejectPolicyType: rejectType,
        rejectTarget: typeof reject === "object" ? reject?.target : undefined
      };
    }
    if (node.type === "cc") {
      return {
        id: node.id,
        type: "cc",
        name: node.name || "抄送人",
        childNode: build(node.next, stopId, nextAncestors),
        candidateStrategy: node.candidate?.strategy || "USER",
        candidateParam: { ...(node.candidate?.param || {}) }
      };
    }
    if (node.type === "delay") {
      return {
        id: node.id,
        type: "delay",
        name: node.name || "延迟器",
        seconds: Number(node.seconds) || 3600,
        childNode: build(node.next, stopId, nextAncestors)
      };
    }
    if (node.type === "condition") {
      const branches = node.branches || [];
      const entries = branches.map((branch: any) => branch?.next || "").filter(Boolean);
      const mergeId = entries.length >= 2 ? findMergeNode(entries, map) : undefined;
      const conditionNodes = branches.map((branch: any, index: number) => ({
        id: branch.id || generateId("Flow"),
        type: "condition" as FlowNodeType,
        name: branch.name || (branch.default ? "其他情况" : `条件${index + 1}`),
        defaultFlow: !!branch.default,
        condition: whenToGroup(branch.when),
        childNode: build(branch.next, mergeId, new Set(nextAncestors))
      }));
      return {
        id: node.id,
        type: "condition_branch",
        name: node.name || "条件分支",
        conditionNodes,
        childNode:
          mergeId && mergeId !== stopId
            ? build(mergeId, stopId, new Set(nextAncestors))
            : undefined
      };
    }
    return undefined;
  };

  return {
    id: start.id,
    type: "start",
    name: start.name || "发起人",
    childNode: build(start.next, undefined, new Set([start.id])) || {
      id: "EndEvent",
      type: "end",
      name: "结束"
    }
  };
}

export function treeToFlowModel(root: FlowNode): FlowModel {
  const nodes: any[] = [];
  const pushed = new Set<string>();
  const ensureEnd = () => {
    if (!pushed.has("EndEvent")) {
      nodes.push({ id: "EndEvent", type: "end", name: "结束" });
      pushed.add("EndEvent");
    }
    return "EndEvent";
  };
  const pushNode = (node: any) => {
    if (!pushed.has(node.id)) {
      nodes.push(node);
      pushed.add(node.id);
    }
  };

  const emit = (node: FlowNode | undefined, afterId?: string): string | undefined => {
    if (!node) return afterId;
    if (node.type === "end") {
      const endId = node.id || "EndEvent";
      if (!pushed.has(endId)) {
        pushNode({ id: endId, type: "end", name: node.name || "结束" });
      }
      return endId;
    }
    if (node.type === "start") {
      const next = emit(node.childNode, afterId) || ensureEnd();
      pushNode({ id: node.id || "StartUserNode", type: "start", name: node.name || "发起人", next });
      return node.id || "StartUserNode";
    }
    if (node.type === "approval") {
      const next = emit(node.childNode, afterId) || ensureEnd();
      const graphNode: any = {
        id: node.id,
        type: "approval",
        name: node.name || "审批人",
        approval_mode: node.approvalMode || "any",
        candidate: {
          strategy: node.candidateStrategy || "USER",
          param: node.candidateParam || {}
        },
        form_permissions: normalizePermissions(node.formPermissions),
        reject_policy:
          node.rejectPolicyType === "return_node"
            ? { type: "return_node", target: node.rejectTarget || "start" }
            : node.rejectPolicyType || "terminate",
        next
      };
      if (node.skipStartUser) graphNode.skip_start_user = true;
      if (node.emptyStrategy) {
        graphNode.empty_policy = {
          strategy: node.emptyStrategy,
          param: node.emptyStrategy === "USER" ? node.emptyParam || {} : {}
        };
      }
      pushNode(graphNode);
      return node.id;
    }
    if (node.type === "cc") {
      const next = emit(node.childNode, afterId) || ensureEnd();
      pushNode({
        id: node.id,
        type: "cc",
        name: node.name || "抄送人",
        candidate: {
          strategy: node.candidateStrategy || "USER",
          param: node.candidateParam || {}
        },
        next
      });
      return node.id;
    }
    if (node.type === "delay") {
      const next = emit(node.childNode, afterId) || ensureEnd();
      pushNode({
        id: node.id,
        type: "delay",
        name: node.name || "延迟器",
        seconds: Math.max(1, Number(node.seconds) || 3600),
        next
      });
      return node.id;
    }
    if (node.type === "condition_branch") {
      const conditionNodes = node.conditionNodes || [];
      if (!conditionNodes.length) return afterId;
      const after = emit(node.childNode, afterId) || ensureEnd();
      const branches = conditionNodes.map(cond => {
        const next = emit(cond.childNode, after) || after;
        if (cond.defaultFlow) {
          return { id: cond.id, name: cond.name || "其他情况", default: true, next };
        }
        return {
          id: cond.id,
          name: cond.name || "条件",
          when: groupToWhen(cond.condition),
          next
        };
      });
      pushNode({
        id: node.id,
        type: "condition",
        name: node.name || "条件分支",
        branches
      });
      return node.id;
    }
    return afterId;
  };

  emit(root, undefined);
  if (!nodes.some(node => node.type === "end")) ensureEnd();
  return { nodes };
}

function valuesToText(values: any, lookup: Map<any, string>) {
  const list = Array.isArray(values) ? values : values === undefined || values === null ? [] : [values];
  const names = list.map(value => lookup.get(value) || lookup.get(String(value))).filter(Boolean);
  return names.join("、");
}

function resolveRoleCodes(param: Record<string, any>, roles: RoleOption[]) {
  if (Array.isArray(param.role_codes) && param.role_codes.length) return param.role_codes;
  const codes = (param.role_ids || [])
    .map((id: any) => roles.find(role => role.id === Number(id) || role.id === id)?.code)
    .filter(Boolean);
  return codes.length ? codes : param.role_ids || [];
}

export function candidateParamText(
  strategy: string | undefined,
  param: Record<string, any> | undefined,
  options: {
    users: UserOption[];
    roles: RoleOption[];
    groups: GroupOption[];
    fields?: FormField[];
  }
): string {
  const code = strategy || "USER";
  const data = param || {};
  if (code === "START_USER") return "发起人本人";
  if (code === "START_USER_SELECT") return "由发起人选择";
  if (code === "APPROVE_USER_SELECT") return "由上一节点审批人选择";
  if (code === "PROJECT_MEMBER") return data.can_release ? "项目成员（可发布）" : "项目成员";
  if (code === "USER") {
    const map = new Map(options.users.map(user => [user.id, user.label || user.nickname || user.username]));
    const text = valuesToText(data.user_ids || [], map);
    return text || "未选择成员";
  }
  if (code === "ROLE") {
    const codes = resolveRoleCodes(data, options.roles);
    const map = new Map<any, string>(options.roles.map(role => [role.code, role.name]));
    options.roles.forEach(role => map.set(role.id, role.name));
    const text = valuesToText(codes, map);
    return text || "未选择角色";
  }
  if (code === "USER_GROUP" || code === "GROUP_LEADER") {
    const map = new Map(options.groups.map(group => [group.id, group.name]));
    const text = valuesToText(data.group_ids || [], map);
    return text || "未选择用户组";
  }
  if (code === "FORM_USER") {
    const field = (options.fields || []).find(item => item.key === data.field);
    return field ? `表单字段：${field.label}` : "未选择表单字段";
  }
  if (code === "EXPRESSION") {
    return data.variable ? `变量：${data.variable}` : "未配置变量";
  }
  return strategyLabel(code);
}

export function conditionText(condition?: ConditionGroup): string {
  const rules = (condition?.rules || []).filter(rule => rule.field);
  if (!rules.length) return "未配置条件";
  const joiner = condition?.logic === "or" ? " 或 " : " 且 ";
  return rules
    .map(rule => {
      const opLabel = CONDITION_OPERATORS.find(item => item.value === rule.op)?.label || rule.op;
      const fieldLabel =
        SYSTEM_CONDITION_FIELDS.find(item => item.key === rule.field)?.label || rule.field;
      const hideValue = rule.op === "is_empty" || rule.op === "exists";
      return `${fieldLabel} ${opLabel}${hideValue ? "" : ` ${rule.value ?? ""}`}`;
    })
    .join(joiner);
}

export function nodeDisplayText(
  node: FlowNode,
  options: {
    users: UserOption[];
    roles: RoleOption[];
    groups: GroupOption[];
    fields?: FormField[];
  }
) {
  if (node.type === "approval" || node.type === "cc") {
    return candidateParamText(node.candidateStrategy, node.candidateParam, options);
  }
  if (node.type === "delay") {
    return `延迟 ${Math.round((node.seconds || 0) / 60)} 分钟`;
  }
  if (node.type === "condition") {
    if (node.defaultFlow) return "其他条件均不满足时进入";
    return conditionText(node.condition);
  }
  if (node.type === "condition_branch") {
    return "条件分支";
  }
  if (node.type === "start") return "所有人可发起";
  return "";
}

export function defaultFormPermissions(schema: FormSchema | null | undefined, node: FlowNode) {
  const map: Record<string, "edit" | "read" | "hidden"> = {};
  const configured = node.formPermissions || {};
  (schema?.fields || []).forEach(field => {
    map[field.key] = configured[field.key] || (node.type === "start" ? "edit" : "read");
  });
  return map;
}
