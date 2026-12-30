<template>
  <div>
    <div class="ai-hero">
      <div>
        <div class="big">AI 层：研发 AI 养系统 · 运营 AI 员工干运营活 · 巡检 AI 盯失败</div>
        <div class="small">
          Python FastAPI + LangGraph（:8010），通过业务中台 API 与任务体系协作；模型调用按层级路由，Mock 模式可一键切换 OpenAI 兼容真实接口。
        </div>
      </div>
      <div v-if="health" style="text-align: right; min-width: 260px">
        <div style="font-size: 13px">模式：<b>{{ health.mockMode ? 'Mock 网关' : 'OpenAI 兼容真实模型' }}</b></div>
        <div class="small">
          主AI(PLAN)：{{ health.models?.plan }} · 执行(CODE)：{{ health.models?.code }}<br />
          运营(OPS)：{{ health.models?.ops }} · 文本(TEXT)：{{ health.models?.text }}<br />
          今日模型花费：¥{{ health.todaySpend }} / 熔断线 ¥{{ health.dailyBudget }} · 自动调度：{{ health.autoSchedule ? '开' : '关' }}
        </div>
      </div>
      <div v-else style="text-align: right">
        <el-tag type="danger" effect="dark">{{ aiOffline ? 'AI 服务离线（请启动 ai-service :8010）' : '加载中...' }}</el-tag>
      </div>
    </div>

    <!-- 运营 AI 员工 -->
    <div class="card">
      <div class="card-title">
        运营 AI 员工 <span class="sub">一天三班 · 每班全新开工 · 先看上一班班次日志 · 白名单 / 花费熔断线 / 合价护栏 · 工作记录可抽查</span>
      </div>
      <div class="filter-bar">
        <el-button type="primary" :loading="opsLoading === 'MORNING'" @click="runOps('MORNING')">运行早班</el-button>
        <el-button type="success" :loading="opsLoading === 'AFTERNOON'" @click="runOps('AFTERNOON')">运行午班</el-button>
        <el-button type="warning" :loading="opsLoading === 'EVENING'" @click="runOps('EVENING')">运行晚班</el-button>
        <el-button @click="loadOps">刷新</el-button>
      </div>
      <div v-if="lastOps" class="card" style="background: #f8fafc; box-shadow: none; border: 1px solid #e2e8f0">
        <div style="font-weight: 700">最近班次结果：{{ lastOps.shiftLabel }}（{{ lastOps.shiftDate }}）</div>
        <div class="muted" style="margin: 6px 0">上一班交接：{{ lastOps.previousLog }}</div>
        <div style="font-size: 13px; line-height: 1.7"><b>本班计划：</b>{{ lastOps.plan }}</div>
        <div style="margin-top: 8px; font-size: 13px">
          <b>本班操作（{{ lastOps.actions?.length || 0 }}）：</b>
          <el-tag v-for="(a, i) in lastOps.actions" :key="i" size="small" style="margin: 2px 4px 2px 0">{{ actionLabel(a.action) }} {{ a.target_id }}</el-tag>
        </div>
        <div v-if="lastOps.blocked?.length" style="margin-top: 6px; color: #b45309; font-size: 13px">
          <b>卡点（已记录并通知人工）：</b>{{ lastOps.blocked.join('；') }}
        </div>
      </div>
      <el-table :data="shifts" size="small" style="margin-top: 12px">
        <el-table-column prop="id" label="ID" width="65" />
        <el-table-column label="班次" width="100">
          <template #default="{ row }">{{ shiftLabel(row.shift_code) }}</template>
        </el-table-column>
        <el-table-column prop="shift_date" label="日期" width="110" />
        <el-table-column prop="status" label="状态" width="95">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'SUCCESS' ? 'success' : 'warning'">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="summary" label="班次日志（交接凭据）" min-width="320" show-overflow-tooltip />
        <el-table-column label="开工时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.started_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="100">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openWorkLogs(row)">工作记录</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 巡检 AI -->
    <div class="card">
      <div class="card-title">
        巡检 AI <span class="sub">白天每 2 小时扫失败任务 · 按报错归类 · 同类当天 ≥2 次且非外部原因 → 自动开修复单 · 外部原因通知运营</span>
      </div>
      <div class="filter-bar">
        <el-button type="primary" :loading="inspecting" @click="runInspector">立即巡检</el-button>
        <el-button @click="loadInspector">刷新</el-button>
      </div>
      <div v-if="lastInspector" class="card" style="background: #fff7ed; box-shadow: none; border: 1px solid #fed7aa">
        <div style="font-weight: 700">最近巡检：扫描近 24h 失败任务 {{ lastInspector.scannedCount }} 个，错误分组 {{ lastInspector.groups?.length || 0 }} 组</div>
        <div style="font-size: 13px; margin-top: 6px; line-height: 1.8">{{ lastInspector.summary }}</div>
        <div v-for="(d, i) in lastInspector.decisions || []" :key="i" style="font-size: 13px; margin-top: 4px">
          <el-tag size="small" :type="decisionType(d.type)" style="margin-right: 6px">{{ decisionLabel(d.type) }}</el-tag>
          <template v-if="d.group">
            {{ d.group.taskType }} / {{ d.group.errorCode }} × {{ d.group.count }}
            <span v-if="d.ticketNo"> → 已创建修复单 <b>{{ d.ticketNo }}</b></span>
            <span v-if="d.type === 'EXTERNAL_NOTICE'"> → 已生成运营通知卡片：{{ d.text }}</span>
            <span v-if="d.text && d.type !== 'EXTERNAL_NOTICE'"> {{ d.text }}</span>
          </template>
        </div>
        <div v-if="lastInspector.ticketNos?.length" style="margin-top: 6px; font-size: 13px">新建研发任务单：{{ lastInspector.ticketNos.join('、') }}（已进入下方研发流水线等待人工审批上线）</div>
      </div>
      <el-table :data="inspectorRuns" size="small" style="margin-top: 12px">
        <el-table-column prop="id" label="ID" width="65" />
        <el-table-column prop="scanned_count" label="扫描失败数" width="100" />
        <el-table-column prop="group_count" label="错误分组" width="90" />
        <el-table-column prop="ticket_nos" label="新建修复单" width="150" />
        <el-table-column prop="external_notice" label="外部原因通知" min-width="220" show-overflow-tooltip />
        <el-table-column prop="summary" label="巡检总结" min-width="240" show-overflow-tooltip />
        <el-table-column label="时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 研发 AI 流水线 -->
    <div class="card">
      <div class="card-title">
        研发 AI 流水线 <span class="sub">受理 AI 写任务单 → 主AI 出方案拆任务 → 执行 AI 写代码跑测试 → 全量测试 → 人工审批 → 上线发布</span>
      </div>
      <div class="filter-bar">
        <el-input v-model="rndForm.title" placeholder="需求标题（可选）" style="width: 220px" />
        <el-input v-model="rndForm.requirement" placeholder="需求描述，例如：订单审单支持批量导出" style="flex: 1; min-width: 280px" @keyup.enter="createTicket" />
        <el-button type="primary" :loading="creatingTicket" @click="createTicket">提交需求任务单</el-button>
        <el-button @click="loadRnd">刷新</el-button>
      </div>
      <el-table :data="tickets" size="small">
        <el-table-column prop="ticket_no" label="任务单号" width="160" />
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column prop="source" label="来源" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="row.source === 'INSPECTOR' ? 'warning' : ''">{{ row.source === 'INSPECTOR' ? '巡检AI' : '人工需求' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="140">
          <template #default="{ row }">
            <el-tag size="small" :type="ticketStatusType(row.status)">{{ ticketStatusLabel(row.status) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="110">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openTicket(row)">查看 / 审批</el-button>
          </template>
        </el-table-column>
      </el-table>

      <el-divider content-position="left">发布记录（上线永远需要人点头）</el-divider>
      <el-table :data="releases" size="small">
        <el-table-column prop="version" label="版本" width="90" />
        <el-table-column prop="ticket_no" label="任务单" width="160" />
        <el-table-column prop="change_summary" label="变更内容" min-width="280" show-overflow-tooltip />
        <el-table-column prop="approved_by" label="审批人" width="110" />
        <el-table-column label="发布时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.deployed_at) }}</template>
        </el-table-column>
      </el-table>
    </div>

    <!-- 工作记录抽屉 -->
    <el-drawer v-model="workLogDrawer" size="50%" :title="'班次工作记录 · #' + (currentShift?.id || '')">
      <el-table :data="workLogs" size="small">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column label="动作" width="130">
          <template #default="{ row }"><el-tag size="small">{{ actionLabel(row.action) }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="target_type" label="对象" width="90" />
        <el-table-column prop="target_id" label="对象ID" width="80" />
        <el-table-column prop="detail" label="详情（判断与操作）" min-width="260" show-overflow-tooltip />
        <el-table-column label="时间" width="170">
          <template #default="{ row }">{{ fmtTime(row.created_at) }}</template>
        </el-table-column>
      </el-table>
      <el-empty v-if="!workLogs.length" description="本班次暂无工作记录" :image-size="60" />
    </el-drawer>

    <!-- 任务单抽屉 -->
    <el-drawer v-model="ticketDrawer" size="58%" :title="'研发任务单 · ' + (currentTicket?.ticket_no || '')">
      <template v-if="currentTicket">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="标题" :span="2">{{ currentTicket.title }}</el-descriptions-item>
          <el-descriptions-item label="来源">{{ currentTicket.source === 'INSPECTOR' ? '巡检 AI 自动生成' : '人工提出' }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag size="small" :type="ticketStatusType(currentTicket.status)">{{ ticketStatusLabel(currentTicket.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ fmtTime(currentTicket.created_at) }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">{{ fmtTime(currentTicket.updated_at) }}</el-descriptions-item>
          <el-descriptions-item label="原始需求" :span="2">{{ currentTicket.requirement }}</el-descriptions-item>
          <el-descriptions-item v-if="currentTicket.approval_note" label="审批记录" :span="2">{{ currentTicket.approval_note }}</el-descriptions-item>
        </el-descriptions>

        <el-divider content-position="left">流水线步骤</el-divider>
        <el-timeline>
          <el-timeline-item v-for="step in currentTicket.steps || []" :key="step.id" :timestamp="fmtTime(step.created_at)" placement="top">
            <div style="font-weight: 700; font-size: 13px">
              <el-tag size="small" effect="plain">{{ step.step }}</el-tag>
              <span style="margin-left: 8px">{{ step.title }}</span>
              <span class="muted" style="margin-left: 8px">模型：{{ step.model }}</span>
            </div>
            <div style="font-size: 13px; line-height: 1.8; margin-top: 4px">{{ step.content }}</div>
          </el-timeline-item>
        </el-timeline>

        <template v-if="currentTicket.status === 'WAITING_APPROVAL'">
          <el-divider content-position="left">人工审批（上线必须人点头）</el-divider>
          <el-input v-model="approvalNote" placeholder="审批意见（可选）" style="margin-bottom: 10px" />
          <el-input v-model="approver" placeholder="审批人" style="width: 160px; margin-right: 10px" />
          <el-button type="primary" :loading="approving" @click="approve(true)">批准上线发布</el-button>
          <el-button type="danger" plain :loading="approving" @click="approve(false)">驳回</el-button>
        </template>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const health = ref(null)
const aiOffline = ref(false)

const shifts = ref([])
const opsLoading = ref('')
const lastOps = ref(null)
const workLogDrawer = ref(false)
const workLogs = ref([])
const currentShift = ref(null)

const inspectorRuns = ref([])
const inspecting = ref(false)
const lastInspector = ref(null)

const tickets = ref([])
const releases = ref([])
const rndForm = reactive({ title: '', requirement: '' })
const creatingTicket = ref(false)
const ticketDrawer = ref(false)
const currentTicket = ref(null)
const approvalNote = ref('')
const approver = ref('老板')
const approving = ref(false)

const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')
const shiftLabels = { MORNING: '早班', AFTERNOON: '午班', EVENING: '晚班' }
const shiftLabel = (c) => shiftLabels[c] || c
const actionLabels = {
  CREATE_LISTING: '创建上架单', LISTING_ON_SALE: '执行开售', CREATE_CONTENT: '创建种草内容', DATA_CHECK: '数据巡检'
}
const actionLabel = (a) => actionLabels[a] || a
const decisionLabels = {
  EXTERNAL_NOTICE: '外部原因通知', CREATE_FIX_TICKET: '开修复单', OBSERVE_ONLY: '仅观察', NOTICE_FAILED: '通知失败'
}
const decisionLabel = (t) => decisionLabels[t] || t
const decisionType = (t) => (t === 'EXTERNAL_NOTICE' ? 'warning' : t === 'CREATE_FIX_TICKET' ? 'danger' : 'info')
const ticketStatusLabels = {
  INTAKE: '受理中', PLANNED: '已出方案', EXECUTING: '执行中', WAITING_APPROVAL: '等待人工审批', DEPLOYED: '已上线', REJECTED: '已驳回'
}
const ticketStatusLabel = (s) => ticketStatusLabels[s] || s
const ticketStatusType = (s) =>
  s === 'WAITING_APPROVAL' ? 'warning' : s === 'DEPLOYED' ? 'success' : s === 'REJECTED' ? 'danger' : 'primary'

async function loadHealth() {
  try {
    health.value = await http.get('/api/ai/health')
    aiOffline.value = false
  } catch (e) {
    health.value = null
    aiOffline.value = true
  }
}
async function loadOps() {
  try { shifts.value = await http.get('/api/ai/ops/shifts') } catch (e) { /* ignore */ }
}
async function runOps(code) {
  opsLoading.value = code
  try {
    lastOps.value = await http.post('/api/ai/ops/run', { shiftCode: code })
    ElMessage.success(shiftLabel(code) + '执行完成')
    await loadOps()
    await loadHealth()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    opsLoading.value = ''
  }
}
async function openWorkLogs(row) {
  currentShift.value = row
  try {
    workLogs.value = await http.get('/api/ai/ops/work-logs', { params: { shiftRunId: row.id } })
    workLogDrawer.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function loadInspector() {
  try { inspectorRuns.value = await http.get('/api/ai/inspector/runs') } catch (e) { /* ignore */ }
}
async function runInspector() {
  inspecting.value = true
  try {
    lastInspector.value = await http.post('/api/ai/inspector/run')
    ElMessage.success('巡检完成')
    await loadInspector()
    await loadRnd()
    await loadHealth()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    inspecting.value = false
  }
}
async function loadRnd() {
  try {
    tickets.value = await http.get('/api/ai/rnd/tickets')
    releases.value = await http.get('/api/ai/releases')
  } catch (e) { /* ignore */ }
}
async function createTicket() {
  if (!rndForm.requirement.trim()) {
    ElMessage.warning('请填写需求描述')
    return
  }
  creatingTicket.value = true
  try {
    const ticket = await http.post('/api/ai/rnd/tickets', { title: rndForm.title || rndForm.requirement.slice(0, 30), requirement: rndForm.requirement })
    ElMessage.success('任务单已生成：' + ticket.ticket_no + '，当前状态 ' + ticketStatusLabel(ticket.status))
    rndForm.title = ''
    rndForm.requirement = ''
    await loadRnd()
    await loadHealth()
    await openTicket(ticket)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    creatingTicket.value = false
  }
}
async function openTicket(row) {
  try {
    currentTicket.value = await http.get(`/api/ai/rnd/tickets/${row.ticket_no}`)
    approvalNote.value = ''
    ticketDrawer.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}
async function approve(approved) {
  approving.value = true
  try {
    currentTicket.value = await http.post(`/api/ai/rnd/tickets/${currentTicket.value.ticket_no}/approve`, {
      approved, approvedBy: approver.value || '老板', note: approvalNote.value
    })
    ElMessage.success(approved ? '已批准上线发布' : '已驳回')
    await loadRnd()
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    approving.value = false
  }
}

onMounted(async () => {
  await loadHealth()
  await Promise.all([loadOps(), loadInspector(), loadRnd()])
})
</script>
