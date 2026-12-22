import { defineStore } from "pinia";
import { ref } from "vue";
import { visibleTrees, type TreeMenu } from "@/api/serviceTrees";
import { useMultiTagsStoreHook } from "./multiTags";

export const useServiceTrees = defineStore("serviceTrees", () => {
  const trees = ref<TreeMenu[]>([]);
  const canManage = ref(false);
  const error = ref(false);
  let pending: Promise<void> | undefined;
  let epoch = 0;

  function reset() {
    epoch++;
    pending = undefined;
    trees.value = [];
    canManage.value = false;
    error.value = false;
  }
  function load(force = false) {
    if (pending && !force) return pending;
    const id = ++epoch;
    pending = visibleTrees()
      .then(({ data }) => {
        if (id !== epoch) return;
        error.value = false;
        trees.value = data.trees ?? [];
        canManage.value = !!data.can_manage;
        const tags = useMultiTagsStoreHook();
        for (const tag of [...tags.multiTags]) {
          if (
            tag.name === "AssetServiceTree" &&
            !trees.value.some(t => String(t.id) === tag.params?.treeId)
          )
            tags.handleTags("splice", tag.path);
        }
      })
      .catch(() => {
        if (id === epoch) error.value = true;
      })
      .finally(() => {
        if (id === epoch) pending = undefined;
      });
    return pending;
  }
  function title(tag: {
    name?: string;
    params?: Record<string, string>;
    meta?: { title?: string };
  }) {
    if (tag.name === "AssetsNavigation" && trees.value.length)
      return "全部资产";
    if (tag.name === "AssetServiceTree")
      return (
        trees.value.find(t => String(t.id) === tag.params?.treeId)?.name ??
        "服务树"
      );
    return tag.meta?.title;
  }
  return { trees, canManage, error, load, reset, title };
});
