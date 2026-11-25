<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { getEmailStatus, type EmailVerification } from '@/api/auth'
import { ApiError } from '@/api/http'
import EmailCodeFields from '@/components/EmailCodeFields.vue'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

const form = reactive({ username: '', nickname: '', password: '', confirm: '' })
const loading = ref(false)
const mail = ref<Awaited<ReturnType<typeof getEmailStatus>> | null>(null)
const checkingMail = ref(false)
const proof = ref<EmailVerification | null>(null)
const errorMessage = ref('')
let disposed = false

async function loadMail() {
  if (checkingMail.value) return
  checkingMail.value = true
  try {
    const result = await getEmailStatus()
    if (!disposed) mail.value = result
  } catch {
    if (!disposed) mail.value = null
  } finally {
    checkingMail.value = false
  }
}
onMounted(loadMail)
onBeforeUnmount(() => { disposed = true })

async function onSubmit() {
  if (loading.value || !mail.value || (mail.value.verification_required && !mail.value.available)) {
    return
  }
  errorMessage.value = ''
  if (mail.value.verification_required && !proof.value) {
    errorMessage.value = '请先获取并填写邮箱验证码。'
    return
  }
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
    const registered = await store.register(
      form.username,
      form.password,
      form.nickname ? form.nickname : undefined,
      proof.value ?? undefined,
      () => !disposed,
    )
    if (disposed || registered === null) return
    ElMessage.success('注册成功，已自动登录')
    await router.push('/')
  } catch (error) {
    if (!disposed) {
      errorMessage.value = error instanceof ApiError ? error.message : '网络错误，请稍后重试'
    }
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="auth-card">
    <h2>注册</h2>
    <p v-if="checkingMail" role="status">正在检查注册方式…</p>
    <p v-else-if="!mail" role="alert">
      无法读取注册方式。
      <el-button text @click="loadMail">重试</el-button>
    </p>
    <p v-else-if="mail.verification_required && !mail.available" role="alert">
      邮箱注册暂不可用，请稍后再试。
    </p>
    <p v-if="errorMessage" role="alert" class="form-error">{{ errorMessage }}</p>
    <el-form label-position="top" @submit.prevent="onSubmit">
      <el-form-item label="用户名（1–32 位字母、数字、_ 或 -，注册后不可修改）">
        <el-input
          v-model="form.username"
          name="username"
          autocomplete="username"
          :spellcheck="false"
          placeholder="用户名"
          :disabled="loading"
        />
      </el-form-item>
      <el-form-item label="昵称（可选，默认与用户名相同）">
        <el-input
          v-model="form.nickname"
          name="nickname"
          autocomplete="nickname"
          placeholder="昵称"
          :disabled="loading"
        />
      </el-form-item>
      <el-form-item label="密码（至少 8 位）">
        <el-input
          v-model="form.password"
          name="password"
          type="password"
          autocomplete="new-password"
          :disabled="loading"
          placeholder="密码"
          show-password
        />
      </el-form-item>
      <el-form-item label="确认密码">
        <el-input
          v-model="form.confirm"
          name="confirm_password"
          type="password"
          autocomplete="new-password"
          :disabled="loading"
          placeholder="再次输入密码"
          show-password
        />
      </el-form-item>
      <EmailCodeFields
        v-if="mail?.verification_required && mail.available"
        v-model="proof"
        purpose="register"
        :disabled="loading"
      />
      <el-button
        type="primary"
        native-type="submit"
        :loading="loading"
        :disabled="loading || !mail || (mail.verification_required && !mail.available)"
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
  background: var(--surface);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  padding: clamp(18px, 5vw, 32px);
}

.auth-card h2 {
  margin: 0 0 16px;
  font-size: 22px;
}

.submit {
  width: 100%;
}

.form-error {
  color: var(--danger);
}

.switch {
  margin-top: 16px;
  font-size: 14px;
  color: #4e5969;
}
</style>
