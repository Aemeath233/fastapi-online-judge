<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import OjIcon from '@/components/OjIcon.vue'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

const form = reactive({ token: '', newPassword: '', confirmPassword: '' })
const submitting = ref(false)
const errorMessage = ref('')

function validate(): string | null {
  const token = form.token.trim()
  if (token.length < 16 || token.length > 256) {
    return '重置凭据长度须为 16–256 个字符'
  }
  if (form.newPassword.length < 8 || form.newPassword.length > 128) {
    return '新密码长度须为 8–128 个字符'
  }
  if (form.newPassword !== form.confirmPassword) {
    return '两次输入的新密码不一致'
  }
  return null
}

async function onSubmit(): Promise<void> {
  if (submitting.value) return
  errorMessage.value = ''
  const message = validate()
  if (message) {
    errorMessage.value = message
    return
  }
  submitting.value = true
  try {
    await store.resetPassword(form.token.trim(), form.newPassword)
    form.token = ''
    form.newPassword = ''
    form.confirmPassword = ''
    ElMessage.success('密码已重置，请使用新密码登录')
    await router.push({ name: 'login' })
  } catch (error) {
    if (error instanceof ApiError) {
      // 服务端错误信息不包含凭据或密码；422 表示凭据已用、过期或无效。
      errorMessage.value = error.message
    } else {
      errorMessage.value = '网络错误，请稍后重试'
    }
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <div class="auth-card oj-stagger">
    <div class="auth-head">
      <span class="auth-emblem" aria-hidden="true">
        <OjIcon name="shield" :size="20" />
      </span>
      <div>
        <h2>重置密码</h2>
        <p class="auth-sub">使用管理员发放的一次性重置凭据</p>
      </div>
    </div>

    <p class="hint">
      粘贴管理员发放的一次性重置凭据，并设置新密码。凭据成功使用后立即失效，账号的全部旧会话都会退出。
    </p>

    <el-alert
      v-if="errorMessage"
      type="error"
      :closable="false"
      :title="errorMessage"
      class="error"
    />

    <el-form label-position="top" @submit.prevent="onSubmit">
      <el-form-item label="重置凭据">
        <el-input
          v-model="form.token"
          type="textarea"
          :rows="3"
          maxlength="256"
          show-word-limit
          autocomplete="one-time-code"
          placeholder="粘贴一次性重置凭据"
        />
      </el-form-item>
      <el-form-item label="新密码（8–128 个字符）">
        <el-input
          v-model="form.newPassword"
          type="password"
          maxlength="128"
          show-password
          autocomplete="new-password"
          placeholder="新密码"
        />
      </el-form-item>
      <el-form-item label="确认新密码">
        <el-input
          v-model="form.confirmPassword"
          type="password"
          maxlength="128"
          show-password
          autocomplete="new-password"
          placeholder="再次输入新密码"
        />
      </el-form-item>
      <el-button type="primary" native-type="submit" :loading="submitting" class="submit">
        重置密码
      </el-button>
    </el-form>

    <p class="switch">
      想起密码了？
      <router-link to="/login">返回登录</router-link>
      <br />
      未持有凭据请联系管理员。
    </p>
  </div>
</template>

<style scoped>
.auth-card {
  position: relative;
  overflow: hidden;
  max-width: 460px;
  margin: clamp(20px, 5vh, 48px) auto;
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

.auth-card h2 {
  margin: 0;
  font-size: 1.45rem;
  font-weight: 800;
}

.auth-sub {
  margin: 3px 0 0;
  color: var(--muted);
  font-size: 0.85rem;
}

.hint {
  margin: 0 0 16px;
  color: var(--muted);
  font-size: 0.875rem;
  line-height: 1.6;
}

.error {
  margin-bottom: 16px;
}

.submit {
  width: 100%;
  min-height: 42px;
}

.switch {
  margin-top: 18px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  font-size: 14px;
  color: var(--muted);
  line-height: 1.8;
}

.switch a {
  font-weight: 650;
  text-decoration: none;
}

.switch a:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}
</style>
