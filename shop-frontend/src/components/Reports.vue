<template>
  <div>
    <div class="card">
      <div class="toolbar">
        <h3 style="margin: 0">经营数据报表</h3>
        <el-select v-model="date" placeholder="日期" size="small" style="width: 150px" @change="load">
          <el-option v-for="d in data.dates" :key="d" :label="d" :value="d" />
        </el-select>
        <span class="muted">每天各店数据自动采集 → 按款号合表 → 净销售/退货率/推广占比/毛利自动算好</span>
        <div class="spacer" />
        <el-button size="small" type="primary" :loading="loading" @click="collect">采集并汇总今天</el-button>
        <el-button size="small" @click="load">刷新</el-button>
      </div>

      <el-table :data="data.rows" size="small" style="width: 100%" show-summary :summary-method="summary">
        <el-table-column prop="product_code" label="款号" width="100" />
        <el-table-column prop="product_name" label="商品" width="150" />
        <el-table-column prop="sales_qty" label="销量" width="70" />
        <el-table-column prop="sales_amount" label="销售额" width="100" />
        <el-table-column prop="refund_amount" label="退款" width="90" />
        <el-table-column prop="net_sales" label="净销售" width="100" />
        <el-table-column label="退货率" width="90">
          <template #default="{ row }">{{ (row.return_rate * 100).toFixed(1) }}%</template>
        </el-table-column>
        <el-table-column label="推广占比" width="90">
          <template #default="{ row }">{{ (row.ad_ratio * 100).toFixed(1) }}%</template>
        </el-table-column>
        <el-table-column prop="ad_spend" label="推广花费" width="95" />
        <el-table-column prop="gross_profit" label="毛利" width="100">
          <template #default="{ row }">
            <span :style="{ color: row.gross_profit >= 0 ? '#059669' : '#dc2626' }">{{ row.gross_profit }}</span>
          </template>
        </el-table-column>
        <el-table-column label="在卖店铺">
          <template #default="{ row }">{{ (row.shops || []).join('、') }}</template>
        </el-table-column>
      </el-table>
      <div v-if="!data.rows.length" class="muted" style="padding: 14px">暂无报表，点右上角「采集并汇总今天」。</div>
    </div>

    <div class="demo-grid">
      <div class="card">
        <h3>按店铺 / 运营汇总</h3>
        <el-table :data="data.by_shop" size="small" style="width: 100%">
          <el-table-column prop="shop" label="店铺" width="120" />
          <el-table-column prop="operator" label="运营" width="70" />
          <el-table-column prop="sales_qty" label="销量" width="70" />
          <el-table-column prop="sales_amount" label="销售额" width="100" />
          <el-table-column label="退货率" width="80">
            <template #default="{ row }">{{ (row.return_rate * 100).toFixed(1) }}%</template>
          </el-table-column>
          <el-table-column prop="ad_spend" label="推广" width="80" />
          <el-table-column prop="gross_profit" label="毛利" />
        </el-table>
      </div>
      <div class="card">
        <h3>按运营汇总</h3>
        <el-table :data="data.by_operator" size="small" style="width: 100%">
          <el-table-column prop="operator" label="运营" width="90" />
          <el-table-column prop="sales_qty" label="销量" width="80" />
          <el-table-column prop="sales_amount" label="销售额" width="110" />
          <el-table-column prop="return_qty" label="退货" width="80" />
          <el-table-column prop="ad_spend" label="推广花费" />
        </el-table>
        <div class="muted" style="margin-top: 10px">每天的数都留着一份；改了标题、换了图，翻回去前后一比就知道有没有用。</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const data = ref({ date: '', dates: [], rows: [], by_shop: [], by_operator: [] })
const date = ref('')
const loading = ref(false)

const load = async () => {
  data.value = await api.reports(date.value)
  if (!date.value) date.value = data.value.date
}
const collect = async () => {
  loading.value = true
  try {
    await api.triggerReport({})
    ElMessage.success('经营数据采集任务已入队，稍后自动出现在报表中')
    setTimeout(load, 1800)
  } finally {
    loading.value = false
  }
}
const summary = ({ columns, data: rows }) => {
  return columns.map((col, idx) => {
    if (idx === 0) return '合计'
    const keys = { sales_qty: 'sales_qty', sales_amount: 'sales_amount', refund_amount: 'refund_amount', net_sales: 'net_sales', ad_spend: 'ad_spend', gross_profit: 'gross_profit' }
    const k = keys[col.property]
    if (!k) return ''
    const sum = rows.reduce((acc, r) => acc + Number(r[k] || 0), 0)
    return Math.round(sum * 100) / 100
  })
}

onMounted(load)
</script>
