import { createRouter, createWebHistory } from 'vue-router'
import Layout from './components/Layout.vue'

const routes = [
  {
    path: '/',
    component: Layout,
    children: [
      { path: '', name: 'dashboard', component: () => import('./views/Dashboard.vue'), meta: { title: '总览看板' } },
      { path: 'tasks', name: 'tasks', component: () => import('./views/Tasks.vue'), meta: { title: '任务中心' } },
      { path: 'human', name: 'human', component: () => import('./views/HumanTasks.vue'), meta: { title: '转人工' } },
      { path: 'styles', name: 'styles', component: () => import('./views/Styles.vue'), meta: { title: '款式与定价' } },
      { path: 'images', name: 'images', component: () => import('./views/ImageTasks.vue'), meta: { title: '搭配与出图' } },
      { path: 'listings', name: 'listings', component: () => import('./views/Listings.vue'), meta: { title: '上架单与合价' } },
      { path: 'contents', name: 'contents', component: () => import('./views/Contents.vue'), meta: { title: '种草与搜推素材' } },
      { path: 'orders', name: 'orders', component: () => import('./views/Orders.vue'), meta: { title: '订单审单' } },
      { path: 'inventory', name: 'inventory', component: () => import('./views/Inventory.vue'), meta: { title: '库存与采购' } },
      { path: 'returns', name: 'returns', component: () => import('./views/Returns.vue'), meta: { title: '退货管理' } },
      { path: 'reports', name: 'reports', component: () => import('./views/Reports.vue'), meta: { title: '经营报表' } },
      { path: 'ai', name: 'ai', component: () => import('./views/AiConsole.vue'), meta: { title: 'AI 中控' } },
      { path: 'mock', name: 'mock', component: () => import('./views/MockConsole.vue'), meta: { title: '演示控制台' } }
    ]
  }
]

export default createRouter({ history: createWebHistory(), routes })
