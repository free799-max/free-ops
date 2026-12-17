<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import {
  NAlert,
  NButton,
  NDrawer,
  NDrawerContent,
  NForm,
  NFormItem,
  NIcon,
  NInput,
  NSelect,
  type InputInst
} from "naive-ui";
import Workflow from "~icons/ri/flow-chart";
import Send from "~icons/ri/send-plane-line";
import { ticketApi, type TicketType } from "@/api/ticket";
import { getOptionProjects, getOptionUsers } from "@/api/workflow";
import DynamicForm from "@/components/DynamicForm/index.vue";
import { message } from "@/utils/message";
import { PRIORITY_OPTIONS } from "../helpers";

const props = defineProps<{ type: TicketType }>();
const emit = defineEmits<{ closed: [] }>();
const router = useRouter();
const show = ref(true);
const submitting = ref(false);
const titleInput = ref<InputInst>();
const titleError = ref(false);
const error = ref("");
const form = reactive({
  title: "",
  description: "",
  priority: props.type.default_priority,
  project_id: null as number | null
});
const formData = ref<Record<string, unknown>>({});
const selections = reactive<Record<string, number[]>>({});
type Option = { label: string; value: number };
const projects = ref<Option[]>([]);
const users = ref<Option[]>([]);
const loadingProjects = ref(false);
const loadingUsers = ref(false);
const projectError = ref(false);
const userError = ref(false);

async function loadProjects() {
  loadingProjects.value = true;
  projectError.value = false;
  try {
    const { data } = await getOptionProjects();
    projects.value = data.map(item => ({ label: item.label, value: item.id }));
  } catch {
    projectError.value = true;
  } finally {
    loadingProjects.value = false;
  }
}

async function loadUsers() {
  loadingUsers.value = true;
  userError.value = false;
  try {
    const { data } = await getOptionUsers({ limit: 200 });
    users.value = data.map(user => ({
      label: user.label || user.nickname || user.username,
      value: user.id
    }));
  } catch {
    userError.value = true;
  } finally {
    loadingUsers.value = false;
  }
}

onMounted(() => {
  loadProjects();
  if (props.type.start_select_nodes?.length) loadUsers();
});

async function submit() {
  if (submitting.value) return;
  error.value = "";
  if (!form.title.trim()) {
    titleError.value = true;
    titleInput.value?.focus();
    return;
  }
  submitting.value = true;
  try {
    const res = await ticketApi.create({
      type_id: props.type.id,
      ...form,
      title: form.title.trim(),
      description: form.description.trim(),
      form_data: formData.value,
      assignee_selections: { ...selections }
    });
    message("工单已提交", { type: "success" });
    router.push(`/ticket/detail/${res.data.id}`);
  } catch (e) {
    error.value = e instanceof Error ? e.message : "提交失败，请重试";
  } finally {
    submitting.value = false;
  }
}
</script>

<template>
  <n-drawer
    v-model:show="show"
    width="min(600px, 100vw)"
    :mask-closable="false"
    :close-on-esc="!submitting"
    @after-leave="emit('closed')"
  >
    <n-drawer-content :title="type.name" :closable="!submitting">
      <div class="summary">
        <p v-if="type.description">{{ type.description }}</p>
        <span
          ><Workflow aria-hidden="true" />{{
            type.workflow_name || "无需审批"
          }}</span
        >
      </div>

      <n-form label-placement="top" :disabled="submitting" @submit.prevent>
        <n-form-item
          label="工单标题"
          required
          :validation-status="titleError ? 'error' : undefined"
          :feedback="titleError ? '请填写工单标题' : undefined"
        >
          <n-input
            ref="titleInput"
            v-model:value="form.title"
            :maxlength="255"
            show-count
            placeholder="用一句话描述问题或需求"
            @update:value="titleError = false"
          />
        </n-form-item>
        <div class="options">
          <n-form-item label="优先级">
            <n-select
              v-model:value="form.priority"
              :options="PRIORITY_OPTIONS"
            />
          </n-form-item>
          <n-form-item label="关联项目">
            <n-button
              v-if="projectError"
              text
              type="primary"
              @click="loadProjects"
            >
              项目加载失败，点击重试
            </n-button>
            <n-select
              v-else
              v-model:value="form.project_id"
              :options="projects"
              :loading="loadingProjects"
              clearable
              filterable
              placeholder="可选，关联 CMDB 项目"
            />
          </n-form-item>
        </div>
        <n-form-item label="详细描述">
          <n-input
            v-model:value="form.description"
            type="textarea"
            :autosize="{ minRows: 3, maxRows: 8 }"
            placeholder="补充背景、影响范围、期望结果等"
          />
        </n-form-item>
        <template v-if="type.form_schema?.fields?.length">
          <h3>{{ type.form_name || "补充信息" }}</h3>
          <DynamicForm v-model="formData" :schema="type.form_schema" />
        </template>
        <template v-if="type.start_select_nodes?.length">
          <h3>指定审批人</h3>
          <n-button v-if="userError" text type="primary" @click="loadUsers">
            审批人加载失败，点击重试
          </n-button>
          <template v-else>
            <n-form-item
              v-for="node in type.start_select_nodes"
              :key="node.id"
              :label="node.name"
            >
              <n-select
                v-model:value="selections[node.id]"
                multiple
                filterable
                :options="users"
                :loading="loadingUsers"
                placeholder="选择该节点的审批人"
              />
            </n-form-item>
          </template>
        </template>
      </n-form>
      <template #footer>
        <div class="footer">
          <n-alert v-if="error" type="error" role="alert">{{ error }}</n-alert>
          <div class="actions">
            <n-button :disabled="submitting" @click="show = false"
              >取消</n-button
            >
            <n-button type="primary" :loading="submitting" @click="submit">
              <template #icon
                ><n-icon><Send /></n-icon
              ></template>
              提交工单
            </n-button>
          </div>
        </div>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>

<style scoped>
.summary {
  padding: 14px 16px;
  margin-bottom: 20px;
  color: var(--db-text-body);
  overflow-wrap: anywhere;
  background: var(--db-primary-mist);
  border-radius: var(--radius);
}

.summary p {
  margin-bottom: 6px;
}

.summary span {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 13px;
  color: var(--primary);
}

.summary svg {
  flex-shrink: 0;
  font-size: 16px;
}

.options {
  display: grid;
  grid-template-columns: 1fr 2fr;
  gap: 16px;
}

h3 {
  padding: 16px 0 12px;
  margin-top: 4px;
  font-size: 15px;
  border-top: 1px solid var(--db-border);
}

.footer {
  display: grid;
  gap: 12px;
  width: 100%;
}

.actions {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

@media (width <= 480px) {
  .options {
    grid-template-columns: 1fr;
    gap: 0;
  }
}
</style>
