<template>
  <div class="card">
    <div class="filter-bar">
      <el-select v-model="filters.status" placeholder="订单状态" clearable style="width: 150px" @change="reload">
        <el-option v-for="s in statuses" :key="s" :label="statusLabel(s)" :value="s" />
      </el-select>
      <el-input v-model="filters.keyword" placeholder="订单号 / 买家 / 店铺 / 手机" clearable style="width: 240px" @keyup.enter="reload" />
      <el-button type="primary" @click="reload">查询</el-button>
      <el-button @click="openRules">查看 25 条审单规则</el-button>
      <span class="muted" style="margin-left: auto">ERP 推单 → 25 条规则自动判 → 有货自仓发 / 缺货厂家直发 / 判不了转人工</span>
    </div>

    <el-table v-loading="loading" :data="items" size="small" @row-click="openDetail" style="cursor: pointer">
      <el-table-column prop="id" label="ID" width="75" />
      <el-table-column prop="orderNo" label="订单号" width="170" />
      <el-table-column prop="shopName" label="店铺" width="115" />
      <el-table-column prop="buyerName" label="买家" width="100" />
      <el-table-column prop="payAmount" label="实付" width="90" />
      <el-table-column prop="province" label="省份" width="90" />
      <el-table-column label="状态" width="125">
        <template #default="{ row }">
          <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="审单时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.auditAt) }}</template>
      </el-table-column>
      <el-table-column label="创建时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="80" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click.stop="openDetail(row)">详情</el-button>
        </template>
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

    <el-drawer v-model="drawer" size="60%" :title="'订单详情 · ' + (detail?.order?.orderNo || '')">
      <template v-if="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="订单号">{{ detail.order.orderNo }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag size="small" :type="statusType(detail.order.status)">{{ statusLabel(detail.order.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="店铺">{{ detail.order.shopName }}</el-descriptions-item>
          <el-descriptions-item label="买家">{{ detail.order.buyerName }}</el-descriptions-item>
          <el-descriptions-item label="收货人">{{ detail.order.receiverName }} {{ detail.order.receiverPhone }}</el-descriptions-item>
          <el-descriptions-item label="省份">{{ detail.order.province }}</el-descriptions-item>
          <el-descriptions-item label="地址" :span="2">{{ detail.order.address }}</el-descriptions-item>
          <el-descriptions-item label="买家备注" :span="2">{{ detail.order.buyerNote || '-' }}</el-descriptions-item>
          <el-descriptions-item label="订单总额">¥{{ detail.order.totalAmount }}</el-descriptions-item>
          <el-descriptions-item label="实付金额">¥{{ detail.order.payAmount }}</el-descriptions-item>
        </el-descriptions>

        <el-divider content-position="left">订单行与履约方式</el-divider>
        <el-table :data="detail.lines" size="small" border>
          <el-table-column prop="skuCode" label="商品编码" width="150" />
          <el-table-column prop="styleName" label="商品" />
          <el-table-column prop="qty" label="数量" width="70" />
          <el-table-column prop="unitPrice" label="单价" width="90" />
          <el-table-column label="履约" width="120">
            <template #default="{ row }">
              <el-tag v-if="row.fulfillType === 'SELF_SHIP'" size="small" type="success">自仓发货</el-tag>
              <el-tag v-else-if="row.fulfillType === 'FACTORY_DIRECT'" size="small" type="warning">厂家直发</el-tag>
              <span v-else class="muted">待判定</span>
            </template>
          </el-table-column>
        </el-table>

        <template v-if="detail.order.auditSummary">
          <el-divider content-position="left">审单结果</el-divider>
          <div v-if="detail.order.auditSummary.ruleResults?.length">
            <div class="muted" style="margin-bottom: 6px">共 {{ detail.order.auditSummary.ruleResults.length }} 条规则，通过 {{ detail.order.auditSummary.passed ?? '-' }} 条</div>
            <el-table :data="detail.order.auditSummary.ruleResults" size="small" border max-height="320">
              <el-table-column prop="code" label="规则" width="65" />
              <el-table-column prop="category" label="分类" width="110" />
              <el-table-column prop="name" label="名称" width="140" />
              <el-table-column label="结果" width="90">
                <template #default="{ row }">
                  <el-tag v-if="row.passed" size="small" type="success">通过</el-tag>
                  <el-tag v-else-if="row.needHuman" size="small" type="warning">转人工</el-tag>
                  <el-tag v-else size="small" type="danger">拦截</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="message" label="说明" />
            </el-table>
          </div>
          <pre class="json" style="margin-top: 8px">{{ pretty(detail.order.auditSummary) }}</pre>
        </template>
      </template>
    </el-drawer>

    <el-dialog v-model="rulesDialog" title="25 条审单规则" width="860px">
      <el-table :data="rules" size="small" border max-height="480">
        <el-table-column prop="code" label="编号" width="70" />
        <el-table-column prop="category" label="分类" width="110" />
        <el-table-column prop="name" label="规则名称" width="150" />
        <el-table-column prop="description" label="说明" />
      </el-table>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const statuses = ['WAIT_HUMAN', 'WAIT_SELF_SHIP', 'WAIT_FACTORY_SHIP', 'SPLIT_SHIP', 'REJECTED']
const statusLabels = {
  WAIT_HUMAN: '待人工审单', WAIT_SELF_SHIP: '待自仓发货', WAIT_FACTORY_SHIP: '待厂家直发', SPLIT_SHIP: '拆单发货', REJECTED: '已拒绝'
}
const statusLabel = (s) => statusLabels[s] || s
const statusType = (s) => (s === 'SPLIT_SHIP' ? 'primary' : s === 'WAIT_HUMAN' ? 'warning' : s === 'REJECTED' ? 'danger' : 'success')
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')
const pretty = (obj) => { try { return JSON.stringify(obj, null, 2) } catch (e) { return String(obj) } }

const filters = reactive({ status: '', keyword: '' })
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(15)
const loading = ref(false)
const drawer = ref(false)
const detail = ref(null)
const rulesDialog = ref(false)
const rules = ref([])

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, size: size.value }
    if (filters.status) params.status = filters.status
    if (filters.keyword) params.keyword = filters.keyword
    const data = await http.get('/api/orders', { params })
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
async function openDetail(row) {
  try {
    detail.value = await http.get(`/api/orders/${row.id}`)
    drawer.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function openRules() {
  try {
    rules.value = await http.get('/api/order-rules')
    rulesDialog.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}

onMounted(load)
</script>
