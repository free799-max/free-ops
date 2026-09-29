<script setup lang="ts">
import { ref, watch } from "vue";
import { message } from "@/utils/message";
import {
  updateDeployConfig,
  type AppConfig,
  type AppDeployConfig
} from "@/api/cicd";

defineOptions({ name: "DeployConfigForm" });

const props = defineProps<{
  appConfig: AppConfig;
  deployConfig: AppDeployConfig;
}>();

const emit = defineEmits<{
  saved: [];
}>();

interface DeployForm {
  // server 型
  build_command: string;
  packet_path: string;
  release_path: string;
  restart_command: string;
  // kube 型
  base_image: string;
  mirror_name: string;
  entrypoint: string;
  kube_cluster: string;
  kube_namespace: string;
  replicas: number | null;
  ports: string[];
  limits_cpu: string;
  limits_memory: string;
  requests_cpu: string;
  requests_memory: string;
  deployment: string;
  service_yaml: string;
  ingress: string;
  // 通用
  build_script: string;
  dockerfile: string;
}

function jsonText(v: any) {
  return v ? JSON.stringify(v, null, 2) : "";
}

function reset(dc: AppDeployConfig): DeployForm {
  const resources = dc.container?.resources || {};
  return {
    build_command: dc.build_command || "",
    packet_path: dc.packet_path || "",
    release_path: dc.release_path || "",
    restart_command: dc.restart_command || "",
    base_image: dc.base_image || "",
    mirror_name: dc.mirror_name || "",
    entrypoint: dc.entrypoint || "",
    kube_cluster: dc.kube_cluster || "",
    kube_namespace: dc.kube_namespace || "",
    replicas: dc.replicas ?? null,
    ports: (dc.ports || []).map(p => String(p)),
    limits_cpu: resources.limits?.cpu || "",
    limits_memory: resources.limits?.memory || "",
    requests_cpu: resources.requests?.cpu || "",
    requests_memory: resources.requests?.memory || "",
    deployment: jsonText(dc.deployment),
    service_yaml: jsonText(dc.service_yaml),
    ingress: jsonText(dc.ingress),
    build_script: dc.build_script || "",
    dockerfile: dc.dockerfile || ""
  };
}

const form = ref<DeployForm>(reset(props.deployConfig));

watch(
  () => props.deployConfig,
  dc => {
    form.value = reset(dc);
  }
);

const saving = ref(false);

function parseManifest(text: string, label: string): any {
  const t = text.trim();
  if (!t) return null;
  try {
    return JSON.parse(t);
  } catch {
    throw new Error(`${label} 不是合法的 JSON`);
  }
}

async function save() {
  const dc = props.deployConfig;
  let payload: Record<string, any>;
  try {
    if (props.appConfig.release_type === "kube") {
      payload = {
        base_image: form.value.base_image,
        mirror_name: form.value.mirror_name,
        entrypoint: form.value.entrypoint,
        kube_cluster: form.value.kube_cluster,
        kube_namespace: form.value.kube_namespace,
        replicas: form.value.replicas ?? 1,
        ports: form.value.ports
          .map(p => Number(p))
          .filter(p => Number.isInteger(p) && p > 0),
        container: {
          ...(dc.container || {}),
          resources: {
            limits: {
              cpu: form.value.limits_cpu,
              memory: form.value.limits_memory
            },
            requests: {
              cpu: form.value.requests_cpu,
              memory: form.value.requests_memory
            }
          }
        },
        deployment: parseManifest(form.value.deployment, "Deployment"),
        service_yaml: parseManifest(form.value.service_yaml, "Service"),
        ingress: parseManifest(form.value.ingress, "Ingress"),
        dockerfile: form.value.dockerfile
      };
    } else {
      payload = {
        build_command: form.value.build_command,
        packet_path: form.value.packet_path,
        release_path: form.value.release_path,
        restart_command: form.value.restart_command,
        build_script: form.value.build_script
      };
    }
  } catch (e: any) {
    message(e?.message || "JSON 解析失败", { type: "error" });
    return;
  }
  saving.value = true;
  try {
    await updateDeployConfig(dc.id, payload);
    message("已保存", { type: "success" });
    emit("saved");
  } catch (e: any) {
    message(e?.message || "保存失败", { type: "error" });
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <n-form label-placement="left" label-width="110px">
    <template v-if="appConfig.release_type === 'kube'">
      <n-grid :cols="2" :x-gap="16">
        <n-form-item-gi label="基础镜像">
          <n-input
            v-model:value="form.base_image"
            placeholder="如 openjdk:17-jdk-slim"
          />
        </n-form-item-gi>
        <n-form-item-gi label="镜像名称">
          <n-input
            v-model:value="form.mirror_name"
            placeholder="如 registry/app:tag"
          />
        </n-form-item-gi>
        <n-form-item-gi label="启动命令">
          <n-input v-model:value="form.entrypoint" placeholder="选填" />
        </n-form-item-gi>
        <n-form-item-gi label="K8s 集群">
          <n-input v-model:value="form.kube_cluster" placeholder="集群名称" />
        </n-form-item-gi>
        <n-form-item-gi label="命名空间">
          <n-input
            v-model:value="form.kube_namespace"
            placeholder="如 default"
          />
        </n-form-item-gi>
        <n-form-item-gi label="副本数">
          <n-input-number
            v-model:value="form.replicas"
            :min="0"
            style="width: 100%"
          />
        </n-form-item-gi>
        <n-form-item-gi label="端口" :span="2">
          <n-select
            v-model:value="form.ports"
            multiple
            filterable
            tag
            :options="[]"
            placeholder="输入端口号后回车，如 8080"
          />
        </n-form-item-gi>
      </n-grid>

      <n-divider style="margin: 8px 0 16px">资源配额</n-divider>
      <n-grid :cols="2" :x-gap="16">
        <n-form-item-gi label="Limits CPU">
          <n-input v-model:value="form.limits_cpu" placeholder="如 500m" />
        </n-form-item-gi>
        <n-form-item-gi label="Limits 内存">
          <n-input v-model:value="form.limits_memory" placeholder="如 512Mi" />
        </n-form-item-gi>
        <n-form-item-gi label="Requests CPU">
          <n-input v-model:value="form.requests_cpu" placeholder="如 250m" />
        </n-form-item-gi>
        <n-form-item-gi label="Requests 内存">
          <n-input
            v-model:value="form.requests_memory"
            placeholder="如 256Mi"
          />
        </n-form-item-gi>
      </n-grid>

      <n-form-item label="Dockerfile" label-placement="top">
        <n-input
          v-model:value="form.dockerfile"
          type="textarea"
          :rows="6"
          placeholder="Dockerfile 内容"
        />
      </n-form-item>
      <n-form-item label="Deployment (JSON)" label-placement="top">
        <n-input
          v-model:value="form.deployment"
          type="textarea"
          :rows="6"
          placeholder="K8s Deployment manifest（JSON），留空则不配置"
        />
      </n-form-item>
      <n-form-item label="Service (JSON)" label-placement="top">
        <n-input
          v-model:value="form.service_yaml"
          type="textarea"
          :rows="6"
          placeholder="K8s Service manifest（JSON），留空则不配置"
        />
      </n-form-item>
      <n-form-item label="Ingress (JSON)" label-placement="top">
        <n-input
          v-model:value="form.ingress"
          type="textarea"
          :rows="6"
          placeholder="K8s Ingress manifest（JSON），留空则不配置"
        />
      </n-form-item>
    </template>

    <template v-else>
      <n-grid :cols="2" :x-gap="16">
        <n-form-item-gi label="打包命令">
          <n-input
            v-model:value="form.build_command"
            placeholder="如 mvn clean package -DskipTests"
          />
        </n-form-item-gi>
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
        <n-form-item-gi label="重启命令">
          <n-input
            v-model:value="form.restart_command"
            placeholder="如 systemctl restart app"
          />
        </n-form-item-gi>
      </n-grid>
      <n-form-item label="构建脚本" label-placement="top">
        <n-input
          v-model:value="form.build_script"
          type="textarea"
          :rows="6"
          placeholder="构建脚本内容"
        />
      </n-form-item>
    </template>

    <div class="form-footer">
      <n-button type="primary" size="small" :loading="saving" @click="save">
        保存
      </n-button>
    </div>
  </n-form>
</template>

<style scoped>
.form-footer {
  display: flex;
  justify-content: flex-end;
}
</style>
