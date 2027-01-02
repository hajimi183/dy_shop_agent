<template>
  <div>
    <div class="card" style="display: flex; align-items: center; gap: 12px">
      <div>
        <b>从商品图到售后，一期讲一环，全部可点</b>
        <div class="muted">点击各期按钮会发出对应事件，业务中台统一变成任务自己流转；需要人拍板的地方自动出现在「人机协作」。</div>
      </div>
      <div class="spacer" />
      <el-button size="small" @click="loadAll">刷新数据</el-button>
    </div>

    <div class="demo-grid">
      <!-- 第 2 期：货源 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 2 期</span><span class="name">货源采集 → 清洗 → 映射 → 录入 ERP → 自动建档打标搭配出图</span></div>
        <div class="desc">每天 7 点自动看重点厂家新款；规则定不了的交给 AI，AI 拿不准的转人工；人定过一次就变成新规；字段映射校验不过转人工并锁定；ERP 建资料后自动接商品建档、搭配、出图。</div>
        <div class="actions">
          <el-button type="primary" size="small" @click="run(api.triggerSource, '厂家上新事件已发出：采集→清洗→映射→ERP→建档→搭配→出图全链路自动流转')">模拟厂家上新（全链路）</el-button>
        </div>
      </div>

      <!-- 第 1 期：商品图 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 1 期</span><span class="name">AI 换装出图 · 换模特换场景 · 审图不合格自己重出</span></div>
        <div class="desc">衣服建档（正面/背面/细节图各带要求）→ AI 打标签 → 运营校对 → 提示词按用途选模型（香蕉/Seedream/GPT Image）→ AI 审图不合格自己挑出来重出。</div>
        <div class="actions">
          <el-select v-model="ep1ProductId" size="small" placeholder="选商品" style="width: 200px">
            <el-option v-for="p in products" :key="p.id" :label="`${p.code} ${p.name}`" :value="p.id" />
          </el-select>
          <el-button size="small" @click="loadProduct">查看建档/标签/搭配/出图</el-button>
        </div>
        <div v-if="productDetail">
          <div class="muted">标签：{{ JSON.stringify(productDetail.product.tags) }}；细节要求：{{ productDetail.product.prompt_notes || '无' }}</div>
          <el-table :data="productDetail.generations.slice(0, 8)" size="small" max-height="200" style="margin-top: 6px">
            <el-table-column prop="image_kind" label="用途" width="70" />
            <el-table-column prop="model_name" label="模型" width="76" />
            <el-table-column prop="attempt" label="第几次" width="70" />
            <el-table-column label="审图" width="76">
              <template #default="{ row }">
                <el-tag :type="row.status === 'accepted' ? 'success' : 'danger'" size="small">{{ row.status === 'accepted' ? '通过' : '淘汰' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="reject_reason" label="淘汰原因" show-overflow-tooltip />
          </el-table>
        </div>
      </div>

      <!-- 第 3 期：标签与搭配 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 3 期</span><span class="name">打标签 · 挑搭配 · 数据先剔除 · 运营终审</span></div>
        <div class="desc">词表定维度（衣服看面料/版型/衣长/领型，模特照看姿势/场景/身材）→ AI 看图打标 → 运营校对 → 按本季风格挑搭配，卖不动/退货率高的先拿掉 → 运营终审。</div>
        <div class="actions">
          <el-select v-model="ep1ProductId" size="small" placeholder="选商品" style="width: 200px">
            <el-option v-for="p in products" :key="p.id" :label="`${p.code} ${p.name}`" :value="p.id" />
          </el-select>
          <el-button size="small" type="primary" @click="run(() => api.triggerOutfit(ep1ProductId), '搭配任务已入队：AI 按标签挑，随后转运营终审')">重新挑搭配</el-button>
        </div>
        <div class="muted">搭配终审卡片在「人机协作」处理；通过后自动出图（AI 审图不合格自己重出）。</div>
      </div>

      <!-- 第 4 期：标题 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 4 期</span><span class="name">标题与卖点 · 搜索词库 · 组词规则可调</span></div>
        <div class="desc">每周一自动采搜索词（人气/转化/竞争度）；标题从词库里挑，主干词打头，小词补足；同一个词只出现一次、同店不撞车，每条附带「为什么这么组」。权重和屏蔽词在规则页改。</div>
        <div class="actions">
          <el-button size="small" @click="run(api.triggerTerms, '每周搜索词采集任务已入队')">采集搜索词</el-button>
          <el-select v-model="titleProductId" size="small" placeholder="选商品" style="width: 190px">
            <el-option v-for="p in products" :key="p.id" :label="`${p.code} ${p.name}`" :value="p.id" />
          </el-select>
          <el-button size="small" type="primary" @click="run(() => api.triggerTitle(titleProductId), '标题生成任务已入队')">生成标题</el-button>
        </div>
        <el-table :data="titles.slice(0, 4)" size="small" max-height="220">
          <el-table-column type="expand">
            <template #default="{ row }">
              <div v-for="(e, i) in row.explain" :key="i" class="timeline-note">· [{{ e.part }}] {{ e.term }}：{{ e.reason }}</div>
            </template>
          </el-table-column>
          <el-table-column prop="product_code" label="款号" width="82" />
          <el-table-column prop="title" label="标题" show-overflow-tooltip />
        </el-table>
      </div>

      <!-- 第 5 期：报表 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 5 期</span><span class="name">经营数据 · 自动采集合表出指标</span></div>
        <div class="desc">每天定时去各店后台采销量/退货/转化/推广花费，按款号合表，算净销售、退货率、推广占比、毛利；每天留一份，改标题换图前后一比就知道有没有用。</div>
        <div class="actions">
          <el-button type="primary" size="small" @click="run(() => api.triggerReport({}), '经营数据采集与合表任务已入队')">采集今天各店数据</el-button>
          <span class="muted">结果看「经营报表」页面</span>
        </div>
      </div>

      <!-- 第 6 期：上架 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 6 期</span><span class="name">上架单 → 建商品放仓库 → 人点开售（合价不过开不了）</span></div>
        <div class="desc">备上架单（图+标题+颜色尺码+价格）→ 照着平台对照表建商品，先放仓库不开卖 → 运营看图和标题，可改；售价低于底线（成本×倍率）开售不了。</div>
        <div class="actions">
          <el-select v-model="listing.product_ids" multiple collapse-tags size="small" placeholder="选商品" style="width: 230px">
            <el-option v-for="p in products" :key="p.id" :label="`${p.code} ${p.name}`" :value="p.id" />
          </el-select>
          <el-select v-model="listing.shops" multiple collapse-tags size="small" style="width: 230px">
            <el-option label="抖店旗舰店" value="抖店旗舰店" />
            <el-option label="淘宝专卖店" value="淘宝专卖店" />
            <el-option label="拼多多店" value="拼多多店" />
          </el-select>
          <el-input v-model="listing.price" size="small" placeholder="售价(可选)" style="width: 110px" />
          <el-button size="small" type="primary" @click="triggerListing">生成上架单并建商品</el-button>
        </div>
        <el-table :data="sheets.slice(0, 4)" size="small" max-height="220">
          <el-table-column prop="sheet_no" label="上架单" width="130" />
          <el-table-column prop="product_code" label="款号" width="80" />
          <el-table-column prop="price" label="售价" width="64" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="row.status === 'on_sale' ? 'success' : (row.status === 'ready_to_sale' ? 'warning' : 'info')">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="平台商品">
            <template #default="{ row }">
              <span v-for="l in row.listings" :key="l.id" class="mono" style="margin-right: 8px">{{ l.shop }} {{ l.platform_item_code }} {{ l.status === 'on_sale' ? '已开售' : '仓库中' }}</span>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <!-- 第 7 期：审单 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 7 期</span><span class="name">订单审核 · 仓库发 / 厂家直发 / 拆单 / 缺货先挂起</span></div>
        <div class="desc">退款、留言、改地址一单不碰直接转人工；查库存，能等就先挂着，到点复检仍无货才拆给厂家；每动一单前先看有没有人动过（以人为准）。</div>
        <div class="actions">
          <el-button type="primary" size="small" @click="run(() => api.triggerOrder({}), '订单推送事件已发出，按规则自动审单')">推送所有待审订单</el-button>
        </div>
        <el-table :data="orders" size="small" max-height="260">
          <el-table-column prop="order_no" label="订单" width="86" />
          <el-table-column label="状态 / 决策" width="150">
            <template #default="{ row }">{{ orderStatus(row.status) }} · {{ row.decision || '-' }}</template>
          </el-table-column>
          <el-table-column label="说明" show-overflow-tooltip>
            <template #default="{ row }">{{ row.detail?.note || row.detail?.reason || row.buyer_note || '' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="90">
            <template #default="{ row }">
              <el-button v-if="row.status === 'new'" size="small" text type="warning" @click="touch(row)">人动过</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <!-- 第 8 期：补货 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 8 期</span><span class="name">补货预警 · 一道算术 · 按供应商分批下采购单</span></div>
        <div class="desc">日均销量 × 备货天数 − 现有库存 − 在途 = 该补的数；断货标缺货、快断标备货；运营勾选后按供应商一厂一张单，对不上的系统不猜交给人。</div>
        <div class="actions">
          <el-button type="primary" size="small" @click="run(api.triggerPurchase, '补货扫描任务已入队，算出补货单后转运营勾选')">扫描库存算补货单</el-button>
        </div>
        <el-table :data="suggestions.slice(0, 5)" size="small" max-height="200">
          <el-table-column prop="sku" label="SKU" width="130" />
          <el-table-column prop="status_tag" label="标记" width="60" />
          <el-table-column prop="qty" label="应补" width="56" />
          <el-table-column prop="status" label="状态" width="90" />
          <el-table-column prop="reason" label="算法" show-overflow-tooltip />
        </el-table>
        <div class="muted" v-if="purchaseOrders.length">采购单：{{ purchaseOrders.slice(0, 3).map(p => `${p.po_no}(${p.supplier_name || '未绑定'}) ${p.items.length}个SKU`).join('；') }}</div>
      </div>

      <!-- 第 9 期：退货 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 9 期</span><span class="name">每周挑退货 · 对上原采购单 · 自动申请/回填单号/盯退款</span></div>
        <div class="desc">残次全退、过季没卖动、零散尾货；规则在设置页，运营勾一下提交；系统对上当初那张采购单，自动提申请、拿退货地址、填快递单号、盯退款并通知到人；供应商不同意交回给人。</div>
        <div class="actions">
          <el-button type="primary" size="small" @click="run(api.triggerReturn, '退货扫描任务已入队，挑出的货转运营勾选确认')">每周扫仓库挑应退</el-button>
        </div>
        <el-table :data="returns.items.slice(0, 5)" size="small" max-height="220">
          <el-table-column prop="sku" label="SKU" width="125" />
          <el-table-column prop="qty" label="数量" width="56" />
          <el-table-column prop="po_no" label="原采购单" width="130" />
          <el-table-column prop="status" label="状态" width="110" />
          <el-table-column prop="reason" label="原因" show-overflow-tooltip />
        </el-table>
      </div>

      <!-- 第 10 期：找货 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 10 期</span><span class="name">按图找货 · 飞书远程使唤电脑上的找货 Agent · 与你自己的厂家库比对排序</span></div>
        <div class="desc">云上系统把图发飞书，本地小程序反向轮询认领、用飞书身份发给 ACKIWORK，回传核对任务编号；结果与厂家库比对，用过/合作过的排最前，排序规则可在设置页改。</div>
        <div class="actions">
          <el-input v-model="finder.image_url" size="small" placeholder="商品图 URL" style="width: 240px" />
          <el-button type="primary" size="small" @click="run(() => api.triggerFinder({ image_url: finder.image_url }), '找货任务已入队')">发起找货</el-button>
        </div>
        <div v-if="latestFinder">
          <div class="muted">模式 {{ latestFinder.mode }} · 任务编号 {{ latestFinder.task_no }} · 共 {{ latestFinder.response?.raw?.length || 0 }} 家 · 隐藏 {{ latestFinder.response?.hidden?.length || 0 }} 家</div>
          <el-table :data="(latestFinder.response?.ranked || []).slice(0, 6)" size="small" max-height="240">
            <el-table-column prop="supplier_name" label="厂家" width="120" />
            <el-table-column prop="platform_code" label="商品编号" width="90" />
            <el-table-column label="标签" width="110">
              <template #default="{ row }">
                <el-tag v-if="row.used" size="small" type="success">用过</el-tag>
                <el-tag v-if="row.factory_tag === '源头工厂'" size="small" type="warning" style="margin-left: 4px">源头厂</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="近3月销/退" width="92">
              <template #default="{ row }">{{ row.sales_3m }}/{{ row.returns_3m }}</template>
            </el-table-column>
            <el-table-column label="操作" width="86">
              <template #default="{ row }">
                <el-button v-if="!row.used" size="small" text type="primary" @click="collect(row)">收进厂家库</el-button>
              </template>
            </el-table-column>
          </el-table>
        </div>
      </div>

      <!-- 第 11 期：主图视频 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 11 期</span><span class="name">主图视频 · 提示词模板 · 积分用完自动换一家 · 按动作选模型</span></div>
        <div class="desc">商品图出完，运营勾图点一下；模板先锁住衣服和人再加不许扭曲清单；站着给便宜模型、拧身给好模型；即梦积分用完自动切下一家；升一段拼起来配乐 10 秒，挂到商品主图视频。</div>
        <div class="actions">
          <el-select v-model="video.product_id" size="small" placeholder="选商品" style="width: 190px">
            <el-option v-for="p in products" :key="p.id" :label="`${p.code} ${p.name}`" :value="p.id" />
          </el-select>
          <el-select v-model="video.action" size="small" style="width: 140px">
            <el-option label="站着转身" value="站着转身" />
            <el-option label="瑜伽拧身" value="瑜伽拧身" />
          </el-select>
          <el-button size="small" type="primary" @click="run(() => api.triggerVideo(video), '主图视频生成任务已入队')">生成主图视频</el-button>
        </div>
        <el-table :data="videos.slice(0, 5)" size="small" max-height="200">
          <el-table-column prop="product_code" label="款号" width="82" />
          <el-table-column prop="action" label="动作" width="86" />
          <el-table-column prop="model" label="模型档" width="70" />
          <el-table-column prop="provider" label="供应商" width="76" />
          <el-table-column label="状态" width="86">
            <template #default="{ row }">
              <el-tag :type="row.status === 'attached' ? 'success' : (row.status === 'failed' ? 'danger' : 'info')" size="small">{{ row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="url" label="成片" show-overflow-tooltip />
        </el-table>
      </div>

      <!-- 第 12 期：AI 员工 / 研发 / 巡检 -->
      <div class="demo-card">
        <div class="head"><span class="ep">第 12 期</span><span class="name">AI 员工三班 · 研发 AI 流水线 · 巡检 AI</span></div>
        <div class="desc">AI 员工每班全新开工，先看上一班交接日志和共用记忆，再按数定任务，工具走白名单、花钱有熔断线，卡点不硬闯记下来通知人；研发流水线：受理→主 AI 方案→执行 AI 写代码测试→全量测试→人审批上线；巡检：同类错一天两次以上，外部原因通知运营，程序原因自己开修复单。</div>
        <div class="actions">
          <el-button size="small" type="primary" @click="run(api.triggerShift, 'AI 员工开班任务已入队（Python AI 服务执行）')">AI 员工开班</el-button>
          <el-button size="small" @click="run(fakeAndInspect, '已模拟失败任务并触发巡检 AI')">模拟失败 + 巡检 AI</el-button>
        </div>
        <div class="actions">
          <el-input v-model="dev.title" size="small" placeholder="提一个需求/修复题目" style="width: 230px" />
          <el-input v-model="dev.description" size="small" placeholder="说明" style="width: 180px" />
          <el-button size="small" @click="run(createTicket, '研发任务单已创建，进入 AI 流水线')">提交研发需求</el-button>
        </div>
        <div class="muted">最近班次：</div>
        <el-table :data="shifts.slice(0, 3)" size="small" max-height="150">
          <el-table-column prop="shift_no" label="班次" width="56" />
          <el-table-column prop="status" label="状态" width="76" />
          <el-table-column prop="handoff_log" label="交接日志" show-overflow-tooltip />
        </el-table>
        <div class="muted">研发任务单：</div>
        <el-table :data="tickets.slice(0, 4)" size="small" max-height="170">
          <el-table-column prop="ticket_no" label="单号" width="130" />
          <el-table-column prop="source" label="来源" width="72" />
          <el-table-column prop="title" label="标题" show-overflow-tooltip />
          <el-table-column prop="status" label="状态" width="120" />
        </el-table>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api } from '../api'

const products = ref([])
const titles = ref([])
const sheets = ref([])
const orders = ref([])
const suggestions = ref([])
const purchaseOrders = ref([])
const returns = ref({ items: [], batches: [] })
const finderJobs = ref([])
const videos = ref([])
const tickets = ref([])
const shifts = ref([])
const productDetail = ref(null)

const ep1ProductId = ref(null)
const titleProductId = ref(null)
const listing = reactive({ product_ids: [], shops: ['抖店旗舰店', '淘宝专卖店'], price: '' })
const video = reactive({ product_id: null, action: '站着转身' })
const finder = reactive({ image_url: 'https://mock-cdn.local/user/wool-cardigan.jpg' })
const dev = reactive({ title: '优化审单拆单规则提示', description: '拆单超过上限时给出更清楚的提示并补充回归测试' })

const latestFinder = computed(() => finderJobs.value[0] || null)

const orderStatus = (s) => ({
  new: '待审', waiting: '缺货挂起', shipped: '仓库已发', supplier_shipped: '厂家直发',
  split_shipped: '拆单已发', manual: '转人工', cancelled: '已取消'
}[s] || s)

const loadAll = async () => {
  try {
    const [p, t, s, o, sug, po, ret, fj, v, tk, sh] = await Promise.all([
      api.products(), api.titles(), api.sheets(), api.orders(), api.purchaseSuggestions(),
      api.purchaseOrders(), api.returns(), api.finderJobs(), api.videos(), api.devTickets(), api.shifts()
    ])
    products.value = p
    titles.value = t
    sheets.value = s
    orders.value = o
    suggestions.value = sug
    purchaseOrders.value = po
    returns.value = ret
    finderJobs.value = fj
    videos.value = v
    tickets.value = tk
    shifts.value = sh
    if (!ep1ProductId.value && p.length) ep1ProductId.value = p[0].id
    if (!titleProductId.value && p.length) titleProductId.value = p[0].id
    if (!video.product_id && p.length) video.product_id = p[0].id
  } catch (e) { /* ignore */ }
}

const run = async (fn, okMsg) => {
  await fn()
  ElMessage.success(okMsg)
  setTimeout(loadAll, 1200)
  setTimeout(loadAll, 3000)
}

const triggerListing = () => {
  if (!listing.product_ids.length) return ElMessage.warning('先选商品')
  const body = { product_ids: listing.product_ids, shops: listing.shops }
  if (listing.price !== '' && listing.price !== null) body.price = Number(listing.price)
  return run(() => api.triggerListing(body), '上架单已提交：建商品放仓库，随后在「人机协作」点开售')
}
const loadProduct = async () => {
  if (!ep1ProductId.value) return
  productDetail.value = await api.productDetail(ep1ProductId.value)
}
const touch = async (row) => {
  await api.touchOrder(row.id)
  ElMessage.success('已模拟运营在 ERP 动过这一单，系统判单时会以人为准不碰它')
  loadAll()
}
const collect = async (row) => {
  await api.collectFinder({
    supplier_name: row.supplier_name, platform_code: row.platform_code,
    factory_tag: row.factory_tag, star: row.star, repurchase_rate: row.repurchase_rate, years: row.years
  })
  ElMessage.success(`已收进厂家库：${row.supplier_name}`)
  loadAll()
}
const fakeAndInspect = async () => {
  await api.triggerFakeFailures()
  await api.triggerInspect()
}
const createTicket = () => {
  if (!dev.title.trim()) return ElMessage.warning('先写需求题目')
  return run(() => api.createDevTicket({ title: dev.title, description: dev.description }), '研发任务单已创建，进入 AI 流水线')
}

onMounted(loadAll)
</script>
