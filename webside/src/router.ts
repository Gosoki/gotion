import { createRouter, createWebHistory } from 'vue-router'
import { loadSession, session } from '@/store/session'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', component: () => import('@/views/Auth.vue'), props: { mode: 'login' }, meta: { open: true } },
    { path: '/signup', component: () => import('@/views/Auth.vue'), props: { mode: 'signup' }, meta: { open: true } },
    { path: '/reset/:token', component: () => import('@/views/Reset.vue'), props: true, meta: { open: true } },
    { path: '/invite/:token', component: () => import('@/views/Invite.vue'), props: true, meta: { open: true } },
    { path: '/s/:slug/:sub?', component: () => import('@/views/PublicPage.vue'), props: true, meta: { open: true } },
    { path: '/v/:sub', component: () => import('@/views/PublicPage.vue'), props: true, meta: { open: true } },
    { path: '/f/:id', component: () => import('@/views/FormPage.vue'), props: true, meta: { open: true } },
    {
      path: '/', component: () => import('@/layout/Shell.vue'),
      children: [
        { path: '', name: 'home', component: () => import('@/views/Home.vue') },
        { path: 'library', name: 'library', component: () => import('@/views/Library.vue') },
        { path: 'calendar', name: 'calendar', component: () => import('@/views/Calendar.vue') },
        { path: 'graph', name: 'graph', component: () => import('@/views/Graph.vue') },
        { path: 'clip', name: 'clip', component: () => import('@/views/Home.vue') },
        { path: 'p/:id', name: 'page', component: () => import('@/views/PageRoute.vue'), props: true },
      ],
    },
    { path: '/:rest(.*)*', redirect: '/' },
  ],
})

router.beforeEach(async (to) => {
  if (!session.ready) await loadSession().catch(() => { session.ready = true })
  if (session.user) return /^\/(login|signup)$/.test(to.path) ? '/' : true
  if (to.meta.open) return true
  // 未登录打开页面链接：可能是「知道链接的任何人可看」，先按公开页面试，不行再转登录
  if (to.name === 'page') return { path: `/v/${String(to.params.id)}`, query: { next: to.fullPath } }
  return { path: session.firstRun ? '/signup' : '/login', query: to.fullPath === '/' ? {} : { next: to.fullPath } }
})
