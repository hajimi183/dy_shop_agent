<script setup>
import { onBeforeUnmount, onMounted, ref } from "vue";
import { Loader2, RefreshCw, X } from "lucide-vue-next";
import { confirmBindTicket, fetchBindQrBlob, fetchBindTicket, startBind } from "../portal.js";

const props = defineProps({
  provider: { type: String, required: true },
});
const emit = defineEmits(["close", "bound"]);

const providerLabel = props.provider === "douyin" ? "抖音创作者中心" : "抖店";

const ticketId = ref("");
const status = ref("pending");
const message = ref("正在生成二维码…");
const qrUrl = ref("");
const lastQrVersion = ref(0);
const busy = ref(false);
const confirming = ref(false);
let pollTimer = null;
let stopped = false;

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer);
    pollTimer = null;
  }
}

function releaseQr() {
  if (qrUrl.value) {
    URL.revokeObjectURL(qrUrl.value);
    qrUrl.value = "";
  }
}

async function loadQr(id) {
  try {
    const blob = await fetchBindQrBlob(id);
    releaseQr();
    qrUrl.value = URL.createObjectURL(blob);
  } catch {
    // 二维码尚未生成，等待下一次轮询
  }
}

async function begin() {
  if (busy.value) return;
  busy.value = true;
  stopPolling();
  releaseQr();
  lastQrVersion.value = 0;
  status.value = "pending";
  message.value = "正在启动浏览器生成二维码…";
  try {
    const ticket = await startBind(props.provider);
    ticketId.value = ticket.ticket_id;
    status.value = ticket.status;
    message.value = ticket.message || "等待扫码";
    if (ticket.status === "success") {
      emit("bound", props.provider);
      return;
    }
    pollTimer = setInterval(poll, 1500);
  } catch (err) {
    status.value = "failed";
    message.value = err.message || String(err);
  } finally {
    busy.value = false;
  }
}

async function poll() {
  if (!ticketId.value || stopped) return;
  try {
    const ticket = await fetchBindTicket(ticketId.value);
    status.value = ticket.status;
    message.value = ticket.message || "";
    if (ticket.has_qr && ticket.qr_version !== lastQrVersion.value) {
      lastQrVersion.value = ticket.qr_version;
      await loadQr(ticketId.value);
    }
    if (ticket.status === "success") {
      stopPolling();
      emit("bound", props.provider);
    } else if (ticket.status === "failed" || ticket.status === "expired") {
      stopPolling();
    }
  } catch (err) {
    stopPolling();
    status.value = "failed";
    message.value = err.message || String(err);
  }
}

async function confirmScanned() {
  if (!ticketId.value || confirming.value) return;
  confirming.value = true;
  message.value = "正在校验登录状态…";
  try {
    await confirmBindTicket(ticketId.value);
    // 给后台任务留出重新打开页面并校验 Cookie 的时间
    await new Promise((resolve) => setTimeout(resolve, 3500));
    const latest = await fetchBindTicket(ticketId.value);
    status.value = latest.status;
    message.value = latest.message || message.value;
    if (latest.has_qr && latest.qr_version !== lastQrVersion.value) {
      lastQrVersion.value = latest.qr_version;
      await loadQr(ticketId.value);
    }
    if (latest.status === "success") {
      stopPolling();
      emit("bound", props.provider);
    }
  } catch (err) {
    message.value = err.message || String(err);
  } finally {
    confirming.value = false;
  }
}

onMounted(begin);

onBeforeUnmount(() => {
  stopped = true;
  stopPolling();
  releaseQr();
});
</script>

<template>
  <div class="modal-mask" @click.self="emit('close')">
    <div class="modal-card bind-card">
      <div class="modal-head">
        <h3>绑定{{ providerLabel }}</h3>
        <button type="button" class="icon-ghost" @click="emit('close')">
          <X :size="16" />
        </button>
      </div>
      <div class="bind-body">
        <div v-if="status === 'success'" class="bind-state success">
          <p>绑定成功，现在可以使用你自己的{{ providerLabel }}账号操作。</p>
        </div>
        <template v-else>
          <div class="qr-box">
            <img v-if="qrUrl" :src="qrUrl" alt="登录二维码" class="qr-image" />
            <div v-else class="qr-placeholder">
              <Loader2 :size="22" class="spin" />
              <span>二维码生成中…</span>
            </div>
          </div>
          <p class="bind-hint">
            请用手机{{ provider === "douyin" ? "抖音" : "抖音/抖店" }} App 扫描上方二维码并确认登录。
          </p>
          <p class="bind-msg" :class="status">{{ message }}</p>
          <button
            v-if="status === 'pending'"
            type="button"
            class="bind-confirm"
            :disabled="confirming || !ticketId"
            @click="confirmScanned"
          >
            {{ confirming ? "校验中…" : "我已扫码并确认登录" }}
          </button>
          <button
            v-if="status === 'failed' || status === 'expired'"
            type="button"
            class="bind-retry"
            :disabled="busy"
            @click="begin"
          >
            <RefreshCw :size="14" />
            重新获取二维码
          </button>
        </template>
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
}
.bind-card {
  max-width: 420px;
}
.modal-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 20px;
  border-bottom: 1px solid #e2e8f0;
}
.modal-head h3 {
  margin: 0;
  font-size: 16px;
  color: #0f172a;
}
.bind-body {
  padding: 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
.qr-box {
  width: 280px;
  height: 280px;
  border-radius: 12px;
  border: 1px solid #e2e8f0;
  background: #f8fafc;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.qr-image {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.qr-placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  color: #64748b;
  font-size: 13px;
}
.bind-hint {
  margin: 0;
  font-size: 13px;
  color: #475569;
  text-align: center;
  line-height: 1.6;
}
.bind-msg {
  margin: 0;
  font-size: 13px;
  color: #64748b;
}
.bind-msg.failed,
.bind-msg.expired {
  color: #dc2626;
}
.bind-confirm {
  width: 100%;
  height: 40px;
  border: none;
  border-radius: 10px;
  background: linear-gradient(135deg, #6366f1, #4f46e5);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.bind-confirm:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.bind-retry {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  border: 1px solid #cbd5e1;
  background: #fff;
  border-radius: 8px;
  padding: 8px 14px;
  font-size: 13px;
  font-weight: 600;
  color: #334155;
  cursor: pointer;
}
.bind-state.success p {
  color: #166534;
  font-size: 14px;
  text-align: center;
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
