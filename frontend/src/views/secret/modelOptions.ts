import type { AssetModel } from "@/api/cmdb";

export interface ModelOption {
  label: string;
  value: number;
}

export interface ModelOptionGroup {
  type: "group";
  key: string;
  label: string;
  children: ModelOption[];
}

export type ModelOptionGroups = Array<ModelOption | ModelOptionGroup>;

const UNGROUPED_KEY = "ungrouped";

/**
 * 把 CMDB 模型整理成 NSelect 可直接使用的分组选项。
 *
 * 分组顺序沿用接口返回顺序（后端已按 分组排序 → 组内排序 → id 排好），
 * 未归属分组的模型统一收进「未分组」并固定排在最后；
 * 若所有模型都没有分组，则退化为平铺选项，不显示分组标题。
 */
export function groupModelOptions(models: AssetModel[]): ModelOptionGroups {
  const groups = new Map<string, ModelOptionGroup>();

  for (const model of models) {
    const key = model.group != null ? `g-${model.group}` : UNGROUPED_KEY;
    let group = groups.get(key);
    if (!group) {
      group = {
        type: "group",
        key,
        label: model.group != null ? model.group_name || "未分组" : "未分组",
        children: []
      };
      groups.set(key, group);
    }
    group.children.push({ label: model.name, value: model.id });
  }

  const ordered = [...groups.values()];
  const ungrouped = groups.get(UNGROUPED_KEY);
  if (ungrouped) {
    ordered.splice(ordered.indexOf(ungrouped), 1);
    ordered.push(ungrouped);
  }

  if (ordered.length === 1 && ordered[0].key === UNGROUPED_KEY) {
    return ordered[0].children;
  }
  return ordered;
}
