<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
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
  <section class="auth-card" aria-labelledby="login-heading">
    <h1 id="login-heading">登录</h1>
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
  max-width: 400px;
  margin: 40px auto;
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: clamp(18px, 5vw, 32px);
}

.auth-card h1 {
  margin: 0 0 16px;
  font-size: 22px;
}

.submit {
  width: 100%;
}

.account-links {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 4px 16px;
  margin-top: 20px;
  padding-top: 10px;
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
}
</style>
