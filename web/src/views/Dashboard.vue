<template>
  <div>
    <div class="stat-grid">
      <div class="stat-card" style="border-left-color: #6366f1">
        <div class="stat-label">累计任务</div>
        <div class="stat-value">{{ fmt(data.totalTasks) }}</div>
        <div class="stat-sub">今日新增 {{ fmt(data.todayTotal) }} · 成功 {{ fmt(data.todaySuccess) }} · 失败 {{ fmt(data.todayFailed) }}</div>
      </div>
      <div class="stat-card" style="border-left-color: #22c55e">
        <div class="stat-label">任务完成率</div>
        <div class="stat-value">{{ data.completionRate ?? 0 }}%</div>
        <div class="stat-sub">失败率 {{ data.failRate ?? 0 }}% · 排队 {{ data.queuedTasks ?? 0 }} · 运行中 {{ data.runningTasks ?? 0 }}</div>
      </div>
      <div class="stat-card" style="border-left-color: #ef4444">
        <div class="stat-label">待人工处理</div>
        <div class="stat-value">{{ data.pendingHumanCards?.pending ?? 0 }}</div>
        <div class="stat-sub">老板 {{ data.pendingHumanCards?.byRole?.BOSS ?? 0 }} · 运营 {{ data.pendingHumanCards?.byRole?.OPERATOR ?? 0 }} · 采购 {{ data.pendingHumanCards?.byRole?.PURCHASER ?? 0 }}</div>
      </div>
      <div class="stat-card" style="border-left-color: #f59e0b">
        <div class="stat-label">订单（今日）</div>
        <div class="stat-value">{{ fmt(data.ordersTotal) }}</div>
        <div class="stat-sub">今日 {{ data.ordersToday ?? 0 }} · 待人工 {{ data.ordersWaitHuman ?? 0 }} · 拆单 {{ data.ordersSplit ?? 0 }}</div>
      </div>
      <div class="stat-card" style="border-left-color: #0ea5e9">
        <div class="stat-label">商品图 / 主图视频</div>
        <div class="stat-value">{{ fmt(data.imageCount) }} / {{ fmt(data.videoCount) }}</div>
        <div class="stat-sub">款式 {{ fmt(data.stylesTotal) }} · 就绪 {{ data.stylesContentReady ?? 0 }} · 在售 {{ data.stylesOnSale ?? 0 }}</div>
      </div>
      <div class="stat-card" style="border-left-color: #a855f7">
        <div class="stat-label">上架单 / 在售</div>
        <div class="stat-value">{{ fmt(data.listingsTotal) }} / {{ fmt(data.listingsOnSale) }}</div>
        <div class="stat-sub">待开售 {{ data.listingsReady ?? 0 }} · 今日新建 {{ data.listingsToday ?? 0 }} · 种草 {{ fmt(data.contentsPublished) }}</div>
      </div>
      <div class="stat-card" style="border-left-color: #14b8a6">
        <div class="stat-label">库存编码 / 低库存</div>
        <div class="stat-value">{{ fmt(data.skusTotal) }} / {{ fmt(data.lowStockSkus) }}</div>
        <div class="stat-sub">采购中 {{ data.purchaseOrdered ?? 0 }} · 退货完成 {{ data.returnsCompleted ?? 0 }} · 在途 {{ data.returnsInTransit ?? 0 }}</div>
      </div>
      <div class="stat-card" style="border-left-color: #64748b">
        <div class="stat-label">共享记忆条数</div>
        <div class="stat-value">{{ data.memoryCount ?? 0 }}</div>
        <div class="stat-sub">人工拍板沉淀的知识，AI 共用</div>
      </div>
    </div>

    <div class="two-col">
      <div class="card">
        <div class="card-title">近 7 日任务趋势 <span class="sub">每秒调度 · 失败自动重试</span></div>
        <div ref="trendRef" class="chart-box"></div>
      </div>
      <div class="card">
        <div class="card-title">任务类型分布 <span class="sub">Top 12</span></div>
        <div ref="typeRef" class="chart-box"></div>
      </div>
    </div>

    <div class="two-col">
      <div class="card">
        <div class="card-title">店铺任务分布 <span class="sub">哪条线最忙一目了然</span></div>
        <div ref="shopRef" class="chart-box"></div>
      </div>
      <div class="card">
        <div class="card-title">
          最近任务
          <span>
            <el-switch v-model="autoRefresh" active-text="自动刷新" style="margin-right: 10px" />
            <el-button size="small" @click="load">刷新</el-button>
          </span>
        </div>
        <el-table :data="recent" size="small" max-height="280">
          <el-table-column prop="taskNo" label="任务号" width="110" />
          <el-table-column prop="taskType" label="类型" min-width="140" />
          <el-table-column prop="title" label="标题" min-width="150" show-overflow-tooltip />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="时间" width="150">
            <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
          </el-table-column>
        </el-table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import * as echarts from 'echarts'
import http from '../api'

const data = ref({})
const recent = ref([])
const autoRefresh = ref(true)
const trendRef = ref(null)
const typeRef = ref(null)
const shopRef = ref(null)
let charts = {}
let timer = null

const statusLabels = {
  QUEUED: '排队中', RUNNING: '执行中', SUCCESS: '成功', FAILED: '失败', WAITING_HUMAN: '转人工', CANCELLED: '已取消'
}
const statusTypeMap = { QUEUED: 'info', RUNNING: 'warning', SUCCESS: 'success', FAILED: 'danger', WAITING_HUMAN: 'primary', CANCELLED: 'info' }
const statusLabel = (s) => statusLabels[s] || s
const statusType = (s) => statusTypeMap[s] || 'info'
const fmt = (n) => (n === null || n === undefined ? '-' : Number(n).toLocaleString('zh-CN'))
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')

function initCharts() {
  if (trendRef.value) charts.trend = echarts.init(trendRef.value)
  if (typeRef.value) charts.type = echarts.init(typeRef.value)
  if (shopRef.value) charts.shop = echarts.init(shopRef.value)
}

function renderCharts() {
  const d = data.value
  if (charts.trend) {
    const trend = d.trend || []
    charts.trend.setOption({
      tooltip: { trigger: 'axis' },
      legend: { data: ['总任务', '成功', '失败'], top: 0 },
      grid: { left: 40, right: 16, top: 34, bottom: 28 },
      xAxis: { type: 'category', data: trend.map((x) => x.date.slice(5)) },
      yAxis: { type: 'value' },
      series: [
        { name: '总任务', type: 'line', smooth: true, data: trend.map((x) => x.total), areaStyle: { opacity: 0.12 }, itemStyle: { color: '#6366f1' } },
        { name: '成功', type: 'line', smooth: true, data: trend.map((x) => x.success), itemStyle: { color: '#22c55e' } },
        { name: '失败', type: 'line', smooth: true, data: trend.map((x) => x.failed), itemStyle: { color: '#ef4444' } }
      ]
    })
  }
  if (charts.type) {
    const dist = [...(d.typeDistribution || [])].sort((a, b) => b.count - a.count).slice(0, 12).reverse()
    charts.type.setOption({
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 130, right: 30, top: 10, bottom: 24 },
      xAxis: { type: 'value' },
      yAxis: { type: 'category', data: dist.map((x) => x.taskType), axisLabel: { fontSize: 11 } },
      series: [{ type: 'bar', data: dist.map((x) => x.count), itemStyle: { color: '#7c3aed', borderRadius: [0, 6, 6, 0] }, barMaxWidth: 16 }]
    })
  }
  if (charts.shop) {
    const shops = d.shopDistribution || []
    charts.shop.setOption({
      tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
      grid: { left: 40, right: 16, top: 20, bottom: 44 },
      xAxis: { type: 'category', data: shops.map((x) => x.shopName), axisLabel: { interval: 0, rotate: 20, fontSize: 11 } },
      yAxis: { type: 'value' },
      series: [{ type: 'bar', data: shops.map((x) => x.count), itemStyle: { color: '#0ea5e9', borderRadius: [6, 6, 0, 0] }, barMaxWidth: 36 }]
    })
  }
}

async function load() {
  try {
    const [ov, tasks] = await Promise.all([
      http.get('/api/dashboard/overview'),
      http.get('/api/tasks', { params: { page: 1, size: 8 } })
    ])
    data.value = ov
    recent.value = tasks.items || []
    renderCharts()
  } catch (e) {
    // 后端离线时保留旧数据
  }
}

function onResize() {
  Object.values(charts).forEach((c) => c && c.resize())
}

onMounted(async () => {
  initCharts()
  await load()
  window.addEventListener('resize', onResize)
  timer = setInterval(() => {
    if (autoRefresh.value) load()
  }, 6000)
})

onUnmounted(() => {
  clearInterval(timer)
  window.removeEventListener('resize', onResize)
  Object.values(charts).forEach((c) => c && c.dispose())
})
</script>
