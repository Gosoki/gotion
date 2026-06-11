import { createRouter, createWebHashHistory } from 'vue-router'
import TablePage from '@/views/TablePage.vue'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    { path: '/', redirect: '/table' },
    { path: '/table', component: TablePage },
    { path: '/table/:id', component: TablePage },
  ],
})

export default router
