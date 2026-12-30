<template>
  <div class="card">
    <div class="filter-bar">
      <el-select v-model="filters.status" placeholder="任务状态" clearable style="width: 150px" @change="reload">
        <el-option v-for="s in statuses" :key="s" :label="statusLabel(s)" :value="s" />
      </el-select>
      <el-select v-model="filters.taskType" placeholder="任务类型" clearable filterable style="width: 240px" @change="reload">
        <el-option v-for="t in taskTypes" :key="t.taskType" :label="t.taskType" :value="t.taskType">
          <span>{{ t.taskType }}</span>
          <span class="muted" style="float: right; margin-left: 10px">{{ t.description }}</span>
        </el-option>
      </el-select>
      <el-input v-model="filters.keyword" placeholder="任务号 / 标题 / 业务ID" clearable style="width: 230px" @keyup.enter="reload" />
      <el-button type="primary" @click="reload">查询</el-button>
      <span style="margin-left: auto; display: flex; align-items: center; gap: 8px">
        <span class="muted">自动刷新(3s)</span>
        <el-switch v-model="autoRefresh" />
      </span>
    </div>

    <el-table v-loading="loading" :data="items" size="small" @row-click="openDetail" style="cursor: pointer">
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="taskNo" label="任务号" width="115" />
      <el-table-column prop="taskType" label="任务类型" width="180" />
      <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
      <el-table-column label="状态" width="100">
        <template #default="{ row }">
          <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="尝试" width="80">
        <template #default="{ row }">{{ row.attempt }}/{{ row.maxAttempts }}</template>
      </el-table-column>
      <el-table-column label="错误码" width="160">
        <template #default="{ row }">
          <span v-if="row.errorCode" class="mono" style="color: #dc2626">{{ row.errorCode }}</span>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
      </el-table-column>
      <el-table-column label="完成时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.finishedAt) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="110" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click.stop="openDetail(row)">详情</el-button>
          <el-button v-if="row.status === 'FAILED'" link type="warning" size="small" @click.stop="retry(row)">重试</el-button>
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

    <el-drawer v-model="drawer" size="58%" :title="'任务详情 · ' + (detail?.task?.taskNo || '')">
      <template v-if="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="任务ID">{{ detail.task.id }}</el-descriptions-item>
          <el-descriptions-item label="任务类型">{{ detail.task.taskType }}</el-descriptions-item>
          <el-descriptions-item label="标题" :span="2">{{ detail.task.title }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag size="small" :type="statusType(detail.task.status)">{{ statusLabel(detail.task.status) }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="尝试次数">{{ detail.task.attempt }} / {{ detail.task.maxAttempts }}</el-descriptions-item>
          <el-descriptions-item label="业务对象">{{ detail.task.bizType }} / {{ detail.task.bizId }}</el-descriptions-item>
          <el-descriptions-item label="店铺ID">{{ detail.task.shopId ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="创建人">{{ detail.task.createdBy }}</el-descriptions-item>
          <el-descriptions-item label="来源事件">{{ detail.task.sourceEventId ?? '-' }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ fmtTime(detail.task.createdAt) }}</el-descriptions-item>
          <el-descriptions-item label="完成时间">{{ fmtTime(detail.task.finishedAt) }}</el-descriptions-item>
          <el-descriptions-item v-if="detail.task.errorCode" label="错误码">
            <span class="mono" style="color: #dc2626">{{ detail.task.errorCode }}</span>
          </el-descriptions-item>
          <el-descriptions-item v-if="detail.task.errorMessage" label="错误信息" :span="2">{{ detail.task.errorMessage }}</el-descriptions-item>
        </el-descriptions>

        <el-divider content-position="left">任务入参</el-divider>
        <pre class="json">{{ pretty(detail.task.payload) }}</pre>

        <template v-if="detail.task.result">
          <el-divider content-position="left">执行结果</el-divider>
          <pre class="json">{{ pretty(detail.task.result) }}</pre>
        </template>

        <el-divider content-position="left">执行留痕（{{ detail.logs?.length || 0 }} 条）</el-divider>
        <el-timeline v-if="detail.logs?.length">
          <el-timeline-item
            v-for="log in detail.logs"
            :key="log.id"
            :timestamp="fmtTime(log.createdAt)"
            placement="top"
            :type="logType(log.action)"
          >
            <div style="font-weight: 600; font-size: 13px">
              <el-tag size="small" effect="plain">{{ log.action }}</el-tag>
              <span style="margin-left: 8px">{{ log.message }}</span>
            </div>
            <template v-if="log.beforeSnapshot || log.afterSnapshot">
              <div class="two-col" style="margin-top: 8px">
                <div v-if="log.beforeSnapshot">
                  <div class="muted">写入前现状（读）</div>
                  <pre class="json">{{ pretty(log.beforeSnapshot) }}</pre>
                </div>
                <div v-if="log.afterSnapshot">
                  <div class="muted">写入后核对（读回验证）</div>
                  <pre class="json">{{ pretty(log.afterSnapshot) }}</pre>
                </div>
              </div>
            </template>
            <pre v-if="log.detail" class="json" style="margin-top: 8px">{{ pretty(log.detail) }}</pre>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无执行日志" :image-size="60" />

        <template v-if="detail.humanTasks?.length">
          <el-divider content-position="left">关联人工卡片</el-divider>
          <div v-for="h in detail.humanTasks" :key="h.id" class="human-card">
            <div class="head">
              <span class="title">{{ h.title }}</span>
              <el-tag size="small" :type="h.status === 'RESOLVED' ? 'success' : 'warning'">{{ h.status }}</el-tag>
            </div>
            <div class="desc">{{ h.description }}</div>
            <div class="muted">处理角色：{{ roleLabel(h.assigneeRole) }} · 卡片类型：{{ h.cardType }} · 处理人：{{ h.resolvedBy || '-' }}</div>
            <pre v-if="h.decision" class="json" style="margin-top: 8px">{{ pretty(h.decision) }}</pre>
          </div>
        </template>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const statuses = ['QUEUED', 'RUNNING', 'SUCCESS', 'FAILED', 'WAITING_HUMAN', 'CANCELLED']
const statusLabels = {
  QUEUED: '排队中', RUNNING: '执行中', SUCCESS: '成功', FAILED: '失败', WAITING_HUMAN: '转人工', CANCELLED: '已取消'
}
const statusTypeMap = { QUEUED: 'info', RUNNING: 'warning', SUCCESS: 'success', FAILED: 'danger', WAITING_HUMAN: 'primary', CANCELLED: 'info' }
const roleLabels = { BOSS: '老板', OPERATOR: '运营', PURCHASER: '采购' }
const statusLabel = (s) => statusLabels[s] || s
const statusType = (s) => statusTypeMap[s] || 'info'
const roleLabel = (r) => roleLabels[r] || r
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')
const pretty = (obj) => {
  if (!obj) return '-'
  try { return JSON.stringify(obj, null, 2) } catch (e) { return String(obj) }
}
const logType = (action) => {
  if (!action) return 'info'
  if (action.includes('FAIL') || action.includes('ERROR')) return 'danger'
  if (action.includes('HUMAN')) return 'warning'
  if (action.includes('VERIFY') || action.includes('WRITE')) return 'success'
  return 'primary'
}

const filters = reactive({ status: '', taskType: '', keyword: '' })
const taskTypes = ref([])
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(15)
const loading = ref(false)
const autoRefresh = ref(true)
const drawer = ref(false)
const detail = ref(null)
let timer = null

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, size: size.value }
    if (filters.status) params.status = filters.status
    if (filters.taskType) params.taskType = filters.taskType
    if (filters.keyword) params.keyword = filters.keyword
    const data = await http.get('/api/tasks', { params })
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    // ignore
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
    detail.value = await http.get(`/api/tasks/${row.id}`)
    drawer.value = true
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function retry(row) {
  try {
    await http.post(`/api/tasks/${row.id}/retry`)
    ElMessage.success('已重新入队')
    load()
  } catch (e) {
    ElMessage.error(e.message)
  }
}

onMounted(async () => {
  try {
    taskTypes.value = await http.get('/api/meta/task-types')
  } catch (e) { /* ignore */ }
  await load()
  timer = setInterval(() => {
    if (autoRefresh.value && !drawer.value) load()
  }, 3000)
})
onUnmounted(() => clearInterval(timer))
</script>
