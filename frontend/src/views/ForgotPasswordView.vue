<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { getEmailStatus, type EmailVerification } from '@/api/auth'
import { ApiError } from '@/api/http'
import EmailCodeFields from '@/components/EmailCodeFields.vue'
import OjIcon from '@/components/OjIcon.vue'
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
  <section class="auth-card oj-stagger" aria-labelledby="forgot-heading">
    <div class="auth-head">
      <span class="auth-emblem" aria-hidden="true">
        <OjIcon name="shield" :size="20" />
      </span>
      <div>
        <h1 id="forgot-heading">找回密码</h1>
        <p class="auth-sub">通过已验证邮箱重置账号密码</p>
      </div>
    </div>

    <p class="hint">使用账号已验证的邮箱。密码更新后，账号的旧会话都会退出。</p>
    <p v-if="mailStatus === 'loading'" class="status-hint" role="status">正在检查邮件服务…</p>
    <p v-if="mailStatus === 'unavailable'" class="status-hint" role="alert">邮箱找回暂不可用。</p>
    <p v-if="mailStatus === 'error'" class="status-hint" role="alert">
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
      <el-button type="primary" native-type="submit" :loading="submitting" :disabled="submitting" class="submit">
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
  position: relative;
  overflow: hidden;
  max-width: 460px;
  margin: clamp(20px, 5vh, 48px) auto;
  padding: clamp(22px, 5vw, 34px);
  border: 1px solid var(--line);
  border-radius: var(--radius-lg);
  background: var(--surface);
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
  margin-bottom: 14px;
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

h1 {
  margin: 0;
  font-size: 1.45rem;
  font-weight: 800;
}

.auth-sub {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 0.85rem;
}

.hint,
.status-hint {
  color: var(--muted);
  font-size: 0.875rem;
  line-height: 1.6;
}

.form-error {
  color: var(--danger);
}

.submit {
  width: 100%;
  min-height: 42px;
}

.links {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px 16px;
  margin-top: 20px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  font-size: 14px;
}

.links a {
  font-weight: 650;
  text-decoration: none;
}

.links a:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
