import type { RouteLocationNormalized, Router } from 'vue-router'

const retryKey = 'oj:route-load-retry'
const assetError =
  /failed to fetch dynamically imported module|error loading dynamically imported module|importing a module script failed|unable to preload css/i

type NavigationBrowser = {
  location: Pick<Location, 'href' | 'assign'>
  sessionStorage: Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
}

/** Recover a lazy route from a removed deployment chunk, at most once per failed navigation. */
export function installRouteLoadRecovery(
  router: Router,
  notify: (message: string) => void,
  browser: NavigationBrowser = window,
): void {
  let latestTarget: RouteLocationNormalized | undefined
  let reloading = false
  router.beforeEach((to) => {
    latestTarget = to
  })
  router.afterEach((_to, _from, failure) => {
    if (failure) return
    try {
      browser.sessionStorage.removeItem(retryKey)
    } catch {
      // Blocked storage only disables automatic release recovery.
    }
  })
  router.onError((error, to) => {
    if (latestTarget !== to || reloading) return
    if (error instanceof Error && assetError.test(error.message)) {
      try {
        const current = new URL(browser.location.href)
        const target = new URL(router.resolve(to).href, current)
        if (
          target.origin === current.origin &&
          browser.sessionStorage.getItem(retryKey) !== target.href
        ) {
          browser.sessionStorage.setItem(retryKey, target.href)
          reloading = true
          browser.location.assign(target.href)
          return
        }
      } catch {
        reloading = false
      }
      notify('页面资源加载失败，请检查网络或手动刷新后重试。')
      return
    }
    notify('页面打开失败，请稍后重试。')
  })
}
