<script setup>
import { ref } from "vue";
import { Sparkles } from "lucide-vue-next";
import { login, register } from "../portal.js";
import { setSession } from "../session.js";

const emit = defineEmits(["authed"]);

const mode = ref("login");
const username = ref("");
const password = ref("");
const inviteCode = ref("");
const submitting = ref(false);
const error = ref("");

async function submit() {
  if (submitting.value) return;
  error.value = "";
  const name = username.value.trim();
  if (!name || !password.value) {
    error.value = "请输入用户名和密码";
    return;
  }
  if (mode.value === "register") {
    if (name.length < 3) {
      error.value = "用户名至少 3 个字符";
      return;
    }
    if (password.value.length < 6) {
      error.value = "密码至少 6 个字符";
      return;
    }
    if (!inviteCode.value.trim()) {
      error.value = "请输入邀请码";
      return;
    }
  }
  submitting.value = true;
  try {
    const result =
      mode.value === "login"
        ? await login(name, password.value)
        : await register(name, password.value, inviteCode.value.trim());
    setSession(result.token, result.user);
    emit("authed", result);
  } catch (err) {
    error.value = err.message || String(err);
  } finally {
    submitting.value = false;
  }
}

function switchMode(next) {
  mode.value = next;
  error.value = "";
}
</script>

<template>
  <div class="auth-page">
    <div class="auth-card">
      <div class="auth-brand">
        <div class="auth-logo">
          <Sparkles :size="22" />
        </div>
        <div>
          <div class="auth-title">抖店 Agent</div>
          <div class="auth-sub">Douyin Shop Console</div>
        </div>
      </div>

      <div class="auth-tabs">
        <button
          type="button"
          :class="{ active: mode === 'login' }"
          @click="switchMode('login')"
        >
          登录
        </button>
        <button
          type="button"
          :class="{ active: mode === 'register' }"
          @click="switchMode('register')"
        >
          邀请码注册
        </button>
      </div>

      <form class="auth-form" @submit.prevent="submit">
        <label class="auth-field">
          <span>用户名</span>
          <input
            v-model="username"
            type="text"
            autocomplete="username"
            placeholder="请输入用户名"
            :disabled="submitting"
          />
        </label>
        <label class="auth-field">
          <span>密码</span>
          <input
            v-model="password"
            type="password"
            :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
            placeholder="请输入密码"
            :disabled="submitting"
          />
        </label>
        <label v-if="mode === 'register'" class="auth-field">
          <span>邀请码</span>
          <input
            v-model="inviteCode"
            type="text"
            placeholder="向管理员获取邀请码"
            :disabled="submitting"
          />
        </label>

        <div v-if="error" class="auth-error">{{ error }}</div>

        <button type="submit" class="auth-submit" :disabled="submitting">
          {{ submitting ? "请稍候…" : mode === "login" ? "登录" : "注册并登录" }}
        </button>
      </form>

      <p class="auth-foot">
        新用户请联系管理员获取邀请码，或由管理员直接创建账号。
      </p>
    </div>
  </div>
</template>

<style scoped>
.auth-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: radial-gradient(circle at 20% 20%, #eef2ff 0, #f8fafc 45%, #f1f5f9 100%);
  padding: 24px;
}
.auth-card {
  width: 100%;
  max-width: 400px;
  background: #fff;
  border-radius: 18px;
  box-shadow: 0 24px 60px rgba(15, 23, 42, 0.12);
  padding: 32px 30px 24px;
  border: 1px solid rgba(148, 163, 184, 0.25);
}
.auth-brand {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-bottom: 24px;
}
.auth-logo {
  width: 44px;
  height: 44px;
  border-radius: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  background: linear-gradient(135deg, #6366f1, #4f46e5);
}
.auth-title {
  font-size: 18px;
  font-weight: 700;
  color: #0f172a;
}
.auth-sub {
  font-size: 12px;
  color: #64748b;
}
.auth-tabs {
  display: flex;
  gap: 6px;
  background: #f1f5f9;
  border-radius: 10px;
  padding: 4px;
  margin-bottom: 20px;
}
.auth-tabs button {
  flex: 1;
  border: none;
  background: transparent;
  border-radius: 8px;
  padding: 8px 0;
  font-size: 13px;
  font-weight: 600;
  color: #64748b;
  cursor: pointer;
}
.auth-tabs button.active {
  background: #fff;
  color: #4338ca;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.12);
}
.auth-form {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.auth-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 13px;
  color: #334155;
  font-weight: 500;
}
.auth-field input {
  height: 40px;
  border-radius: 10px;
  border: 1px solid #cbd5e1;
  padding: 0 12px;
  font-size: 14px;
  outline: none;
  transition: border-color 0.15s;
}
.auth-field input:focus {
  border-color: #6366f1;
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.12);
}
.auth-error {
  font-size: 13px;
  color: #dc2626;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 8px;
  padding: 8px 10px;
}
.auth-submit {
  height: 42px;
  border: none;
  border-radius: 10px;
  background: linear-gradient(135deg, #6366f1, #4f46e5);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  margin-top: 4px;
}
.auth-submit:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.auth-foot {
  margin: 16px 0 0;
  font-size: 12px;
  color: #94a3b8;
  text-align: center;
}
</style>
