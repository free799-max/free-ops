<script setup lang="ts">
import RiArrowUpLine from "~icons/ri/arrow-up-line";
import RiStopCircleLine from "~icons/ri/stop-circle-line";

defineProps<{ busy?: boolean }>();

const emit = defineEmits<{
  send: [text: string];
  stop: [];
}>();

const text = defineModel<string>({ required: true });

function submit() {
  const content = text.value.trim();
  if (!content) return;
  emit("send", content);
  text.value = "";
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submit();
  }
}
</script>

<template>
  <div class="composer">
    <n-input
      v-model:value="text"
      type="textarea"
      :bordered="false"
      resize="none"
      :autosize="{ minRows: 1, maxRows: 5 }"
      placeholder="问资产、发布、监控…"
      @keydown="onKeydown"
    />
    <div class="composer-bar">
      <span class="composer-hint">Enter 发送 · Shift+Enter 换行</span>
      <n-button
        v-if="busy"
        circle
        size="small"
        quaternary
        @click="emit('stop')"
      >
        <template #icon>
          <RiStopCircleLine />
        </template>
      </n-button>
      <n-button
        v-else
        circle
        size="small"
        type="primary"
        :disabled="!text.trim()"
        @click="submit"
      >
        <template #icon>
          <RiArrowUpLine />
        </template>
      </n-button>
    </div>
  </div>
</template>

<style scoped>
.composer {
  padding: 8px 10px 6px;
  background: #fff;
  border: 1px solid #e6e8ee;
  border-radius: 14px;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease;
}
.composer:focus-within {
  border-color: #b9bdf7;
  box-shadow: 0 0 0 3px rgb(79 70 229 / 8%);
}
.composer :deep(.n-input) {
  background: transparent;
}
.composer :deep(.n-input__textarea-el) {
  padding: 4px 2px;
  font-size: 13px;
  line-height: 1.6;
}
.composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 26px;
}
.composer-hint {
  padding-left: 2px;
  font-size: 11px;
  color: #b0b4bd;
}
</style>
