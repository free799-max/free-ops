import { defineStore } from "pinia";
import { appModules, type AppModuleKey } from "@/config/modules";
import { store, storageLocal, responsiveStorageNameSpace } from "../utils";

/** 本地缓存的模块可能已被删除，失效时回退到 CMDB */
function initialModule(): AppModuleKey {
  const cached = storageLocal().getItem<{ currentModule: AppModuleKey }>(
    `${responsiveStorageNameSpace()}module`
  )?.currentModule;
  return appModules.some(m => m.key === cached)
    ? cached
    : ("cmdb" as AppModuleKey);
}

export const useModuleStore = defineStore("pure-module", {
  state: () => ({
    // 当前激活的功能模块（顶部模块切换器），默认 CMDB
    currentModule: initialModule()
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
