<template>
  <div class="card">
    <div class="filter-bar">
      <el-select v-model="filters.status" placeholder="状态" clearable style="width: 130px" @change="reload">
        <el-option label="待发布" value="PENDING" />
        <el-option label="已发布" value="PUBLISHED" />
      </el-select>
      <el-input v-model="filters.keyword" placeholder="内容号 / 标题 / 款式" clearable style="width: 230px" @keyup.enter="reload" />
      <el-button type="primary" @click="reload">查询</el-button>
      <el-button type="success" @click="openCreate">新建种草 / 搜推内容单</el-button>
      <span class="muted" style="margin-left: auto">运营选好内容方向，标题/正文/配图由系统生成并发布</span>
    </div>

    <el-table v-loading="loading" :data="items" size="small">
      <el-table-column prop="id" label="ID" width="75" />
      <el-table-column prop="contentNo" label="内容单号" width="150" />
      <el-table-column prop="contentType" label="类型" width="100">
        <template #default="{ row }">
          <el-tag size="small" :type="row.contentType === 'SEEDING' ? 'success' : 'warning'">{{ row.contentType === 'SEEDING' ? '种草图文' : '搜推素材' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="shopName" label="店铺" width="115" />
      <el-table-column prop="styleName" label="款式" min-width="140" show-overflow-tooltip />
      <el-table-column prop="title" label="生成标题" min-width="220" show-overflow-tooltip />
      <el-table-column prop="brief" label="内容方向" min-width="180" show-overflow-tooltip />
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="row.status === 'PUBLISHED' ? 'success' : 'warning'">{{ row.status === 'PUBLISHED' ? '已发布' : '待发布' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="createdBy" label="创建人" width="105" />
      <el-table-column label="发布时间" width="155">
        <template #default="{ row }">{{ fmtTime(row.publishedAt) }}</template>
      </el-table-column>
    </el-table>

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

    <el-dialog v-model="dialog" title="新建种草 / 搜推内容单" width="520px">
      <el-form label-width="100px">
        <el-form-item label="店铺">
          <el-select v-model="form.shopId" placeholder="选择店铺" style="width: 100%">
            <el-option v-for="s in shops" :key="s.id" :label="s.name + '（' + s.platform + '）'" :value="s.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="款式">
          <el-select v-model="form.styleId" placeholder="选择款式" filterable style="width: 100%">
            <el-option v-for="st in styles" :key="st.id" :label="st.name + '（' + st.styleNo + '）'" :value="st.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="内容类型">
          <el-select v-model="form.contentType" style="width: 100%">
            <el-option label="种草图文（SEEDING）" value="SEEDING" />
            <el-option label="搜推素材（SEARCH_PUSH）" value="SEARCH_PUSH" />
          </el-select>
        </el-form-item>
        <el-form-item label="内容方向">
          <el-input v-model="form.brief" type="textarea" :rows="3" placeholder="例如：突出显瘦、百搭、通勤场景" />
        </el-form-item>
        <el-form-item label="创建人">
          <el-select v-model="form.createdBy" style="width: 100%">
            <el-option label="运营人工（HUMAN）" value="HUMAN" />
            <el-option label="AI 员工（AI_EMPLOYEE）" value="AI_EMPLOYEE" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialog = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="submit">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'

const filters = reactive({ status: '', keyword: '' })
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(15)
const loading = ref(false)
const dialog = ref(false)
const creating = ref(false)
const shops = ref([])
const styles = ref([])
const form = reactive({ shopId: null, styleId: null, contentType: 'SEEDING', brief: '', createdBy: 'HUMAN' })
const fmtTime = (t) => (t ? String(t).replace('T', ' ').slice(0, 19) : '-')

async function load() {
  loading.value = true
  try {
    const params = { page: page.value, size: size.value }
    if (filters.status) params.status = filters.status
    if (filters.keyword) params.keyword = filters.keyword
    const data = await http.get('/api/contents', { params })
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
async function openCreate() {
  form.shopId = shops.value[0]?.id || null
  form.styleId = null
  form.contentType = 'SEEDING'
  form.brief = ''
  form.createdBy = 'HUMAN'
  try {
    const [ready, onSale] = await Promise.all([
      http.get('/api/styles', { params: { status: 'CONTENT_READY', page: 1, size: 100 } }),
      http.get('/api/styles', { params: { status: 'ON_SALE', page: 1, size: 100 } })
    ])
    styles.value = [...(ready.items || []), ...(onSale.items || [])]
  } catch (e) {
    styles.value = []
  }
  dialog.value = true
}
async function submit() {
  if (!form.shopId || !form.styleId) {
    ElMessage.warning('请选择店铺和款式')
    return
  }
  creating.value = true
  try {
    const content = await http.post('/api/contents', { ...form })
    ElMessage.success('内容单已创建：' + content.contentNo)
    dialog.value = false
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
