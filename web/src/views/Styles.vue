<template>
  <div class="card">
    <div class="filter-bar">
      <el-select v-model="filters.status" placeholder="款式状态" clearable style="width: 170px" @change="reload">
        <el-option v-for="s in statuses" :key="s" :label="statusLabel(s)" :value="s" />
      </el-select>
      <el-input v-model="filters.keyword" placeholder="款号 / 名称 / 品类" clearable style="width: 230px" @keyup.enter="reload" />
      <el-button type="primary" @click="reload">查询</el-button>
      <el-button @click="ruleDialog = true; loadRules()">品类定价规则</el-button>
      <span class="muted" style="margin-left: auto">新款自动补成本 → 按品类规则算售价 → 配料/出图 → 标题属性 → 就绪可上架</span>
    </div>

    <el-table v-loading="loading" :data="items" size="small" @row-click="openDetail" style="cursor: pointer">
      <el-table-column prop="id" label="ID" width="75" />
      <el-table-column prop="styleNo" label="款号" width="130" />
      <el-table-column prop="name" label="款式名称" min-width="180" show-overflow-tooltip />
      <el-table-column prop="categoryName" label="品类" width="90" />
      <el-table-column prop="color" label="颜色" width="80" />
      <el-table-column prop="styleTag" label="风格标签" width="100" />
      <el-table-column prop="season" label="季节" width="80" />
      <el-table-column label="成本价" width="90">
        <template #default="{ row }">{{ row.costPrice ?? '-' }}</template>
      </el-table-column>
      <el-table-column label="售价" width="90">
        <template #default="{ row }">{{ row.salePrice ?? '-' }}</template>
      </el-table-column>
      <el-table-column label="状态" width="115">
        <template #default="{ row }">
          <el-tag size="small" :type="styleTagType(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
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

    <!-- 款式详情 -->
    <el-drawer v-model="drawer" size="62%" :title="'款式详情 · ' + (detail?.style?.name || '')">
      <template v-if="detail">
        <el-descriptions :column="3" border size="small">
          <el-descriptions-item label="款号">{{ detail.style.styleNo }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag size="small" :type="styleTagType(detail.style.status)">{{ statusLabel(detail.style.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="来源">{{ detail.style.sourceType }}</el-descriptions-item>
          <el-descriptions-item label="品类">{{ detail.style.categoryName }}（{{ detail.style.category }}）</el-descriptions-item>
          <el-descriptions-item label="颜色">{{ detail.style.color }}</el-descriptions-item>
          <el-descriptions-item label="风格/季节">{{ detail.style.styleTag }} / {{ detail.style.season }}</el-descriptions-item>
          <el-descriptions-item label="成本价">¥{{ detail.style.costPrice ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="售价">¥{{ detail.style.salePrice ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ fmtTime(detail.style.createdAt) }}</el-descriptions-item>
        </el-descriptions>

        <div v-if="detail.style.status === 'CONTENT_READY'" style="margin-top: 12px">
          <el-button type="primary" @click="openCreateListing">为该款创建上架单</el-button>
          <span class="muted" style="margin-left: 10px">创建后系统自动填充图文标题 → 推店铺仓库 → 合价校验 → 可开售</span>
        </div>

        <el-divider content-position="left">SKU 编码（{{ detail.skus?.length || 0 }}）</el-divider>
        <el-table :data="detail.skus" size="small" border max-height="200">
          <el-table-column prop="skuCode" label="编码" width="130" />
          <el-table-column prop="color" label="颜色" width="80" />
          <el-table-column prop="sizeName" label="尺码" width="70" />
          <el-table-column prop="stockLocal" label="自仓库存" width="90" />
          <el-table-column prop="warningLine" label="预警线" width="80" />
          <el-table-column label="库存状态">
            <template #default="{ row }">
              <el-tag v-if="row.stockLocal < row.warningLine" size="small" type="danger">低库存</el-tag>
              <el-tag v-else size="small" type="success">正常</el-tag>
            </template>
          </el-table-column>
        </el-table>

        <el-divider content-position="left">AI 搭配（{{ detail.outfits?.length || 0 }}）</el-divider>
        <div v-if="detail.outfits?.length" style="display: flex; gap: 12px; flex-wrap: wrap">
          <div v-for="o in detail.outfits" :key="o.id" style="border: 1px solid #e5e7eb; border-radius: 10px; padding: 10px; width: 270px">
            <div style="display: flex; gap: 10px; align-items: center">
              <el-image :src="o.modelImageUrl" style="width: 64px; height: 64px; border-radius: 8px" fit="cover" />
              <div>
                <div style="font-weight: 700">{{ o.outfitNo }}</div>
                <div class="muted">匹配分 {{ o.matchScore }}</div>
                <div class="muted">{{ o.matchDetail }}</div>
              </div>
            </div>
          </div>
        </div>
        <el-empty v-else description="暂无搭配记录" :image-size="50" />

        <el-divider content-position="left">出图任务（{{ detail.imageTasks?.length || 0 }}）</el-divider>
        <div v-if="detail.imageTasks?.length" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 10px">
          <div v-for="it in detail.imageTasks" :key="it.id" style="border: 1px solid #e5e7eb; border-radius: 10px; padding: 8px">
            <el-image v-if="it.imageUrl" :src="it.imageUrl" :preview-src-list="[it.imageUrl]" style="width: 100%; height: 140px; border-radius: 6px" fit="cover" />
            <div class="muted" style="margin-top: 4px">{{ it.shotType }} · {{ it.mediaType }}</div>
            <div style="font-size: 12px">{{ it.modelUsed || it.modelPrimary }} <el-tag size="small" :type="imgStatusType(it.status)">{{ imgStatusLabel(it.status) }}</el-tag></div>
          </div>
        </div>
        <el-empty v-else description="暂无出图任务" :image-size="50" />

        <el-divider content-position="left">各平台标题与属性（{{ detail.contents?.length || 0 }}）</el-divider>
        <el-table v-if="detail.contents?.length" :data="detail.contents" size="small" border>
          <el-table-column prop="platform" label="平台" width="90" />
          <el-table-column prop="title" label="标题" min-width="220" />
          <el-table-column label="属性">
            <template #default="{ row }"><span class="mono">{{ pretty(row.attributes) }}</span></template>
          </el-table-column>
        </el-table>
        <el-empty v-else description="暂无标题属性" :image-size="50" />

        <el-divider content-position="left">上架单（{{ detail.listings?.length || 0 }}）</el-divider>
        <el-table v-if="detail.listings?.length" :data="detail.listings" size="small" border>
          <el-table-column prop="listingNo" label="上架单号" width="140" />
          <el-table-column prop="shopName" label="店铺" width="120" />
          <el-table-column prop="price" label="售价" width="80" />
          <el-table-column label="状态" width="110">
            <template #default="{ row }"><el-tag size="small">{{ listingStatusLabel(row.status) }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="createdBy" label="创建人" width="100" />
        </el-table>
        <el-empty v-else description="暂无上架单" :image-size="50" />
      </template>
    </el-drawer>

    <!-- 创建上架单 -->
    <el-dialog v-model="listingDialog" title="创建上架单" width="460px">
      <el-form label-width="90px">
        <el-form-item label="店铺">
          <el-select v-model="listingForm.shopId" placeholder="选择店铺" style="width: 100%">
            <el-option v-for="s in shops" :key="s.id" :label="s.name + '（' + s.platform + '）'" :value="s.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="款式">
          <div>{{ detail?.style?.name }}（{{ detail?.style?.styleNo }}）</div>
        </el-form-item>
        <el-form-item label="售价">
          <el-input v-model="listingForm.price" placeholder="留空按款式售价" />
        </el-form-item>
        <el-form-item label="创建人">
          <el-select v-model="listingForm.createdBy" style="width: 100%">
            <el-option label="人工（HUMAN）" value="HUMAN" />
            <el-option label="AI 员工（AI_EMPLOYEE）" value="AI_EMPLOYEE" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="listingDialog = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submitListing">提交</el-button>
      </template>
    </el-dialog>

    <!-- 定价规则 -->
    <el-dialog v-model="ruleDialog" title="品类定价规则（售价 = 成本 × 加价率 + 固定加价，不低于底线价）" width="760px">
      <el-table :data="rules" size="small" border>
        <el-table-column prop="category" label="品类编码" width="100" />
        <el-table-column prop="categoryName" label="品类" width="90" />
        <el-table-column prop="markupRate" label="加价率" width="80" />
        <el-table-column prop="fixedAdd" label="固定加价" width="90" />
        <el-table-column prop="minPrice" label="底线价" width="80" />
        <el-table-column prop="createdBy" label="来源" width="90" />
        <el-table-column prop="note" label="备注" />
      </el-table>
      <div class="muted" style="margin-top: 8px">未配置规则的品类（如 ACC / SHOES / HAT）在新款算价时会生成老板卡片，由人拍板后写入共享记忆，同品类后续自动套用。</div>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const statuses = ['NEW', 'COST_FILLED', 'READY', 'CONTENT_READY', 'ON_SALE']
const statusLabels = {
  NEW: '新发现', COST_FILLED: '已补成本', READY: '就绪', CONTENT_READY: '图文就绪', ON_SALE: '在售'
}
const styleTagTypeMap = {
  NEW: 'info', COST_FILLED: 'warning', READY: 'primary', CONTENT_READY: 'success', ON_SALE: 'success'
}
const imgStatusLabels = { QUEUED: '排队', GENERATING: '生成中', GENERATED: '已出图', SUCCESS: '已完成', FAILED: '失败' }
const listingStatusLabels = {
  PENDING_FILL: '待填充', FILLED: '已填充', IN_WAREHOUSE: '店铺仓库', READY_ON_SALE: '可开售', ON_SALE: '在售', RETURNED: '已退回'
}
const statusLabel = (s) => statusLabels[s] || s
const styleTagType = (s) => styleTagTypeMap[s] || 'info'
const imgStatusLabel = (s) => imgStatusLabels[s] || s
const imgStatusType = (s) => (s === 'SUCCESS' ? 'success' : s === 'FAILED' ? 'danger' : 'warning')
const listingStatusLabel = (s) => listingStatusLabels[s] || s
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
const listingDialog = ref(false)
const creating = ref(false)
const listingForm = reactive({ shopId: null, price: '', createdBy: 'HUMAN' })
const ruleDialog = ref(false)
const rules = ref([])

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, size: size.value }
    if (filters.status) params.status = filters.status
    if (filters.keyword) params.keyword = filters.keyword
    const data = await http.get('/api/styles', { params })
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
    detail.value = await http.get(`/api/styles/${row.id}`)
    drawer.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}
function openCreateListing() {
  listingForm.shopId = shops.value[0]?.id || null
  listingForm.price = detail.value?.style?.salePrice ?? ''
  listingForm.createdBy = 'HUMAN'
  listingDialog.value = true
}
async function submitListing() {
  if (!listingForm.shopId) {
    ElMessage.warning('请选择店铺')
    return
  }
  creating.value = true
  try {
    const body = { shopId: listingForm.shopId, styleId: detail.value.style.id, createdBy: listingForm.createdBy }
    if (listingForm.price !== '' && listingForm.price !== null) body.price = listingForm.price
    const listing = await http.post('/api/listings', body)
    ElMessage.success('上架单已创建：' + listing.listingNo + '，后续任务自动流转')
    listingDialog.value = false
    load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    creating.value = false
  }
}
async function loadRules() {
  try {
    rules.value = await http.get('/api/pricing-rules')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

onMounted(async () => {
  await load()
  try {
    shops.value = (await http.get('/api/shops')).filter((s) => s.enabled)
  } catch (e) { /* ignore */ }
})
</script>
