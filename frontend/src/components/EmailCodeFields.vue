<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'

import { requestEmailCode, type EmailPurpose, type EmailVerification } from '@/api/auth'
import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const props = defineProps<{ purpose: EmailPurpose; disabled?: boolean }>()
const proof = defineModel<EmailVerification | null>({ required: true })
const store = useAuthStore()

const email = ref('')
const code = ref('')
const challengeId = ref('')
const sending = ref(false)
const remaining = ref(0)
const feedback = ref('')
const error = ref('')
let generation = 0
let timer: ReturnType<typeof setInterval> | undefined

function stopTimer() {
  if (timer !== undefined) clearInterval(timer)
  timer = undefined
}

function startCooldown(seconds: number) {
  stopTimer()
  const deadline = Date.now() + seconds * 1000
  remaining.value = seconds
  timer = setInterval(() => {
    remaining.value = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
    if (remaining.value === 0) {
      stopTimer()
      feedback.value = '现在可以重新发送验证码。'
    }
  }, 250)
}

function clearChallenge() {
  generation += 1
  challengeId.value = ''
  code.value = ''
  sending.value = false
  remaining.value = 0
  feedback.value = ''
  error.value = ''
  stopTimer()
}

watch(() => email.value.trim(), clearChallenge, { flush: 'sync' })
watch(() => store.sessionGeneration, clearChallenge, { flush: 'sync' })
watch([challengeId, code], () => {
  proof.value = challengeId.value && /^[0-9]{8}$/.test(code.value.trim())
    ? { email: email.value.trim(), challenge_id: challengeId.value, code: code.value.trim() }
    : null
}, { flush: 'sync' })

async function send() {
  if (props.disabled || sending.value || remaining.value > 0) return
  const address = email.value.trim()
  error.value = ''
  feedback.value = ''
  if (!address.includes('@')) {
    error.value = '请输入有效的邮箱地址。'
    return
  }
  sending.value = true
  const current = generation
  try {
    const result = await store.write((csrf) =>
      current === generation ? requestEmailCode(address, props.purpose, csrf) : Promise.resolve(null),
    )
    if (current !== generation || !result) return
    challengeId.value = result.challenge_id
    code.value = ''
    startCooldown(result.resend_after_seconds)
    feedback.value = props.purpose === 'reset'
      ? '如果此邮箱已绑定可用账号，你会收到验证码。'
      : '已受理验证码请求，请查收邮件。'
  } catch (cause) {
    if (current !== generation) return
    if (props.purpose === 'bind' && cause instanceof ApiError && cause.status === 401) {
      store.expireSession()
      return
    }
    error.value = cause instanceof ApiError ? cause.message : '发送失败，请稍后重试。'
    if (cause instanceof ApiError && cause.status === 429) {
      const details = cause.details as { retry_after?: number } | null
      if (details?.retry_after && details.retry_after > 0) startCooldown(details.retry_after)
    }
  } finally {
    if (current === generation) sending.value = false
  }
}

onBeforeUnmount(clearChallenge)
</script>

<template>
  <el-form-item label="邮箱地址">
    <div class="email-send">
      <el-input
        v-model="email"
        name="email"
        type="email"
        autocomplete="email"
        aria-label="邮箱地址"
        :spellcheck="false"
        :disabled="disabled"
        maxlength="254"
      />
      <el-button
        native-type="button"
        class="resend-btn oj-pressable"
        :loading="sending"
        :disabled="disabled || sending || remaining > 0"
        @click="send"
      >{{ remaining > 0 ? `${remaining} 秒后重发` : '发送验证码' }}</el-button>
    </div>
  </el-form-item>
  <p v-if="error" class="email-error" role="alert">{{ error }}</p>
  <p class="email-status" role="status">{{ feedback }}</p>
  <el-form-item label="8 位邮箱验证码">
    <el-input
      v-model="code"
      class="code-input"
      name="code"
      autocomplete="one-time-code"
      inputmode="numeric"
      :spellcheck="false"
      maxlength="8"
      :disabled="disabled"
    />
  </el-form-item>
</template>

<style scoped>
.email-send {
  width: 100%;
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.email-send .el-input {
  flex: 1 1 160px;
  min-width: 0;
}

.resend-btn {
  font-variant-numeric: tabular-nums;
}

.code-input :deep(input) {
  font-family: var(--mono);
  letter-spacing: 0.14em;
  font-weight: 600;
}

.email-status:not(:empty),
.email-error {
  margin: -6px 0 12px;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  font-size: 13px;
  line-height: 1.5;
}

.email-status:not(:empty) {
  background: var(--accent-soft);
  color: var(--accent-strong);
}

.email-status:empty {
  margin: 0;
}

.email-error {
  background: var(--danger-soft);
  color: var(--danger);
}
</style>
