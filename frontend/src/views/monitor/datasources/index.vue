<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { monitorDatasources, type MonitorDatasource } from "@/api/monitor";
import { getSecretOptions, type SecretOption } from "@/api/secret";
import { message } from "@/utils/message";
import { AUTH_OPTIONS, DATASOURCE_KIND_OPTIONS } from "../helpers";

defineOptions({ name: "MonitorDatasources" });

const loading = ref(false);
const saving = ref(false);
const list = ref<MonitorDatasource[]>([]);
const secrets = ref<SecretOption[]>([]);
const dialogShow = ref(false);
const editing = ref<MonitorDatasource | null>(null);
const testing = reactive<Record<number, boolean>>({});
const testResult = reactive<Record<number, string>>({});

const emptyForm = () => ({
  name: "",
  kind: "prometheus" as MonitorDatasource["kind"],
  base_url: "",
  auth_type: "none" as MonitorDatasource["auth_type"],
  username: "",
  secret_ref: "",
  verify_ssl: true,
  timeout: 10,
  is_default: false,
  enabled: true,
  remark: ""
});

const form = reactive(emptyForm());

const secretOptions = computed(() =>
  secrets.value.map(item => ({
    label: `${item.name}${item.secret_type_label ? " · " + item.secret_type_label : ""}`,
    value: `secret://${item.id}`
  }))
);

const requireSecret = computed(() => form.auth_type !== "none");

async function load() {
  loading.value = true;
  try {
    const res = await monitorDatasources.list({ page_size: 100 });
    list.value = res.data?.list || [];
  } catch (e: any) {
    message(e?.message || "加载数据源失败", { type: "error" });
  } finally {
    loading.value = false;
  }
}

async function loadSecrets() {
  try {
    const res = await getSecretOptions();
    secrets.value = res.data || [];
  } catch {
    secrets.value = [];
  }
}

function openDialog(row: MonitorDatasource | null) {
  editing.value = row;
  Object.assign(form, emptyForm());
  if (row) {
    Object.assign(form, {
      name: row.name,
      kind: row.kind,
      base_url: row.base_url,
      auth_type: row.auth_type,
      username: row.username,
      secret_ref: row.secret_ref,
      verify_ssl: row.verify_ssl,
      timeout: row.timeout,
      is_default: row.is_default,
      enabled: row.enabled,
      remark: row.remark
    });
  }
  dialogShow.value = true;
}

async function submit() {
  if (!form.name.trim() || !form.base_url.trim()) {
    message("请填写名称与地址", { type: "warning" });
    return;
  }
  saving.value = true;
  try {
    const payload = {
      ...form,
      name: form.name.trim(),
      base_url: form.base_url.trim()
    };
    if (editing.value) {
      await monitorDatasources.update(editing.value.id, payload);
    } else {
      await monitorDatasources.create(payload);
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

async function test(row: MonitorDatasource) {
  testing[row.id] = true;
  testResult[row.id] = "";
  try {
    const res = await monitorDatasources.test(row.id);
    testResult[row.id] =
      `连接成功${res.data.version ? " · " + res.data.version : ""}`;
    message("连接成功", { type: "success" });
  } catch (e: any) {
    testResult[row.id] = e?.message || "连接失败";
    message(e?.message || "连接失败", { type: "error" });
  } finally {
    testing[row.id] = false;
  }
}

async function setDefault(row: MonitorDatasource) {
  try {
    await monitorDatasources.update(row.id, { is_default: true });
    message("已设为默认数据源", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "操作失败", { type: "error" });
  }
}

async function remove(row: MonitorDatasource) {
  try {
    await monitorDatasources.remove(row.id);
    message("已删除", { type: "success" });
    load();
  } catch (e: any) {
    message(e?.message || "删除失败", { type: "error" });
  }
}

onMounted(() => {
  load();
  loadSecrets();
});
</script>

<template>
  <div class="page mon-page">
    <div class="mon-header">
      <div>
        <h2 class="mon-title">数据源</h2>
        <div class="mon-sub">
          接入 Prometheus（兼容 VictoriaMetrics / Thanos）与 Loki
        </div>
      </div>
      <div class="mon-toolbar">
        <n-button size="small" type="primary" @click="openDialog(null)">
          新建数据源
        </n-button>
      </div>
    </div>

    <n-spin :show="loading">
      <div v-if="list.length" class="ds-grid">
        <div v-for="row in list" :key="row.id" class="mon-panel ds-card">
          <div class="ds-head">
            <span class="ds-name">{{ row.name }}</span>
            <n-tag size="tiny" :bordered="false">
              {{ row.kind === "loki" ? "Loki" : "Prometheus" }}
            </n-tag>
            <n-tag
              v-if="row.is_default"
              size="tiny"
              :bordered="false"
              type="success"
            >
              默认
            </n-tag>
            <n-tag
              v-if="!row.enabled"
              size="tiny"
              :bordered="false"
              type="default"
            >
              已停用
            </n-tag>
          </div>
          <div class="ds-line mon-mono">{{ row.base_url }}</div>
          <div class="ds-line mon-muted">
            {{ row.auth_label }} · 超时 {{ row.timeout }}s
            <template v-if="row.remark"> · {{ row.remark }}</template>
          </div>
          <div v-if="testResult[row.id]" class="ds-test-result">
            {{ testResult[row.id] }}
          </div>
          <div class="ds-actions">
            <n-button size="tiny" :loading="testing[row.id]" @click="test(row)">
              测试连接
            </n-button>
            <n-button size="tiny" @click="openDialog(row)">编辑</n-button>
            <n-button
              v-if="!row.is_default"
              size="tiny"
              quaternary
              @click="setDefault(row)"
            >
              设为默认
            </n-button>
            <n-popconfirm @positive-click="remove(row)">
              <template #trigger>
                <n-button size="tiny" quaternary type="error">删除</n-button>
              </template>
              确认删除该数据源？已导入的监控对象不会被删除。
            </n-popconfirm>
          </div>
        </div>
      </div>
      <div v-else-if="!loading" class="ds-empty">
        <IconifyIconOnline icon="ri:database-2-line" class="ds-empty-icon" />
        <div class="ds-empty-title">还没有数据源</div>
        <div class="ds-empty-desc">
          先接入一个 Prometheus，平台会自动发现主机与中间件指标
        </div>
        <n-button size="small" type="primary" @click="openDialog(null)">
          接入 Prometheus
        </n-button>
      </div>
    </n-spin>

    <n-modal
      v-model:show="dialogShow"
      preset="card"
      :title="editing ? '编辑数据源' : '新建数据源'"
      style="width: 640px"
    >
      <n-form label-placement="left" label-width="90px" size="small">
        <n-form-item label="名称" required>
          <n-input
            v-model:value="form.name"
            placeholder="如：主集群 Prometheus"
          />
        </n-form-item>
        <n-form-item label="类型">
          <n-select
            v-model:value="form.kind"
            :options="DATASOURCE_KIND_OPTIONS"
          />
        </n-form-item>
        <n-form-item label="地址" required>
          <n-input
            v-model:value="form.base_url"
            placeholder="http://10.0.0.10:9090"
          />
        </n-form-item>
        <n-form-item label="认证方式">
          <n-select v-model:value="form.auth_type" :options="AUTH_OPTIONS" />
        </n-form-item>
        <n-form-item v-if="form.auth_type === 'basic'" label="账号">
          <n-input
            v-model:value="form.username"
            placeholder="Basic 认证用户名"
          />
        </n-form-item>
        <n-form-item v-if="requireSecret" label="密钥">
          <n-select
            v-model:value="form.secret_ref"
            clearable
            filterable
            :options="secretOptions"
            placeholder="从密钥管理中选择 Token / 密码"
          />
        </n-form-item>
        <n-form-item label="超时">
          <n-input-number v-model:value="form.timeout" :min="1" :max="120">
            <template #suffix>秒</template>
          </n-input-number>
        </n-form-item>
        <n-form-item label="选项">
          <div class="mon-inline">
            <n-checkbox v-model:checked="form.verify_ssl">
              校验 SSL
            </n-checkbox>
            <n-checkbox v-model:checked="form.enabled">启用</n-checkbox>
            <n-checkbox v-model:checked="form.is_default">
              设为默认
            </n-checkbox>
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
            type="primary"
            size="small"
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

<style scoped src="../monitor.css"></style>

<style scoped>
.ds-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 14px;
}
.ds-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.ds-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.ds-name {
  font-size: 15px;
  font-weight: 600;
}
.ds-line {
  word-break: break-all;
}
.ds-test-result {
  font-size: 12px;
  color: #18a058;
}
.ds-actions {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: 4px;
}
.ds-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 48px 16px;
  background: #fafbfc;
  border: 1px dashed #e3e6eb;
  border-radius: 10px;
  text-align: center;
}
.ds-empty-icon {
  font-size: 34px;
  color: #c6cad3;
}
.ds-empty-title {
  font-size: 14px;
  font-weight: 600;
  color: #333;
}
.ds-empty-desc {
  margin-bottom: 6px;
  font-size: 12px;
  color: #8a8a8a;
}
.footer-row {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
