<template>
  <div>
    <div class="stat-grid">
      <div class="stat-card blue">
        <div class="label">任务总数 / 今日</div>
        <div class="value">{{ stats.tasks_total || 0 }} / {{ stats.tasks_today || 0 }}</div>
        <div class="sub">排队 {{ stats.task_stats?.queued || 0 }} · 执行中 {{ stats.task_stats?.running || 0 }}</div>
      </div>
      <div class="stat-card green">
        <div class="label">任务完成率</div>
        <div class="value">{{ stats.success_rate || 0 }}%</div>
        <div class="sub">失败率 {{ stats.failed_rate || 0 }}%</div>
      </div>
      <div class="stat-card orange">
        <div class="label">待转人工 / 待审批</div>
        <div class="value">{{ stats.pending_cards || 0 }} / {{ stats.pending_approvals || 0 }}</div>
        <div class="sub">人只在需要拍板处出现</div>
      </div>
      <div class="stat-card">
        <div class="label">商品图（合格）</div>
        <div class="value">{{ stats.images || 0 }}</div>
        <div class="sub">AI 审图不合格自动重出</div>
      </div>
      <div class="stat-card">
        <div class="label">主图视频</div>
        <div class="value">{{ stats.videos || 0 }}</div>
        <div class="sub">10 秒自动拼接配乐</div>
      </div>
      <div class="stat-card">
        <div class="label">在售平台商品</div>
        <div class="value">{{ stats.on_sale || 0 }}</div>
        <div class="sub">标题 {{ stats.titles || 0 }} 条 · 商品 {{ stats.products || 0 }}</div>
      </div>
    </div>

    <div class="card">
      <div class="toolbar">
        <h3 style="margin: 0">任务列表</h3>
        <el-select v-model="filters.status" placeholder="全部状态" clearable size="small" style="width: 130px" @change="loadTasks">
          <el-option label="排队中" value="queued" />
          <el-option label="执行中" value="running" />
          <el-option label="已完成" value="succeeded" />
          <el-option label="失败" value="failed" />
          <el-option label="转人工" value="manual" />
        </el-select>
        <el-input v-model="filters.type" placeholder="任务类型，如 source.collect" clearable size="small" style="width: 220px" @change="loadTasks" />
        <div class="spacer" />
        <el-button size="small" type="primary" plain :loading="ticking" @click="tick">立即调度一次</el-button>
        <el-button size="small" @click="loadAll">刷新</el-button>
      </div>
      <el-table :data="tasks" size="small" height="420" highlight-current-row @row-click="openTask" style="width: 100%">
        <el-table-column prop="id" label="ID" width="66" />
        <el-table-column prop="type" label="任务类型" width="150" />
        <el-table-column prop="owner" label="归属" width="96" />
        <el-table-column label="状态" width="92">
          <template #default="{ row }">
            <el-tag :type="statusTag(row.status).type" size="small">{{ statusTag(row.status).text }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="retry_count" label="重试" width="62" />
        <el-table-column prop="created_at" label="创建时间" width="156" />
        <el-table-column prop="error" label="错误/备注" show-overflow-tooltip>
          <template #default="{ row }">{{ row.error || '' }}</template>
        </el-table-column>
      </el-table>
    </div>

    <div class="card">
      <h3>事件流（时间 / 外部推送 / 人的动作 / 上一步完成）</h3>
      <el-table :data="events" size="small" height="240" style="width: 100%">
        <el-table-column prop="id" label="ID" width="66" />
        <el-table-column prop="source" label="来源" width="96" />
        <el-table-column prop="type" label="事件类型" width="170" />
        <el-table-column prop="created_at" label="时间" width="156" />
        <el-table-column label="载荷">
          <template #default="{ row }">
            <span class="mono">{{ JSON.stringify(row.payload) }}</span>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-drawer v-model="drawer" size="52%" :title="`任务详情 #${detail?.task?.id || ''}`">
      <div v-if="detail">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="类型">{{ detail.task.type }}</el-descriptions-item>
          <el-descriptions-item label="归属">{{ detail.task.owner }}</el-descriptions-item>
          <el-descriptions-item label="状态">
            <el-tag :type="statusTag(detail.task.status).type" size="small">{{ statusTag(detail.task.status).text }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="重试 / 上限">{{ detail.task.retry_count }} / {{ detail.task.max_retry }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ detail.task.created_at }}</el-descriptions-item>
          <el-descriptions-item label="更新时间">{{ detail.task.updated_at }}</el-descriptions-item>
          <el-descriptions-item label="错误" :span="2">{{ detail.task.error || '-' }}</el-descriptions-item>
        </el-descriptions>

        <h3 style="margin: 16px 0 6px">执行留痕</h3>
        <el-timeline>
          <el-timeline-item v-for="log in detail.logs" :key="log.id" :timestamp="`${log.created_at} · ${log.step}`" placement="top">
            <div class="timeline-note">{{ log.message }}</div>
            <pre v-if="log.data && Object.keys(log.data).length" class="json">{{ pretty(log.data) }}</pre>
          </el-timeline-item>
        </el-timeline>

        <h3 style="margin: 16px 0 6px">外部系统写入审计（先读现状 → 写 → 再核对）</h3>
        <el-table v-if="detail.audit.length" :data="detail.audit" size="small" style="width: 100%">
          <el-table-column prop="system" label="系统" width="120" />
          <el-table-column prop="action" label="动作" width="220" />
          <el-table-column label="核对" width="70">
            <template #default="{ row }">
              <el-tag :type="row.verified ? 'success' : 'danger'" size="small">{{ row.verified ? '通过' : '未通过' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="写入前 / 后">
            <template #default="{ row }">
              <div class="mono">前：{{ JSON.stringify(row.before_data) }}</div>
              <div class="mono">后：{{ JSON.stringify(row.after_data) }}</div>
            </template>
          </el-table-column>
        </el-table>
        <div v-else class="muted">本任务未写外部系统</div>

        <h3 style="margin: 16px 0 6px">载荷</h3>
        <pre class="json">{{ pretty(detail.task.payload) }}</pre>
        <h3 style="margin: 16px 0 6px">结果</h3>
        <pre class="json">{{ pretty(detail.task.result) }}</pre>
      </div>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { api, statusTag, pretty } from '../api'

const stats = ref({})
const tasks = ref([])
const events = ref([])
const filters = reactive({ status: '', type: '' })
const drawer = ref(false)
const detail = ref(null)
const ticking = ref(false)
let timer = null

const loadTasks = async () => {
  tasks.value = await api.tasks({ status: filters.status, type: filters.type, limit: 120 })
}
const loadAll = async () => {
  try {
    stats.value = await api.dashboard()
    events.value = await api.events(40)
    await loadTasks()
  } catch (e) { /* ignore */ }
}
const tick = async () => {
  ticking.value = true
  try {
    const res = await api.tick()
    ElMessage.success(`已调度处理 ${res.processed} 个任务`)
    await loadAll()
  } finally {
    ticking.value = false
  }
}
const openTask = async (row) => {
  detail.value = await api.taskDetail(row.id)
  drawer.value = true
}

onMounted(() => {
  loadAll()
  timer = setInterval(loadAll, 2500)
})
onUnmounted(() => clearInterval(timer))
</script>
