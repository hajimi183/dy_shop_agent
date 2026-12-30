<template>
  <div class="card">
    <div class="filter-bar">
      <el-select v-model="filters.status" placeholder="上架单状态" clearable style="width: 160px" @change="reload">
        <el-option v-for="s in statuses" :key="s" :label="statusLabel(s)" :value="s" />
      </el-select>
      <el-input v-model="filters.keyword" placeholder="上架单号 / 标题 / 款式" clearable style="width: 230px" @keyup.enter="reload" />
      <el-button type="primary" @click="reload">查询</el-button>
      <el-button type="success" @click="openCreate">新建上架单</el-button>
      <span class="muted" style="margin-left: auto">建单 → 填图/标题/属性/价格 → 先入店铺仓库 → 合价校验（低于底线转人工）→ 开售</span>
    </div>

    <el-table v-loading="loading" :data="items" size="small" @row-click="openDetail" style="cursor: pointer">
      <el-table-column prop="id" label="ID" width="75" />
      <el-table-column prop="listingNo" label="上架单号" width="145" />
      <el-table-column prop="shopName" label="店铺" width="115" />
      <el-table-column prop="styleName" label="款式" min-width="150" show-overflow-tooltip />
      <el-table-column prop="title" label="平台标题" min-width="220" show-overflow-tooltip />
      <el-table-column prop="price" label="售价" width="85" />
      <el-table-column label="状态" width="105">
        <template #default="{ row }">
          <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="createdBy" label="创建人" width="105" />
      <el-table-column label="创建时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="130" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click.stop="openDetail(row)">详情</el-button>
          <el-button v-if="row.status === 'READY_ON_SALE'" link type="success" size="small" @click.stop="onSale(row)">开售</el-button>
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

    <!-- 详情 -->
    <el-drawer v-model="drawer" size="54%" :title="'上架单详情 · ' + (detail?.listingNo || '')">
      <template v-if="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="上架单号">{{ detail.listingNo }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag size="small" :type="statusType(detail.status)">{{ statusLabel(detail.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="店铺">{{ detail.shopName }}（ID {{ detail.shopId }}）</el-descriptions-item>
          <el-descriptions-item label="款式">{{ detail.styleName }}（ID {{ detail.styleId }}）</el-descriptions-item>
          <el-descriptions-item label="平台标题" :span="2">{{ detail.title }}</el-descriptions-item>
          <el-descriptions-item label="售价">¥{{ detail.price }}</el-descriptions-item>
          <el-descriptions-item label="创建人">{{ detail.createdBy }}</el-descriptions-item>
          <el-descriptions-item label="仓库外部ID">{{ detail.externalItemId || '-' }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ fmtTime(detail.createdAt) }}</el-descriptions-item>
          <el-descriptions-item label="入库时间">{{ fmtTime(detail.warehouseAt) }}</el-descriptions-item>
          <el-descriptions-item label="开售时间">{{ fmtTime(detail.onSaleAt) }}</el-descriptions-item>
        </el-descriptions>

        <div v-if="detail.images?.length" style="margin-top: 12px; display: flex; gap: 8px; flex-wrap: wrap">
          <el-image v-for="(img, i) in detail.images" :key="i" :src="img" :preview-src-list="detail.images" style="width: 86px; height: 86px; border-radius: 8px" fit="cover" />
        </div>

        <el-divider content-position="left">平台属性（已做属性映射翻译）</el-divider>
        <pre class="json">{{ pretty(detail.attributes) }}</pre>

        <template v-if="detail.priceCheck">
          <el-divider content-position="left">合价校验</el-divider>
          <pre class="json">{{ pretty(detail.priceCheck) }}</pre>
        </template>

        <div v-if="detail.status === 'READY_ON_SALE'" style="margin-top: 14px">
          <el-button type="success" @click="onSale(detail)">立即开售</el-button>
        </div>
      </template>
    </el-drawer>

    <!-- 新建 -->
    <el-dialog v-model="createDialog" title="新建上架单" width="520px">
      <el-form label-width="100px">
        <el-form-item label="店铺">
          <el-select v-model="form.shopId" placeholder="选择店铺" style="width: 100%">
            <el-option v-for="s in shops" :key="s.id" :label="s.name + '（' + s.platform + (s.aiWhitelisted ? ' · AI白名单' : '') + '）'" :value="s.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="款式">
          <el-select v-model="form.styleId" placeholder="选择图文就绪的款式" filterable style="width: 100%">
            <el-option v-for="st in readyStyles" :key="st.id" :label="st.name + '（' + st.styleNo + ' · ¥' + st.salePrice + '）'" :value="st.id" />
          </el-select>
          <div v-if="readyStyles.length === 0" class="muted">暂无 CONTENT_READY 款式，可先到演示控制台触发「厂家上新」，等待出图与标题生成完成。</div>
        </el-form-item>
        <el-form-item label="售价（可选）">
          <el-input v-model="form.price" placeholder="留空按款式售价；低于底线会被合价拦截" />
        </el-form-item>
        <el-form-item label="创建人">
          <el-select v-model="form.createdBy" style="width: 100%">
            <el-option label="运营人工（HUMAN）" value="HUMAN" />
            <el-option label="AI 员工（AI_EMPLOYEE）" value="AI_EMPLOYEE" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="createDialog = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitCreate">创建并派发任务</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const statuses = ['PENDING_FILL', 'FILLED', 'IN_WAREHOUSE', 'READY_ON_SALE', 'ON_SALE', 'RETURNED']
const statusLabels = {
  PENDING_FILL: '待填充', FILLED: '已填充', IN_WAREHOUSE: '店铺仓库', READY_ON_SALE: '可开售', ON_SALE: '在售', RETURNED: '已退回'
}
const statusLabel = (s) => statusLabels[s] || s
const statusType = (s) => (s === 'ON_SALE' ? 'success' : s === 'READY_ON_SALE' ? 'primary' : s === 'RETURNED' ? 'danger' : s === 'IN_WAREHOUSE' ? 'warning' : 'info')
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
const shops = ref([])
const readyStyles = ref([])
const createDialog = ref(false)
const creating = ref(false)
const form = reactive({ shopId: null, styleId: null, price: '', createdBy: 'HUMAN' })

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, size: size.value }
    if (filters.status) params.status = filters.status
    if (filters.keyword) params.keyword = filters.keyword
    const data = await http.get('/api/listings', { params })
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
    detail.value = await http.get(`/api/listings/${row.id}`)
    drawer.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function onSale(row) {
  try {
    await http.post(`/api/listings/${row.id}/on-sale`, { operator: '运营人工' })
    ElMessage.success('开售任务已派发')
    drawer.value = false
    setTimeout(load, 1500)
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function openCreate() {
  form.shopId = shops.value[0]?.id || null
  form.styleId = null
  form.price = ''
  form.createdBy = 'HUMAN'
  try {
    const data = await http.get('/api/styles', { params: { status: 'CONTENT_READY', page: 1, size: 100 } })
    readyStyles.value = data.items || []
  } catch (e) {
    readyStyles.value = []
  }
  createDialog.value = true
}
async function submitCreate() {
  if (!form.shopId || !form.styleId) {
    ElMessage.warning('请选择店铺和款式')
    return
  }
  creating.value = true
  try {
    const body = { shopId: form.shopId, styleId: form.styleId, createdBy: form.createdBy }
    if (form.price !== '' && form.price !== null) body.price = form.price
    const listing = await http.post('/api/listings', body)
    ElMessage.success('上架单已创建：' + listing.listingNo)
    createDialog.value = false
    reload()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    creating.value = false
  }
}

onMounted(async () => {
  await load()
  try {
    shops.value = (await http.get('/api/shops')).filter((s) => s.enabled)
  } catch (e) { /* ignore */ }
})
</script>
