<script setup lang="ts">
import { reactive, ref, watch } from "vue";
import {
  monitorSilences,
  type MonitorSilence,
  type MonitorSilenceMatcher
} from "@/api/monitor";
import { message } from "@/utils/message";
import { SCOPE_OPTIONS } from "../helpers";

const props = defineProps<{
  show: boolean;
  silence: MonitorSilence | null;
}>();

const emit = defineEmits<{
  "update:show": [boolean];
  saved: [];
}>();

const saving = ref(false);

const emptyForm = () => ({
  name: "",
  scope: "" as MonitorSilence["scope"],
  ends_at: null as number | null,
  reason: "",
  enabled: true,
  matchers: [] as MonitorSilenceMatcher[]
});

const form = reactive(emptyForm());

function reset() {
  Object.assign(form, emptyForm());
  if (props.silence) {
    Object.assign(form, {
      name: props.silence.name,
      scope: props.silence.scope || "",
      ends_at: props.silence.ends_at
        ? new Date(props.silence.ends_at).getTime()
        : null,
      reason: props.silence.reason,
      enabled: props.silence.enabled,
      matchers: (props.silence.matchers || []).map(item => ({ ...item }))
    });
  }
  if (!form.matchers.length) addMatcher();
}

function addMatcher() {
  form.matchers.push({ label: "instance", value: "", regex: false });
}

function removeMatcher(index: number) {
  form.matchers.splice(index, 1);
}

async function submit() {
  if (!form.name.trim()) {
    message("请填写静默名称", { type: "warning" });
    return;
  }
  const matchers = form.matchers.filter(item => item.label.trim());
  if (!matchers.length && !form.scope) {
    message("请至少填写一个匹配条件或选择分类", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const payload = {
      name: form.name.trim(),
      scope: form.scope,
      reason: form.reason.trim(),
      enabled: form.enabled,
      matchers: matchers.map(item => ({
        label: item.label.trim(),
        value: item.value,
        regex: item.regex
      })),
      ends_at: form.ends_at ? new Date(form.ends_at).toISOString() : null
    };
    if (props.silence) {
      await monitorSilences.update(props.silence.id, payload);
    } else {
      await monitorSilences.create(payload);
    }
    message("保存成功", { type: "success" });
    emit("saved");
    emit("update:show", false);
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

watch(
  () => props.show,
  show => {
    if (show) reset();
  }
);
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    :title="silence ? '编辑静默' : '新建静默'"
    style="width: 680px"
    @update:show="value => emit('update:show', value)"
  >
    <n-form label-placement="left" label-width="90px" size="small">
      <n-form-item label="名称" required>
        <n-input
          v-model:value="form.name"
          placeholder="如：数据库升级维护窗口"
        />
      </n-form-item>
      <n-form-item label="分类">
        <n-select
          v-model:value="form.scope"
          clearable
          placeholder="不限制分类"
          :options="SCOPE_OPTIONS"
        />
      </n-form-item>
      <n-form-item label="结束时间">
        <n-date-picker
          v-model:value="form.ends_at"
          type="datetime"
          clearable
          style="width: 240px"
        />
      </n-form-item>
      <n-form-item label="匹配条件">
        <div class="matcher-box">
          <div
            v-for="(item, index) in form.matchers"
            :key="index"
            class="matcher-row"
          >
            <n-input
              v-model:value="item.label"
              size="small"
              placeholder="标签名，如 instance"
              style="width: 170px"
            />
            <n-input
              v-model:value="item.value"
              size="small"
              placeholder="匹配值，如 10.0.0.5:9100"
            />
            <n-checkbox v-model:checked="item.regex" size="small"
              >正则</n-checkbox
            >
            <n-button
              size="tiny"
              quaternary
              circle
              @click="removeMatcher(index)"
            >
              ×
            </n-button>
          </div>
          <n-button size="tiny" dashed @click="addMatcher">添加条件</n-button>
        </div>
      </n-form-item>
      <n-form-item label="原因">
        <n-input
          v-model:value="form.reason"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 3 }"
          placeholder="静默原因（选填）"
        />
      </n-form-item>
      <n-form-item label="启用">
        <n-switch v-model:value="form.enabled" />
      </n-form-item>
    </n-form>
    <template #footer>
      <div class="footer-row">
        <n-button size="small" @click="emit('update:show', false)"
          >取消</n-button
        >
        <n-button type="primary" size="small" :loading="saving" @click="submit">
          保存
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.matcher-box {
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.matcher-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.footer-row {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
