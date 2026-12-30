<template>
  <div>
    <el-alert type="info" :closable="false" style="margin-bottom: 16px">
      <template #title>演示控制台：四类事件来源（时间 / 外部 / 人 / 上一步完成）在这里手动触发；外部系统全部本地 Mock，不会调用真实 ERP、电商平台或模型。</template>
    </el-alert>

    <div class="two-col">
      <div class="card">
        <div class="card-title">流程 1 · 厂家上新（人 / 时间触发）</div>
        <p class="muted" style="line-height: 1.8; margin-top: 0">
          触发一次重点厂家扫描：Mock ERP 返回新款 → 新款池自动补成本 → 按品类定价规则算售价。
          若遇到未配置规则的新品类（ACC / SHOES / HAT），会生成「老板定价」转人工卡片，拍板后写入共享记忆并自动算出新款。
        </p>
        <el-button type="primary" :loading="loadingKey === 'scan'" @click="factoryScan">触发厂家上新扫描</el-button>
        <el-button @click="go('/tasks')">去任务中心看任务链</el-button>
      </div>

      <div class="card">
        <div class="card-title">流程 2 / 3 / 4 · 出图 → 标题属性 → 上架开售（自动流转）</div>
        <p class="muted" style="line-height: 1.8; margin-top: 0">
          新款定价完成（READY）后自动搭配 → 异步出图（主力模型失败自动切备选）→ AI 审图 → 裁多平台尺寸 → 生成各平台标题与属性（CONTENT_READY）。
          之后可在「上架单与合价」创建上架单（人工或 AI 员工），系统自动填充、推店铺仓库、合价校验、开售。
        </p>
        <el-button @click="go('/listings')">去创建上架单</el-button>
        <el-button @click="go('/human')">去转人工处理卡片</el-button>
      </div>

      <div class="card">
        <div class="card-title">流程 5 · 订单审单（外部 ERP 推送）</div>
        <div class="filter-bar">
          <el-select v-model="orderForm.scenario" placeholder="自动轮换 7 种场景" clearable style="width: 250px">
            <el-option v-for="(name, idx) in scenarios" :key="idx" :label="idx + ' · ' + name" :value="idx" />
          </el-select>
          <el-input-number v-model="orderForm.count" :min="1" :max="10" />
          <el-button type="primary" :loading="loadingKey === 'orders'" @click="pushOrders">推送 ERP 订单</el-button>
        </div>
        <div class="muted" style="line-height: 1.7">
          7 种场景：正常自仓发货 / 缺货转厂家直发 / 编码未绑定转人工选候选编码 / 拆单发货 / 备注敏感词转人工 / 港澳台转人工 / 成交价不一致转人工。
        </div>
      </div>

      <div class="card">
        <div class="card-title">流程 6 · 库存与采购（外部变动 / 时间核对）</div>
        <div class="filter-bar">
          <el-input v-model="stockForm.skuCode" placeholder="商品编码" style="width: 160px" />
          <el-input-number v-model="stockForm.newStock" :min="0" :max="500" />
          <el-button type="primary" :loading="loadingKey === 'stock'" @click="inventoryChange">推送库存变动</el-button>
        </div>
        <div class="filter-bar">
          <el-button :loading="loadingKey === 'missed'" @click="inventoryMissed">模拟一次漏同步（不推事件）</el-button>
          <el-button :loading="loadingKey === 'fullcheck'" @click="inventoryFullCheck">触发全量核对（每 2 小时自动跑）</el-button>
        </div>
        <div class="muted" style="line-height: 1.7">
          库存低于预警线 → 自动生成采购建议并推给采购确认 → 确认后向厂家生成采购单；全量核对会对比 Mock ERP 权威库存与本地库，修正漏掉的差异。
        </div>
      </div>

      <div class="card">
        <div class="card-title">流程 7 · 每周退货批次（时间 / 人触发）</div>
        <p class="muted" style="line-height: 1.8; margin-top: 0">
          触发后系统筛出退货候选，生成「勾选确认」卡片给运营；确认后自动申请取运单号、跟进物流，签收后自动完成。
        </p>
        <el-button type="primary" :loading="loadingKey === 'returns'" @click="returnBatch">触发每周退货批次</el-button>
        <el-button @click="go('/returns')">去退货管理</el-button>
      </div>

      <div class="card">
        <div class="card-title">贯穿全程 · 每日经营报表（时间触发）</div>
        <div class="filter-bar">
          <el-date-picker v-model="reportDate" type="date" value-format="YYYY-MM-DD" placeholder="统计日期" style="width: 160px" />
          <el-button type="primary" :loading="loadingKey === 'report'" @click="dailyReport">触发日报汇总</el-button>
          <el-button @click="go('/reports')">去报表页</el-button>
        </div>
        <div class="muted">某店数据缺失时，Mock ERP 会返回缺失；系统自动补拉备用数据源并标注「缺失自动补拉」，最后核对报表一致性。</div>
      </div>
    </div>

    <div class="two-col">
      <div class="card">
        <div class="card-title">故障注入（演示重试、备选模型、AI 审图、巡检通知）</div>
        <el-form label-width="170px" size="small">
          <el-form-item label="主力出图模型失败">
            <el-switch v-model="faults.primaryFail" @change="(v) => setFault('MODEL_PRIMARY_FAIL', v)" />
          </el-form-item>
          <el-form-item label="AI 审图驳回">
            <el-switch v-model="faults.reviewReject" @change="(v) => setFault('AI_REVIEW_REJECT', v)" />
          </el-form-item>
          <el-form-item label="备选模型也失败（重试后 FAILED）">
            <el-switch v-model="faults.backupFail" @change="(v) => setFault('MODEL_BACKUP_FAIL', v)" />
          </el-form-item>
          <el-form-item label="指定店铺图片空间满">
            <el-select v-model="faultShopId" placeholder="选择店铺（不选=全部店铺）" clearable style="width: 200px; margin-right: 8px">
              <el-option v-for="s in shops" :key="s.id" :label="s.name" :value="s.id" />
            </el-select>
            <el-button size="small" :loading="loadingKey === 'fault'" @click="setStorageFull(true)">开启</el-button>
            <el-button size="small" @click="setStorageFull(false)">关闭</el-button>
          </el-form-item>
        </el-form>
        <div class="muted" style="line-height: 1.8">
          当前故障标记：
          <span class="mono">{{ Object.keys(faultStatus).length ? pretty(faultStatus) : '无' }}</span>
        </div>
        <div style="margin-top: 12px">
          <el-button size="small" @click="resetFaults">清除全部故障</el-button>
        </div>
      </div>

      <div class="card">
        <div class="card-title">最近一次操作结果</div>
        <pre class="json" style="min-height: 160px">{{ lastResult ? pretty(lastResult) : '暂无操作，点击左侧按钮开始体验' }}</pre>
      </div>
    </div>

    <div class="card">
      <div class="card-title">重置演示数据 <span class="sub">清空并重新初始化全部演示数据（约 15 秒）</span></div>
      <el-button type="danger" plain :loading="loadingKey === 'reset'" @click="resetData">重置演示数据</el-button>
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import http from '../api'

const router = useRouter()
const loadingKey = ref('')
const lastResult = ref(null)
const scenarios = ref([])
const shops = ref([])
const faultStatus = ref({})
const faultShopId = ref(null)

const orderForm = reactive({ scenario: '', count: 3 })
const stockForm = reactive({ skuCode: 'SKU-A2-01', newStock: 2 })
const reportDate = ref(yesterday())
const faults = reactive({ primaryFail: false, reviewReject: false, backupFail: false })

function yesterday() {
  const d = new Date(Date.now() - 86400000)
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${d.getFullYear()}-${m}-${day}`
}
const pretty = (obj) => { try { return JSON.stringify(obj, null, 2) } catch (e) { return String(obj) } }
const go = (path) => router.push(path)

async function loadStatus() {
  try {
    const data = await http.get('/api/demo/status')
    scenarios.value = data.scenarios || []
    shops.value = data.shops || []
    faultStatus.value = data.faults || {}
    faults.primaryFail = faultStatus.value['fault.modelPrimaryFail'] === 'true'
    faults.reviewReject = faultStatus.value['fault.aiReviewReject'] === 'true'
    faults.backupFail = faultStatus.value['fault.modelBackupFail'] === 'true'
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function call(key, title, method, url, body) {
  loadingKey.value = key
  try {
    const data = await http[method](url, body)
    lastResult.value = { title, time: new Date().toLocaleTimeString(), data }
    ElMessage.success(title + ' 已触发')
    await loadStatus()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingKey.value = ''
  }
}

const factoryScan = () => call('scan', '厂家上新扫描', 'post', '/api/demo/actions/factory-scan')
function pushOrders() {
  const body = { count: orderForm.count }
  if (orderForm.scenario !== '' && orderForm.scenario !== null && orderForm.scenario !== undefined) body.scenario = orderForm.scenario
  return call('orders', '推送 ERP 订单', 'post', '/api/demo/actions/erp-push-orders', body)
}
const inventoryChange = () => call('stock', '推送库存变动', 'post', '/api/demo/actions/inventory-change', { ...stockForm })
const inventoryMissed = () => call('missed', '模拟漏同步库存', 'post', '/api/demo/actions/inventory-missed-change')
const inventoryFullCheck = () => call('fullcheck', '触发库存全量核对', 'post', '/api/demo/actions/inventory-full-check')
const returnBatch = () => call('returns', '触发每周退货批次', 'post', '/api/demo/actions/return-batch')
function dailyReport() {
  const body = {}
  if (reportDate.value) body.date = reportDate.value
  return call('report', '触发日报汇总', 'post', '/api/demo/actions/daily-report', body)
}

async function setFault(faultType, enabled) {
  try {
    await http.post('/api/demo/faults', { faultType, enabled })
    ElMessage.success(`${faultType} 已${enabled ? '开启' : '关闭'}`)
    await loadStatus()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function setStorageFull(enabled) {
  loadingKey.value = 'fault'
  try {
    await http.post('/api/demo/faults', { faultType: 'SHOP_STORAGE_FULL', shopId: faultShopId.value || undefined, enabled })
    ElMessage.success('店铺图片空间满故障已' + (enabled ? '开启' : '关闭'))
    await loadStatus()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingKey.value = ''
  }
}
async function resetFaults() {
  try {
    await http.post('/api/demo/reset-faults')
    ElMessage.success('已清除全部故障')
    await loadStatus()
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function resetData() {
  try {
    await ElMessageBox.confirm('将清空并重新初始化全部演示数据，确定继续？', '重置演示数据', { type: 'warning' })
  } catch (e) {
    return
  }
  loadingKey.value = 'reset'
  try {
    const data = await http.post('/api/demo/reset-data')
    lastResult.value = { title: '重置演示数据', time: new Date().toLocaleTimeString(), data }
    ElMessage.success('演示数据已重置')
    await loadStatus()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loadingKey.value = ''
  }
}

onMounted(loadStatus)
</script>
