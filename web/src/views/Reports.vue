<template>
  <div>
    <div class="card">
      <div class="filter-bar" style="margin-bottom: 0">
        <el-date-picker v-model="date" type="date" value-format="YYYY-MM-DD" placeholder="选择统计日期" style="width: 170px" />
        <el-button type="primary" @click="load">查询</el-button>
        <el-button type="success" :loading="triggering" @click="triggerReport">触发日报汇总（缺数据自动补）</el-button>
        <span class="muted" style="margin-left: auto">每天自动汇总各店销量与推广数据 → 缺失自动补拉 → 汇成一张对得上的经营报表</span>
      </div>
    </div>

    <div class="card">
      <div class="card-title">
        日报批次 · {{ statDate || '-' }}
        <span v-if="batch" style="display: flex; gap: 8px; align-items: center">
          <el-tag size="small">店铺 {{ batch.totalShops }}</el-tag>
          <el-tag size="small" type="warning">缺失 {{ batch.missingCount }}</el-tag>
          <el-tag size="small" type="primary">补拉 {{ batch.filledCount }}</el-tag>
          <el-tag size="small" :type="batch.checkStatus === 'PASS' ? 'success' : 'danger'">
            核对{{ batch.checkStatus === 'PASS' ? '通过' : '异常' }}：{{ batch.checkMessage }}
          </el-tag>
        </span>
      </div>

      <el-table :data="metrics" size="small" border>
        <el-table-column prop="shopId" label="店铺ID" width="80" />
        <el-table-column prop="shopName" label="店铺" width="140" />
        <el-table-column prop="salesAmount" label="销售额(¥)" width="120" />
        <el-table-column prop="orderCount" label="订单数" width="90" />
        <el-table-column prop="refundAmount" label="退款(¥)" width="110" />
        <el-table-column prop="promotionCost" label="推广费(¥)" width="110" />
        <el-table-column label="数据来源" width="120">
          <template #default="{ row }">
            <el-tag size="small" :type="row.dataSource === 'FILLED' ? 'warning' : 'success'">
              {{ row.dataSource === 'FILLED' ? '缺失自动补拉' : '正常同步' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="汇总时间" min-width="155">
          <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!metrics.length" description="该日期暂无日报数据，可点击「触发日报汇总」" :image-size="60" />
    </div>

    <div class="card">
      <div class="card-title">历史批次</div>
      <el-table :data="batches" size="small">
        <el-table-column prop="id" label="ID" width="70" />
        <el-table-column prop="statDate" label="统计日期" width="120" />
        <el-table-column prop="totalShops" label="店铺数" width="85" />
        <el-table-column prop="missingCount" label="缺失数" width="85" />
        <el-table-column prop="filledCount" label="补拉数" width="85" />
        <el-table-column label="核对结果" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="row.checkStatus === 'PASS' ? 'success' : 'danger'">{{ row.checkStatus }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="checkMessage" label="核对说明" min-width="220" show-overflow-tooltip />
        <el-table-column label="生成时间" width="155">
          <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="85">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="pick(row.statDate)">查看</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const date = ref('')
const statDate = ref('')
const batch = ref(null)
const metrics = ref([])
const batches = ref([])
const triggering = ref(false)
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')

async function load() {
  try {
    const params = {}
    if (date.value) params.date = date.value
    const data = await http.get('/api/reports/daily', { params })
    statDate.value = data.statDate
    batch.value = data.batch
    metrics.value = data.metrics || []
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function loadBatches() {
  try {
    batches.value = await http.get('/api/reports/batches')
  } catch (e) { /* ignore */ }
}
function pick(d) {
  date.value = d
  load()
}
async function triggerReport() {
  triggering.value = true
  try {
    const body = {}
    if (date.value) body.date = date.value
    const res = await http.post('/api/demo/actions/daily-report', body)
    ElMessage.success('日报汇总任务已派发（统计日期 ' + res.date + '），稍后自动出结果')
    setTimeout(async () => {
      date.value = res.date
      await load()
      await loadBatches()
    }, 2500)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    triggering.value = false
  }
}

onMounted(async () => {
  await load()
  await loadBatches()
})
</script>
