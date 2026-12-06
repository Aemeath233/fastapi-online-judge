<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import OjIcon from '@/components/OjIcon.vue'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()
const route = useRoute()

const form = reactive({ username: '', password: '' })
const loading = ref(false)

async function onSubmit() {
  if (loading.value) return
  if (!form.username || !form.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  loading.value = true
  try {
    await store.login(form.username, form.password)
    ElMessage.success('登录成功')
    const next = typeof route.query.next === 'string' ? route.query.next : '/'
    await router.replace(next)
  } catch (error) {
    if (error instanceof ApiError) {
      ElMessage.error(error.message)
    } else {
      ElMessage.error('网络错误，请稍后重试')
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <section class="auth-card oj-stagger" aria-labelledby="login-heading">
    <div class="auth-head">
      <span class="auth-emblem" aria-hidden="true">
        <OjIcon name="code" :size="20" />
      </span>
      <div>
        <h1 id="login-heading">登录</h1>
        <p class="auth-sub">继续你的练习与比赛记录</p>
      </div>
    </div>

    <el-form label-position="top" @submit.prevent="onSubmit">
      <el-form-item label="用户名">
        <el-input
          v-model="form.username"
          name="username"
          autocomplete="username"
          :spellcheck="false"
        />
      </el-form-item>
      <el-form-item label="密码">
        <el-input
          v-model="form.password"
          name="password"
          type="password"
          autocomplete="current-password"
          show-password
        />
      </el-form-item>
      <el-button
        type="primary"
        native-type="submit"
        :loading="loading"
        :disabled="loading"
        class="submit"
      >
        登录
      </el-button>
    </el-form>
    <div class="account-links">
      <span>还没有账号？ <router-link to="/register">注册</router-link></span>
      <router-link to="/forgot-password">忘记密码？</router-link>
    </div>
  </section>
</template>

<style scoped>
.auth-card {
  position: relative;
  overflow: hidden;
  max-width: 420px;
  margin: clamp(20px, 6vh, 52px) auto;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  padding: clamp(22px, 5vw, 34px);
  box-shadow: var(--shadow-md);
}

.auth-card::before {
  content: '';
  position: absolute;
  inset-block-start: 0;
  inset-inline: 0;
  height: 4px;
  background: linear-gradient(90deg, var(--accent), var(--accent-strong));
}

.auth-head {
  display: flex;
  align-items: center;
  gap: 14px;
  margin-bottom: 22px;
}

.auth-emblem {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: linear-gradient(135deg, var(--accent), var(--accent-strong));
  color: var(--on-accent);
  box-shadow: 0 6px 16px var(--accent-glow);
  flex-shrink: 0;
}

.auth-card h1 {
  margin: 0;
  font-size: 1.45rem;
  font-weight: 800;
}

.auth-sub {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 0.85rem;
}

.submit {
  width: 100%;
  min-height: 42px;
  margin-top: 6px;
}

.account-links {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 4px 16px;
  margin-top: 20px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  font-size: 14px;
  color: var(--muted);
}

.account-links a {
  display: inline-flex;
  align-items: center;
  min-height: 36px;
  font-weight: 650;
  text-decoration: none;
}

.account-links a:hover,
.account-links a:focus-visible {
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
