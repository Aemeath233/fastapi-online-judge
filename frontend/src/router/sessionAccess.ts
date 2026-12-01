import type { RouteLocationNormalized } from 'vue-router'

export function sessionRedirect(
  route: RouteLocationNormalized,
  session: { isAuthenticated: boolean; isAdmin: boolean },
) {
  if (route.name === 'login' && session.isAuthenticated) return { name: 'home' }
  if (!route.meta.requiresAuth) return
  if (!session.isAuthenticated) return { name: 'login', query: { next: route.fullPath } }
  if (route.meta.requiresAdmin && !session.isAdmin) return { name: 'home' }
}
