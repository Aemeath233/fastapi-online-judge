<script setup lang="ts">
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
</script>

<template>
  <section class="home">
    <h1>FastAPI OJ</h1>
    <p>中文在线评测系统：题库、在线提交、真实沙箱评测、练习排行榜与个人 ACM 比赛。</p>
    <p v-if="store.isAuthenticated" class="hint">
      欢迎回来，{{ store.user?.nickname || store.user?.username }}。题库与排行榜正在建设中（P2/P4 阶段交付）。
    </p>
    <p v-else class="hint">
      <router-link to="/login">登录</router-link>
      或
      <router-link to="/register">注册</router-link>
      后开始刷题。
    </p>
  </section>
</template>

<style scoped>
.home {
  padding: 48px 8px;
  text-align: center;
}

.home h1 {
  font-size: 32px;
  margin-bottom: 12px;
}

.hint {
  color: #4e5969;
  margin-top: 24px;
}
</style>
