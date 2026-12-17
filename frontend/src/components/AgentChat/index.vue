<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch
} from "vue";
import { useDialog } from "naive-ui";
import SparklingIcon from "~icons/ri/sparkling-2-line";
import RiAddLine from "~icons/ri/add-line";
import RiHistoryLine from "~icons/ri/history-line";
import RiDeleteBin6Line from "~icons/ri/delete-bin-6-line";
import RiCloseLine from "~icons/ri/close-line";
import RiDatabase2Line from "~icons/ri/database-2-line";
import RiRocket2Line from "~icons/ri/rocket-2-line";
import RiUploadCloud2Line from "~icons/ri/upload-cloud-2-line";
import RiPulseLine from "~icons/ri/pulse-line";
import RiAlertLine from "~icons/ri/alert-line";
import { useRouter } from "vue-router";
import { useWindowSize } from "@vueuse/core";
import { useUserStoreHook } from "@/store/modules/user";
import { useAgentChat } from "@/composables/useAgentChat";
import MessageItem from "./MessageItem.vue";
import Composer from "./Composer.vue";

defineOptions({ name: "AgentChat" });

const router = useRouter();
const { width } = useWindowSize();
const isAdmin = computed(() => useUserStoreHook().roles.includes("admin"));
const chat = useAgentChat();
const show = ref(false);
const draft = ref("");
const dialog = useDialog();
const loaded = ref(false);
const modelReady = ref(true);
const scrollRef = ref<HTMLElement | null>(null);

const drawerWidth = computed(() => (width.value < 760 ? "100%" : 520));

const historyOptions = computed(() =>
  chat.sessions.value.map(item => ({
    label: item.title || "未命名会话",
    key: item.id
  }))
);

const quickPrompts = [
  {
    title: "资产盘点",
    text: "查一下有哪些资产模型",
    icon: RiDatabase2Line
  },
  {
    title: "发布记录",
    text: "最近有哪些发布记录",
    icon: RiRocket2Line
  },
  {
    title: "发布到测试",
    text: "帮我把一个应用发布到测试环境",
    icon: RiUploadCloud2Line
  },
  {
    title: "监控告警",
    text: "看一下最近的告警情况",
    icon: RiPulseLine
  }
];

async function open() {
  show.value = true;
  if (!loaded.value) {
    loaded.value = true;
    try {
      await chat.loadSessions();
    } catch {
      /* 未登录/网络问题由页面全局兜底 */
    }
    modelReady.value = await chat.checkModel();
  }
}

async function onSend(text: string) {
  await chat.send(text);
}

async function onConfirm(actionId: string) {
  await chat.confirm(actionId, "confirm");
}

async function onCancel(actionId: string) {
  await chat.confirm(actionId, "cancel");
}

async function newSession() {
  await chat.createSession();
}

function switchHistory(key: string | number) {
  chat.switchSession(String(key));
}

async function removeSession() {
  if (chat.currentId.value) await chat.removeSession(chat.currentId.value);
}

function goModelConfig() {
  show.value = false;
  router.push("/ai-agent/models");
}

function handleExternalOpen(event: Event) {
  open();
  const example = event instanceof CustomEvent ? event.detail : null;
  if (typeof example !== "string" || example === draft.value) return;
  if (!draft.value.trim()) {
    draft.value = example;
    return;
  }
  dialog.warning({
    title: "替换未发送的内容？",
    content: "输入框中已有草稿，使用示例会覆盖这段内容。",
    negativeText: "保留草稿",
    positiveText: "使用示例",
    onPositiveClick: () => {
      draft.value = example;
    }
  });
}

onMounted(() => {
  window.addEventListener("agent-chat:open", handleExternalOpen);
});

onBeforeUnmount(() => {
  window.removeEventListener("agent-chat:open", handleExternalOpen);
});

watch(
  () => [chat.items.value.length, chat.busy.value, chat.items.value],
  async () => {
    await nextTick();
    const el = scrollRef.value;
    if (el) el.scrollTop = el.scrollHeight;
  },
  { deep: true }
);
</script>

<template>
  <button class="agent-fab" title="AI 助手" @click="open">
    <SparklingIcon width="22" height="22" />
  </button>

  <n-drawer
    v-model:show="show"
    placement="right"
    :width="drawerWidth"
    :show-mask="false"
    body-content-style="padding: 0"
  >
    <div class="agent-panel">
      <div class="panel-head">
        <div class="head-title">
          <span class="head-logo">
            <SparklingIcon width="15" height="15" />
          </span>
          <span class="head-text">
            <span class="head-name">AI 助手</span>
            <span class="head-sub">
              {{ modelReady ? chat.modelHint.value || "在线" : "未配置模型" }}
            </span>
          </span>
        </div>
        <div class="head-actions">
          <n-tooltip trigger="hover">
            <template #trigger>
              <n-button quaternary circle size="small" @click="newSession">
                <template #icon>
                  <RiAddLine />
                </template>
              </n-button>
            </template>
            新建会话
          </n-tooltip>
          <n-dropdown
            :options="historyOptions"
            trigger="click"
            :disabled="!historyOptions.length"
            @select="switchHistory"
          >
            <n-button
              quaternary
              circle
              size="small"
              title="历史会话"
              :disabled="!historyOptions.length"
            >
              <template #icon>
                <RiHistoryLine />
              </template>
            </n-button>
          </n-dropdown>
          <n-popconfirm @positive-click="removeSession">
            <template #trigger>
              <n-button
                quaternary
                circle
                size="small"
                :disabled="!chat.currentId.value"
              >
                <template #icon>
                  <RiDeleteBin6Line />
                </template>
              </n-button>
            </template>
            删除当前会话？
          </n-popconfirm>
          <n-button quaternary circle size="small" @click="show = false">
            <template #icon>
              <RiCloseLine />
            </template>
          </n-button>
        </div>
      </div>

      <div ref="scrollRef" class="panel-body">
        <MessageItem
          v-for="item in chat.items.value"
          :key="item.id"
          :item="item"
          :busy="chat.busy.value"
          @confirm="onConfirm"
          @cancel="onCancel"
        />

        <div v-if="!chat.items.value.length" class="empty">
          <div class="hero-icon">
            <SparklingIcon width="24" height="24" />
          </div>
          <div class="hero-title">有什么可以帮你？</div>
          <div class="hero-sub">查资产、看发布、发起变更，一句话搞定</div>

          <div class="prompt-grid">
            <button
              v-for="prompt in quickPrompts"
              :key="prompt.text"
              class="prompt-card"
              @click="onSend(prompt.text)"
            >
              <span class="prompt-icon">
                <component :is="prompt.icon" width="16" height="16" />
              </span>
              <span class="prompt-title">{{ prompt.title }}</span>
              <span class="prompt-desc">{{ prompt.text }}</span>
            </button>
          </div>

          <div v-if="!modelReady" class="model-warning">
            <RiAlertLine width="15" height="15" />
            <span>还没有可用的 AI 模型</span>
            <n-button
              v-if="isAdmin"
              text
              type="primary"
              size="tiny"
              @click="goModelConfig"
            >
              去配置
            </n-button>
          </div>
        </div>
      </div>

      <div class="panel-foot">
        <Composer
          v-model="draft"
          :busy="chat.busy.value"
          @send="onSend"
          @stop="chat.stop"
        />
        <div class="disclaimer">AI 生成内容仅供参考，执行前请核对</div>
      </div>
    </div>
  </n-drawer>
</template>

<style scoped>
.agent-fab {
  position: fixed;
  right: 24px;
  bottom: 28px;
  z-index: 1000;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 46px;
  height: 46px;
  color: #fff;
  cursor: pointer;
  background: linear-gradient(135deg, #6366f1, #4f46e5);
  border: none;
  border-radius: 50%;
  box-shadow: 0 8px 20px rgb(79 70 229 / 30%);
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease;
}
.agent-fab:hover {
  box-shadow: 0 10px 24px rgb(79 70 229 / 40%);
  transform: translateY(-2px);
}
.agent-panel {
  display: flex;
  flex-direction: column;
  height: 100vh;
  background: #fff;
}
.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px 12px 16px;
  border-bottom: 1px solid #f0f1f4;
}
.head-title {
  display: flex;
  gap: 10px;
  align-items: center;
}
.head-logo {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  color: #fff;
  background: linear-gradient(135deg, #6366f1, #4f46e5);
  border-radius: 9px;
}
.head-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
}
.head-name {
  font-size: 14px;
  font-weight: 600;
  color: #1f2430;
}
.head-sub {
  max-width: 220px;
  overflow: hidden;
  font-size: 11px;
  color: #8a8f99;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.head-actions {
  display: flex;
  gap: 2px;
  align-items: center;
}
.panel-body {
  flex: 1;
  padding: 16px 16px 8px;
  overflow-y: auto;
  scrollbar-width: thin;
}
.panel-body::-webkit-scrollbar {
  width: 6px;
}
.panel-body::-webkit-scrollbar-thumb {
  background: #e3e5ea;
  border-radius: 3px;
}
.panel-foot {
  padding: 10px 16px 14px;
  background: #fff;
}
.empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 48px 8px 24px;
  text-align: center;
}
.hero-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 52px;
  height: 52px;
  margin-bottom: 14px;
  color: #4f46e5;
  background: #eef0ff;
  border-radius: 16px;
}
.hero-title {
  font-size: 17px;
  font-weight: 600;
  color: #1f2430;
}
.hero-sub {
  margin-top: 6px;
  font-size: 12px;
  color: #8a8f99;
}
.prompt-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
  width: 100%;
  margin-top: 24px;
}
.prompt-card {
  display: flex;
  flex-direction: column;
  gap: 3px;
  align-items: flex-start;
  padding: 12px;
  text-align: left;
  cursor: pointer;
  background: #fff;
  border: 1px solid #eef0f4;
  border-radius: 12px;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}
.prompt-card:hover {
  border-color: #c7caf8;
  box-shadow: 0 6px 16px rgb(79 70 229 / 8%);
  transform: translateY(-1px);
}
.prompt-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  margin-bottom: 3px;
  color: #4f46e5;
  background: #eef0ff;
  border-radius: 8px;
}
.prompt-title {
  font-size: 12px;
  font-weight: 600;
  color: #303540;
}
.prompt-desc {
  font-size: 11px;
  line-height: 1.5;
  color: #9096a1;
}
.model-warning {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 8px 12px;
  margin-top: 20px;
  font-size: 12px;
  color: #b26a00;
  background: #fff8eb;
  border: 1px solid #ffe7bf;
  border-radius: 10px;
}
.disclaimer {
  margin-top: 8px;
  font-size: 10px;
  color: #b0b4bd;
  text-align: center;
}
</style>
