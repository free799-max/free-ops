<script setup lang="ts">
import { computed, h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import RiPulseLine from "~icons/ri/pulse-line";
import RiEdit2Line from "~icons/ri/edit-2-line";
import RiDeleteBin6Line from "~icons/ri/delete-bin-6-line";
import { message } from "@/utils/message";
import {
  assistantModels,
  type AiModelConfig,
  type AiProviderPreset,
  type ModelProvider
} from "@/api/assistant";

defineOptions({ name: "SystemAssistantModels" });

const rows = ref<AiModelConfig[]>([]);
const presets = ref<AiProviderPreset[]>([]);
const loading = ref(false);
const saving = ref(false);
const dialogShow = ref(false);
const editing = ref<AiModelConfig | null>(null);
const testingId = ref<number | null>(null);

const providerOptions = computed(() => {
  const groups = new Map<string, Array<{ label: string; value: string }>>();
  for (const preset of presets.value) {
    const list = groups.get(preset.group) || [];
    list.push({ label: preset.label, value: preset.value });
    groups.set(preset.group, list);
  }
  return Array.from(groups.entries()).map(([label, children], index) => ({
    type: "group" as const,
    key: `group-${index}`,
    label,
    children
  }));
});

const currentPreset = computed(
  () => presets.value.find(p => p.value === form.provider) || null
);
const remoteModels = ref<string[]>([]);
const discovering = ref(false);
const modelOptions = computed(() =>
  remoteModels.value.map(name => ({ label: name, value: name }))
);
const modelSelectShow = ref(false);
const modelSearch = ref("");
const secretOptional = computed(
  () => currentPreset.value && !currentPreset.value.key_required
);
const maskedHint = computed(() => {
  if (editing.value?.has_api_key) {
    return `已保存：${editing.value.api_key_masked || "****"}，留空不修改`;
  }
  return "创建时填写";
});

const emptyForm = () => ({
  name: "",
  provider: "compatible" as ModelProvider,
  base_url: "",
  model: "",
  api_key: "",
  clear_api_key: false,
  temperature: 0.2,
  max_tokens: 2048,
  timeout: 60,
  extra_params_text: "",
  is_default: false,
  enabled: true,
  remark: ""
});
const form = reactive(emptyForm());

async function load() {
  loading.value = true;
  try {
    const res = await assistantModels.list();
    rows.value = res.data || [];
  } catch (e: any) {
    message(e?.message || "加载模型配置失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadPresets() {
  try {
    const res = await assistantModels.providers();
    presets.value = res.data || [];
  } catch (e: any) {
    message(e?.message || "加载供应商列表失败", { type: "error" });
  }
}

function onProviderChange(value: ModelProvider) {
  const preset = presets.value.find(item => item.value === value);
  if (!preset) return;
  form.base_url = preset.base_url;
  remoteModels.value = [];
}

function onModelSearch(text: string) {
  modelSearch.value = text;
}

function onModelMenuToggle(show: boolean) {
  if (show) return;
  const text = modelSearch.value.trim();
  // 从列表选中时 naive-ui 会先清空 search；此时 text 为空，不会覆盖已选值
  if (text && text !== form.model) {
    form.model = text;
  }
  modelSearch.value = "";
}

async function discoverModels() {
  if (!form.base_url.trim()) {
    message("请先填写接口地址", { type: "warning" });
    return;
  }
  discovering.value = true;
  try {
    const res = await assistantModels.discover({
      provider: form.provider,
      base_url: form.base_url.trim(),
      api_key: form.api_key.trim(),
      config_id: editing.value?.id
    });
    remoteModels.value = res.data?.models || [];
    if (remoteModels.value.length) {
      message(`拉取到 ${remoteModels.value.length} 个模型，请在下方选择`, {
        type: "success"
      });
      modelSelectShow.value = true;
    } else {
      message("接口没有返回模型，请手工填写", { type: "warning" });
    }
  } catch (e: any) {
    message(e?.message || "拉取失败，可直接手工填写模型名", { type: "error" });
  } finally {
    discovering.value = false;
  }
}

function openDialog(row: AiModelConfig | null) {
  editing.value = row;
  remoteModels.value = [];
  modelSelectShow.value = false;
  modelSearch.value = "";
  Object.assign(form, emptyForm());
  if (row) {
    Object.assign(form, {
      name: row.name,
      provider: row.provider,
      base_url: row.base_url,
      model: row.model,
      temperature: row.temperature,
      max_tokens: row.max_tokens,
      timeout: row.timeout,
      extra_params_text: Object.keys(row.extra_params || {}).length
        ? JSON.stringify(row.extra_params, null, 2)
        : "",
      is_default: row.is_default,
      enabled: row.enabled,
      remark: row.remark
    });
  }
  dialogShow.value = true;
}

function clearApiKey() {
  form.api_key = "";
  form.clear_api_key = true;
  message("保存后将清除已有 API Key", { type: "info" });
}

async function submit() {
  if (!form.name.trim() || !form.base_url.trim() || !form.model.trim()) {
    message("请填写名称、接口地址和模型名", { type: "warning" });
    return;
  }
  let extraParams: Record<string, any> = {};
  const extraText = form.extra_params_text.trim();
  if (extraText) {
    try {
      const parsed = JSON.parse(extraText);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
        throw new Error("not object");
      }
      extraParams = parsed;
    } catch {
      message("高级参数需要是合法的 JSON 对象", { type: "warning" });
      return;
    }
  }
  saving.value = true;
  try {
    if (form.api_key.trim()) form.clear_api_key = false;
    const payload = {
      name: form.name.trim(),
      provider: form.provider,
      base_url: form.base_url.trim(),
      model: form.model.trim(),
      api_key: form.api_key.trim(),
      clear_api_key: form.clear_api_key,
      temperature: form.temperature,
      max_tokens: form.max_tokens,
      timeout: form.timeout,
      extra_params: extraParams,
      is_default: form.is_default,
      enabled: form.enabled,
      remark: form.remark
    };
    if (editing.value) {
      await assistantModels.update(editing.value.id, payload);
    } else {
      await assistantModels.create(payload);
    }
    message("保存成功", { type: "success" });
    dialogShow.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

async function test(row: AiModelConfig) {
  testingId.value = row.id;
  try {
    const res = await assistantModels.test(row.id);
    message(
      `连接成功${res.data?.latency_ms ? ` · ${res.data.latency_ms}ms` : ""}`,
      { type: "success" }
    );
  } catch (e: any) {
    message(e?.message || "连接失败", { type: "error" });
  } finally {
    testingId.value = null;
    load();
  }
}

async function remove(row: AiModelConfig) {
  try {
    await assistantModels.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

const columns: DataTableColumns<AiModelConfig> = [
  {
    title: "名称",
    key: "name",
    minWidth: 160,
    render: row =>
      h("div", { class: "name-cell" }, [
        h("span", { class: "name" }, row.name),
        row.is_default
          ? h(
              NTag,
              { size: "tiny", type: "success", bordered: false },
              { default: () => "默认" }
            )
          : null,
        row.enabled
          ? null
          : h(
              NTag,
              { size: "tiny", bordered: false },
              { default: () => "已停用" }
            )
      ])
  },
  {
    title: "供应商",
    key: "provider_label",
    width: 150,
    ellipsis: { tooltip: true }
  },
  {
    title: "模型",
    key: "model",
    minWidth: 150,
    render: row => row.model
  },
  {
    title: "接口地址",
    key: "base_url",
    minWidth: 220,
    ellipsis: { tooltip: true }
  },
  {
    title: "API Key",
    key: "has_api_key",
    minWidth: 140,
    render: row =>
      row.has_api_key
        ? h("span", { class: "mono" }, row.api_key_masked || "已配置")
        : h("span", { class: "muted" }, "未填写")
  },
  {
    title: "最近测试",
    key: "last_test_at",
    width: 150,
    render: row => {
      if (!row.last_test_at) return h("span", { class: "muted" }, "-");
      const ok = row.last_test_ok;
      return h("span", { class: ok ? "ok" : "fail" }, [
        ok ? "通过" : "失败",
        row.last_test_latency_ms ? ` · ${row.last_test_latency_ms}ms` : ""
      ]);
    }
  },
  {
    title: "操作",
    key: "actions",
    width: 130,
    align: "center",
    render: row =>
      h("div", { class: "op-cell" }, [
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "测试连接",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  loading: testingId.value === row.id,
                  onClick: () => test(row)
                },
                { icon: () => h(RiPulseLine) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "编辑",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "primary",
                  onClick: () => openDialog(row)
                },
                { icon: () => h(RiEdit2Line) }
              )
          }
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => remove(row) },
          {
            default: () => "删除该模型配置？",
            trigger: () =>
              h(
                NTooltip,
                { trigger: "hover" },
                {
                  default: () => "删除",
                  trigger: () =>
                    h(
                      NButton,
                      {
                        quaternary: true,
                        circle: true,
                        size: "small",
                        type: "error"
                      },
                      { icon: () => h(RiDeleteBin6Line) }
                    )
                }
              )
          }
        )
      ])
  }
];

onMounted(() => {
  load();
  loadPresets();
});
</script>

<template>
  <div class="page mon-page">
    <div class="mon-header">
      <div>
        <h2 class="mon-title">AI 模型</h2>
        <div class="mon-sub">
          为平台内置 AI 助手配置大模型；API Key 在本模块加密保存，页面只显示掩码
        </div>
      </div>
      <div class="mon-toolbar">
        <n-button size="small" @click="load">刷新</n-button>
        <n-button size="small" type="primary" @click="openDialog(null)">
          新建模型
        </n-button>
      </div>
    </div>

    <n-data-table
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :bordered="false"
      :pagination="false"
    >
      <template #empty>
        <div class="table-empty">
          还没有模型配置。点击右上角「新建模型」接入 DeepSeek / Qwen / 本地
          vLLM。
        </div>
      </template>
    </n-data-table>

    <n-modal
      v-model:show="dialogShow"
      preset="card"
      :title="editing ? '编辑模型' : '新建模型'"
      style="width: 700px"
    >
      <n-form label-placement="left" label-width="96px" size="small">
        <n-form-item label="名称" required>
          <n-input v-model:value="form.name" placeholder="如：DeepSeek 生产" />
        </n-form-item>
        <n-form-item label="供应商" required>
          <div class="field">
            <n-select
              v-model:value="form.provider"
              :options="providerOptions"
              filterable
              @update:value="onProviderChange"
            />
            <div v-if="currentPreset?.note" class="preset-note">
              {{ currentPreset.note }}
            </div>
          </div>
        </n-form-item>
        <n-form-item label="接口地址" required>
          <div class="field">
            <n-input
              v-model:value="form.base_url"
              :placeholder="
                currentPreset?.base_url || 'https://api.example.com/v1'
              "
            />
            <div v-if="!currentPreset?.base_url" class="preset-note">
              需包含版本路径，通常以 /v1 结尾
            </div>
          </div>
        </n-form-item>
        <n-form-item label="API Key">
          <div class="field">
            <div class="secret-row">
              <n-input
                v-model:value="form.api_key"
                type="password"
                show-password-on="click"
                :placeholder="
                  editing?.has_api_key ? '留空表示不修改' : 'sk-...'
                "
                style="flex: 1 1 260px"
              />
              <n-button
                v-if="editing?.has_api_key"
                size="small"
                quaternary
                type="error"
                @click="clearApiKey"
              >
                清除密钥
              </n-button>
            </div>
            <div class="preset-note">
              {{ maskedHint }}
              <template v-if="secretOptional">
                ；该供应商未强制鉴权，可留空
              </template>
            </div>
          </div>
        </n-form-item>
        <n-form-item label="模型名" required>
          <div class="field">
            <div class="secret-row">
              <n-select
                v-model:value="form.model"
                v-model:show="modelSelectShow"
                :options="modelOptions"
                filterable
                tag
                clearable
                placeholder="点击选择，或输入模型名"
                style="flex: 1 1 260px"
                @search="onModelSearch"
                @update:show="onModelMenuToggle"
              />
              <n-button
                size="small"
                :loading="discovering"
                @click="discoverModels"
              >
                拉取模型
              </n-button>
            </div>
            <div class="preset-note">
              点「拉取模型」读取供应商当前可用的模型，也可以直接输入模型名
            </div>
          </div>
        </n-form-item>
        <n-form-item label="生成参数">
          <div class="param-panel">
            <div class="param-line">
              <span class="param-name">温度</span>
              <div class="param-control">
                <n-slider
                  v-model:value="form.temperature"
                  :min="0"
                  :max="2"
                  :step="0.1"
                  :tooltip="false"
                />
              </div>
              <n-input-number
                v-model:value="form.temperature"
                :min="0"
                :max="2"
                :step="0.1"
                :show-button="false"
                size="small"
                class="param-number"
              />
            </div>
            <div class="param-line">
              <span class="param-name">最大输出</span>
              <div class="param-control">
                <n-input-number
                  v-model:value="form.max_tokens"
                  :min="64"
                  :max="32768"
                  :show-button="false"
                  size="small"
                  style="width: 150px"
                >
                  <template #suffix>Tokens</template>
                </n-input-number>
              </div>
              <span class="param-tip">单次回复上限</span>
            </div>
            <div class="param-line">
              <span class="param-name">请求超时</span>
              <div class="param-control">
                <n-input-number
                  v-model:value="form.timeout"
                  :min="5"
                  :max="300"
                  :show-button="false"
                  size="small"
                  style="width: 150px"
                >
                  <template #suffix>秒</template>
                </n-input-number>
              </div>
              <span class="param-tip">流式请求建议 ≥ 60 秒</span>
            </div>
          </div>
        </n-form-item>
        <n-form-item label="高级参数">
          <div class="field">
            <n-input
              v-model:value="form.extra_params_text"
              type="textarea"
              :rows="4"
              placeholder='{"top_p": 0.8, "frequency_penalty": 0.2}'
            />
            <div class="preset-note">
              透传给模型的额外参数（JSON 对象）；Azure 需填 api_version，如
              {"api_version": "2024-10-21"}
            </div>
          </div>
        </n-form-item>
        <n-form-item label="选项">
          <div class="param-row">
            <n-checkbox v-model:checked="form.is_default">设为默认</n-checkbox>
            <n-checkbox v-model:checked="form.enabled">启用</n-checkbox>
          </div>
        </n-form-item>
        <n-form-item label="备注">
          <n-input v-model:value="form.remark" placeholder="选填" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="footer-row">
          <n-button size="small" @click="dialogShow = false">取消</n-button>
          <n-button
            size="small"
            type="primary"
            :loading="saving"
            @click="submit"
          >
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped src="../../monitor/monitor.css"></style>

<style scoped>
.name-cell {
  display: flex;
  gap: 6px;
  align-items: center;
}
.name {
  font-weight: 500;
}
.muted {
  color: #a0a4ad;
  font-size: 12px;
}
.ok {
  color: #18a058;
  font-size: 12px;
}
.fail {
  color: #d03050;
  font-size: 12px;
}
.op-cell {
  display: flex;
  gap: 6px;
  justify-content: center;
}
.secret-row {
  display: flex;
  gap: 8px;
  align-items: center;
}
.mono {
  font-family: var(--n-font-family-mono, ui-monospace, monospace);
  font-size: 12px;
}
.param-panel {
  width: 100%;
  padding: 0 14px;
  border: 1px solid #eef0f4;
  border-radius: 10px;
}
.param-line {
  display: grid;
  grid-template-columns: 76px minmax(0, 1fr) auto;
  gap: 14px;
  align-items: center;
  min-height: 46px;
}
.param-line + .param-line {
  border-top: 1px solid #f2f4f7;
}
.param-name {
  font-size: 13px;
  color: #5a5f6a;
}
.param-control {
  display: flex;
  align-items: center;
  min-width: 0;
}
.param-number {
  width: 80px;
}
.param-tip {
  font-size: 12px;
  color: #9aa0aa;
  white-space: nowrap;
}
.param-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.field {
  display: flex;
  flex: 1 1 100%;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.preset-note {
  font-size: 12px;
  line-height: 1.6;
  color: #8a8f99;
}
.footer-row {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
}
</style>
