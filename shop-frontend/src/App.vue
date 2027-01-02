<template>
  <div class="layout">
    <aside class="side">
      <div class="brand">
        电商自动化 AI 中台
        <small>业务中台 · 商品系统 · 自动化系统 · AI 层</small>
      </div>
      <el-menu :default-active="active" @select="(k) => (active = k)">
        <el-menu-item index="dashboard">总览看板</el-menu-item>
        <el-menu-item index="rules">规则设置</el-menu-item>
        <el-menu-item index="collab">
          人机协作
          <el-badge v-if="pending > 0" :value="pending" style="margin-left: 10px" />
        </el-menu-item>
        <el-menu-item index="reports">经营报表</el-menu-item>
        <el-menu-item index="demo">业务演示（12 期）</el-menu-item>
      </el-menu>
      <div class="foot">后端 8090 · AI 服务 8001<br />前端 5173</div>
    </aside>
    <div class="main">
      <header class="topbar">
        <div class="title">{{ titles[active] }}</div>
        <div class="right">
          <span>待人工卡片：{{ pending }}</span>
          <span>·</span>
          <span>待审批：{{ approvals }}</span>
          <el-button size="small" @click="refreshBadge">刷新</el-button>
        </div>
      </header>
      <div class="content">
        <Dashboard v-if="active === 'dashboard'" @go-collab="active = 'collab'" />
        <Rules v-else-if="active === 'rules'" />
        <Collaboration v-else-if="active === 'collab'" @resolved="refreshBadge" />
        <Reports v-else-if="active === 'reports'" />
        <Demo v-else-if="active === 'demo'" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { api } from './api'
import Dashboard from './components/Dashboard.vue'
import Rules from './components/Rules.vue'
import Collaboration from './components/Collaboration.vue'
import Reports from './components/Reports.vue'
import Demo from './components/Demo.vue'

const active = ref('dashboard')
const pending = ref(0)
const approvals = ref(0)
const titles = {
  dashboard: '总览看板 · 任务调度与留痕',
  rules: '规则设置 · 运营自己就能改',
  collab: '人机协作 · 转人工卡片 / 审批 / 组织记忆',
  reports: '经营报表 · 按款合表与指标',
  demo: '业务演示 · 从商品图到售后一环一环'
}

const refreshBadge = async () => {
  try {
    const [cards, aps] = await Promise.all([api.cards(), api.approvals()])
    pending.value = (cards.pending || []).length
    approvals.value = (aps || []).filter((a) => a.status === 'pending').length
  } catch (e) { /* ignore */ }
}

onMounted(() => {
  refreshBadge()
  setInterval(refreshBadge, 3000)
})
</script>
