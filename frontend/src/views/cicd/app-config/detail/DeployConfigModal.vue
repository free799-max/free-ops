<script setup lang="ts">
import { computed, ref } from "vue";
import { message } from "@/utils/message";
import {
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

const ENV_OPTIONS = [
  { label: "开发", value: "dev" },
  { label: "测试", value: "test" },
  { label: "预发", value: "staging" },
  { label: "生产", value: "prod" }
];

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
  kube_cluster: string;
  // 通用
  build_command: string;
  dockerfile: string;
}

const show = ref(false);
const editing = ref<AppDeployConfig | null>(null);
const saving = ref(false);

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
    kube_cluster: "",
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

function fillFrom(dc: AppDeployConfig) {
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
    kube_cluster: dc.kube_cluster || "",
    build_command: dc.build_command || "",
    dockerfile: dc.dockerfile || ""
  };
}

function openEdit(dc: AppDeployConfig) {
  editing.value = dc;
  fillFrom(dc);
  loadBaseImages();
  show.value = true;
}

defineExpose({ openEdit });

// ---------------- 提交 ----------------

async function save() {
  const f = form.value;
  let payload: Record<string, any>;
  if (props.appConfig.release_type === "kube") {
    payload = {
      image_registry: f.image_registry,
      base_image: f.base_image,
      kube_cluster: f.kube_cluster,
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
    if (editing.value) {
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
    title="编辑发布配置"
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
              disabled
              placeholder="选择部署区域（取自 CMDB）"
              @update:value="v => (form.origin = (v as string) || '')"
            />
          </n-form-item-gi>
          <n-form-item-gi label="环境" :show-require-mark="true">
            <n-select
              v-model:value="form.env"
              filterable
              tag
              disabled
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
          </n-grid>
        </div>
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
          保存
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
</style>
