<script setup lang="ts">
import { computed, ref } from "vue";
import { syncApi, kinds, type Plan, type Source } from "@/api/cmdbSync";
import { message } from "@/utils/message";

const props = defineProps<{ sources: Source[] }>();
const emit = defineEmits<{ saved: [] }>();
const show = ref(false),
  busy = ref(false);
const plan = ref<Plan>({
  id: 0,
  name: "",
  source: null,
  kinds: ["cloud_vm"],
  cron: "",
  auto_update: false,
  enabled: true
});
const selected = computed(() =>
  props.sources.find(x => x.id === plan.value.source)
);
const provider = computed(() => selected.value?.provider);
const netbox = computed(() => provider.value === "netbox");
const inventory = computed(
  () => provider.value === "inventory" || netbox.value
);
const options = (data: Record<string, string>) =>
  Object.entries(data).map(([value, label]) => ({ value, label }));
function openPlan(item?: Plan) {
  plan.value = item
    ? JSON.parse(JSON.stringify(item))
    : {
        id: 0,
        name: "",
        source: null,
        kinds: ["cloud_vm"],
        cron: "",
        auto_update: false,
        enabled: true
      };
  show.value = true;
}
defineExpose({ openPlan });
function changeSource(id: number) {
  plan.value.source = id;
  plan.value.kinds = inventory.value ? ["physical_machine"] : ["cloud_vm"];
  plan.value.cron = "";
  plan.value.auto_update = false;
}
async function save() {
  busy.value = true;
  try {
    await syncApi.save("plans", plan.value);
    show.value = false;
    message("配置已保存", { type: "success" });
    emit("saved");
  } catch (e) {
    message((e as Error).message, { type: "error" });
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <n-drawer v-model:show="show" :width="560" style="max-width: 100vw">
    <n-drawer-content
      closable
      :title="(plan.id ? '编辑' : '新建') + '同步任务'"
    >
      <n-form label-placement="top">
        <n-form-item label="名称" required
          ><n-input
            v-model:value="plan.name"
            maxlength="80"
            placeholder="输入便于识别的名称"
        /></n-form-item>
        <n-form-item label="数据源" required
          ><n-select
            :value="plan.source"
            :disabled="!!plan.id"
            :options="
              sources.map(s => ({
                value: s.id,
                label: s.name + ' · ' + s.region,
                disabled: !s.enabled
              }))
            "
            @update:value="changeSource"
        /></n-form-item>
        <n-form-item label="资源类型" required
          ><n-select
            v-model:value="plan.kinds"
            multiple
            :disabled="inventory"
            :options="
              options(kinds).filter(
                k => (k.value === 'physical_machine') === inventory
              )
            "
        /></n-form-item>
        <n-alert v-if="inventory && !netbox" type="info"
          >保存后进入「资产发现」导入清单。依据序列号匹配现有物理机，确认前不会写入资产。</n-alert
        >
        <template v-else>
          <n-alert v-if="netbox" type="info"
            >定时拉取站点登记的带外管理地址，匹配后需人工确认。</n-alert
          >
          <n-alert
            v-if="
              selected?.provider === 'openstack' && plan.kinds.includes('vpc')
            "
            type="warning"
            >Neutron 网络将映射至 VPC 模型，请核对网络语义。</n-alert
          >
          <n-form-item label="定时采集（上海时区）"
            ><n-input
              v-model:value="plan.cron"
              clearable
              placeholder="留空仅手动执行，如 0 3 * * *"
              @clear="plan.cron = ''"
          /></n-form-item>
          <n-checkbox
            v-if="plan.cron && !inventory"
            v-model:checked="plan.auto_update"
            >定时自动更新无冲突的已绑定资产</n-checkbox
          >
        </template>
        <n-divider />
        <n-space align="center"
          ><n-switch v-model:value="plan.enabled" />启用</n-space
        >
      </n-form>
      <template #footer>
        <n-space>
          <n-button @click="show = false">取消</n-button>
          <n-button
            type="primary"
            :loading="busy"
            :disabled="!plan.name.trim()"
            @click="save"
            >保存</n-button
          >
        </n-space>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
