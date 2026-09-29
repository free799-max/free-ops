<script setup lang="ts">
import { initRouter } from "@/router/utils";
import { storageLocal } from "@pureadmin/utils";
import { ref } from "vue";
import { useUserStoreHook } from "@/store/modules/user";
import { usePermissionStoreHook } from "@/store/modules/permission";

defineOptions({
  name: "PermissionPage"
});

const username = ref(useUserStoreHook()?.username);

const options = [
  {
    value: "admin",
    label: "管理员角色"
  },
  {
    value: "common",
    label: "普通角色"
  }
];

function onChange() {
  useUserStoreHook()
    .loginByUsername({ username: username.value, password: "admin123" })
    .then(res => {
      if (res.success) {
        storageLocal().removeItem("async-routes");
        usePermissionStoreHook().clearAllCachePage();
        initRouter();
      }
    });
}
</script>

<template>
  <div class="page">
    <n-alert type="info" :bordered="false" class="desc">
      模拟后台根据不同角色返回对应路由，观察左侧菜单变化（管理员角色可查看系统管理菜单、普通角色不可查看系统管理菜单）
    </n-alert>
    <n-card title="当前角色" class="role-card">
      <n-space align="center">
        <span class="role-name">{{ username }}</span>
        <n-select
          v-model:value="username"
          :options="options"
          class="role-select"
          @update:value="onChange"
        />
      </n-space>
    </n-card>
  </div>
</template>

<style scoped>
.desc {
  margin-bottom: 16px;
}

.role-card {
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.role-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.role-select {
  width: 160px;
}
</style>
