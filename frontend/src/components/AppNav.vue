<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

const accountMenu = ref<HTMLDetailsElement | null>(null)
const adminMenu = ref<HTMLDetailsElement | null>(null)
const loggingOut = ref(false)

const displayName = () => store.user?.nickname || store.user?.username || '账号'

function closeMenus(): void {
  accountMenu.value?.removeAttribute('open')
  adminMenu.value?.removeAttribute('open')
}

async function onLogout(): Promise<void> {
  if (loggingOut.value) return
  closeMenus()
  loggingOut.value = true
  try {
    const loggedOut = await store.logout()
    if (!loggedOut) return
    await router.push({ name: 'home' })
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '退出失败，请稍后重试')
  } finally {
    loggingOut.value = false
  }
}
</script>

<template>
  <header class="nav">
    <div class="nav-inner">
      <router-link to="/" class="brand">FastAPI OJ</router-link>

      <nav class="links" aria-label="主导航">
        <router-link to="/problems">题库</router-link>
        <router-link to="/contests">比赛</router-link>
        <router-link to="/submissions">提交记录</router-link>
        <router-link to="/rankings">排行榜</router-link>
      </nav>

      <div class="account">
        <template v-if="store.isAuthenticated">
          <details v-if="store.isAdmin" ref="adminMenu" class="menu">
            <summary class="menu-trigger">管理</summary>
            <div class="menu-panel" @click="closeMenus">
              <router-link to="/admin/problems">题目管理</router-link>
              <router-link to="/admin/contests">比赛管理</router-link>
              <router-link to="/admin/users">用户管理</router-link>
              <router-link to="/admin/ops">运维</router-link>
            </div>
          </details>

          <details ref="accountMenu" class="menu" @keydown.esc="closeMenus">
            <summary class="menu-trigger whoami" :title="displayName()">
              {{ displayName() }}
            </summary>
            <div class="menu-panel" @click="closeMenus">
              <router-link to="/profile">个人中心</router-link>
              <router-link to="/settings">账号设置</router-link>
              <button type="button" class="logout" :disabled="loggingOut" @click="onLogout">
                {{ loggingOut ? '退出中…' : '退出登录' }}
              </button>
            </div>
          </details>
        </template>
        <template v-else>
          <router-link to="/login" class="login-link">登录</router-link>
          <router-link to="/register" class="register-link">注册</router-link>
        </template>
      </div>
    </div>
  </header>
</template>

<style scoped>
.nav {
  background: #fff;
  border-bottom: 1px solid #e5e6eb;
}

.nav-inner {
  max-width: 1100px;
  margin: 0 auto;
  padding: 8px 16px;
  min-height: 56px;
  box-sizing: border-box;
  display: flex;
  align-items: center;
  gap: 12px 20px;
  flex-wrap: wrap;
}

.brand {
  font-weight: 700;
  font-size: 18px;
  color: #1f2329;
  text-decoration: none;
  white-space: nowrap;
}

.links {
  display: flex;
  align-items: center;
  gap: 16px;
  flex: 1;
  flex-wrap: wrap;
}

.links a,
.account a,
.menu-trigger {
  color: #4e5969;
  text-decoration: none;
  font-size: 14px;
}

.links a:hover,
.account a:hover,
.menu-trigger:hover {
  color: #165dff;
}

.links a.router-link-active {
  color: #165dff;
  font-weight: 600;
}

.account {
  display: flex;
  align-items: center;
  gap: 12px;
  margin-left: auto;
  flex-wrap: wrap;
}

.login-link,
.register-link {
  white-space: nowrap;
}

.menu {
  position: relative;
}

.menu > summary {
  list-style: none;
  cursor: pointer;
  padding: 6px 8px;
  border-radius: 6px;
}

.menu > summary::-webkit-details-marker {
  display: none;
}

.menu > summary:hover,
.menu[open] > summary {
  background: #f2f3f5;
}

.whoami {
  display: inline-block;
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: middle;
}

.menu-panel {
  position: absolute;
  right: 0;
  top: calc(100% + 4px);
  min-width: 140px;
  background: #fff;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  box-shadow: 0 6px 18px rgb(31 35 41 / 12%);
  padding: 6px;
  z-index: 20;
  display: flex;
  flex-direction: column;
}

.menu-panel a,
.menu-panel .logout {
  display: block;
  padding: 8px 10px;
  border-radius: 6px;
  text-align: left;
  color: #1f2329;
  text-decoration: none;
  font-size: 14px;
  background: transparent;
  border: 0;
  cursor: pointer;
}

.menu-panel a:hover,
.menu-panel .logout:hover {
  background: #f2f3f5;
}

.logout:disabled {
  color: #86909c;
  cursor: default;
}

@media (max-width: 640px) {
  .nav-inner {
    gap: 8px 12px;
  }

  .links {
    order: 3;
    width: 100%;
    flex-basis: 100%;
    gap: 12px;
  }

  .account {
    margin-left: auto;
  }

  .whoami {
    max-width: 120px;
  }
}
</style>
