<template>
  <div class="card">
    <div class="filter-bar">
      <el-select v-model="filters.status" placeholder="退货状态" clearable style="width: 160px" @change="reload">
        <el-option v-for="s in statuses" :key="s" :label="statusLabel(s)" :value="s" />
      </el-select>
      <el-input v-model="filters.keyword" placeholder="退货单号 / 订单号 / 款式 / 运单号" clearable style="width: 270px" @keyup.enter="reload" />
      <el-button type="primary" @click="reload">查询</el-button>
      <span class="muted" style="margin-left: auto">每周一批：系统筛候选 → 运营勾选确认 → 自动申请取运单号 → 跟进物流 → 签收自动完成</span>
    </div>

    <el-table v-loading="loading" :data="items" size="small">
      <el-table-column prop="id" label="ID" width="75" />
      <el-table-column prop="returnNo" label="退货单号" width="150" />
      <el-table-column prop="batchNo" label="批次" width="115" />
      <el-table-column prop="orderNo" label="订单号" width="160" />
      <el-table-column prop="skuCode" label="商品编码" width="130" />
      <el-table-column prop="styleName" label="款式" min-width="140" show-overflow-tooltip />
      <el-table-column prop="qty" label="数量" width="65" />
      <el-table-column prop="reason" label="原因" width="120" show-overflow-tooltip />
      <el-table-column label="状态" width="110">
        <template #default="{ row }">
          <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="waybillNo" label="取件运单号" width="150" />
      <el-table-column prop="trackingStatus" label="物流状态" width="100" />
      <el-table-column label="创建时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
      </el-table-column>
      <el-table-column label="完成时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.completedAt) }}</template>
      </el-table-column>
    </el-table>

    <div class="pager">
      <el-pagination
        background
        layout="total, prev, pager, next, sizes"
        :total="total"
        :page-size="size"
        :current-page="page"
        :page-sizes="[15, 30, 50]"
        @current-change="(p) => { page = p; load() }"
        @size-change="(s) => { size = s; page = 1; load() }"
      />
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const statuses = ['CANDIDATE', 'CONFIRMED', 'CANCELLED', 'IN_TRANSIT', 'COMPLETED']
const statusLabels = {
  CANDIDATE: '候选待确认', CONFIRMED: '已确认', CANCELLED: '已取消', IN_TRANSIT: '物流在途', COMPLETED: '已完成'
}
const statusLabel = (s) => statusLabels[s] || s
const statusType = (s) => (s === 'COMPLETED' ? 'success' : s === 'CANDIDATE' ? 'warning' : s === 'CANCELLED' ? 'info' : 'primary')
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')

const filters = reactive({ status: '', keyword: '' })
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(15)
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, size: size.value }
    if (filters.status) params.status = filters.status
    if (filters.keyword) params.keyword = filters.keyword
    const data = await http.get('/api/returns', { params })
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}
function reload() {
  page.value = 1
  load()
}

onMounted(load)
</script>
