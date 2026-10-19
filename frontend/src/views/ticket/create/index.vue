<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { useRouter } from "vue-router";
import { message } from "@/utils/message";
import {
  createTicket,
  getCategories,
  getProcesses,
  PRIORITY_OPTIONS,
  type FormField,
  type TicketCategory,
  type TicketPriority,
  type TicketProcess
} from "@/api/ticket";
import { IconifyIconOnline } from "@/components/ReIcon";

defineOptions({ name: "TicketCreate" });

const router = useRouter();

// ---------------- ① 分类 ----------------

const categories = ref<TicketCategory[]>([]);
const loadingCategories = ref(false);
const category = ref<TicketCategory | null>(null);

const enabledCategories = computed(() =>
  categories.value.filter(c => c.enabled)
);

async function loadCategories() {
  loadingCategories.value = true;
  try {
    const r = await getCategories();
    categories.value = r.data || [];
  } finally {
    loadingCategories.value = false;
  }
}

function pickCategory(c: TicketCategory) {
  category.value = c;
  process.value = null;
  loadProcesses(c.id);
}

// ---------------- ② 流程 ----------------

const processes = ref<TicketProcess[]>([]);
const loadingProcesses = ref(false);
const process = ref<TicketProcess | null>(null);

async function loadProcesses(categoryId: number) {
  loadingProcesses.value = true;
  try {
    const r = await getProcesses({
      category: categoryId,
      is_active: "true",
      page: 1,
      page_size: 200
    });
    processes.value = r.data?.list || [];
  } finally {
    loadingProcesses.value = false;
  }
}

function pickProcess(p: TicketProcess) {
  process.value = p;
  initFormData(p.form_fields || []);
}

// ---------------- ③ 表单 ----------------

const form = reactive({
  title: "",
  priority: "normal" as TicketPriority
});

const formData = ref<Record<string, any>>({});

function initFormData(fields: FormField[]) {
  const data: Record<string, any> = {};
  for (const f of fields) {
    data[f.key] = f.type === "number" ? null : f.type === "select" ? null : "";
  }
  formData.value = data;
}

function validate(): string | null {
  if (!form.title.trim()) return "请填写工单标题";
  for (const f of process.value?.form_fields || []) {
    if (!f.required) continue;
    const v = formData.value[f.key];
    if (v === null || v === undefined || v === "") {
      return `请填写「${f.label}」`;
    }
  }
  return null;
}

const submitting = ref(false);

async function submit() {
  if (!process.value) return;
  const err = validate();
  if (err) {
    message(err, { type: "warning" });
    return;
  }
  submitting.value = true;
  try {
    await createTicket({
      process: process.value.id,
      title: form.title.trim(),
      priority: form.priority,
      form_data: formData.value
    });
    message("工单已提交", { type: "success" });
    router.push("/ticket/mine");
  } finally {
    submitting.value = false;
  }
}

onMounted(loadCategories);
</script>

<template>
  <div class="page">
    <div class="page-header">
      <h2>提交工单</h2>
    </div>

    <!-- ① 选择分类 -->
    <div class="section">
      <div class="section-title">① 选择工单分类</div>
      <n-spin :show="loadingCategories">
        <div v-if="enabledCategories.length" class="category-grid">
          <div
            v-for="c in enabledCategories"
            :key="c.id"
            class="category-card"
            :class="{ active: category?.id === c.id }"
            @click="pickCategory(c)"
          >
            <span class="category-icon">
              <IconifyIconOnline :icon="c.icon || 'ri:file-list-3-line'" />
            </span>
            <div class="category-info">
              <div class="category-name">{{ c.name }}</div>
              <div class="category-desc">{{ c.description || c.code }}</div>
            </div>
          </div>
        </div>
        <n-empty
          v-else-if="!loadingCategories"
          description="暂无可用分类，请联系管理员在「工单分类」中创建"
          class="block-empty"
        />
      </n-spin>
    </div>

    <!-- ② 选择流程 -->
    <div v-if="category" class="section">
      <div class="section-title">② 选择「{{ category.name }}」下的流程</div>
      <n-spin :show="loadingProcesses">
        <div v-if="processes.length" class="process-list">
          <div
            v-for="p in processes"
            :key="p.id"
            class="process-item"
            :class="{ active: process?.id === p.id }"
            @click="pickProcess(p)"
          >
            <div class="process-main">
              <span class="process-name">{{ p.name }}</span>
              <n-tag size="tiny" :bordered="false">v{{ p.version }}</n-tag>
            </div>
            <div class="process-desc">{{ p.description || "暂无描述" }}</div>
          </div>
        </div>
        <n-empty
          v-else-if="!loadingProcesses"
          description="该分类下暂无启用的流程，请联系管理员在「流程定义」中配置"
          class="block-empty"
        />
      </n-spin>
    </div>

    <!-- ③ 填写表单 -->
    <div v-if="process" class="section">
      <div class="section-title">③ 填写「{{ process.name }}」工单信息</div>
      <n-form
        label-placement="left"
        label-width="110px"
        class="ticket-form"
        require-mark-placement="left"
      >
        <n-form-item label="工单标题" required>
          <n-input
            v-model:value="form.title"
            maxlength="100"
            show-count
            placeholder="一句话说明你的需求"
          />
        </n-form-item>
        <n-form-item label="优先级" required>
          <n-radio-group v-model:value="form.priority">
            <n-radio-button
              v-for="o in PRIORITY_OPTIONS"
              :key="o.value"
              :value="o.value"
            >
              {{ o.label }}
            </n-radio-button>
          </n-radio-group>
        </n-form-item>
        <n-form-item
          v-for="f in process.form_fields || []"
          :key="f.key"
          :label="f.label"
          :required="f.required"
        >
          <n-input
            v-if="f.type === 'text'"
            v-model:value="formData[f.key]"
            :placeholder="`请输入${f.label}`"
          />
          <n-input
            v-else-if="f.type === 'textarea'"
            v-model:value="formData[f.key]"
            type="textarea"
            :autosize="{ minRows: 3 }"
            :placeholder="`请输入${f.label}`"
          />
          <n-input-number
            v-else-if="f.type === 'number'"
            v-model:value="formData[f.key]"
            class="full-width"
            :placeholder="`请输入${f.label}`"
          />
          <n-select
            v-else-if="f.type === 'select'"
            v-model:value="formData[f.key]"
            :options="(f.options || []).map(o => ({ label: o, value: o }))"
            clearable
            :placeholder="`请选择${f.label}`"
          />
          <n-date-picker
            v-else-if="f.type === 'date'"
            v-model:formatted-value="formData[f.key]"
            type="date"
            value-format="yyyy-MM-dd"
            class="full-width"
            :placeholder="`请选择${f.label}`"
          />
          <n-input
            v-else
            v-model:value="formData[f.key]"
            :placeholder="`请输入${f.label}`"
          />
        </n-form-item>
      </n-form>

      <div class="submit-bar">
        <n-button @click="router.push('/ticket/mine')">取消</n-button>
        <n-button type="primary" :loading="submitting" @click="submit">
          提交工单
        </n-button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.page-header {
  margin-bottom: 16px;
}

.section {
  padding: 18px 20px;
  margin-bottom: 14px;
  background: var(--bg-card, #fff);
  border-radius: var(--radius, 8px);
  box-shadow: var(--shadow-sm);
}

.section-title {
  margin-bottom: 14px;
  font-size: 14px;
  font-weight: 600;
}

.block-empty {
  padding: 24px 0;
}

.category-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 12px;
}

.category-card {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 14px;
  cursor: pointer;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 8px;
  transition:
    border-color 0.15s,
    box-shadow 0.15s;
}

.category-card:hover {
  border-color: var(--primary-color, #18a058);
}

.category-card.active {
  border-color: var(--primary-color, #18a058);
  box-shadow: 0 0 0 2px rgb(24 160 88 / 12%);
}

.category-icon {
  display: flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  font-size: 18px;
  color: var(--primary-color, #18a058);
  background: rgb(24 160 88 / 10%);
  border-radius: 8px;
}

.category-info {
  min-width: 0;
}

.category-name {
  font-size: 13px;
  font-weight: 600;
}

.category-desc {
  margin-top: 2px;
  overflow: hidden;
  font-size: 12px;
  color: var(--text-muted, #909399);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.process-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.process-item {
  padding: 12px 14px;
  cursor: pointer;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 8px;
  transition: border-color 0.15s;
}

.process-item:hover {
  border-color: var(--primary-color, #18a058);
}

.process-item.active {
  border-color: var(--primary-color, #18a058);
  box-shadow: 0 0 0 2px rgb(24 160 88 / 12%);
}

.process-main {
  display: flex;
  gap: 8px;
  align-items: center;
}

.process-name {
  font-size: 13px;
  font-weight: 600;
}

.process-desc {
  margin-top: 4px;
  font-size: 12px;
  color: var(--text-muted, #909399);
}

.ticket-form {
  max-width: 720px;
}

.full-width {
  width: 100%;
}

.submit-bar {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
  max-width: 720px;
  padding-top: 8px;
}
</style>
