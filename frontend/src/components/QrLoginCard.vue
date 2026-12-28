<script setup>
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  ExternalLink,
  Maximize2,
  QrCode,
  X,
  ZoomIn,
} from "lucide-vue-next";

const props = defineProps({
  url: {
    type: String,
    required: true,
  },
});

defineEmits(["close"]);

const previewOpen = ref(false);
const imageFailed = ref(false);

watch(
  () => props.url,
  () => {
    imageFailed.value = false;
    previewOpen.value = false;
  },
);

function openPreview() {
  if (!imageFailed.value) previewOpen.value = true;
}

function onKeydown(event) {
  if (event.key === "Escape" && previewOpen.value) {
    previewOpen.value = false;
  }
}

onMounted(() => window.addEventListener("keydown", onKeydown));
onBeforeUnmount(() => window.removeEventListener("keydown", onKeydown));
</script>

<template>
  <section class="qr-login-card" aria-label="抖店登录二维码">
    <div class="qr-card-main">
      <button
        type="button"
        class="qr-thumb"
        title="点击放大二维码"
        :disabled="imageFailed"
        @click="openPreview"
      >
        <img
          v-if="!imageFailed"
          :src="url"
          alt="抖店登录二维码"
          referrerpolicy="no-referrer"
          @error="imageFailed = true"
        />
        <span v-else class="qr-load-error">
          二维码加载失败，请点击「打开原图」或重新获取
        </span>
        <span v-if="!imageFailed" class="qr-zoom-hint">
          <ZoomIn :size="13" />
          点击放大
        </span>
      </button>

      <div class="qr-card-info">
        <div class="qr-card-title">
          <QrCode :size="17" />
          请使用手机抖音扫码登录抖店
        </div>
        <p class="qr-card-desc">
          打开抖音 App 扫一扫，在手机上确认登录；登录成功后回到这里重试刚才的操作。
        </p>
        <p class="qr-card-tip">
          二维码有效期约 10 分钟，过期或失效时请让 Agent 重新获取。
        </p>
        <div class="qr-card-actions">
          <button
            type="button"
            class="qr-btn primary"
            :disabled="imageFailed"
            @click="openPreview"
          >
            <Maximize2 :size="14" />
            放大查看
          </button>
          <a
            class="qr-btn"
            :href="url"
            target="_blank"
            rel="noopener noreferrer"
          >
            <ExternalLink :size="14" />
            打开原图
          </a>
          <button type="button" class="qr-btn ghost" @click="$emit('close')">
            <X :size="14" />
            隐藏
          </button>
        </div>
      </div>
    </div>

    <Teleport to="body">
      <div
        v-if="previewOpen"
        class="qr-modal"
        role="dialog"
        aria-modal="true"
        aria-label="登录二维码大图"
        @click.self="previewOpen = false"
      >
        <div class="qr-modal-card">
          <button
            type="button"
            class="qr-modal-close"
            title="关闭"
            @click="previewOpen = false"
          >
            <X :size="16" />
          </button>
          <img
            class="qr-modal-img"
            :src="url"
            alt="抖店登录二维码大图"
            referrerpolicy="no-referrer"
          />
          <div class="qr-modal-caption">用手机抖音 App 扫码登录</div>
          <div class="qr-modal-actions">
            <a
              class="qr-btn primary"
              :href="url"
              target="_blank"
              rel="noopener noreferrer"
            >
              <ExternalLink :size="14" />
              打开原图
            </a>
            <button
              type="button"
              class="qr-btn"
              @click="previewOpen = false"
            >
              关闭
            </button>
          </div>
        </div>
      </div>
    </Teleport>
  </section>
</template>
