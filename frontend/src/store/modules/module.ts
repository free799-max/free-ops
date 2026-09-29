import { defineStore } from "pinia";
import type { AppModuleKey } from "@/config/modules";
import { store, storageLocal, responsiveStorageNameSpace } from "../utils";

export const useModuleStore = defineStore("pure-module", {
  state: () => ({
    // 当前激活的功能模块（顶部模块切换器），默认 CMDB
    currentModule:
      storageLocal().getItem<{ currentModule: AppModuleKey }>(
        `${responsiveStorageNameSpace()}module`
      )?.currentModule ?? ("cmdb" as AppModuleKey)
  }),
  actions: {
    setModule(key: AppModuleKey) {
      this.currentModule = key;
      storageLocal().setItem(`${responsiveStorageNameSpace()}module`, {
        currentModule: key
      });
    }
  }
});

export function useModuleStoreHook() {
  return useModuleStore(store);
}
