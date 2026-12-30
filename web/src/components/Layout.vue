<template>
  <div class="layout">
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-logo">A</div>
        <div>
          <div class="brand-title">电商自动化中台</div>
          <div class="brand-sub">Agent Middle Platform</div>
        </div>
      </div>
      <el-menu
        :default-active="route.path"
        router
        class="menu"
        background-color="transparent"
        text-color="#cbd5e1"
        active-text-color="#ffffff"
      >
        <el-menu-item v-for="item in menus" :key="item.path" :index="item.path">
          <span>{{ item.label }}</span>
          <span v-if="item.path === '/human' && pending > 0" class="badge">{{ pending }}</span>
        </el-menu-item>
      </el-menu>
      <div class="sidebar-foot">业务中台 Java :18080<br />AI 层 Python :8010<br />Web 控制台 :5188</div>
    </aside>
    <main class="main">
      <header class="topbar">
        <div class="page-title">{{ route.meta.title || '总览看板' }}</div>
        <div class="topbar-right">
          <el-tag v-if="pending > 0" type="danger" effect="dark" round style="cursor: pointer" @click="router.push('/human')">
            待人工处理 {{ pending }}
          </el-tag>
          <span class="dot" :class="{ ok: backendOk }"></span>
          <span class="muted">{{ backendOk ? '后端在线' : '后端离线' }}</span>
        </div>
      </header>
      <div class="page-body">
        <router-view />
      </div>
    </main>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import http from '../api'

const route = useRoute()
const router = useRouter()
const pending = ref(0)
const backendOk = ref(true)

const menus = [
  { path: '/', label: '总览看板' },
  { path: '/tasks', label: '任务中心' },
  { path: '/human', label: '转人工' },
  { path: '/styles', label: '款式与定价' },
  { path: '/images', label: '搭配与出图' },
  { path: '/listings', label: '上架单与合价' },
  { path: '/contents', label: '种草与搜推素材' },
  { path: '/orders', label: '订单审单' },
  { path: '/inventory', label: '库存与采购' },
  { path: '/returns', label: '退货管理' },
  { path: '/reports', label: '经营报表' },
  { path: '/ai', label: 'AI 中控' },
  { path: '/mock', label: '演示控制台' }
]

let timer = null
async function loadPending() {
  try {
    const data = await http.get('/api/human-tasks/pending-counts')
    pending.value = data.pending || 0
    backendOk.value = true
  } catch (e) {
    backendOk.value = false
  }
}

onMounted(() => {
  loadPending()
  timer = setInterval(loadPending, 4000)
})
onUnmounted(() => clearInterval(timer))
</script>
