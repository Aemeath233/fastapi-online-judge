<script setup lang="ts">
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
</script>

<template>
  <section class="home">
    <h1>FastAPI OJ</h1>
    <p>中文在线评测系统：题库、在线提交、真实沙箱评测、练习排行榜与个人 ACM 比赛。</p>
    <p v-if="store.isAuthenticated" class="hint">
      欢迎回来，{{ store.user?.nickname || store.user?.username }}。
    </p>
    <p v-else class="hint">
      <router-link to="/login">登录</router-link>
      或
      <router-link to="/register">注册</router-link>
      后开始刷题。
    </p>
    <div class="actions">
      <router-link to="/problems">
        <el-button type="primary">进入题库</el-button>
      </router-link>
      <router-link to="/contests">
        <el-button plain>浏览比赛</el-button>
      </router-link>
      <router-link to="/rankings">
        <el-button link type="primary">查看排行榜</el-button>
      </router-link>
    </div>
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

.actions {
  margin-top: 24px;
  display: flex;
  justify-content: center;
  gap: 12px;
  flex-wrap: wrap;
}
</style>
