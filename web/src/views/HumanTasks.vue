<template>
  <div>
    <div class="card">
      <div class="filter-bar" style="margin-bottom: 0">
        <el-radio-group v-model="tab" @change="reload">
          <el-radio-button value="PENDING">待处理</el-radio-button>
          <el-radio-button value="RESOLVED">已处理</el-radio-button>
        </el-radio-group>
        <el-select v-model="role" placeholder="处理角色" clearable style="width: 150px" @change="reload">
          <el-option label="老板 BOSS" value="BOSS" />
          <el-option label="运营 OPERATOR" value="OPERATOR" />
          <el-option label="采购 PURCHASER" value="PURCHASER" />
        </el-select>
        <span class="muted">人只做两件事：关键决策 + 协调；点一下，任务回到中台继续流转</span>
        <div style="margin-left: auto; display: flex; align-items: center; gap: 8px">
          <span class="muted">处理人</span>
          <el-input v-model="resolvedBy" size="small" style="width: 130px" />
          <el-button size="small" @click="load">刷新</el-button>
        </div>
      </div>
    </div>

    <div v-loading="loading">
      <el-empty v-if="!loading && items.length === 0" description="暂无人工任务卡片" />
      <div v-for="card in items" :key="card.id" class="human-card">
        <div class="head">
          <div>
            <span class="title">{{ card.title }}</span>
            <el-tag size="small" style="margin-left: 8px" :type="roleTag(card.assigneeRole)">{{ roleLabel(card.assigneeRole) }}</el-tag>
            <el-tag size="small" style="margin-left: 6px" effect="plain">{{ cardTypeLabel(card.cardType) }}</el-tag>
            <el-tag v-if="card.status === 'RESOLVED'" size="small" type="success" style="margin-left: 6px">已处理</el-tag>
          </div>
          <span class="muted">{{ fmtTime(card.createdAt) }} · 卡片#{{ card.id }} · 任务#{{ card.taskId ?? '无' }}</span>
        </div>
        <div class="desc">{{ card.description }}</div>

        <el-collapse v-if="card.context && Object.keys(card.context).length">
          <el-collapse-item title="查看判断所需信息（上下文）" :name="1">
            <pre class="json">{{ pretty(card.context) }}</pre>
          </el-collapse-item>
        </el-collapse>

        <!-- 已处理 -->
        <template v-if="card.status === 'RESOLVED'">
          <div class="muted" style="margin-top: 10px">处理人：{{ card.resolvedBy || '-' }} · 处理时间：{{ fmtTime(card.resolvedAt) }}</div>
          <pre class="json" style="margin-top: 8px">{{ pretty(card.decision) }}</pre>
        </template>

        <!-- 待处理：OPTIONS -->
        <template v-else-if="card.cardType === 'OPTIONS'">
          <div class="actions">
            <el-button
              v-for="opt in card.options || []"
              :key="opt.key"
              type="primary"
              plain
              :loading="submitting === card.id"
              @click="resolveOptions(card, opt)"
            >
              {{ opt.label }}
            </el-button>
          </div>
          <div v-if="card.options?.length" class="muted" style="margin-top: 8px">
            {{ card.options.map((o) => o.label + '：' + (o.desc || '')).join(' ｜ ') }}
          </div>
        </template>

        <!-- 待处理：CHECKBOX -->
        <template v-else-if="card.cardType === 'CHECKBOX'">
          <div style="margin-top: 10px">
            <el-checkbox-group v-model="checked[card.id]">
              <div v-for="it in card.context?.items || []" :key="it.value" style="margin-bottom: 6px">
                <el-checkbox :value="it.value">
                  <b>{{ it.label }}</b>
                  <span class="muted" style="margin-left: 8px">{{ it.desc }}</span>
                </el-checkbox>
              </div>
            </el-checkbox-group>
          </div>
          <div class="actions">
            <el-button type="primary" :loading="submitting === card.id" @click="resolveCheckbox(card)">确认勾选（{{ (checked[card.id] || []).length }} 项）</el-button>
          </div>
        </template>

        <!-- 待处理：ORDER_AUDIT -->
        <template v-else-if="card.cardType === 'ORDER_AUDIT'">
          <div v-if="card.context?.lines?.length" style="margin-top: 8px">
            <el-table :data="card.context.lines" size="small" border>
              <el-table-column prop="skuCode" label="商品编码" width="130" />
              <el-table-column prop="styleName" label="商品" />
              <el-table-column prop="qty" label="数量" width="70" />
              <el-table-column prop="unitPrice" label="单价" width="90" />
            </el-table>
          </div>
          <div v-if="card.context?.issues?.length" style="margin-top: 8px">
            <div v-for="iss in card.context.issues" :key="iss.code" class="muted" style="color: #b45309">
              【{{ iss.code }} {{ iss.name }}】{{ iss.message }}
            </div>
          </div>
          <div v-if="card.context?.candidates?.length" style="margin-top: 10px">
            <div class="muted" style="margin-bottom: 4px">候选商品编码（选一个即可绑定并放行）：</div>
            <el-radio-group v-model="boundSku[card.id]">
              <el-radio v-for="c in card.context.candidates" :key="c.value" :value="c.value">
                {{ c.label }} <span class="muted">（{{ c.value }}）</span>
              </el-radio>
            </el-radio-group>
          </div>
          <div class="actions">
            <el-button type="primary" :loading="submitting === card.id" @click="resolveOrderApprove(card)">确认放行，继续发货</el-button>
            <el-button type="danger" plain :loading="submitting === card.id" @click="resolveOrderReject(card)">拒绝该订单</el-button>
          </div>
        </template>

        <!-- 待处理：NOTICE -->
        <template v-else>
          <div class="actions">
            <el-button type="primary" :loading="submitting === card.id" @click="resolveNotice(card)">已知悉</el-button>
          </div>
        </template>
      </div>
    </div>

    <div class="pager">
      <el-pagination
        background
        layout="total, prev, pager, next"
        :total="total"
        :page-size="size"
        :current-page="page"
        @current-change="(p) => { page = p; load() }"
      />
    </div>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const tab = ref('PENDING')
const role = ref('')
const page = ref(1)
const size = ref(10)
const total = ref(0)
const items = ref([])
const loading = ref(false)
const submitting = ref(null)
const resolvedBy = ref('管理员')
const checked = reactive({})
const boundSku = reactive({})

const roleLabels = { BOSS: '老板', OPERATOR: '运营', PURCHASER: '采购' }
const roleLabel = (r) => roleLabels[r] || r
const roleTag = (r) => (r === 'BOSS' ? 'danger' : r === 'PURCHASER' ? 'warning' : 'primary')
const cardTypeLabels = { OPTIONS: '选择题', CHECKBOX: '勾选确认', ORDER_AUDIT: '订单审单', NOTICE: '通知' }
const cardTypeLabel = (t) => cardTypeLabels[t] || t
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')
const pretty = (obj) => { try { return JSON.stringify(obj, null, 2) } catch (e) { return String(obj) } }

async function load() {
  loading.value = true
  try {
    const params = { status: tab.value, page: page.value, size: size.value }
    if (role.value) params.role = role.value
    const data = await http.get('/api/human-tasks', { params })
    items.value = data.items || []
    total.value = data.total || 0
    for (const card of items.value) {
      if (card.status !== 'PENDING') continue
      if (card.cardType === 'CHECKBOX') {
        if (!checked[card.id]) checked[card.id] = (card.context?.items || []).map((i) => i.value)
      }
      if (card.cardType === 'ORDER_AUDIT') {
        if (boundSku[card.id] === undefined) {
          boundSku[card.id] = card.context?.candidates?.[0]?.value || ''
        }
      }
    }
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

async function resolve(card, decision) {
  submitting.value = card.id
  try {
    await http.post(`/api/human-tasks/${card.id}/resolve`, { decision, resolvedBy: resolvedBy.value || '管理员' })
    ElMessage.success('已提交，任务回到中台继续流转')
    await load()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    submitting.value = null
  }
}

function resolveOptions(card, opt) {
  resolve(card, { ...(opt.params || {}), action: opt.key })
}
function resolveCheckbox(card) {
  resolve(card, { selected: checked[card.id] || [] })
}
function resolveOrderApprove(card) {
  const decision = { action: 'approve' }
  if (boundSku[card.id]) decision.skuCode = boundSku[card.id]
  resolve(card, decision)
}
function resolveOrderReject(card) {
  resolve(card, { action: 'reject' })
}
function resolveNotice(card) {
  resolve(card, { action: 'ack' })
}

onMounted(load)
</script>
