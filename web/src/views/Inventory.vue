<template>
  <div class="card">
    <el-tabs v-model="tab" @tab-change="onTab">
      <el-tab-pane label="库存编码" name="skus">
        <div class="filter-bar">
          <el-input v-model="skuFilter.keyword" placeholder="编码 / 款式名称" clearable style="width: 230px" @keyup.enter="reloadSkus" />
          <el-switch v-model="skuFilter.lowStockOnly" active-text="仅看低库存" @change="reloadSkus" />
          <el-button type="primary" @click="reloadSkus">查询</el-button>
          <span class="muted" style="margin-left: auto">库存变动实时同步 + 每 2 小时全量核对；低于预警线自动生成采购建议并通知采购确认</span>
        </div>
        <el-table v-loading="skuLoading" :data="skus" size="small">
          <el-table-column prop="id" label="ID" width="80" />
          <el-table-column prop="skuCode" label="商品编码" width="150" />
          <el-table-column prop="styleName" label="款式" min-width="180" show-overflow-tooltip />
          <el-table-column prop="color" label="颜色" width="90" />
          <el-table-column prop="sizeName" label="尺码" width="75" />
          <el-table-column prop="stockLocal" label="自仓库存" width="95" />
          <el-table-column prop="warningLine" label="预警线" width="85" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag v-if="row.stockLocal < row.warningLine" size="small" type="danger">低于预警线</el-tag>
              <el-tag v-else size="small" type="success">正常</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="创建时间" width="155">
            <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
          </el-table-column>
        </el-table>
        <div class="pager">
          <el-pagination
            background
            layout="total, prev, pager, next, sizes"
            :total="skuTotal"
            :page-size="skuSize"
            :current-page="skuPage"
            :page-sizes="[15, 30, 50]"
            @current-change="(p) => { skuPage = p; loadSkus() }"
            @size-change="(s) => { skuSize = s; skuPage = 1; loadSkus() }"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane label="采购单" name="purchase">
        <div class="filter-bar">
          <el-select v-model="poFilter.status" placeholder="采购单状态" clearable style="width: 160px" @change="reloadPos">
            <el-option v-for="s in ['WAITING_CONFIRM', 'ORDERED', 'CONFIRMED', 'IGNORED']" :key="s" :label="poStatusLabel(s)" :value="s" />
          </el-select>
          <el-input v-model="poFilter.keyword" placeholder="采购单号 / 编码 / 款式 / 厂家" clearable style="width: 250px" @keyup.enter="reloadPos" />
          <el-button type="primary" @click="reloadPos">查询</el-button>
        </div>
        <el-table v-loading="poLoading" :data="pos" size="small">
          <el-table-column prop="id" label="ID" width="75" />
          <el-table-column prop="poNo" label="采购单号" width="170" />
          <el-table-column prop="skuCode" label="商品编码" width="140" />
          <el-table-column prop="styleName" label="款式" min-width="160" show-overflow-tooltip />
          <el-table-column prop="factoryName" label="厂家" width="130" />
          <el-table-column prop="qty" label="采购数量" width="85" />
          <el-table-column prop="triggerStock" label="触发库存" width="85" />
          <el-table-column label="状态" width="135">
            <template #default="{ row }">
              <el-tag size="small" :type="poStatusType(row.status)">{{ poStatusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="创建时间" width="155">
            <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
          </el-table-column>
          <el-table-column label="下单时间" width="155">
            <template #default="{ row }">{{ fmtTime(row.orderedAt) }}</template>
          </el-table-column>
        </el-table>
        <div class="pager">
          <el-pagination
            background
            layout="total, prev, pager, next"
            :total="poTotal"
            :page-size="poSize"
            :current-page="poPage"
            @current-change="(p) => { poPage = p; loadPos() }"
          />
        </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const tab = ref('skus')
const skus = ref([])
const skuTotal = ref(0)
const skuPage = ref(1)
const skuSize = ref(15)
const skuLoading = ref(false)
const skuFilter = reactive({ keyword: '', lowStockOnly: false })

const pos = ref([])
const poTotal = ref(0)
const poPage = ref(1)
const poSize = ref(15)
const poLoading = ref(false)
const poFilter = reactive({ status: '', keyword: '' })

const poStatusLabels = { WAITING_CONFIRM: '待采购确认', ORDERED: '已向厂家下单', CONFIRMED: '已确认', IGNORED: '暂不采购' }
const poStatusLabel = (s) => poStatusLabels[s] || s
const poStatusType = (s) => (s === 'ORDERED' ? 'success' : s === 'WAITING_CONFIRM' ? 'warning' : s === 'IGNORED' ? 'info' : 'primary')
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')

async function loadSkus() {
  skuLoading.value = true
  try {
    const params = { page: skuPage.value, size: skuSize.value }
    if (skuFilter.keyword) params.keyword = skuFilter.keyword
    if (skuFilter.lowStockOnly) params.lowStockOnly = true
    const data = await http.get('/api/skus', { params })
    skus.value = data.items || []
    skuTotal.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    skuLoading.value = false
  }
}
function reloadSkus() {
  skuPage.value = 1
  loadSkus()
}

async function loadPos() {
  poLoading.value = true
  try {
    const params = { page: poPage.value, size: poSize.value }
    if (poFilter.status) params.status = poFilter.status
    if (poFilter.keyword) params.keyword = poFilter.keyword
    const data = await http.get('/api/purchase-orders', { params })
    pos.value = data.items || []
    poTotal.value = data.total || 0
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    poLoading.value = false
  }
}
function reloadPos() {
  poPage.value = 1
  loadPos()
}
function onTab(name) {
  if (name === 'purchase') loadPos()
}

onMounted(loadSkus)
</script>
