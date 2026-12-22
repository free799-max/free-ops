import type { AssetModel } from "@/api/cmdb";

/** 模型订阅和资产数据共用接口返回的分组、模型顺序。 */
export function groupAssetModels(models: AssetModel[]) {
  const groups = new Map<
    string,
    { key: string; name: string; items: AssetModel[] }
  >();
  for (const model of models) {
    const key = String(model.group ?? "ungrouped");
    const group = groups.get(key);
    if (group) {
      group.items.push(model);
    } else {
      groups.set(key, {
        key,
        name: model.group_name || "未分组",
        items: [model]
      });
    }
  }
  return Array.from(groups.values());
}
