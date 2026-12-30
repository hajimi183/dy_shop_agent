<template>
  <div class="card">
    <div class="filter-bar">
      <el-select v-model="filters.mediaType" placeholder="媒体类型" clearable style="width: 130px" @change="reload">
        <el-option label="图片 IMAGE" value="IMAGE" />
        <el-option label="视频 VIDEO" value="VIDEO" />
      </el-select>
      <el-select v-model="filters.status" placeholder="状态" clearable style="width: 130px" @change="reload">
        <el-option v-for="s in ['QUEUED', 'GENERATING', 'GENERATED', 'SUCCESS', 'FAILED']" :key="s" :label="statusLabel(s)" :value="s" />
      </el-select>
      <el-input v-model="filters.styleId" placeholder="款式ID" clearable style="width: 120px" @keyup.enter="reload" />
      <el-button type="primary" @click="reload">查询</el-button>
      <span class="muted" style="margin-left: auto">每件衣服/每张模特底图先打标签 → AI 按标签与配色规则搭配 → 异步出图（主力失败自动切备选）→ AI 审图 → 裁多平台尺寸</span>
    </div>

    <el-table v-loading="loading" :data="items" size="small" @row-click="openDetail" style="cursor: pointer">
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="styleId" label="款式ID" width="80" />
      <el-table-column prop="styleName" label="款式" min-width="150" show-overflow-tooltip />
      <el-table-column prop="shotType" label="景别/镜头" width="110" />
      <el-table-column label="类型" width="80">
        <template #default="{ row }">
          <el-tag size="small" :type="row.mediaType === 'VIDEO' ? 'warning' : ''">{{ row.mediaType }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="modelPrimary" label="主力模型" width="120" />
      <el-table-column label="实际模型" width="130">
        <template #default="{ row }">
          <span :style="{ color: row.modelUsed && row.modelUsed !== row.modelPrimary ? '#d97706' : '' }">{{ row.modelUsed || '-' }}</span>
          <el-tag v-if="row.modelUsed && row.modelUsed !== row.modelPrimary" size="small" type="warning" style="margin-left: 4px">备选</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="95">
        <template #default="{ row }">
          <el-tag size="small" :type="statusType(row.status)">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="成图" width="80">
        <template #default="{ row }">
          <el-image v-if="row.imageUrl" :src="row.imageUrl" :preview-src-list="[row.imageUrl]" preview-teleported class="img-thumb" fit="cover" @click.stop />
          <span v-else class="muted">-</span>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.createdAt) }}</template>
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

    <el-dialog v-model="dialog" :title="'出图任务详情 #' + (current?.id || '')" width="720px">
      <template v-if="current">
        <el-descriptions :column="2" border size="small">
          <el-descriptions-item label="款式">{{ current.styleName }}（ID {{ current.styleId }}）</el-descriptions-item>
          <el-descriptions-item label="景别">{{ current.shotType }} / {{ current.mediaType }}</el-descriptions-item>
          <el-descriptions-item label="主力模型">{{ current.modelPrimary }}</el-descriptions-item>
          <el-descriptions-item label="实际使用">{{ current.modelUsed || '-' }}</el-descriptions-item>
          <el-descriptions-item label="状态">{{ statusLabel(current.status) }}</el-descriptions-item>
          <el-descriptions-item label="完成时间">{{ fmtTime(current.finishedAt) }}</el-descriptions-item>
          <el-descriptions-item label="提示词" :span="2">{{ current.prompt }}</el-descriptions-item>
        </el-descriptions>
        <div v-if="current.imageUrl" style="margin-top: 14px; text-align: center">
          <el-image :src="current.imageUrl" :preview-src-list="[current.imageUrl]" style="max-width: 320px; border-radius: 10px" />
        </div>
        <template v-if="current.reviewResult">
          <el-divider content-position="left">AI 审图结果</el-divider>
          <pre class="json">{{ pretty(current.reviewResult) }}</pre>
        </template>
        <template v-if="current.croppedUrls">
          <el-divider content-position="left">多平台裁图</el-divider>
          <pre class="json">{{ pretty(current.croppedUrls) }}</pre>
        </template>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const statusLabels = { QUEUED: '排队', GENERATING: '生成中', GENERATED: '已出图', SUCCESS: '已完成', FAILED: '失败' }
const statusLabel = (s) => statusLabels[s] || s
const statusType = (s) => (s === 'SUCCESS' ? 'success' : s === 'FAILED' ? 'danger' : s === 'GENERATED' ? 'primary' : 'warning')
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')
const pretty = (obj) => { try { return JSON.stringify(obj, null, 2) } catch (e) { return String(obj) } }

const filters = reactive({ mediaType: '', status: '', styleId: '' })
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(15)
const loading = ref(false)
const dialog = ref(false)
const current = ref(null)

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, size: size.value }
    if (filters.mediaType) params.mediaType = filters.mediaType
    if (filters.status) params.status = filters.status
    if (filters.styleId) params.styleId = filters.styleId
    const data = await http.get('/api/image-tasks', { params })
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
function openDetail(row) {
  current.value = row
  dialog.value = true
}

onMounted(load)
</script>
