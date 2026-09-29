<script setup lang="ts">
import { hasAuth, getAuths } from "@/router/utils";

defineOptions({
  name: "PermissionButtonRouter"
});
</script>

<template>
  <div class="page">
    <n-alert type="info" :bordered="false" class="desc">
      当前拥有的code列表：{{ getAuths() }}
    </n-alert>

    <n-card title="组件方式判断权限" class="demo-card">
      <n-space wrap>
        <Auth value="permission:btn:add">
          <n-button secondary type="warning">
            拥有code：'permission:btn:add' 权限可见
          </n-button>
        </Auth>
        <Auth :value="['permission:btn:edit']">
          <n-button secondary type="primary">
            拥有code：['permission:btn:edit'] 权限可见
          </n-button>
        </Auth>
        <Auth
          :value="[
            'permission:btn:add',
            'permission:btn:edit',
            'permission:btn:delete'
          ]"
        >
          <n-button secondary type="error">
            拥有code：['permission:btn:add', 'permission:btn:edit',
            'permission:btn:delete'] 权限可见
          </n-button>
        </Auth>
      </n-space>
    </n-card>

    <n-card title="函数方式判断权限" class="demo-card">
      <n-space wrap>
        <n-button v-if="hasAuth('permission:btn:add')" secondary type="warning">
          拥有code：'permission:btn:add' 权限可见
        </n-button>
        <n-button
          v-if="hasAuth(['permission:btn:edit'])"
          secondary
          type="primary"
        >
          拥有code：['permission:btn:edit'] 权限可见
        </n-button>
        <n-button
          v-if="
            hasAuth([
              'permission:btn:add',
              'permission:btn:edit',
              'permission:btn:delete'
            ])
          "
          secondary
          type="error"
        >
          拥有code：['permission:btn:add', 'permission:btn:edit',
          'permission:btn:delete'] 权限可见
        </n-button>
      </n-space>
    </n-card>

    <n-card
      title="指令方式判断权限（该方式不能动态修改权限）"
      class="demo-card"
    >
      <n-space wrap>
        <n-button v-auth="'permission:btn:add'" secondary type="warning">
          拥有code：'permission:btn:add' 权限可见
        </n-button>
        <n-button v-auth="['permission:btn:edit']" secondary type="primary">
          拥有code：['permission:btn:edit'] 权限可见
        </n-button>
        <n-button
          v-auth="[
            'permission:btn:add',
            'permission:btn:edit',
            'permission:btn:delete'
          ]"
          secondary
          type="error"
        >
          拥有code：['permission:btn:add', 'permission:btn:edit',
          'permission:btn:delete'] 权限可见
        </n-button>
      </n-space>
    </n-card>
  </div>
</template>

<style scoped>
.desc {
  margin-bottom: 16px;
}

.demo-card {
  margin-bottom: 16px;
  border-radius: var(--radius);
  box-shadow: var(--shadow-sm);
}

.demo-card:last-child {
  margin-bottom: 0;
}
</style>
