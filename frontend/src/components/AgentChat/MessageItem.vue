<script setup lang="ts">
import { computed } from "vue";
import SparklingIcon from "~icons/ri/sparkling-2-line";
import type { ChatItem } from "@/composables/useAgentChat";
import ToolTimeline from "./ToolTimeline.vue";
import ConfirmCard from "./ConfirmCard.vue";
import { renderMarkdown } from "./markdown";

const props = defineProps<{ item: ChatItem; busy?: boolean }>();

const emit = defineEmits<{
  confirm: [actionId: string];
  cancel: [actionId: string];
}>();

const html = computed(() => renderMarkdown(props.item.text));
</script>

<template>
  <div class="msg" :class="item.role">
    <div v-if="item.role !== 'user'" class="avatar">
      <SparklingIcon width="15" height="15" />
    </div>
    <div class="bubble">
      <template v-if="item.role === 'user'">
        <div class="plain">{{ item.text }}</div>
      </template>
      <template v-else>
        <div v-if="item.tools.length" class="tools">
          <ToolTimeline :tools="item.tools" />
        </div>
        <div v-if="item.text" class="markdown" v-html="html" />
        <div v-else-if="item.streaming && !item.tools.length" class="thinking">
          <span class="dot" />
          <span class="dot" />
          <span class="dot" />
        </div>
        <ConfirmCard
          v-if="item.confirm"
          :confirm="item.confirm"
          :busy="busy"
          @confirm="id => emit('confirm', id)"
          @cancel="id => emit('cancel', id)"
        />
        <div v-if="item.error" class="error">{{ item.error }}</div>
      </template>
      <span v-if="item.streaming && item.text" class="cursor" />
    </div>
  </div>
</template>

<style scoped>
.msg {
  display: flex;
  gap: 8px;
  margin-bottom: 16px;
}
.msg.user {
  justify-content: flex-end;
}
.avatar {
  display: flex;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  margin-top: 2px;
  color: #fff;
  background: linear-gradient(135deg, #6366f1, #4f46e5);
  border-radius: 50%;
}
.bubble {
  max-width: calc(100% - 40px);
  padding: 10px 12px;
  font-size: 13px;
  line-height: 1.7;
}
.msg.user .bubble {
  max-width: 86%;
  color: #fff;
  background: #4f46e5;
  border-radius: 12px 12px 4px 12px;
}
.msg.assistant .bubble {
  color: #303540;
  background: #fff;
  border: 1px solid #eef0f4;
  border-radius: 4px 12px 12px;
  box-shadow: 0 1px 2px rgb(17 24 39 / 3%);
}
.plain {
  white-space: pre-wrap;
  word-break: break-word;
}
.thinking {
  display: flex;
  gap: 4px;
  align-items: center;
  padding: 4px 0;
}
.dot {
  width: 5px;
  height: 5px;
  background: #b7bcd6;
  border-radius: 50%;
  animation: bounce 1.2s infinite ease-in-out;
}
.dot:nth-child(2) {
  animation-delay: 0.15s;
}
.dot:nth-child(3) {
  animation-delay: 0.3s;
}
@keyframes bounce {
  0%,
  60%,
  100% {
    opacity: 0.4;
    transform: translateY(0);
  }
  30% {
    opacity: 1;
    transform: translateY(-3px);
  }
}
.cursor {
  display: inline-block;
  width: 2px;
  height: 14px;
  margin-left: 2px;
  vertical-align: -2px;
  background: #4f46e5;
  animation: blink 1s steps(2) infinite;
}
@keyframes blink {
  50% {
    opacity: 0;
  }
}
.error {
  margin-top: 6px;
  font-size: 12px;
  color: #d03050;
}
.markdown :deep(p) {
  margin: 4px 0;
}
.markdown :deep(ul),
.markdown :deep(ol) {
  margin: 4px 0;
  padding-left: 18px;
}
.markdown :deep(table) {
  width: 100%;
  margin: 6px 0;
  font-size: 12px;
  border-collapse: collapse;
}
.markdown :deep(th),
.markdown :deep(td) {
  padding: 4px 6px;
  border: 1px solid #e5e7eb;
  text-align: left;
}
.markdown :deep(th) {
  background: #f6f7fa;
}
.markdown :deep(code) {
  padding: 1px 4px;
  font-size: 12px;
  background: #f1f2f6;
  border-radius: 4px;
}
.markdown :deep(pre) {
  padding: 8px;
  overflow-x: auto;
  background: #1f2430;
  border-radius: 8px;
}
.markdown :deep(pre code) {
  color: #e6e6e6;
  background: transparent;
}
.markdown :deep(a) {
  color: #4f46e5;
}
</style>
