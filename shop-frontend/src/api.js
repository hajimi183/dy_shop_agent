import axios from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({ baseURL: '/api', timeout: 120000 })

http.interceptors.response.use(
  (res) => res.data,
  (err) => {
    const msg = err?.response?.data?.message || err?.response?.data?.error || err.message || '请求失败'
    ElMessage.error(msg)
    return Promise.reject(err)
  }
)

export const api = {
  dashboard: () => http.get('/dashboard'),
  tasks: (params) => http.get('/tasks', { params }),
  taskDetail: (id) => http.get(`/tasks/${id}`),
  events: (limit = 40) => http.get('/events', { params: { limit } }),
  tick: () => http.post('/scheduler/tick'),
  rules: () => http.get('/rules'),
  saveRule: (key, value) => http.put(`/rules/${key}`, { value }),
  cards: () => http.get('/cards'),
  resolveCard: (id, resolution) => http.post(`/cards/${id}/resolve`, { resolution }),
  approvals: () => http.get('/approvals'),
  decideApproval: (id, approved) => http.post(`/approvals/${id}/decide`, { approved }),
  memory: () => http.get('/memory'),
  reports: (date) => http.get('/reports', { params: date ? { date } : {} }),
  products: () => http.get('/products'),
  productDetail: (id) => http.get(`/products/${id}`),
  titles: () => http.get('/titles'),
  sheets: () => http.get('/sheets'),
  orders: () => http.get('/orders'),
  touchOrder: (id) => http.post(`/orders/${id}/touch`),
  purchaseSuggestions: () => http.get('/purchase-suggestions'),
  purchaseOrders: () => http.get('/purchase-orders'),
  returns: () => http.get('/returns'),
  finderJobs: () => http.get('/finder/jobs'),
  collectFinder: (body) => http.post('/finder/collect', body),
  videos: () => http.get('/videos'),
  devTickets: () => http.get('/dev/tickets'),
  createDevTicket: (body) => http.post('/dev/tickets', body),
  shifts: () => http.get('/shifts'),
  schedules: () => http.get('/schedules'),
  // 演示触发
  triggerSource: () => http.post('/trigger/source'),
  triggerTerms: () => http.post('/trigger/terms'),
  triggerReport: (body = {}) => http.post('/trigger/report', body),
  triggerTitle: (product_id) => http.post('/trigger/title', { product_id }),
  triggerOutfit: (product_id) => http.post('/trigger/outfit', { product_id }),
  triggerVideo: (body) => http.post('/trigger/video', body),
  triggerListing: (body) => http.post('/trigger/listing', body),
  triggerOrder: (body = {}) => http.post('/trigger/order', body),
  triggerPurchase: () => http.post('/trigger/purchase'),
  triggerReturn: () => http.post('/trigger/return'),
  triggerFinder: (body = {}) => http.post('/trigger/finder', body),
  triggerShift: () => http.post('/trigger/shift'),
  triggerInspect: () => http.post('/trigger/inspect'),
  triggerFakeFailures: () => http.post('/trigger/fake-failures')
}

export const statusTag = (status) => {
  const map = {
    queued: { type: 'info', text: '排队中' },
    running: { type: 'primary', text: '执行中' },
    succeeded: { type: 'success', text: '已完成' },
    failed: { type: 'danger', text: '失败' },
    manual: { type: 'warning', text: '转人工' }
  }
  return map[status] || { type: 'info', text: status }
}

export const pretty = (v) => JSON.stringify(v ?? {}, null, 2)
