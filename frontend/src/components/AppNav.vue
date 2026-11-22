<script setup lang="ts">
import { useRouter } from 'vue-router'

import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

async function onLogout() {
  try {
    await store.logout()
  } finally {
    await router.push({ name: 'home' })
  }
}
</script>

<template>
  <header class="nav">
    <div class="nav-inner">
      <router-link to="/" class="brand">FastAPI OJ</router-link>
      <nav class="links">
        <router-link to="/">首页</router-link>
        <router-link to="/problems">题库</router-link>
        <router-link to="/contests">比赛</router-link>
        <router-link to="/submissions">提交</router-link>
        <router-link to="/rankings">排行榜</router-link>
        <template v-if="store.isAuthenticated">
          <router-link v-if="store.isAdmin" to="/admin/problems">管理</router-link>
          <router-link v-if="store.isAdmin" to="/admin/contests">比赛管理</router-link>
          <router-link v-if="store.isAdmin" to="/admin/users">用户管理</router-link>
          <router-link v-if="store.isAdmin" to="/admin/ops">运维</router-link>
          <router-link to="/profile">我的</router-link>
          <router-link to="/settings">设置</router-link>
          <span class="whoami">{{ store.user?.nickname || store.user?.username }}</span>
          <el-button size="small" @click="onLogout">退出登录</el-button>
        </template>
        <template v-else>
          <router-link to="/login">登录</router-link>
          <router-link to="/register">注册</router-link>
        </template>
      </nav>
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
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
}

.brand {
  font-weight: 700;
  font-size: 18px;
  color: #1f2329;
  text-decoration: none;
}

.links {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
}

.links a {
  color: #4e5969;
  text-decoration: none;
  font-size: 14px;
}

.links a.router-link-active {
  color: #165dff;
}

.whoami {
  font-size: 14px;
  color: #1f2329;
}
</style>
