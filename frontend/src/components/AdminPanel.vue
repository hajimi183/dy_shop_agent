<script setup>
import { onMounted, ref } from "vue";
import { X } from "lucide-vue-next";
import {
  adminCreateInvite,
  adminCreateUser,
  adminListInvites,
  adminListUsers,
} from "../portal.js";

const emit = defineEmits(["close"]);

const users = ref([]);
const invites = ref([]);
const loading = ref(false);
const error = ref("");

const newUsername = ref("");
const newPassword = ref("");
const creatingUser = ref(false);
const creatingInvite = ref(false);
const latestInvite = ref("");

async function loadAll() {
  loading.value = true;
  error.value = "";
  try {
    const [userRes, inviteRes] = await Promise.all([
      adminListUsers(),
      adminListInvites(),
    ]);
    users.value = userRes.users || [];
    invites.value = inviteRes.invites || [];
  } catch (err) {
    error.value = err.message || String(err);
  } finally {
    loading.value = false;
  }
}

async function createUser() {
  error.value = "";
  if (!newUsername.value.trim() || !newPassword.value) {
    error.value = "请输入新用户的用户名和初始密码";
    return;
  }
  creatingUser.value = true;
  try {
    await adminCreateUser(newUsername.value.trim(), newPassword.value);
    newUsername.value = "";
    newPassword.value = "";
    await loadAll();
  } catch (err) {
    error.value = err.message || String(err);
  } finally {
    creatingUser.value = false;
  }
}

async function createInvite() {
  error.value = "";
  creatingInvite.value = true;
  try {
    const result = await adminCreateInvite(168);
    latestInvite.value = result.code;
    await loadAll();
  } catch (err) {
    error.value = err.message || String(err);
  } finally {
    creatingInvite.value = false;
  }
}

function formatTime(value) {
  if (!value) return "-";
  try {
    return new Date(value).toLocaleString("zh-CN", { hour12: false });
  } catch {
    return value;
  }
}

onMounted(loadAll);
</script>

<template>
  <div class="modal-mask" @click.self="emit('close')">
    <div class="modal-card admin-card">
      <div class="modal-head">
        <h3>用户与邀请码管理</h3>
        <button type="button" class="icon-ghost" @click="emit('close')">
          <X :size="16" />
        </button>
      </div>
      <div class="modal-body">
        <div v-if="error" class="admin-error">{{ error }}</div>

        <section class="admin-section">
          <h4>新建账号</h4>
          <div class="admin-row">
            <input
              v-model="newUsername"
              placeholder="用户名（至少 3 位）"
              :disabled="creatingUser"
            />
            <input
              v-model="newPassword"
              type="password"
              placeholder="初始密码（至少 6 位）"
              :disabled="creatingUser"
            />
            <button
              type="button"
              class="admin-btn primary"
              :disabled="creatingUser"
              @click="createUser"
            >
              {{ creatingUser ? "创建中…" : "创建用户" }}
            </button>
          </div>
        </section>

        <section class="admin-section">
          <div class="admin-section-head">
            <h4>邀请码</h4>
            <button
              type="button"
              class="admin-btn"
              :disabled="creatingInvite"
              @click="createInvite"
            >
              {{ creatingInvite ? "生成中…" : "生成邀请码（7 天有效）" }}
            </button>
          </div>
          <div v-if="latestInvite" class="admin-highlight">
            新邀请码：<strong>{{ latestInvite }}</strong>
          </div>
          <div class="admin-table-wrap">
            <table class="admin-table">
              <thead>
                <tr>
                  <th>邀请码</th>
                  <th>状态</th>
                  <th>使用人</th>
                  <th>创建时间</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in invites" :key="item.code">
                  <td class="mono">{{ item.code }}</td>
                  <td>
                    <span
                      class="status-tag"
                      :class="item.used_by_username ? 'used' : 'free'"
                    >
                      {{ item.used_by_username ? "已使用" : "未使用" }}
                    </span>
                  </td>
                  <td>{{ item.used_by_username || "-" }}</td>
                  <td>{{ formatTime(item.created_at) }}</td>
                </tr>
                <tr v-if="!invites.length">
                  <td colspan="4" class="empty-cell">暂无邀请码</td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>

        <section class="admin-section">
          <h4>用户列表</h4>
          <div class="admin-table-wrap">
            <table class="admin-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>用户名</th>
                  <th>角色</th>
                  <th>最近登录</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in users" :key="item.id">
                  <td>{{ item.id }}</td>
                  <td>{{ item.username }}</td>
                  <td>{{ item.role === "admin" ? "管理员" : "普通用户" }}</td>
                  <td>{{ formatTime(item.last_login_at) }}</td>
                </tr>
                <tr v-if="!users.length">
                  <td colspan="4" class="empty-cell">
                    {{ loading ? "加载中…" : "暂无用户" }}
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.modal-mask {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.45);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 1000;
  padding: 24px;
}
.modal-card {
  background: #fff;
  border-radius: 16px;
  width: 100%;
  box-shadow: 0 24px 60px rgba(15, 23, 42, 0.25);
  display: flex;
  flex-direction: column;
  max-height: 86vh;
}
.admin-card {
  max-width: 720px;
}
.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 18px 22px;
  border-bottom: 1px solid #e2e8f0;
}
.modal-head h3 {
  margin: 0;
  font-size: 16px;
  color: #0f172a;
}
.modal-body {
  padding: 18px 22px 22px;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.admin-section h4 {
  margin: 0 0 10px;
  font-size: 14px;
  color: #1e293b;
}
.admin-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.admin-section-head h4 {
  margin: 0;
}
.admin-row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.admin-row input {
  flex: 1;
  min-width: 140px;
  height: 36px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 0 10px;
  font-size: 13px;
}
.admin-btn {
  height: 36px;
  padding: 0 14px;
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #fff;
  color: #334155;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.admin-btn.primary {
  background: #4f46e5;
  border-color: #4f46e5;
  color: #fff;
}
.admin-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.admin-error {
  color: #dc2626;
  background: #fef2f2;
  border: 1px solid #fecaca;
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 13px;
}
.admin-highlight {
  background: #eef2ff;
  border: 1px solid #c7d2fe;
  color: #3730a3;
  border-radius: 8px;
  padding: 8px 10px;
  margin-bottom: 10px;
  font-size: 13px;
}
.admin-table-wrap {
  max-height: 220px;
  overflow-y: auto;
  border: 1px solid #e2e8f0;
  border-radius: 10px;
}
.admin-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}
.admin-table th,
.admin-table td {
  text-align: left;
  padding: 8px 10px;
  border-bottom: 1px solid #f1f5f9;
  color: #334155;
}
.admin-table th {
  background: #f8fafc;
  color: #64748b;
  font-weight: 600;
  position: sticky;
  top: 0;
}
.admin-table tr:last-child td {
  border-bottom: none;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-weight: 600;
}
.status-tag {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
}
.status-tag.free {
  background: #dcfce7;
  color: #166534;
}
.status-tag.used {
  background: #f1f5f9;
  color: #64748b;
}
.empty-cell {
  text-align: center;
  color: #94a3b8;
  padding: 14px !important;
}
.icon-ghost {
  border: none;
  background: transparent;
  cursor: pointer;
  color: #64748b;
  padding: 4px;
  border-radius: 6px;
}
</style>
