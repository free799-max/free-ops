<script setup lang="ts">
import { ref, watch } from "vue";
import type { FormInst, FormRules } from "naive-ui";
import { message } from "@/utils/message";
import {
  createJenkinsInstance,
  testJenkinsConnection,
  updateJenkinsInstance,
  type JenkinsInstance
} from "@/api/cicd";
import CloudSection from "./jenkins/CloudSection.vue";
import AgentSection from "./jenkins/AgentSection.vue";
import JobTemplateSection from "./jenkins/JobTemplateSection.vue";
import SecretPicker from "@/components/SecretPicker/index.vue";

const props = defineProps<{ instance: JenkinsInstance | null }>();
const emit = defineEmits<{
  saved: [instance: JenkinsInstance];
}>();

const formRef = ref<FormInst | null>(null);
const saving = ref(false);
const testing = ref(false);
const expandedNames = ref<string[]>([]);
/** 已展开过的 Section（懒挂载，展开一次后保持挂载不丢状态） */
const mountedSections = ref<string[]>([]);

watch(expandedNames, names => {
  names.forEach(n => {
    if (!mountedSections.value.includes(n)) {
      mountedSections.value.push(n);
    }
  });
});

async function testConnection() {
  if (!props.instance) return;
  testing.value = true;
  try {
    const r = await testJenkinsConnection(props.instance.id);
    message(r.message || `连接成功，Jenkins 版本 ${r.data?.version}`, {
      type: "success"
    });
  } catch (e: any) {
    message(e?.message || "连接失败", { type: "error" });
  } finally {
    testing.value = false;
  }
}
const form = ref({
  name: props.instance?.name ?? "",
  base_url: props.instance?.base_url ?? "",
  username: props.instance?.username ?? "",
  api_token: "",
  is_default: props.instance?.is_default ?? false,
  is_active: props.instance?.is_active ?? true,
  description: props.instance?.description ?? ""
});

const rules: FormRules = {
  name: { required: true, message: "请填写实例名称", trigger: "blur" },
  base_url: { required: true, message: "请填写服务地址", trigger: "blur" }
};

function onPickSecret(id: number) {
  form.value.api_token = `secret://${id}`;
}

async function save() {
  try {
    await formRef.value?.validate();
  } catch {
    return;
  }
  saving.value = true;
  try {
    const data: Partial<JenkinsInstance> = {
      name: form.value.name.trim(),
      base_url: form.value.base_url.trim(),
      username: form.value.username.trim(),
      is_default: form.value.is_default,
      is_active: form.value.is_active,
      description: form.value.description
    };
    if (form.value.api_token) {
      data.api_token = form.value.api_token;
    }
    const saved = props.instance
      ? (await updateJenkinsInstance(props.instance.id, data)).data
      : (await createJenkinsInstance(data)).data;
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
          <n-input v-model:value="form.name" placeholder="实例名称" />
        </n-form-item-gi>
        <n-form-item-gi label="服务地址" path="base_url">
          <n-input
            v-model:value="form.base_url"
            placeholder="https://jenkins.example.com"
          />
        </n-form-item-gi>
        <n-form-item-gi label="用户名">
          <n-input v-model:value="form.username" placeholder="选填" />
        </n-form-item-gi>
        <n-form-item-gi label="API Token">
          <div class="token-cell">
            <n-input
              v-model:value="form.api_token"
              type="password"
              show-password-on="click"
              :placeholder="
                instance
                  ? '留空则不修改，也可选择凭证引用'
                  : '选填，也可选择凭证引用'
              "
            />
            <SecretPicker secret-type="api_token" @select="onPickSecret" />
          </div>
        </n-form-item-gi>
        <n-form-item-gi label="默认实例">
          <n-switch v-model:value="form.is_default" size="small" />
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
      <n-button
        v-if="instance"
        size="small"
        :loading="testing"
        @click="testConnection"
      >
        测试连接
      </n-button>
      <n-button type="primary" size="small" :loading="saving" @click="save">
        保存设置
      </n-button>
    </div>

    <n-collapse
      v-if="instance"
      v-model:expanded-names="expandedNames"
      class="config-collapse"
    >
      <n-collapse-item title="Clouds 配置" name="cloud">
        <CloudSection
          v-if="mountedSections.includes('cloud')"
          :instance-id="instance.id"
        />
      </n-collapse-item>
      <n-collapse-item title="节点配置" name="agent">
        <AgentSection
          v-if="mountedSections.includes('agent')"
          :instance-id="instance.id"
        />
      </n-collapse-item>
      <n-collapse-item title="Job 模板配置" name="job-template">
        <JobTemplateSection
          v-if="mountedSections.includes('job-template')"
          :instance-id="instance.id"
        />
      </n-collapse-item>
    </n-collapse>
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
  gap: 10px;
  justify-content: flex-end;
  padding-top: 4px;
}

.token-cell {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  width: 100%;
}

.token-cell .n-input {
  flex: 1;
}

.config-collapse {
  margin-top: 20px;
  border-top: 1px solid var(--border-color, #e5e7eb);
}

.config-collapse :deep(.n-collapse-item__header) {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.config-collapse :deep(.n-collapse-item__content-inner) {
  padding: 8px 0 16px;
}
</style>
