<script setup lang="ts">
import { h, onMounted, reactive, ref } from "vue";
import {
  NButton,
  NPopconfirm,
  NSwitch,
  NTag,
  NTooltip,
  type DataTableColumns
} from "naive-ui";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createNotifyChannel,
  deleteNotifyChannel,
  getNotifyChannels,
  testNotifyChannel,
  updateNotifyChannel,
  type NotifyChannel,
  type NotifyChannelType
} from "@/api/notify";

defineOptions({ name: "SystemNotifyChannelPanel" });

const typeLabels: Record<NotifyChannelType, string> = {
  dingtalk: "钉钉",
  wecom: "企业微信",
  feishu: "飞书",
  email: "邮件",
  webhook: "Webhook"
};

const typeTagTypes: Record<
  NotifyChannelType,
  "info" | "success" | "primary" | "warning" | "default"
> = {
  dingtalk: "info",
  wecom: "success",
  feishu: "primary",
  email: "warning",
  webhook: "default"
};

interface ChannelForm {
  name: string;
  channel_type: NotifyChannelType;
  enabled: boolean;
  remark: string;
  // 机器人类（钉钉/企业微信/飞书）
  webhook: string;
  secret: string;
  // 邮件
  host: string;
  port: number;
  use_ssl: boolean;
  username: string;
  password: string;
  from_addr: string;
  to_addrs: string[];
  // 自定义 Webhook
  url: string;
  headers: Array<{ key: string; value: string }>;
}

const defaultForm = (): ChannelForm => ({
  name: "",
  channel_type: "dingtalk",
  enabled: true,
  remark: "",
  webhook: "",
  secret: "",
  host: "",
  port: 465,
  use_ssl: true,
  username: "",
  password: "",
  from_addr: "",
  to_addrs: [],
  url: "",
  headers: []
});

const rows = ref<NotifyChannel[]>([]);
const loading = ref(false);

const pagination = reactive({
  page: 1,
  pageSize: 20,
  itemCount: 0,
  showSizePicker: true,
  pageSizes: [10, 20, 50],
  onUpdatePage(p: number) {
    pagination.page = p;
    load();
  },
  onUpdatePageSize(s: number) {
    pagination.pageSize = s;
    pagination.page = 1;
    load();
  }
});

async function load() {
  loading.value = true;
  try {
    const r = await getNotifyChannels({
      page: pagination.page,
      page_size: pagination.pageSize
    });
    rows.value = r.data?.list || [];
    pagination.itemCount = r.data?.total || 0;
  } catch (e: any) {
    message(e?.message || "加载通知渠道失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function toggleEnabled(row: NotifyChannel, value: boolean) {
  try {
    await updateNotifyChannel(row.id, { enabled: value });
    row.enabled = value;
    message(value ? "已启用" : "已禁用", { type: "success" });
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

// ---------------- 新增 / 编辑 ----------------

const dialog = ref(false);
const editing = ref<NotifyChannel | null>(null);
const saving = ref(false);
const form = ref<ChannelForm>(defaultForm());

function openCreate() {
  editing.value = null;
  form.value = defaultForm();
  dialog.value = true;
}

function openEdit(row: NotifyChannel) {
  editing.value = row;
  const cfg = row.config || {};
  const f = defaultForm();
  f.name = row.name;
  f.channel_type = row.channel_type;
  f.enabled = row.enabled;
  f.remark = row.remark || "";
  if (["dingtalk", "wecom", "feishu"].includes(row.channel_type)) {
    f.webhook = cfg.webhook || "";
    f.secret = cfg.secret || "";
  } else if (row.channel_type === "email") {
    f.host = cfg.host || "";
    f.port = cfg.port ?? 465;
    f.use_ssl = cfg.use_ssl ?? true;
    f.username = cfg.username || "";
    // 读取时后端返回 "***" 掩码，留空表示不修改
    f.password = "";
    f.from_addr = cfg.from_addr || "";
    f.to_addrs = [...(cfg.to_addrs || [])];
  } else if (row.channel_type === "webhook") {
    f.url = cfg.url || "";
    f.headers = Object.entries(cfg.headers || {}).map(([key, value]) => ({
      key,
      value: String(value)
    }));
  }
  form.value = f;
  dialog.value = true;
}

function buildConfig(): Record<string, any> {
  const f = form.value;
  switch (f.channel_type) {
    case "dingtalk":
    case "feishu":
      return {
        webhook: f.webhook.trim(),
        ...(f.secret.trim() ? { secret: f.secret.trim() } : {})
      };
    case "wecom":
      return { webhook: f.webhook.trim() };
    case "email":
      return {
        host: f.host.trim(),
        port: f.port,
        use_ssl: f.use_ssl,
        username: f.username.trim(),
        // 编辑时留空提交 "***"，后端保留原密码
        password: f.password || (editing.value ? "***" : ""),
        from_addr: f.from_addr.trim(),
        to_addrs: f.to_addrs.map(x => (x ?? "").trim()).filter(Boolean)
      };
    case "webhook": {
      const headers: Record<string, string> = {};
      f.headers.forEach(p => {
        if (p?.key?.trim()) headers[p.key.trim()] = p.value ?? "";
      });
      return {
        url: f.url.trim(),
        ...(Object.keys(headers).length ? { headers } : {})
      };
    }
  }
}

function validate(): string | null {
  const f = form.value;
  if (!f.name.trim()) return "请填写渠道名称";
  if (["dingtalk", "wecom", "feishu"].includes(f.channel_type)) {
    if (!f.webhook.trim()) return "请填写 Webhook 地址";
  } else if (f.channel_type === "email") {
    if (!f.host.trim()) return "请填写 SMTP 服务器";
    if (!f.port) return "请填写端口";
    if (!f.username.trim()) return "请填写账号";
    if (!editing.value && !f.password) return "请填写密码";
    if (!f.from_addr.trim()) return "请填写发件人";
    if (!f.to_addrs.some(x => (x ?? "").trim())) return "请至少填写一个收件人";
  } else if (f.channel_type === "webhook") {
    if (!f.url.trim()) return "请填写 URL";
  }
  return null;
}

async function save() {
  const err = validate();
  if (err) {
    message(err, { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const data = {
      name: form.value.name.trim(),
      enabled: form.value.enabled,
      remark: form.value.remark,
      config: buildConfig()
    };
    if (editing.value) {
      await updateNotifyChannel(editing.value.id, data);
    } else {
      await createNotifyChannel({
        ...data,
        channel_type: form.value.channel_type
      });
    }
    message("已保存", { type: "success" });
    dialog.value = false;
    load();
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}

// ---------------- 测试 / 删除 ----------------

const testingId = ref<number | null>(null);

async function test(row: NotifyChannel) {
  testingId.value = row.id;
  try {
    const r = await testNotifyChannel(row.id);
    const results = r.data || [];
    const failed = results.filter(x => !x.success);
    if (!failed.length) {
      message(`渠道「${row.name}」测试消息发送成功`, { type: "success" });
    } else {
      message(
        `发送失败：${failed.map(x => x.error).join("；") || "未知错误"}`,
        {
          type: "error"
        }
      );
    }
  } catch (e: any) {
    message(e?.message || "测试发送失败", { type: "error" });
  } finally {
    testingId.value = null;
  }
}

async function remove(row: NotifyChannel) {
  try {
    await deleteNotifyChannel(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

function formatTime(v: string) {
  return v ? v.replace("T", " ").slice(0, 19) : "-";
}

const EditIcon = useRenderIcon("ri:edit-2-line");
const DeleteIcon = useRenderIcon("ri:delete-bin-6-line");
const TestIcon = useRenderIcon("ri:send-plane-line");

const columns: DataTableColumns<NotifyChannel> = [
  { title: "名称", key: "name", minWidth: 140 },
  {
    title: "类型",
    key: "channel_type",
    width: 110,
    render: row =>
      h(
        NTag,
        { size: "small", type: typeTagTypes[row.channel_type] || "default" },
        { default: () => typeLabels[row.channel_type] || row.channel_type }
      )
  },
  {
    title: "启用",
    key: "enabled",
    width: 80,
    align: "center",
    render: row =>
      h(NSwitch, {
        size: "small",
        value: row.enabled,
        onUpdateValue: (v: boolean) => toggleEnabled(row, v)
      })
  },
  {
    title: "备注",
    key: "remark",
    minWidth: 160,
    render: row => row.remark || "-"
  },
  {
    title: "创建人",
    key: "created_by_name",
    width: 110,
    render: row => row.created_by_name || "-"
  },
  {
    title: "更新时间",
    key: "updated_at",
    width: 170,
    render: row => formatTime(row.updated_at)
  },
  {
    title: "操作",
    key: "actions",
    width: 130,
    align: "center",
    render: row =>
      h("div", { class: "action-cell" }, [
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
                  onClick: () => openEdit(row)
                },
                { icon: () => h(EditIcon) }
              )
          }
        ),
        h(
          NTooltip,
          { trigger: "hover" },
          {
            default: () => "发送测试消息",
            trigger: () =>
              h(
                NButton,
                {
                  quaternary: true,
                  circle: true,
                  size: "small",
                  type: "warning",
                  loading: testingId.value === row.id,
                  onClick: () => test(row)
                },
                { icon: () => h(TestIcon) }
              )
          }
        ),
        h(
          NPopconfirm,
          { onPositiveClick: () => remove(row) },
          {
            default: () => `确认删除渠道「${row.name}」？`,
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
                      { icon: () => h(DeleteIcon) }
                    )
                }
              )
          }
        )
      ])
  }
];

onMounted(load);
</script>

<template>
  <div class="panel">
    <div class="toolbar">
      <div class="toolbar-right">
        <n-button type="primary" size="small" @click="openCreate">
          新建渠道
        </n-button>
      </div>
    </div>

    <n-data-table
      remote
      size="small"
      :columns="columns"
      :data="rows"
      :loading="loading"
      :pagination="pagination"
      :bordered="false"
      striped
    />

    <n-modal
      v-model:show="dialog"
      preset="card"
      class="notify-channel-dialog"
      :title="editing ? '编辑渠道' : '新建渠道'"
      style="width: 560px"
    >
      <n-form size="small" label-placement="left" label-width="90px">
        <n-form-item label="名称" :show-require-mark="true">
          <n-input v-model:value="form.name" placeholder="渠道名称" />
        </n-form-item>
        <n-form-item label="类型" :show-require-mark="true">
          <n-radio-group
            v-model:value="form.channel_type"
            :disabled="!!editing"
          >
            <n-radio-button value="dingtalk">钉钉</n-radio-button>
            <n-radio-button value="wecom">企业微信</n-radio-button>
            <n-radio-button value="feishu">飞书</n-radio-button>
            <n-radio-button value="email">邮件</n-radio-button>
            <n-radio-button value="webhook">Webhook</n-radio-button>
          </n-radio-group>
        </n-form-item>

        <!-- 钉钉 / 飞书：Webhook + 加签密钥 -->
        <template
          v-if="
            form.channel_type === 'dingtalk' || form.channel_type === 'feishu'
          "
        >
          <n-form-item label="Webhook" :show-require-mark="true">
            <n-input
              v-model:value="form.webhook"
              placeholder="群机器人 Webhook 地址"
            />
          </n-form-item>
          <n-form-item label="加签密钥">
            <n-input
              v-model:value="form.secret"
              placeholder="可选，开启加签时填写"
            />
          </n-form-item>
        </template>

        <!-- 企业微信：仅 Webhook -->
        <n-form-item
          v-else-if="form.channel_type === 'wecom'"
          label="Webhook"
          :show-require-mark="true"
        >
          <n-input
            v-model:value="form.webhook"
            placeholder="群机器人 Webhook 地址"
          />
        </n-form-item>

        <!-- 邮件 -->
        <template v-else-if="form.channel_type === 'email'">
          <n-form-item label="SMTP 服务器" :show-require-mark="true">
            <n-input v-model:value="form.host" placeholder="smtp.example.com" />
          </n-form-item>
          <n-form-item label="端口" :show-require-mark="true">
            <n-input-number
              v-model:value="form.port"
              :min="1"
              :max="65535"
              :show-button="false"
              placeholder="465"
              style="width: 140px"
            />
            <span class="field-inline">
              <span class="field-label">SSL</span>
              <n-switch v-model:value="form.use_ssl" size="small" />
            </span>
          </n-form-item>
          <n-form-item label="账号" :show-require-mark="true">
            <n-input
              v-model:value="form.username"
              placeholder="SMTP 登录账号"
            />
          </n-form-item>
          <n-form-item label="密码" :show-require-mark="!editing">
            <n-input
              v-model:value="form.password"
              type="password"
              show-password-on="click"
              :placeholder="editing ? '留空保持不变' : 'SMTP 登录密码/授权码'"
            />
          </n-form-item>
          <n-form-item label="发件人" :show-require-mark="true">
            <n-input
              v-model:value="form.from_addr"
              placeholder="sender@example.com"
            />
          </n-form-item>
          <n-form-item label="收件人" :show-require-mark="true">
            <n-dynamic-input
              v-model:value="form.to_addrs"
              preset="input"
              :min="1"
              placeholder="receiver@example.com"
              style="width: 100%"
            />
          </n-form-item>
        </template>

        <!-- 自定义 Webhook -->
        <template v-else-if="form.channel_type === 'webhook'">
          <n-form-item label="URL" :show-require-mark="true">
            <n-input v-model:value="form.url" placeholder="https://..." />
          </n-form-item>
          <n-form-item label="自定义 Header">
            <n-dynamic-input
              v-model:value="form.headers"
              preset="pair"
              key-placeholder="Header 名"
              value-placeholder="Header 值"
              style="width: 100%"
            />
          </n-form-item>
        </template>

        <n-form-item label="启用">
          <n-switch v-model:value="form.enabled" />
        </n-form-item>
        <n-form-item label="备注">
          <n-input v-model:value="form.remark" placeholder="选填" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button size="small" @click="dialog = false">取消</n-button>
          <n-button size="small" type="primary" :loading="saving" @click="save">
            保存
          </n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<style scoped>
.panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 0;
}

.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 16px;
}

.toolbar-right {
  margin-left: auto;
}

.action-cell {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: center;
}

.modal-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}

/* SSL 开关与端口输入同行 */
.field-inline {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  margin-left: 16px;
}

.field-label {
  font-size: 13px;
  color: var(--text-secondary);
  white-space: nowrap;
}

/* 表格与系统用户页一致：small 尺寸 + 12px 字号，撑满卡片到底部 */
.panel :deep(.n-data-table) {
  display: flex;
  flex: 1;
  flex-direction: column;
  font-size: 12px;
}

.panel :deep(.n-data-table-wrapper) {
  flex: 1;
  min-height: 0;
}
</style>

<!-- 弹窗被 teleport 到 body，需用非 scoped 样式覆盖 -->
<style>
.notify-channel-dialog .n-card-header__main {
  font-size: 15px;
}

.notify-channel-dialog .n-form-item-label {
  font-size: 13px;
  white-space: nowrap;
}

.notify-channel-dialog .n-form-item-feedback {
  font-size: 12px;
}

.notify-channel-dialog .n-input,
.notify-channel-dialog .n-base-selection {
  font-size: 13px;
}

/* 单选按钮：选中态改为主题色填充，替代默认的描边样式 */
.notify-channel-dialog .n-radio-button {
  transition:
    color 0.2s ease,
    background-color 0.2s ease,
    border-color 0.2s ease;
}

.notify-channel-dialog .n-radio-button.n-radio-button--checked {
  background: var(--primary);
  border-color: var(--primary);
  box-shadow: none;
}

/* 去掉选中态外圈的光晕层（naive 的 focus 环画在 state-border 上） */
.notify-channel-dialog
  .n-radio-button.n-radio-button--checked
  .n-radio-button__state-border,
.notify-channel-dialog
  .n-radio-button.n-radio-button--focus:not(:active)
  .n-radio-button__state-border {
  box-shadow: none;
}

.notify-channel-dialog .n-radio-button.n-radio-button--checked .n-radio__label {
  font-weight: 500;
  color: #fff;
}

.notify-channel-dialog .n-radio-button:not(.n-radio-button--checked):hover {
  color: var(--primary);
}
</style>
