<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'

import { bindVerifiedEmail, getEmailStatus, getVerifiedEmail, type EmailVerification } from '@/api/auth'
import { ApiError } from '@/api/http'
import EmailCodeFields from '@/components/EmailCodeFields.vue'
import { useAuthStore } from '@/stores/auth'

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
  <el-card>
    <template #header>邮箱与账号找回</template>
    <p v-if="loading" role="status">正在读取绑定状态…</p>
    <p v-if="error" role="alert" class="form-error">{{ error }}</p>
    <el-button v-if="!loading && !email && error" @click="load">重新读取</el-button>
    <p v-if="notice" role="status">{{ notice }}</p>
    <p v-if="email?.email" class="bound"><span translate="no">{{ email.email }}</span> · 已验证</p>
    <p v-else-if="email && !available">邮箱绑定暂不可用。</p>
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
  </el-card>
</template>

<style scoped>
.hint {
  margin-top: 0;
  color: var(--el-text-color-regular);
}

.form-error {
  color: var(--danger);
}

.bound {
  overflow-wrap: anywhere;
}
</style>
