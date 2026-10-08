<script setup lang="ts">
import { computed, ref, type Ref } from "vue";
import { message } from "@/utils/message";
import { useRenderIcon } from "@/components/ReIcon/src/hooks";
import {
  createDeployConfig,
  getBaseImages,
  updateDeployConfig,
  type AppConfig,
  type AppDeployConfig
} from "@/api/cicd";
import CmdbResourceSelect from "../../components/CmdbResourceSelect.vue";
import ShellEditor from "@/components/ShellEditor/index.vue";
import {
  manageConfigExample,
  manageConfigHint,
  manageConfigLangLabel,
  manageConfigPlaceholder as manageConfigPlaceholderText
} from "../../manageConfigExamples";

defineOptions({ name: "DeployConfigModal" });

const props = defineProps<{
  appConfig: AppConfig;
}>();

const emit = defineEmits<{
  saved: [];
}>();

const AddIcon = useRenderIcon("ri:add-circle-line");
const RemoveIcon = useRenderIcon("ri:indeterminate-circle-line");

const ENV_OPTIONS = [
  { label: "开发", value: "dev" },
  { label: "测试", value: "test" },
  { label: "预发", value: "staging" },
  { label: "生产", value: "prod" }
];

interface ProbeForm {
  path: string;
  port: number | null;
  initial_delay: number | null;
  period: number | null;
  timeout: number | null;
  failure: number | null;
}

interface VolumeRow {
  mountPath: string;
  storage: string;
  shared: boolean;
}

interface IngressRow {
  host: string;
  path: string;
  port: string;
}

interface DeployForm {
  origin: string;
  env: string;
  // server 型
  packet_path: string;
  release_path: string;
  restart_command: string;
  manage_type: "systemd" | "supervisor";
  manage_config: string;
  // kube 型
  image_registry: string;
  base_image: string;
  command: string;
  args: string;
  kube_cluster: string;
  replicas: number | null;
  ports: string[];
  limits_cpu: string;
  limits_memory: string;
  requests_cpu: string;
  requests_memory: string;
  liveness: ProbeForm;
  readiness: ProbeForm;
  volumes: VolumeRow[];
  ingress_rules: IngressRow[];
  // 通用
  build_command: string;
  dockerfile: string;
}

const show = ref(false);
const mode = ref<"create" | "edit">("create");
const editing = ref<AppDeployConfig | null>(null);
const saving = ref(false);
const expandedAdvanced = ref<string[]>([]);

function defaultProbe(): ProbeForm {
  return {
    path: "",
    port: null,
    initial_delay: 60,
    period: 20,
    timeout: 5,
    failure: 1
  };
}

function emptyForm(): DeployForm {
  return {
    origin: "",
    env: "",
    packet_path: "",
    release_path: "",
    restart_command: "",
    manage_type: "systemd",
    manage_config: "",
    image_registry: "",
    base_image: "",
    command: "",
    args: "",
    kube_cluster: "",
    replicas: 1,
    ports: [],
    limits_cpu: "1",
    limits_memory: "1024M",
    requests_cpu: "100m",
    requests_memory: "512M",
    liveness: defaultProbe(),
    readiness: defaultProbe(),
    volumes: [],
    ingress_rules: [],
    build_command: "",
    dockerfile: ""
  };
}

const form = ref<DeployForm>(emptyForm());

// ---------------- 基础镜像选项（构建环境 → 基础镜像） ----------------

const baseImageOptions = ref<{ label: string; value: string }[]>([]);
let baseImageLoaded = false;

async function loadBaseImages() {
  if (baseImageLoaded || props.appConfig.release_type !== "kube") return;
  baseImageLoaded = true;
  try {
    const r = await getBaseImages({ page_size: 200, is_active: "true" });
    baseImageOptions.value = (r.data?.list || []).map(i => ({
      label: `${i.name}（${i.image}）`,
      value: i.image
    }));
  } catch {
    // 加载失败时仍可手动输入
  }
}

// ---------------- 管理方式（server 型） ----------------

const isSupervisor = computed(() => form.value.manage_type === "supervisor");

const restartPlaceholder = computed(() =>
  isSupervisor.value
    ? "如 supervisorctl restart app"
    : "如 systemctl restart app"
);

const manageConfigExampleText = computed(() =>
  manageConfigExample(form.value.manage_type)
);

const manageConfigPlaceholder = computed(() =>
  manageConfigPlaceholderText(form.value.manage_type)
);

const manageConfigHintText = computed(() =>
  manageConfigHint(form.value.manage_type)
);

const manageConfigLang = computed(() =>
  manageConfigLangLabel(form.value.manage_type)
);

function resetProbe(p: any): ProbeForm {
  const d = defaultProbe();
  if (!p) return d;
  return {
    path: p.httpGet?.path || "",
    port: p.httpGet?.port ?? null,
    initial_delay: p.initialDelaySeconds ?? d.initial_delay,
    period: p.periodSeconds ?? d.period,
    timeout: p.timeoutSeconds ?? d.timeout,
    failure: p.failureThreshold ?? d.failure
  };
}

function parseIngressRules(ing: any): IngressRow[] {
  const rows: IngressRow[] = [];
  for (const r of ing?.spec?.rules || []) {
    for (const p of r?.http?.paths || []) {
      const port =
        p?.backend?.service?.port?.number ?? p?.backend?.servicePort ?? "";
      rows.push({
        host: r.host || "",
        path: p.path || "",
        port: port === "" ? "" : String(port)
      });
    }
  }
  return rows;
}

function fillFrom(dc: AppDeployConfig) {
  const container = dc.container || {};
  const resources = container.resources || {};
  form.value = {
    ...emptyForm(),
    origin: dc.origin,
    env: dc.env,
    packet_path: dc.packet_path || "",
    release_path: dc.release_path || "",
    restart_command: dc.restart_command || "",
    manage_type: dc.manage_type || "systemd",
    manage_config: dc.manage_config || "",
    image_registry: dc.image_registry || "",
    base_image: dc.base_image || "",
    command: joinTokens(container.command),
    args: joinTokens(container.args),
    kube_cluster: dc.kube_cluster || "",
    replicas: dc.replicas ?? 1,
    ports: (dc.ports || []).map(p => String(p)),
    limits_cpu: resources.limits?.cpu || "",
    limits_memory: resources.limits?.memory || "",
    requests_cpu: resources.requests?.cpu || "",
    requests_memory: resources.requests?.memory || "",
    liveness: resetProbe(container.livenessProbe),
    readiness: resetProbe(container.readinessProbe),
    volumes: (container.volumes || []).map((v: any) => ({
      mountPath: v.mountPath || "",
      storage: v.storage || "",
      shared: !!v.shared
    })),
    ingress_rules: parseIngressRules(dc.ingress),
    build_command: dc.build_command || "",
    dockerfile: dc.dockerfile || ""
  };
}

function openCreate() {
  mode.value = "create";
  editing.value = null;
  form.value = emptyForm();
  expandedAdvanced.value = [];
  loadBaseImages();
  show.value = true;
}

function openEdit(dc: AppDeployConfig) {
  mode.value = "edit";
  editing.value = dc;
  fillFrom(dc);
  expandedAdvanced.value =
    form.value.volumes.length || form.value.ingress_rules.length
      ? ["advanced"]
      : [];
  loadBaseImages();
  show.value = true;
}

defineExpose({ openCreate, openEdit });

// ---------------- 命令行拆分 / 拼接（空格分隔，引号可包裹带空格的元素） ----------------

function splitTokens(s: string): string[] {
  const tokens: string[] = [];
  const re = /"([^"]*)"|'([^']*)'|(\S+)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(s))) tokens.push(m[1] ?? m[2] ?? m[3]);
  return tokens;
}

function joinTokens(arr?: string[]): string {
  return (arr || []).map(t => (/\s/.test(t) ? `"${t}"` : t)).join(" ");
}

// ---------------- 标签式输入（端口） ----------------

const portInput = ref("");

function makeTagHandlers(input: Ref<string>) {
  function submit(submitFn: (v: string) => void) {
    const v = input.value.trim();
    if (v) submitFn(v);
    input.value = "";
  }

  function blur(submitFn: (v: string) => void, deactivate: () => void) {
    submit(submitFn);
    deactivate();
  }

  return { submit, blur };
}

const portTags = makeTagHandlers(portInput);

// ---------------- 数据卷 / Ingress 规则行 ----------------

function addVolume(index: number) {
  form.value.volumes.splice(index + 1, 0, {
    mountPath: "",
    storage: "",
    shared: false
  });
}

function removeVolume(index: number) {
  form.value.volumes.splice(index, 1);
}

function addIngressRule(index: number) {
  form.value.ingress_rules.splice(index + 1, 0, {
    host: "",
    path: "",
    port: ""
  });
}

function removeIngressRule(index: number) {
  form.value.ingress_rules.splice(index, 1);
}

// ---------------- 提交 ----------------

function buildProbe(p: ProbeForm) {
  if (!p.path.trim()) return null;
  return {
    httpGet: { path: p.path.trim(), port: p.port ?? 80 },
    initialDelaySeconds: p.initial_delay ?? 60,
    periodSeconds: p.period ?? 20,
    timeoutSeconds: p.timeout ?? 5,
    failureThreshold: p.failure ?? 1
  };
}

function buildIngress(): any {
  const rows = form.value.ingress_rules.filter(r => r.host.trim());
  if (!rows.length) return null;
  const name = props.appConfig.system || "app";
  const byHost: Record<string, any[]> = {};
  for (const r of rows) {
    const host = r.host.trim();
    (byHost[host] ||= []).push({
      path: r.path.trim() || "/",
      pathType: "Prefix",
      backend: {
        service: { name, port: { number: Number(r.port) || 80 } }
      }
    });
  }
  return {
    kind: "Ingress",
    metadata: { name, labels: { app: name } },
    spec: {
      rules: Object.entries(byHost).map(([host, paths]) => ({
        host,
        http: { paths }
      }))
    }
  };
}

async function save() {
  const f = form.value;
  if (mode.value === "create" && (!f.origin || !f.env.trim())) {
    message("请选择部署区域和环境", { type: "warning" });
    return;
  }
  if (props.appConfig.release_type === "kube" && f.replicas == null) {
    message("请填写副本数", { type: "warning" });
    return;
  }
  let payload: Record<string, any>;
  if (props.appConfig.release_type === "kube") {
    payload = {
      image_registry: f.image_registry,
      base_image: f.base_image,
      kube_cluster: f.kube_cluster,
      replicas: f.replicas ?? 1,
      ports: f.ports
        .map(p => Number(p))
        .filter(p => Number.isInteger(p) && p > 0),
      container: {
        command: splitTokens(f.command),
        args: splitTokens(f.args),
        resources: {
          limits: { cpu: f.limits_cpu, memory: f.limits_memory },
          requests: { cpu: f.requests_cpu, memory: f.requests_memory }
        },
        livenessProbe: buildProbe(f.liveness),
        readinessProbe: buildProbe(f.readiness),
        volumes: f.volumes
          .filter(v => v.mountPath.trim())
          .map(v => ({
            mountPath: v.mountPath.trim(),
            storage: v.storage.trim(),
            shared: v.shared
          }))
      },
      ingress: buildIngress(),
      build_command: f.build_command,
      dockerfile: f.dockerfile
    };
  } else {
    payload = {
      build_command: f.build_command,
      packet_path: f.packet_path,
      release_path: f.release_path,
      restart_command: f.restart_command,
      manage_type: f.manage_type,
      manage_config: f.manage_config
    };
  }
  saving.value = true;
  try {
    if (mode.value === "create") {
      await createDeployConfig({
        ...payload,
        app: props.appConfig.id,
        origin: f.origin,
        env: f.env.trim()
      });
      message("已创建发布配置", { type: "success" });
    } else if (editing.value) {
      await updateDeployConfig(editing.value.id, payload);
      message("已保存", { type: "success" });
    }
    show.value = false;
    emit("saved");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <n-modal
    v-model:show="show"
    preset="card"
    :title="mode === 'create' ? '新建发布配置' : '编辑发布配置'"
    :bordered="false"
    style="width: 920px; max-width: 94vw"
    :segmented="{ content: true }"
    class="deploy-config-modal"
  >
    <n-form
      label-placement="left"
      :label-width="96"
      require-mark-placement="left"
      size="small"
      :show-require-mark="false"
    >
      <div class="form-section">
        <div class="section-title">基本信息</div>
        <n-grid :cols="2" :x-gap="24">
          <n-form-item-gi label="部署区域" :show-require-mark="true">
            <CmdbResourceSelect
              :value="form.origin"
              resource-key="region"
              :disabled="mode === 'edit'"
              placeholder="选择部署区域（取自 CMDB）"
              @update:value="v => (form.origin = (v as string) || '')"
            />
          </n-form-item-gi>
          <n-form-item-gi label="环境" :show-require-mark="true">
            <n-select
              v-model:value="form.env"
              filterable
              tag
              :disabled="mode === 'edit'"
              :options="ENV_OPTIONS"
              placeholder="选择或输入环境"
            />
          </n-form-item-gi>
        </n-grid>
      </div>

      <template v-if="appConfig.release_type === 'kube'">
        <div class="form-section">
          <div class="section-title">构建配置</div>
          <n-form-item label="基础镜像">
            <n-select
              v-model:value="form.base_image"
              filterable
              tag
              clearable
              :options="baseImageOptions"
              placeholder="选择或手动输入"
            />
          </n-form-item>
          <n-form-item label="构建命令">
            <ShellEditor v-model="form.build_command" height="140px" />
          </n-form-item>
          <n-form-item label="Dockerfile">
            <ShellEditor
              v-model="form.dockerfile"
              label="DOCKERFILE"
              placeholder="Dockerfile 内容，如 FROM / COPY / RUN ..."
              height="200px"
            />
          </n-form-item>
        </div>

        <div class="form-section">
          <div class="section-title">部署配置</div>
          <n-grid :cols="2" :x-gap="24">
            <n-form-item-gi label="镜像仓库">
              <CmdbResourceSelect
                :value="form.image_registry"
                resource-key="image_registry"
                placeholder="选择镜像仓库"
                @update:value="v => (form.image_registry = (v as string) || '')"
              />
            </n-form-item-gi>
            <n-form-item-gi label="容器集群">
              <CmdbResourceSelect
                :value="form.kube_cluster"
                resource-key="k8s_cluster"
                placeholder="选择容器集群"
                @update:value="v => (form.kube_cluster = (v as string) || '')"
              />
            </n-form-item-gi>
            <n-form-item-gi label="副本数" :show-require-mark="true">
              <n-input-number
                v-model:value="form.replicas"
                :min="0"
                style="width: 140px"
              />
            </n-form-item-gi>
            <n-form-item-gi label="端口">
              <n-dynamic-tags
                v-model:value="form.ports"
                :max="20"
                size="small"
                class="tag-editor"
              >
                <template #input="{ submit, deactivate }">
                  <n-input
                    v-model:value="portInput"
                    size="small"
                    placeholder="端口号"
                    style="width: 90px"
                    @keyup.enter="portTags.submit(submit)"
                    @blur="portTags.blur(submit, deactivate)"
                  />
                </template>
                <template #trigger="{ activate, disabled }">
                  <n-button
                    text
                    size="small"
                    class="tag-add-btn"
                    :disabled="disabled"
                    @click="activate()"
                  >
                    <template #icon>
                      <n-icon :component="AddIcon" />
                    </template>
                    添加
                  </n-button>
                </template>
              </n-dynamic-tags>
            </n-form-item-gi>
          </n-grid>
        </div>

        <div class="form-section">
          <div class="section-title">容器配置</div>
          <n-grid :cols="2" :x-gap="24">
            <n-form-item-gi label="启动命令">
              <n-input
                v-model:value="form.command"
                placeholder="如 java -Xms512m -Xmx1024m -jar /app/app.jar，可留空"
              />
            </n-form-item-gi>
            <n-form-item-gi label="启动参数">
              <n-input
                v-model:value="form.args"
                placeholder="如 --spring.profiles.active=prod，可留空"
              />
            </n-form-item-gi>
          </n-grid>
          <n-form-item label="资源限额">
            <div class="inline-fields">
              <span class="sub-label">CPU</span>
              <n-input
                v-model:value="form.limits_cpu"
                class="sub-input"
                placeholder="如 1"
              />
              <span class="sub-label">内存</span>
              <n-input
                v-model:value="form.limits_memory"
                class="sub-input"
                placeholder="如 1024M"
              />
            </div>
          </n-form-item>
          <n-form-item label="资源请求">
            <div class="inline-fields">
              <span class="sub-label">CPU</span>
              <n-input
                v-model:value="form.requests_cpu"
                class="sub-input"
                placeholder="如 100m"
              />
              <span class="sub-label">内存</span>
              <n-input
                v-model:value="form.requests_memory"
                class="sub-input"
                placeholder="如 512M"
              />
            </div>
          </n-form-item>
          <n-form-item label="健康检查">
            <div class="probe-table">
              <span class="probe-th" />
              <span class="probe-th th-grow">检测路径</span>
              <span class="probe-th">端口</span>
              <span class="probe-th th-sec">延迟（秒）</span>
              <span class="probe-th th-sec">频率（秒）</span>
              <span class="probe-th th-sec">超时（秒）</span>
              <span class="probe-th">阈值</span>

              <span class="probe-rh">存活</span>
              <n-input
                v-model:value="form.liveness.path"
                placeholder="如 /healthz，留空则不启用"
              />
              <n-input-number
                v-model:value="form.liveness.port"
                :show-button="false"
                :min="1"
                :max="65535"
                placeholder="80"
              />
              <n-input-number
                v-model:value="form.liveness.initial_delay"
                :show-button="false"
                :min="0"
              />
              <n-input-number
                v-model:value="form.liveness.period"
                :show-button="false"
                :min="1"
              />
              <n-input-number
                v-model:value="form.liveness.timeout"
                :show-button="false"
                :min="1"
              />
              <n-input-number
                v-model:value="form.liveness.failure"
                :show-button="false"
                :min="1"
              />

              <span class="probe-rh">就绪</span>
              <n-input
                v-model:value="form.readiness.path"
                placeholder="如 /healthz，留空则不启用"
              />
              <n-input-number
                v-model:value="form.readiness.port"
                :show-button="false"
                :min="1"
                :max="65535"
                placeholder="80"
              />
              <n-input-number
                v-model:value="form.readiness.initial_delay"
                :show-button="false"
                :min="0"
              />
              <n-input-number
                v-model:value="form.readiness.period"
                :show-button="false"
                :min="1"
              />
              <n-input-number
                v-model:value="form.readiness.timeout"
                :show-button="false"
                :min="1"
              />
              <n-input-number
                v-model:value="form.readiness.failure"
                :show-button="false"
                :min="1"
              />
            </div>
          </n-form-item>
        </div>

        <n-collapse
          v-model:expanded-names="expandedAdvanced"
          arrow-placement="right"
          class="advanced-collapse"
        >
          <n-collapse-item name="advanced">
            <template #header>
              <div class="section-title collapse-title">高级配置</div>
            </template>
            <n-form-item label="数据卷">
              <div class="kv-table">
                <div class="kv-table-head">
                  <span class="col-grow">容器内路径</span>
                  <span class="col-mid">数据卷大小(G)</span>
                  <span class="col-switch">是否共享</span>
                  <span class="col-action" />
                </div>
                <div
                  v-for="(row, index) in form.volumes"
                  :key="index"
                  class="kv-table-row"
                >
                  <n-input
                    v-model:value="row.mountPath"
                    class="col-grow"
                    placeholder="请输入容器内路径"
                  />
                  <n-input
                    v-model:value="row.storage"
                    class="col-mid"
                    placeholder="如 10G"
                  />
                  <n-switch v-model:value="row.shared" class="col-switch" />
                  <span class="col-action">
                    <n-icon
                      size="18"
                      class="row-icon"
                      :component="RemoveIcon"
                      @click="removeVolume(index)"
                    />
                  </span>
                </div>
                <n-button
                  dashed
                  size="small"
                  class="kv-table-add"
                  @click="addVolume(form.volumes.length - 1)"
                >
                  <template #icon>
                    <n-icon :component="AddIcon" />
                  </template>
                  添加数据卷
                </n-button>
              </div>
            </n-form-item>
            <n-form-item label="Ingress">
              <div class="kv-table">
                <div class="kv-table-head">
                  <span class="col-grow">域名</span>
                  <span class="col-mid">路径</span>
                  <span class="col-port">端口</span>
                  <span class="col-action" />
                </div>
                <div
                  v-for="(row, index) in form.ingress_rules"
                  :key="index"
                  class="kv-table-row"
                >
                  <n-input
                    v-model:value="row.host"
                    class="col-grow"
                    placeholder="请输入域名"
                  />
                  <n-input
                    v-model:value="row.path"
                    class="col-mid"
                    placeholder="请输入路径，如 /"
                  />
                  <n-input
                    v-model:value="row.port"
                    class="col-port"
                    placeholder="端口"
                  />
                  <span class="col-action">
                    <n-icon
                      size="18"
                      class="row-icon"
                      :component="RemoveIcon"
                      @click="removeIngressRule(index)"
                    />
                  </span>
                </div>
                <n-button
                  dashed
                  size="small"
                  class="kv-table-add"
                  @click="addIngressRule(form.ingress_rules.length - 1)"
                >
                  <template #icon>
                    <n-icon :component="AddIcon" />
                  </template>
                  添加 Ingress 规则
                </n-button>
              </div>
            </n-form-item>
          </n-collapse-item>
        </n-collapse>
      </template>

      <template v-else>
        <div class="form-section">
          <div class="section-title">构建配置</div>
          <n-form-item label="构建命令">
            <ShellEditor v-model="form.build_command" height="140px" />
          </n-form-item>
        </div>
        <div class="form-section">
          <div class="section-title">部署配置</div>
          <n-grid :cols="2" :x-gap="24">
            <n-form-item-gi label="部署包路径">
              <n-input
                v-model:value="form.packet_path"
                placeholder="如 target/app.jar"
              />
            </n-form-item-gi>
            <n-form-item-gi label="程序路径">
              <n-input
                v-model:value="form.release_path"
                placeholder="如 /opt/apps/app"
              />
            </n-form-item-gi>
          </n-grid>
        </div>
        <div class="form-section">
          <div class="section-title">进程管理</div>
          <n-grid :cols="2" :x-gap="24">
            <n-form-item-gi label="管理方式">
              <n-radio-group v-model:value="form.manage_type">
                <n-radio-button value="systemd">systemd</n-radio-button>
                <n-radio-button value="supervisor">supervisor</n-radio-button>
              </n-radio-group>
            </n-form-item-gi>
            <n-form-item-gi label="重启命令">
              <n-input
                v-model:value="form.restart_command"
                :placeholder="restartPlaceholder"
              />
            </n-form-item-gi>
          </n-grid>
          <n-form-item>
            <template #label>
              配置文件
              <span class="field-hint">{{ manageConfigHintText }}</span>
            </template>
            <ShellEditor
              v-model="form.manage_config"
              lang="ini"
              :label="manageConfigLang"
              :placeholder="manageConfigPlaceholder"
              :example="manageConfigExampleText"
              height="280px"
            />
          </n-form-item>
        </div>
      </template>
    </n-form>
    <template #footer>
      <div class="dialog-footer">
        <n-button size="small" @click="show = false">取消</n-button>
        <n-button size="small" type="primary" :loading="saving" @click="save">
          {{ mode === "create" ? "创建" : "保存" }}
        </n-button>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.field-hint {
  margin-left: 6px;
  font-size: 12px;
  font-weight: normal;
  opacity: 0.55;
}

.form-section {
  margin-bottom: 4px;
}

.section-title {
  display: flex;
  gap: 8px;
  align-items: center;
  margin: 8px 0 14px;
  font-size: 14px;
  font-weight: 600;
  line-height: 20px;
}

.section-title::before {
  flex-shrink: 0;
  width: 3px;
  height: 14px;
  content: "";
  background: var(--primary-color);
  border-radius: 2px;
}

.collapse-title {
  margin: 0;
}

.advanced-collapse {
  margin-bottom: 8px;
}

.advanced-collapse :deep(.n-collapse-item__header) {
  padding: 8px 0;
}

.advanced-collapse :deep(.n-collapse-item__content-inner) {
  padding: 12px 0 4px;
}

.inline-fields {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  width: 100%;
}

.sub-label {
  flex-shrink: 0;
  font-size: 13px;
  opacity: 0.7;
}

.sub-input {
  width: 180px;
}

.probe-table {
  display: grid;
  grid-template-columns: 40px minmax(200px, 1fr) 56px repeat(3, 66px) 56px;
  gap: 8px 10px;
  align-items: center;
  width: 100%;
}

.probe-th {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  text-align: center;
  white-space: nowrap;
  opacity: 0.6;
}

.probe-th.th-grow {
  padding-left: 8px;
  text-align: left;
}

.probe-rh {
  font-size: 13px;
  font-weight: 500;
}

.kv-table {
  width: 100%;
  overflow: hidden;
  border: 1px solid var(--n-border-color, #efeff5);
  border-radius: 6px;
}

.kv-table-head {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 8px 12px;
  font-size: 13px;
  font-weight: 500;
  background: rgba(250, 250, 252, 0.8);
  border-bottom: 1px solid var(--n-border-color, #efeff5);
}

.kv-table-row {
  display: flex;
  gap: 12px;
  align-items: center;
  padding: 8px 12px;
}

.kv-table-row + .kv-table-row {
  border-top: 1px solid var(--n-border-color, #efeff5);
}

.col-grow {
  flex: 1;
  min-width: 0;
}

.col-mid {
  width: 220px;
}

.col-switch {
  display: flex;
  justify-content: center;
  width: 100px;
}

.col-port {
  width: 100px;
}

.col-action {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: center;
  width: 60px;
}

.row-icon {
  color: var(--primary-color, #18a058);
  cursor: pointer;
}

.kv-table-add {
  width: 100%;
  border: none;
  border-top: 1px dashed var(--n-border-color, #efeff5);
  border-radius: 0;
}

.dialog-footer {
  display: flex;
  gap: 12px;
  justify-content: flex-end;
}
</style>

<!-- 单选按钮选中态填充样式：弹窗 teleport 到 body 且需穿透子组件内部，必须非 scoped -->
<style>
.deploy-config-modal .n-radio-button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  line-height: normal;
  transition:
    color 0.2s ease,
    background-color 0.2s ease,
    border-color 0.2s ease;
}

.deploy-config-modal .n-radio-button.n-radio-button--checked {
  background: var(--primary);
  border-color: var(--primary);
  box-shadow: none;
}

/* 去掉选中态外圈的光晕层（naive 的 focus 环画在 state-border 上，需压过其 :not(:active) 规则的优先级） */
.deploy-config-modal
  .n-radio-button.n-radio-button--checked
  .n-radio-button__state-border,
.deploy-config-modal
  .n-radio-button.n-radio-button--focus:not(:active)
  .n-radio-button__state-border {
  box-shadow: none;
}

.deploy-config-modal .n-radio-button.n-radio-button--checked .n-radio__label {
  font-weight: 500;
  color: #fff;
}

.deploy-config-modal .n-radio-button:not(.n-radio-button--checked):hover {
  color: var(--primary);
}

.deploy-config-modal .tag-editor {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  width: 100%;
  min-height: 28px;
}

.deploy-config-modal .tag-editor .tag-add-btn {
  height: 24px;
  padding: 0 4px;
  font-size: 13px;
  color: #2563eb;
}

.deploy-config-modal .tag-editor .tag-add-btn:hover {
  color: #1d4ed8;
}

.deploy-config-modal .tag-editor .tag-add-btn .n-icon {
  font-size: 15px;
}

.deploy-config-modal .tag-editor .n-tag {
  font-weight: 500;
  color: #2563eb;
  background: color-mix(in srgb, #2563eb 8%, #fff);
  border: 1px solid color-mix(in srgb, #2563eb 35%, transparent);
}

.deploy-config-modal .tag-editor .n-tag .n-base-close {
  color: color-mix(in srgb, #2563eb 60%, #fff);
}

.deploy-config-modal .tag-editor .n-tag .n-base-close:hover {
  color: #2563eb;
}
</style>
