<template>
  <div>
    <div class="card">
      <div class="toolbar">
        <h3 style="margin: 0">待人工处理（{{ cards.pending.length }}）</h3>
        <span class="muted">人只出现在两类地方：要有人负责的关键决策，和暂时只有人能做的协调</span>
        <div class="spacer" />
        <el-button size="small" @click="load">刷新</el-button>
      </div>

      <el-empty v-if="!cards.pending.length" description="暂无待人工卡片" />

      <div v-for="card in cards.pending" :key="card.id" class="card-item">
        <div class="card-head">
          <el-tag size="small" :type="kindType(card.kind)">{{ kindText(card.kind) }}</el-tag>
          <span class="mono muted">{{ card.type }}</span>
          <b style="margin-left: 8px">{{ card.title }}</b>
          <div class="spacer" />
          <span class="muted">{{ card.created_at }} · 指派 {{ card.assignee || '运营' }}</span>
        </div>

        <!-- 开售确认 -->
        <template v-if="card.type === 'listing.on_sale'">
          <el-alert v-if="card.payload.price_check && !card.payload.price_check.passed" type="warning" :closable="false"
            :title="(card.payload.price_check.issues || []).join('；') + '（可改售价后重新提交）'" style="margin-bottom: 8px" />
          <div class="muted">成本 {{ card.payload.cost }}，合价底线 {{ card.payload.price_check?.floor }}；可改标题/售价，看完图和标题再点开售。</div>
          <div class="form-row">
            <span>标题</span><el-input v-model="forms[card.id].title" size="small" style="width: 360px" />
            <span>售价</span><el-input v-model="forms[card.id].price" size="small" style="width: 100px" />
          </div>
          <div class="muted" style="margin-top: 6px">图片：{{ (card.payload.images || []).slice(0, 4).join('，') }}</div>
          <div class="actions-row"><el-button size="small" type="primary" @click="resolve(card)">确认开售</el-button></div>
        </template>

        <!-- 搭配终审 -->
        <template v-else-if="card.type === 'outfit.review'">
          <div class="muted">数据：近28天销量 {{ card.payload.detail?.sales_28d }}，退货率 {{ card.payload.detail?.return_rate }}；竞品同款月销 {{ card.payload.detail?.competitor?.competitor_sales_30d }}</div>
          <el-checkbox-group v-model="forms[card.id].selected">
            <div v-for="o in card.payload.outfits" :key="o.id" class="sub-row">
              <el-checkbox :value="o.id">
                模特 {{ o.model_name }}（{{ o.pose }}/{{ o.scene }}/{{ o.body }}）· 匹配分 {{ o.score }} · {{ o.reason }}
              </el-checkbox>
            </div>
          </el-checkbox-group>
          <div class="actions-row">
            <el-button size="small" type="primary" @click="resolve(card)">通过所选搭配并出图</el-button>
            <el-button size="small" @click="forms[card.id].selected = []">全部换掉</el-button>
          </div>
        </template>

        <!-- 勾选确认（补货 / 退货） -->
        <template v-else-if="card.type === 'purchase.confirm' || card.type === 'return.confirm'">
          <el-checkbox-group v-model="forms[card.id].selected">
            <div v-for="it in (card.payload.suggestions || card.payload.items || [])" :key="it.id" class="sub-row">
              <el-checkbox :value="it.id">
                <span class="mono">{{ it.sku }}</span>
                <template v-if="card.type === 'purchase.confirm'"> · {{ it.status_tag }} · 应补 {{ it.qty }} 件 · 供应商 {{ it.supplier_id || '未绑定（将交人工）' }}</template>
                <template v-else> · 退 {{ it.qty }} 件 · {{ it.reason }} · 原采购单 {{ it.purchase_order || '未找到' }}</template>
              </el-checkbox>
            </div>
          </el-checkbox-group>
          <div class="actions-row"><el-button size="small" type="primary" @click="resolve(card)">提交勾选</el-button></div>
        </template>

        <!-- 审单 -->
        <template v-else-if="card.type === 'order.manual' || card.type === 'order.confirm'">
          <div class="muted">原因：{{ card.payload.reason }}（建议：{{ card.payload.suggested }}）</div>
          <div v-for="l in card.payload.lines || []" :key="l.sku" class="sub-row mono">
            {{ l.sku }} × {{ l.qty }} · 仓库现 {{ l.warehouse_qty }} · 仓库发 {{ l.warehouse_part }} · 缺口 {{ l.need }} · 供应商 {{ l.supplier_id || '未绑定' }}
          </div>
          <div class="form-row">
            <el-select v-model="forms[card.id].decision" size="small" style="width: 170px">
              <el-option label="仓库发" value="warehouse" />
              <el-option label="厂家直发" value="supplier" />
              <el-option label="拆单：仓库+厂家" value="split" />
              <el-option label="取消订单" value="cancel" />
            </el-select>
            <el-input v-model="forms[card.id].note" size="small" placeholder="处理说明（可选，写进口径记忆）" style="width: 300px" />
            <el-checkbox v-model="forms[card.id].remember">写进共用记忆</el-checkbox>
            <el-button size="small" type="primary" @click="resolve(card)">提交</el-button>
          </div>
        </template>

        <!-- 货源清洗转人工 -->
        <template v-else-if="card.type === 'source.clean_manual'">
          <div class="muted">AI 拿不准的叫法，请确认；你定完自动沉淀为新规，下次直接照规则清洗。</div>
          <div v-for="it in card.payload.pending || []" :key="it.item_id + it.field" class="form-row">
            <span class="mono">商品#{{ it.item_id }} {{ it.field }}</span>
            <span>{{ it.raw }}</span>
            <span class="muted">{{ it.reason }}</span>
            <el-select v-if="it.options" v-model="forms[card.id].answers[`${it.item_id}:${it.field}`]" size="small" filterable allow-create style="width: 150px">
              <el-option v-for="o in it.options" :key="o" :label="o" :value="o" />
            </el-select>
            <el-input v-else v-model="forms[card.id].answers[`${it.item_id}:${it.field}`]" size="small" style="width: 150px" />
          </div>
          <div class="actions-row"><el-button size="small" type="primary" @click="resolve(card)">确认并沉淀新规</el-button></div>
        </template>

        <!-- 字段映射转人工 -->
        <template v-else-if="card.type === 'source.map_manual'">
          <div class="muted">校验未通过：人工修正后锁定，模型不带动。</div>
          <div v-for="it in card.payload.pending || []" :key="it.item_id" style="margin-bottom: 8px">
            <div class="mono">{{ it.title }} · 错误：{{ (it.errors || []).join('；') }}</div>
            <el-input v-model="forms[card.id].fixesText[it.item_id]" type="textarea" :autosize="{ minRows: 4, maxRows: 10 }" class="mono" />
          </div>
          <div class="actions-row"><el-button size="small" type="primary" @click="resolve(card)">提交人工修正并锁定</el-button></div>
        </template>

        <!-- 标签校对 -->
        <template v-else-if="card.type === 'product.tag_review'">
          <div class="muted">{{ card.payload.name }}：{{ card.payload.description }}</div>
          <div class="form-row">
            <span v-for="(v, k) in forms[card.id].tags" :key="k" style="display: inline-flex; align-items: center; gap: 4px">
              <span>{{ k }}</span><el-input v-model="forms[card.id].tags[k]" size="small" style="width: 100px" />
            </span>
          </div>
          <div class="actions-row"><el-button size="small" type="primary" @click="resolve(card)">校对完成</el-button></div>
        </template>

        <!-- 供应商拒退 -->
        <template v-else-if="card.type === 'return.supplier_reject'">
          <div class="muted">{{ card.payload.sku }} 数量 {{ card.payload.qty }}：{{ card.payload.reason }}</div>
          <div class="form-row">
            <el-radio-group v-model="forms[card.id].decision">
              <el-radio value="keep">留在仓库继续清货</el-radio>
              <el-radio value="resend">换一家供应商重提</el-radio>
              <el-radio value="scrap">走报废/残次处理</el-radio>
            </el-radio-group>
            <el-input v-model="forms[card.id].note" size="small" placeholder="说明" style="width: 240px" />
            <el-checkbox v-model="forms[card.id].remember">写进记忆</el-checkbox>
            <el-button size="small" type="primary" @click="resolve(card)">提交</el-button>
          </div>
        </template>

        <!-- 通用协调类：采购对不上 / 无采购单 / 巡检通知 / AI 员工卡点 -->
        <template v-else>
          <pre v-if="hasPayload(card)" class="json">{{ pretty(card.payload) }}</pre>
          <div class="form-row">
            <el-input v-model="forms[card.id].note" size="small" placeholder="处理说明" style="width: 360px" />
            <el-checkbox v-model="forms[card.id].remember">写进共用记忆</el-checkbox>
            <el-button size="small" type="primary" @click="resolve(card)">已处理</el-button>
          </div>
        </template>
      </div>
    </div>

    <div class="demo-grid">
      <div class="card">
        <h3>审批（要有人负责的关键决策）</h3>
        <el-empty v-if="!approvals.length" description="暂无审批" :image-size="60" />
        <div v-for="a in approvals" :key="a.id" class="card-item">
          <div class="card-head">
            <el-tag size="small" type="danger">{{ a.category }}</el-tag>
            <b>{{ a.title }}</b>
            <div class="spacer" />
            <el-tag v-if="a.status === 'pending'" size="small" type="warning">待审批</el-tag>
            <el-tag v-else-if="a.status === 'approved'" size="small" type="success">已通过</el-tag>
            <el-tag v-else size="small" type="danger">已驳回</el-tag>
          </div>
          <pre class="json">{{ pretty(a.payload) }}</pre>
          <div v-if="a.status === 'pending'" class="actions-row">
            <el-button size="small" type="primary" @click="decide(a, true)">通过并上线</el-button>
            <el-button size="small" @click="decide(a, false)">驳回</el-button>
          </div>
        </div>
      </div>

      <div class="card">
        <h3>组织共用记忆（沉淀口径，AI 不再问第二遍）</h3>
        <el-table :data="memory" size="small" max-height="360">
          <el-table-column prop="title" label="口径" width="150" />
          <el-table-column prop="content" label="内容" show-overflow-tooltip />
          <el-table-column prop="created_by" label="来源" width="70" />
        </el-table>
      </div>
    </div>

    <div class="card">
      <h3>已处理记录</h3>
      <el-table :data="cards.done.slice(0, 15)" size="small">
        <el-table-column prop="title" label="卡片" show-overflow-tooltip />
        <el-table-column prop="type" label="类型" width="150" />
        <el-table-column prop="resolved_by" label="处理人" width="80" />
        <el-table-column prop="resolved_at" label="处理时间" width="160" />
        <el-table-column label="提交内容">
          <template #default="{ row }"><span class="mono">{{ JSON.stringify(row.resolution) }}</span></template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, pretty } from '../api'

const emit = defineEmits(['resolved'])
const cards = ref({ pending: [], done: [] })
const approvals = ref([])
const memory = ref([])
const forms = reactive({})
let timer = null

const kindText = (k) => ({ manual: '转人工', coordination: '协调', decision: '决策' }[k] || k || '转人工')
const kindType = (k) => ({ manual: 'warning', coordination: 'info', decision: 'danger' }[k] || 'info')
const hasPayload = (card) => card.payload && Object.keys(card.payload).length > 0

function ensureForm(card) {
  if (forms[card.id]) return
  const p = card.payload || {}
  let f = {}
  switch (card.type) {
    case 'listing.on_sale':
      f = { title: p.title || '', price: p.price }
      break
    case 'outfit.review':
      f = { selected: (p.outfit_ids || []).slice() }
      break
    case 'return.confirm':
      f = { selected: (p.item_ids || []).slice() }
      break
    case 'purchase.confirm':
      f = { selected: (p.suggestion_ids || []).slice() }
      break
    case 'order.manual':
    case 'order.confirm':
      f = { decision: p.suggested || 'warehouse', note: '', remember: false }
      break
    case 'source.clean_manual':
      f = { answers: {} }
      for (const it of p.pending || []) f.answers[`${it.item_id}:${it.field}`] = it.raw
      break
    case 'source.map_manual':
      f = { fixesText: {} }
      for (const it of p.pending || []) f.fixesText[it.item_id] = JSON.stringify(it.mapped || {}, null, 2)
      break
    case 'product.tag_review':
      f = { tags: { ...(p.tags || {}) } }
      break
    case 'return.supplier_reject':
      f = { decision: 'keep', note: '', remember: false }
      break
    default:
      f = { note: '', remember: false }
  }
  forms[card.id] = f
}

function buildResolution(card) {
  const f = forms[card.id]
  const p = card.payload || {}
  switch (card.type) {
    case 'listing.on_sale':
      return { title: f.title, price: Number(f.price) }
    case 'outfit.review':
      return { approved: f.selected }
    case 'return.confirm':
    case 'purchase.confirm':
      return { selected: f.selected }
    case 'order.manual':
    case 'order.confirm':
      return { decision: f.decision, note: f.note, remember: f.remember }
    case 'source.clean_manual':
      return { answers: f.answers }
    case 'source.map_manual': {
      const fixes = {}
      for (const it of p.pending || []) {
        try {
          fixes[it.item_id] = JSON.parse(f.fixesText[it.item_id])
        } catch (e) {
          ElMessage.error(`商品 #${it.item_id} 的映射 JSON 格式不对`)
          throw e
        }
      }
      return { fixes }
    }
    case 'product.tag_review':
      return { tags: f.tags }
    case 'return.supplier_reject':
      return { decision: f.decision, note: f.note, remember: f.remember }
    default:
      return { note: f.note, remember: f.remember }
  }
}

const load = async () => {
  try {
    const [c, a, m] = await Promise.all([api.cards(), api.approvals(), api.memory()])
    cards.value = c
    approvals.value = a
    memory.value = m
    for (const card of c.pending) ensureForm(card)
  } catch (e) { /* ignore */ }
}

const resolve = async (card) => {
  try {
    await api.resolveCard(card.id, buildResolution(card))
    ElMessage.success('已处理，任务继续往下走')
    delete forms[card.id]
    await load()
    emit('resolved')
  } catch (e) { /* interceptor 已提示 */ }
}

const decide = async (a, approved) => {
  await api.decideApproval(a.id, approved)
  ElMessage.success(approved ? '已通过并上线' : '已驳回')
  load()
}

onMounted(() => {
  load()
  timer = setInterval(load, 4000)
})
onUnmounted(() => clearInterval(timer))
</script>

<style scoped>
.card-item { border: 1px solid #e5e7eb; border-radius: 8px; padding: 12px 14px; margin-bottom: 12px; background: #fbfcfe; }
.card-head { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; }
.form-row { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: 6px 0; font-size: 12px; }
.sub-row { padding: 3px 0; font-size: 12px; }
.actions-row { display: flex; gap: 8px; margin-top: 10px; }
</style>
