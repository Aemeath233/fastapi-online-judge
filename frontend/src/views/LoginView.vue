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
    await router.push(next)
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
  <div class="auth-card">
    <h2>登录</h2>
    <el-form label-position="top" @submit.prevent="onSubmit">
      <el-form-item label="用户名">
        <el-input v-model="form.username" autocomplete="username" placeholder="用户名" />
      </el-form-item>
      <el-form-item label="密码">
        <el-input
          v-model="form.password"
          type="password"
          autocomplete="current-password"
          placeholder="密码"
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
    <p class="switch">
      还没有账号？
      <router-link to="/register">去注册</router-link>
      <br />
      <router-link to="/forgot-password">忘记密码？</router-link>
      <br />
      <router-link to="/reset-password">使用管理员重置凭据</router-link>
    </p>
  </div>
</template>

<style scoped>
.auth-card {
  max-width: 400px;
  margin: 40px auto;
  background: #fff;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  padding: 28px 32px;
}

.auth-card h2 {
  margin: 0 0 16px;
  font-size: 22px;
}

.submit {
  width: 100%;
}

.switch {
  margin-top: 16px;
  font-size: 14px;
  color: #4e5969;
}
</style>
