<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'

import { bindVerifiedEmail, getEmailStatus, getVerifiedEmail, type EmailVerification } from '@/api/auth'
import { ApiError } from '@/api/http'
import EmailCodeFields from '@/components/EmailCodeFields.vue'
import OjIcon from '@/components/OjIcon.vue'
import { useAuthStore } from '@/stores/auth'

const emit = defineEmits<{ bound: [email: string | null] }>()

const store = useAuthStore()
const email = ref<Awaited<ReturnType<typeof getVerifiedEmail>> | null>(null)
const available = ref(false)
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const notice = ref('')
const password = ref('')
const proof = ref<EmailVerification | null>(null)
let generation = 0

async function load() {
  generation += 1
  const current = generation
  email.value = null
  available.value = false
  saving.value = false
  proof.value = null
  password.value = ''
  error.value = ''
  notice.value = ''
  loading.value = !!store.user
  if (!store.user) return

  try {
    const [record, status] = await Promise.all([getVerifiedEmail(), getEmailStatus()])
    if (current !== generation) return
    email.value = record
    available.value = status.available
    emit('bound', record.email ?? null)
  } catch (cause) {
    if (current !== generation) return
    if (cause instanceof ApiError && cause.status === 401) store.expireSession()
    else error.value = '无法读取绑定状态，请重试。'
  } finally {
    if (current === generation) loading.value = false
  }
}

async function save() {
  if (saving.value || !available.value || !store.user) return
  error.value = ''
  if (!proof.value || !password.value) {
    error.value = '请填写邮箱验证码和当前密码。'
    return
  }
  const current = generation
  const body = { ...proof.value, current_password: password.value }
  saving.value = true
  try {
    const result = await store.write((csrf) =>
      current === generation ? bindVerifiedEmail(body, csrf) : Promise.resolve(null),
    )
    if (current !== generation || !result) return
    email.value = result
    password.value = ''
    proof.value = null
    notice.value = '邮箱已绑定。'
    emit('bound', result.email ?? null)
  } catch (cause) {
    if (current !== generation) return
    if (
      cause instanceof ApiError &&
      (cause.code === 'SESSION_EXPIRED' || cause.code === 'AUTH_REQUIRED')
    ) store.expireSession()
    else error.value = cause instanceof ApiError ? cause.message : '绑定失败，请重试。'
  } finally {
    if (current === generation) saving.value = false
  }
}

watch([() => store.user?.id, () => store.sessionGeneration], load, {
  immediate: true,
  flush: 'sync',
})
onBeforeUnmount(() => { generation += 1 })
</script>

<template>
  <section class="settings-card email-card">
    <header class="settings-card-head">
      <h2>邮箱与账号找回</h2>
    </header>
    <div class="settings-card-body">
      <p v-if="loading" class="loading-hint" role="status">正在读取绑定状态…</p>
      <p v-if="error" role="alert" class="form-error oj-fade-up">{{ error }}</p>
      <el-button v-if="!loading && !email && error" @click="load">重新读取</el-button>
      <p v-if="notice" class="notice-ok oj-fade-up" role="status">{{ notice }}</p>
      <div v-if="email?.email" class="bound oj-fade-up">
        <OjIcon name="check-circle" :size="16" />
        <span translate="no">{{ email.email }}</span>
        <span class="verified-pill">已验证</span>
      </div>
      <p v-else-if="email && !available" class="hint">邮箱绑定暂不可用。</p>
      <el-form v-else-if="email && available" label-position="top" @submit.prevent="save">
        <p class="hint">绑定后可用邮箱找回密码。登录仍使用用户名。</p>
        <EmailCodeFields v-model="proof" purpose="bind" :disabled="saving" />
        <el-form-item label="当前密码">
          <el-input
            v-model="password"
            name="current_password"
            type="password"
            autocomplete="current-password"
            maxlength="128"
            :disabled="saving"
            show-password
          />
        </el-form-item>
        <el-button type="primary" native-type="submit" :loading="saving" :disabled="saving">
          绑定邮箱
        </el-button>
      </el-form>
    </div>
  </section>
</template>

<style scoped>
.settings-card {
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  overflow: hidden;
}

.settings-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px 0;
}

.settings-card-head h2 {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 600;
  color: var(--ink);
}

.settings-card-body {
  padding: 16px 20px 20px;
}

.loading-hint {
  margin: 0;
  color: var(--muted);
  font-size: 13px;
}

.hint {
  margin-top: 0;
  color: var(--ink-secondary);
  font-size: 13px;
}

.form-error {
  margin: 0 0 12px;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 13px;
}

.notice-ok {
  margin: 0 0 12px;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 13px;
}

.bound {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 14px;
  border: 1px solid color-mix(in srgb, var(--accent) 28%, transparent);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-weight: 500;
  overflow-wrap: anywhere;
}

.verified-pill {
  padding: 1px 8px;
  border-radius: 999px;
  background: var(--surface);
  color: var(--accent-strong);
  font-size: 12px;
  font-weight: 600;
}
</style>
