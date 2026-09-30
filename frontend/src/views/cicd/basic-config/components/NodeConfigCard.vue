<script setup lang="ts">
import { ref } from "vue";
import type { FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import { createBuildNode, updateBuildNode, type BuildNode } from "@/api/cicd";

const props = defineProps<{
  instance: BuildNode | null;
  regions: { label: string; value: number }[];
}>();
const emit = defineEmits<{
  saved: [instance: BuildNode];
}>();

const formRef = ref<FormInst | null>(null);
const saving = ref(false);
const form = ref({
  name: props.instance?.name ?? "",
  region: props.instance?.region ?? null,
  host: props.instance?.host ?? "",
  ssh_port: props.instance?.ssh_port ?? 22,
  auth_type: props.instance?.auth_type ?? ("password" as "password" | "key"),
  ssh_user: props.instance?.ssh_user ?? "",
  credential: "",
  labels: props.instance ? [...props.instance.labels] : [],
  max_concurrent: props.instance?.max_concurrent ?? 2,
  is_active: props.instance?.is_active ?? true,
  description: props.instance?.description ?? ""
});

const rules: FormRules = {
  name: { required: true, message: "请填写节点名称", trigger: "blur" },
  region: {
    required: true,
    type: "number",
    message: "请选择所属区域",
    trigger: "change"
  },
  host: { required: true, message: "请填写主机地址", trigger: "blur" },
  ssh_user: { required: true, message: "请填写登录用户", trigger: "blur" }
};

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  saving.value = true;
  try {
    const data: Partial<BuildNode> = {
      name: form.value.name.trim(),
      region: form.value.region ?? undefined,
      host: form.value.host.trim(),
      ssh_port: form.value.ssh_port,
      auth_type: form.value.auth_type,
      ssh_user: form.value.ssh_user.trim(),
      labels: form.value.labels,
      max_concurrent: form.value.max_concurrent,
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (form.value.credential) {
      data.credential = form.value.credential;
    }
    const saved = props.instance
      ? (await updateBuildNode(props.instance.id, data)).data
      : (await createBuildNode(data)).data;
    message("已保存", { type: "success" });
    emit("saved", saved);
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <div class="config-card">
    <n-form
      ref="formRef"
      :model="form"
      :rules="rules"
      size="small"
      label-placement="left"
      label-width="80px"
    >
      <n-grid :cols="2" :x-gap="24">
        <n-form-item-gi label="名称" path="name">
          <n-input v-model:value="form.name" placeholder="节点名称" />
        </n-form-item-gi>
        <n-form-item-gi label="所属区域" path="region">
          <n-select
            v-model:value="form.region"
            :options="regions"
            placeholder="选择构建区域"
          />
        </n-form-item-gi>
        <n-form-item-gi label="主机地址" path="host">
          <n-input
            v-model:value="form.host"
            placeholder="IP 或域名，如 10.0.0.1"
          />
        </n-form-item-gi>
        <n-form-item-gi label="SSH 端口">
          <n-input-number
            v-model:value="form.ssh_port"
            :min="1"
            :max="65535"
            placeholder="22"
            style="width: 100%"
          />
        </n-form-item-gi>
        <n-form-item-gi label="认证方式">
          <n-radio-group v-model:value="form.auth_type">
            <n-radio-button value="password">密码</n-radio-button>
            <n-radio-button value="key">私钥</n-radio-button>
          </n-radio-group>
        </n-form-item-gi>
        <n-form-item-gi label="登录用户" path="ssh_user">
          <n-input v-model:value="form.ssh_user" placeholder="如 root" />
        </n-form-item-gi>
        <n-form-item-gi label="凭证" :span="2">
          <n-input
            v-if="form.auth_type === 'password'"
            v-model:value="form.credential"
            type="password"
            show-password-on="click"
            :placeholder="instance ? '留空则不修改' : '登录密码'"
          />
          <n-input
            v-else
            v-model:value="form.credential"
            type="textarea"
            :rows="3"
            :placeholder="instance ? '留空则不修改' : '粘贴 SSH 私钥内容'"
          />
        </n-form-item-gi>
        <n-form-item-gi label="标签" :span="2">
          <n-dynamic-tags
            v-model:value="form.labels"
            size="small"
            placeholder="如 linux、x86_64、docker"
          />
        </n-form-item-gi>
        <n-form-item-gi label="最大并发数">
          <n-input-number
            v-model:value="form.max_concurrent"
            :min="1"
            style="width: 100%"
          />
        </n-form-item-gi>
        <n-form-item-gi label="启用">
          <n-switch v-model:value="form.is_active" size="small" />
        </n-form-item-gi>
        <n-form-item-gi label="描述" :span="2">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :rows="2"
            placeholder="选填"
          />
        </n-form-item-gi>
      </n-grid>
    </n-form>

    <div class="card-footer">
      <n-button type="primary" size="small" :loading="saving" @click="save">
        保存设置
      </n-button>
    </div>
  </div>
</template>

<style scoped>
.config-card {
  padding: 20px 24px;
  margin-bottom: 16px;
  background: var(--bg-card, #fff);
  border: 1px solid var(--border-color, #e5e7eb);
  border-radius: 12px;
}

.card-footer {
  display: flex;
  justify-content: flex-end;
  padding-top: 4px;
}

.config-card :deep(.n-radio-button.n-radio-button--checked) {
  background: var(--primary);
  border-color: var(--primary);
  box-shadow: none;
}

.config-card
  :deep(.n-radio-button.n-radio-button--checked .n-radio-button__state-border),
.config-card
  :deep(
    .n-radio-button.n-radio-button--focus:not(:active)
      .n-radio-button__state-border
  ) {
  box-shadow: none;
}

.config-card :deep(.n-radio-button.n-radio-button--checked .n-radio__label) {
  font-weight: 500;
  color: #fff;
}

.config-card :deep(.n-radio-button:not(.n-radio-button--checked):hover) {
  color: var(--primary);
}
</style>
