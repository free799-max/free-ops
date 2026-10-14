<script setup lang="ts">
import Motion from "./utils/motion";
import { useRouter } from "vue-router";
import { message } from "@/utils/message";
import { loginRules } from "./utils/rule";
import { ref, reactive } from "vue";
import { debounce } from "@pureadmin/utils";
import { getConfig } from "@/config";
import { useEventListener } from "@vueuse/core";
import type { FormInst } from "naive-ui";
import { useUserStoreHook } from "@/store/modules/user";
import { initRouter, getTopMenu } from "@/router/utils";
import { copyText } from "@/utils/copy";

defineOptions({
  name: "Login"
});

const router = useRouter();
const loading = ref(false);
const disabled = ref(false);
const ruleFormRef = ref<FormInst>();

const title = getConfig().Title;

const ruleForm = reactive({
  username: "admin",
  password: "admin123"
});

async function copyValue(text: string) {
  const ok = await copyText(text);
  message(ok ? `已复制：${text}` : "复制失败", {
    type: ok ? "success" : "error"
  });
}

const onLogin = async (formEl: FormInst | undefined) => {
  if (!formEl) return;
  await formEl.validate(errors => {
    if (!errors) {
      loading.value = true;
      useUserStoreHook()
        .loginByUsername({
          username: ruleForm.username,
          password: ruleForm.password
        })
        .then(res => {
          if (res.success) {
            // 获取后端路由
            return initRouter().then(() => {
              disabled.value = true;
              router
                .push(getTopMenu(true).path)
                .then(() => {
                  message("登录成功", { type: "success" });
                })
                .finally(() => (disabled.value = false));
            });
          } else {
            message((res as any).message || "登录失败", { type: "error" });
          }
        })
        .catch(error => {
          message(error?.message || "网络异常，请稍后重试", {
            type: "error"
          });
        })
        .finally(() => (loading.value = false));
    }
  });
};

const immediateDebounce: any = debounce(
  formRef => onLogin(formRef),
  1000,
  true
);

useEventListener(document, "keydown", ({ code }) => {
  if (
    ["Enter", "NumpadEnter"].includes(code) &&
    !disabled.value &&
    !loading.value
  )
    immediateDebounce(ruleFormRef.value);
});

/** 输入框主题覆写（indigo 主色聚焦态） */
const inputThemeOverrides = {
  borderHover: "1px solid #e0e0e6",
  borderFocus: "1px solid #4F46E5",
  boxShadowFocus: "0 0 0 2px rgba(79,70,229,0.12)",
  boxShadowHover: "none"
};
</script>

<template>
  <div class="login-page">
    <!-- 背景层 -->
    <div class="login-bg">
      <div class="login-glow glow-primary" />
      <div class="login-glow glow-purple" />
      <div class="login-glow glow-cyan" />
    </div>

    <!-- 登录卡片 -->
    <div class="login-card">
      <div class="login-card-header">
        <div class="login-icon-wrap">
          <img src="/favicon.png" class="avatar" alt="free-ops" />
        </div>
        <Motion>
          <h2>{{ title }}</h2>
        </Motion>
      </div>

      <n-form
        ref="ruleFormRef"
        :model="ruleForm"
        :rules="loginRules"
        size="large"
        :show-label="false"
      >
        <Motion :delay="100">
          <n-form-item
            path="username"
            :rule="[
              {
                required: true,
                message: '请输入账号',
                trigger: 'blur'
              }
            ]"
          >
            <n-input
              v-model:value="ruleForm.username"
              clearable
              placeholder="账号"
              autocomplete="username"
              :theme-overrides="inputThemeOverrides"
            >
              <template #prefix>
                <IconifyIconOnline icon="ri:user-3-fill" class="input-icon" />
              </template>
            </n-input>
          </n-form-item>
        </Motion>

        <Motion :delay="150">
          <n-form-item path="password">
            <n-input
              v-model:value="ruleForm.password"
              type="password"
              show-password-on="click"
              clearable
              placeholder="密码"
              autocomplete="current-password"
              :theme-overrides="inputThemeOverrides"
            >
              <template #prefix>
                <IconifyIconOnline icon="ri:lock-fill" class="input-icon" />
              </template>
            </n-input>
          </n-form-item>
        </Motion>

        <Motion :delay="250">
          <n-button
            class="login-btn"
            type="primary"
            block
            :loading="loading"
            :disabled="disabled"
            @click="onLogin(ruleFormRef)"
          >
            登录
          </n-button>
        </Motion>

        <Motion :delay="300">
          <p class="login-tip">
            默认账号
            <span class="copy-val" @click="copyValue(ruleForm.username)">
              admin
            </span>
            密码
            <span class="copy-val" @click="copyValue(ruleForm.password)">
              admin123
            </span>
            （点击复制）
          </p>
        </Motion>
      </n-form>
    </div>
  </div>
</template>

<style scoped>
@keyframes float1 {
  from {
    transform: translate(0, 0) scale(1);
  }

  to {
    transform: translate(50px, 30px) scale(1.1);
  }
}

@keyframes float2 {
  from {
    transform: translate(0, 0) scale(1);
  }

  to {
    transform: translate(-40px, -25px) scale(1.08);
  }
}

@keyframes float3 {
  from {
    transform: translate(0, 0);
  }

  to {
    transform: translate(-30px, 20px);
  }
}

.login-page {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 100vh;
  overflow: hidden;
  user-select: none;
  background: linear-gradient(135deg, #f5f6fa 0%, #eef0fc 50%, #f5f6fa 100%);
}

/* 背景光斑 */
.login-bg {
  position: absolute;
  inset: 0;
  pointer-events: none;
}

.login-glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(70px);
}

.glow-primary {
  top: -180px;
  left: -160px;
  width: 520px;
  height: 520px;
  background: rgba(79, 70, 229, 0.12);
  animation: float1 9s ease-in-out infinite alternate;
}

.glow-purple {
  right: -100px;
  bottom: -120px;
  width: 400px;
  height: 400px;
  background: rgba(124, 58, 237, 0.08);
  animation: float2 11s ease-in-out infinite alternate;
}

.glow-cyan {
  top: 45%;
  left: 50%;
  width: 300px;
  height: 300px;
  background: rgba(14, 165, 233, 0.08);
  animation: float3 7s ease-in-out infinite alternate;
}

/* 登录卡片 */
.login-card {
  position: relative;
  z-index: 1;
  width: 400px;
  padding: 44px 40px 40px;
  background: rgba(255, 255, 255, 0.85);
  border: 1px solid rgba(255, 255, 255, 0.9);
  border-radius: var(--radius);
  box-shadow:
    var(--shadow-md),
    0 32px 80px rgba(0, 0, 0, 0.08);
  -webkit-backdrop-filter: blur(24px);
  backdrop-filter: blur(24px);
}

.login-card-header {
  margin-bottom: 36px;
  text-align: center;
}

.login-icon-wrap {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 58px;
  height: 58px;
  margin-bottom: 16px;
  background: var(--primary-light);
  border: 1px solid rgba(79, 70, 229, 0.15);
  border-radius: 16px;
}

.avatar {
  width: 32px;
  height: 32px;
  border-radius: 8px;
}

.login-card-header h2 {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--text-primary);
}

.input-icon {
  color: #bbb;
}

.login-tip {
  margin: 16px 0 0;
  font-size: 12px;
  color: var(--text-muted);
  text-align: center;
}

.copy-val {
  margin: 0 2px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  color: var(--primary);
  cursor: pointer;
}

.copy-val:hover {
  text-decoration: underline;
}

.login-btn {
  --n-color: var(--primary) !important;
  --n-color-hover: #4338ca !important;
  --n-color-pressed: #4338ca !important;
  --n-color-focus: var(--primary) !important;
  --n-text-color: #fff !important;
  --n-text-color-hover: #fff !important;
  --n-text-color-pressed: #fff !important;
  --n-text-color-focus: #fff !important;
  --n-border: 1px solid var(--primary) !important;
  --n-border-hover: 1px solid #4338ca !important;
  --n-border-pressed: 1px solid #4338ca !important;
  --n-border-focus: 1px solid var(--primary) !important;
  height: 46px;
  margin-top: 8px;
  font-size: 15px;
  letter-spacing: 4px;
}
</style>
