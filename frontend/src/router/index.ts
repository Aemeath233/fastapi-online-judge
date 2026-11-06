import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: () => import('@/views/HomeView.vue') },
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue') },
    { path: '/register', name: 'register', component: () => import('@/views/RegisterView.vue') },
    { path: '/problems', name: 'problems', component: () => import('@/views/ProblemsView.vue') },
    {
      path: '/problems/:slug',
      name: 'problem-detail',
      component: () => import('@/views/ProblemDetailView.vue'),
    },
    {
      path: '/admin/problems',
      name: 'admin-problems',
      component: () => import('@/views/admin/AdminProblemsView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/problems/:id',
      name: 'admin-problem-detail',
      component: () => import('@/views/admin/AdminProblemDetailView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/settings',
      name: 'settings',
      component: () => import('@/views/SettingsView.vue'),
      meta: { requiresAuth: true },
    },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  const store = useAuthStore()
  // 首次导航恢复会话（R6）：并发导航共享同一恢复过程，网络错误重试于下一次导航
  if (store.sessionStatus === 'uninitialized' || store.sessionStatus === 'loading') {
    await store.initSession()
  }
  if (!to.meta.requiresAuth) return true
  if (!store.isAuthenticated) {
    return { name: 'login', query: { next: to.fullPath } }
  }
  if (to.meta.requiresAdmin && !store.isAdmin) {
    return { name: 'home' }
  }
  return true
})

export default router
