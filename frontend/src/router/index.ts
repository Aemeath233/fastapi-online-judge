import { ElMessage } from 'element-plus'
import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import { installRouteLoadRecovery } from './loadRecovery'
import { sessionRedirect } from './sessionAccess'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: () => import('@/views/HomeView.vue') },
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue') },
    { path: '/register', name: 'register', component: () => import('@/views/RegisterView.vue') },
    {
      path: '/forgot-password',
      name: 'forgot-password',
      component: () => import('@/views/ForgotPasswordView.vue'),
    },
    {
      path: '/reset-password',
      name: 'reset-password',
      component: () => import('@/views/ResetPasswordView.vue'),
    },
    { path: '/problems', name: 'problems', component: () => import('@/views/ProblemsView.vue') },
    {
      path: '/problems/:slug',
      name: 'problem-detail',
      component: () => import('@/views/ProblemDetailView.vue'),
      meta: { fullWidth: true },
    },
    {
      path: '/problems/featured/lists/:listId?',
      name: 'featured-lists',
      component: () => import('@/views/FeaturedListsView.vue'),
    },
    {
      path: '/submissions',
      name: 'submissions',
      component: () => import('@/views/SubmissionListView.vue'),
    },
    {
      path: '/submissions/:id',
      name: 'submission-detail',
      component: () => import('@/views/SubmissionDetailView.vue'),
    },
    {
      path: '/rankings',
      name: 'rankings',
      component: () => import('@/views/LeaderboardView.vue'),
    },
    {
      path: '/contests',
      name: 'contests',
      component: () => import('@/views/ContestsView.vue'),
    },
    {
      path: '/contests/:id',
      name: 'contest-detail',
      component: () => import('@/views/ContestDetailView.vue'),
    },
    {
      path: '/contests/:id/problems/:label',
      name: 'contest-problem',
      component: () => import('@/views/ContestProblemView.vue'),
      meta: { fullWidth: true },
    },
    {
      path: '/contests/:id/standings',
      name: 'contest-standings',
      component: () => import('@/views/ContestStandingsView.vue'),
    },
    {
      path: '/contests/:id/submissions',
      name: 'contest-submissions',
      component: () => import('@/views/ContestSubmissionsView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/contests/:id/submissions/:submissionId',
      name: 'contest-submission-detail',
      component: () => import('@/views/ContestSubmissionDetailView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/profile',
      name: 'profile',
      component: () => import('@/views/ProfileView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/profile/problem-lists/:listId?',
      name: 'study-lists',
      component: () => import('@/views/StudyListsView.vue'),
      meta: { requiresAuth: true },
    },
    {
      path: '/users/:username',
      name: 'user-profile',
      component: () => import('@/views/ProfileView.vue'),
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
      path: '/admin/problem-lists',
      name: 'admin-featured-lists',
      component: () => import('@/views/admin/AdminFeaturedListsView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/contests',
      name: 'admin-contests',
      component: () => import('@/views/admin/AdminContestsView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/contests/:id',
      name: 'admin-contest-detail',
      component: () => import('@/views/admin/AdminContestDetailView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/users',
      name: 'admin-users',
      component: () => import('@/views/admin/AdminUsersView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/settings',
      name: 'admin-settings',
      component: () => import('@/views/admin/AdminSettingsView.vue'),
      meta: { requiresAuth: true, requiresAdmin: true },
    },
    {
      path: '/admin/ops',
      name: 'admin-ops',
      component: () => import('@/views/admin/AdminOpsView.vue'),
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

installRouteLoadRecovery(router, (message) => ElMessage.error(message))
router.beforeEach(async (to) => {
  const store = useAuthStore()
  // 首次导航恢复会话（R6）：并发导航共享同一恢复过程，网络错误重试于下一次导航
  if (store.sessionStatus === 'uninitialized' || store.sessionStatus === 'loading') {
    await store.initSession()
  }
  return sessionRedirect(to, store)
})

export default router
