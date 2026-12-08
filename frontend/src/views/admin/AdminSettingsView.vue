<script setup lang="ts">
import { onBeforeUnmount, reactive, ref, shallowRef, watch } from 'vue'

import {
  getSmtpSettings,
  saveSmtpSettings,
  sendSmtpTest,
  type SmtpSettings,
  type SmtpSettingsInput,
} from '@/api/adminSettings'
import { ApiError } from '@/api/http'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const settings = shallowRef<SmtpSettings | null>(null)
const pending = ref<'load' | 'save' | 'test' | null>(null)
const feedbackArea = ref<'load' | 'save' | 'test'>('load')
const status = ref('')
const error = ref('')
const recipient = ref('')
const form = reactive({
  host: '',
  port: 587,
  security: 'starttls' as SmtpSettings['security'],
  username: '',
  sender: '',
  password: '',
})
const smtpPorts = [465, 587, 2525] as const
let generation = 0

function scope() {
  const operation = generation
  const id = auth.user?.id
  const session = auth.sessionGeneration
  return () =>
    operation === generation && auth.isAdmin && id === auth.user?.id &&
    session === auth.sessionGeneration
}

function fill(value: SmtpSettings) {
  settings.value = value
  form.host = value.host
  form.port = value.port
  form.security = value.security
  form.username = value.username
  form.sender = value.sender
  form.password = ''
}

async function load() {
  if (!auth.isAdmin) return
  const current = scope()
  feedbackArea.value = 'load'
  pending.value = 'load'
  error.value = ''
  try {
    const value = await getSmtpSettings({ notifyUnauthorized: current })
    if (current()) fill(value)
  } catch (cause) {
    if (current()) error.value = cause instanceof ApiError ? cause.message : '无法读取邮件设置'
  } finally {
    if (current()) pending.value = null
  }
}

async function save() {
  if (pending.value || !settings.value?.key_ready) return
  const port = smtpPorts.find((value) => value === form.port)
  if (!port || form.security === 'plain') return
  const current = scope()
  const body: SmtpSettingsInput = {
    host: form.host.trim(),
    port,
    security: form.security,
    username: form.username.trim(),
    sender: form.sender.trim(),
    password: form.password || null,
  }
  pending.value = 'save'
  feedbackArea.value = 'save'
  status.value = ''
  error.value = ''
  try {
    const value = await auth.write((csrf) => current()
      ? saveSmtpSettings(body, csrf, { notifyUnauthorized: current })
      : Promise.resolve(null))
    if (!current() || !value) return
    fill(value)
    status.value = '邮件设置已保存。可发送测试邮件确认发信。'
  } catch (cause) {
    if (current()) error.value = cause instanceof ApiError ? cause.message : '保存失败，请重试'
  } finally {
    if (current()) pending.value = null
  }
}

async function testDelivery() {
  if (pending.value || !settings.value?.configured) return
  const current = scope()
  const address = recipient.value.trim()
  pending.value = 'test'
  feedbackArea.value = 'test'
  status.value = ''
  error.value = ''
  try {
    await auth.write((csrf) => current()
      ? sendSmtpTest(address, csrf, { notifyUnauthorized: current })
      : Promise.resolve())
    if (current()) status.value = 'SMTP 已接收测试邮件，请检查收件箱和垃圾邮件。'
  } catch (cause) {
    if (current()) error.value = cause instanceof ApiError ? cause.message : '测试邮件发送失败，请重试'
  } finally {
    if (current()) pending.value = null
  }
}

watch([() => auth.user?.id, () => auth.sessionGeneration, () => auth.isAdmin], () => {
  generation += 1
  settings.value = null
  pending.value = null
  status.value = ''
  error.value = ''
  recipient.value = ''
  form.password = ''
  void load()
}, { immediate: true })

onBeforeUnmount(() => {
  generation += 1
  form.password = ''
})
</script>

<template>
  <section class="settings" aria-labelledby="system-settings-title">
    <header class="page-head">
      <h1 id="system-settings-title" class="page-title">系统设置</h1>
    </header>
    <div v-if="pending === 'load'" role="status">
      <LoadingSkeleton label="正在读取设置" :rows="4" />
    </div>
    <p v-if="feedbackArea === 'load' && error" class="error" role="alert">{{ error }}</p>
    <button v-if="!settings && !pending" type="button" class="oj-button" @click="load">重试</button>
    <div v-if="settings" class="settings-panels">
      <section class="panel" aria-labelledby="smtp-title">
        <header class="panel-head">
          <h2 id="smtp-title">邮件服务</h2>
          <span class="source" :class="settings.configured ? 'source--ok' : 'source--pending'">
            <span class="source-dot" aria-hidden="true" />
            <span>{{ settings.source === 'database' ? '后台配置' : '环境配置' }} · {{ settings.configured ? '已填写' : '待配置' }}</span>
          </span>
        </header>
        <p v-if="!settings.key_ready" class="notice">
          部署环境缺少 <code>EMAIL_CODE_SECRET</code>，配置验证码密钥并重启 API 后即可保存。
        </p>
        <p v-else-if="!settings.verification_required" class="notice">
          当前开发环境未启用邮箱验证码。可以先配置并测试发信。
        </p>
        <form @submit.prevent="save">
          <fieldset :disabled="pending !== null || !settings.key_ready" class="fields">
            <label>
              SMTP 服务器
              <input
                v-model="form.host"
                autocomplete="off"
                :spellcheck="false"
                required
                maxlength="253"
                placeholder="smtp.example.com…"
              />
            </label>
            <label>
              端口
              <select v-model="form.port" aria-label="端口">
                <option v-if="!smtpPorts.some((port) => port === settings?.port)" :value="settings.port" disabled>
                  {{ settings.port }}（环境配置）
                </option>
                <option v-for="port in smtpPorts" :key="port" :value="port">{{ port }}</option>
              </select>
            </label>
            <label>
              加密方式
              <select v-model="form.security" aria-label="加密方式" required>
                <option v-if="settings.security === 'plain'" value="plain" disabled>不加密（开发环境）</option>
                <option value="starttls">STARTTLS</option>
                <option value="tls">TLS</option>
              </select>
            </label>
            <label>
              发件邮箱
              <input
                v-model="form.sender"
                type="email"
                autocomplete="email"
                :spellcheck="false"
                required
                maxlength="254"
                placeholder="oj@example.com…"
              />
            </label>
            <label>
              SMTP 用户名
              <input v-model="form.username" maxlength="254" autocomplete="off" :spellcheck="false" />
            </label>
            <label>
              SMTP 授权码
              <input v-model="form.password" type="password" maxlength="512" autocomplete="new-password"
                :placeholder="settings.password_set ? '已设置，留空保留' : '填写服务商提供的授权码…'" />
            </label>
          </fieldset>
          <div class="form-actions">
            <button class="oj-button oj-button--primary" type="submit"
              :disabled="pending !== null || !settings.key_ready || form.security === 'plain' || !smtpPorts.some((port) => port === form.port)">
              {{ pending === 'save' ? '正在保存…' : '保存邮件设置' }}
            </button>
          </div>
        </form>
        <template v-if="feedbackArea === 'save'">
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <p v-if="status" class="status" role="status">{{ status }}</p>
        </template>
      </section>

      <section class="panel" aria-labelledby="smtp-test-title">
        <header class="panel-head">
          <h2 id="smtp-test-title">发送测试邮件</h2>
        </header>
        <p class="hint">{{ settings.configured ? '使用当前生效的配置发送一封测试邮件。' : '保存邮件设置后可发送测试邮件。' }}</p>
        <form class="test-form" @submit.prevent="testDelivery">
          <label>
            收件邮箱
            <input
              v-model="recipient"
              type="email"
              autocomplete="email"
              :spellcheck="false"
              required
              maxlength="254"
              :disabled="pending !== null || !settings.configured"
            />
          </label>
          <button class="oj-button" type="submit" :disabled="pending !== null || !settings.configured">
            {{ pending === 'test' ? '正在发送…' : '发送测试邮件' }}
          </button>
        </form>
        <template v-if="feedbackArea === 'test'">
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <p v-if="status" class="status" role="status">{{ status }}</p>
        </template>
      </section>
    </div>
  </section>
</template>

<style scoped>
.settings {
  max-width: 820px;
}

.page-head {
  margin-bottom: 16px;
}

.settings-panels {
  display: grid;
  gap: 18px;
}

.panel {
  padding: 20px 22px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
}

.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 16px;
  margin-bottom: 14px;
}

h2 {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 600;
}

.source {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 0.8rem;
  font-weight: 500;
  color: var(--muted);
}

.source-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: currentColor;
}

.source--ok {
  color: var(--easy);
}

.source--pending {
  color: var(--medium);
}

.hint {
  margin: 0 0 12px;
  color: var(--muted);
  font-size: 0.8125rem;
}

.notice {
  margin: 0 0 14px;
  padding: 10px 14px;
  border-inline-start: 3px solid var(--accent);
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--ink-secondary);
  font-size: 0.8125rem;
}

.error {
  margin: 12px 0 0;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--danger-soft);
  color: var(--danger);
  font-size: 0.8125rem;
}

.status {
  margin: 12px 0 0;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-size: 0.8125rem;
}

.fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px 20px;
  margin: 16px 0 18px;
  padding: 0;
  border: 0;
  min-inline-size: 0;
}

label {
  display: grid;
  gap: 6px;
  min-width: 0;
  font-size: 0.875rem;
  font-weight: 550;
}

input,
select {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  min-height: 36px;
  padding: 6px 10px;
  border: 1px solid var(--line-strong);
  border-radius: var(--radius-sm);
  background: var(--surface);
  color: var(--ink);
  font: inherit;
  font-weight: normal;
  transition: border-color var(--dur-fast) ease, box-shadow var(--dur-fast) ease;
}

input:hover:not(:disabled),
select:hover:not(:disabled) {
  border-color: var(--muted);
}

input:focus,
select:focus {
  outline: none;
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

input:focus-visible,
select:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}

.test-form {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: end;
  gap: 10px 14px;
}

.test-form button {
  min-height: 36px;
}

.oj-button:disabled {
  cursor: not-allowed;
  border-color: var(--line);
  background: var(--subtle);
  color: var(--muted);
}

@media (max-width: 600px) {
  .fields,
  .test-form {
    grid-template-columns: minmax(0, 1fr);
  }

  .test-form button {
    justify-self: start;
  }
}
</style>
