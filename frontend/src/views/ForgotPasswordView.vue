<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { getEmailStatus, type EmailVerification } from '@/api/auth'
import { ApiError } from '@/api/http'
import EmailCodeFields from '@/components/EmailCodeFields.vue'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const store = useAuthStore()
const proof = ref<EmailVerification | null>(null)
const password = ref('')
const confirmation = ref('')
const error = ref('')
const mailStatus = ref<'loading' | 'available' | 'unavailable' | 'error'>('loading')
const submitting = ref(false)
let disposed = false

async function checkMail() {
  mailStatus.value = 'loading'
  try {
    const result = await getEmailStatus()
    if (!disposed) mailStatus.value = result.available ? 'available' : 'unavailable'
  } catch {
    if (!disposed) mailStatus.value = 'error'
  }
}
void checkMail()

watch(() => store.sessionGeneration, () => {
  password.value = ''
  confirmation.value = ''
  error.value = ''
}, { flush: 'sync' })

async function reset() {
  if (submitting.value || mailStatus.value !== 'available') return
  error.value = ''
  if (!proof.value) {
    error.value = '请先获取并填写邮箱验证码。'
    return
  }
  if (password.value.length < 8 || password.value.length > 128) {
    error.value = '新密码长度须为 8–128 个字符。'
    return
  }
  if (password.value !== confirmation.value) {
    error.value = '两次输入的新密码不一致。'
    return
  }
  submitting.value = true
  try {
    if (!await store.resetEmailPassword(proof.value, password.value, () => !disposed) || disposed) {
      return
    }
    ElMessage.success('密码已重置，请用新密码登录')
    await router.push({ name: 'login' })
  } catch (cause) {
    if (!disposed) error.value = cause instanceof ApiError ? cause.message : '重置失败，请重试。'
  } finally {
    submitting.value = false
  }
}

onBeforeUnmount(() => { disposed = true })
</script>

<template>
  <section class="auth-card" aria-labelledby="forgot-heading">
    <h1 id="forgot-heading">找回密码</h1>
    <p class="hint">使用账号已验证的邮箱。密码更新后，账号的旧会话都会退出。</p>
    <p v-if="mailStatus === 'loading'" role="status">正在检查邮件服务…</p>
    <p v-if="mailStatus === 'unavailable'" role="alert">邮箱找回暂不可用。</p>
    <p v-if="mailStatus === 'error'" role="alert">
      邮件服务状态读取失败。
      <el-button text @click="checkMail">重试</el-button>
    </p>
    <el-form v-if="mailStatus === 'available'" label-position="top" @submit.prevent="reset">
      <EmailCodeFields v-model="proof" purpose="reset" :disabled="submitting" />
      <el-form-item label="新密码（8–128 个字符）">
        <el-input
          v-model="password"
          name="new_password"
          type="password"
          autocomplete="new-password"
          maxlength="128"
          :disabled="submitting"
        />
      </el-form-item>
      <el-form-item label="确认新密码">
        <el-input
          v-model="confirmation"
          name="confirm_password"
          type="password"
          autocomplete="new-password"
          maxlength="128"
          :disabled="submitting"
        />
      </el-form-item>
      <p v-if="error" role="alert" class="form-error">{{ error }}</p>
      <el-button type="primary" native-type="submit" :loading="submitting" :disabled="submitting">
        重置密码
      </el-button>
    </el-form>
    <div class="links">
      <router-link to="/login">返回登录</router-link>
      <router-link to="/reset-password">使用管理员重置凭据</router-link>
    </div>
  </section>
</template>

<style scoped>
.auth-card {
  max-width: 440px;
  margin: 40px auto;
  padding: clamp(18px, 5vw, 32px);
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  background: var(--el-bg-color);
}

h1 {
  margin: 0;
  font-size: 22px;
}

.hint {
  color: var(--el-text-color-regular);
  line-height: 1.6;
}

.form-error {
  color: var(--danger);
}

.links {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin-top: 20px;
}
</style>
