<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

const form = reactive({ username: '', nickname: '', password: '', confirm: '' })
const loading = ref(false)

async function onSubmit() {
  if (loading.value) return
  if (!form.username || !form.password) {
    ElMessage.warning('请输入用户名和密码')
    return
  }
  if (form.password.length < 8) {
    ElMessage.warning('密码至少 8 位')
    return
  }
  if (form.password !== form.confirm) {
    ElMessage.warning('两次输入的密码不一致')
    return
  }
  loading.value = true
  try {
    await store.register(
      form.username,
      form.password,
      form.nickname ? form.nickname : undefined,
    )
    ElMessage.success('注册成功，已自动登录')
    await router.push('/')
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
    <h2>注册</h2>
    <el-form label-position="top" @submit.prevent="onSubmit">
      <el-form-item label="用户名（1–32 位字母、数字、_ 或 -，注册后不可修改）">
        <el-input v-model="form.username" autocomplete="username" placeholder="用户名" />
      </el-form-item>
      <el-form-item label="昵称（可选，默认与用户名相同）">
        <el-input v-model="form.nickname" autocomplete="nickname" placeholder="昵称" />
      </el-form-item>
      <el-form-item label="密码（至少 8 位）">
        <el-input
          v-model="form.password"
          type="password"
          autocomplete="new-password"
          placeholder="密码"
          show-password
        />
      </el-form-item>
      <el-form-item label="确认密码">
        <el-input
          v-model="form.confirm"
          type="password"
          autocomplete="new-password"
          placeholder="再次输入密码"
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
        注册
      </el-button>
    </el-form>
    <p class="switch">
      已有账号？
      <router-link to="/login">去登录</router-link>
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
