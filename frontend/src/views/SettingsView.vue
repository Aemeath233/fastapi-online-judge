<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import {
  getActiveSessions,
  revokeOtherSessions,
  revokeSession,
  type ActiveSessionItem,
} from '@/api/auth'
import { ApiError } from '@/api/http'
import { getLanguages, type Language } from '@/api/users'
import EmailSettings from '@/components/EmailSettings.vue'
import OjIcon, { type OjIconName } from '@/components/OjIcon.vue'
import { AVATAR_PRESETS, avatarInitial, avatarStyle, type AvatarColor } from '@/composables/avatar'
import { savePreferredLanguage } from '@/composables/drafts'
import { editorPreferences, updateEditorPreferences } from '@/composables/editorPreferences'
import { resolvedTheme, setTheme, siteTheme, type SiteTheme } from '@/composables/theme'
import { useAuthStore } from '@/stores/auth'

type SettingsSection = 'profile' | 'preferences' | 'security'

const store = useAuthStore()
const router = useRouter()

const activeSection = ref<SettingsSection>('profile')
const sections: Array<{ key: SettingsSection; label: string; icon: OjIconName }> = [
  { key: 'profile', label: '基本资料', icon: 'user' },
  { key: 'preferences', label: '外观与编程偏好', icon: 'sliders' },
  { key: 'security', label: '账号与安全', icon: 'shield' },
]

const profileNickname = ref(store.user?.nickname ?? '')
const profileBio = ref(store.user?.bio ?? '')
const profileOrg = ref(store.user?.organization ?? '')
const profileWebsite = ref(store.user?.website ?? '')
const profileAvatarColor = ref<AvatarColor>((store.user?.avatar_color as AvatarColor | null) ?? 'sky')
const savingProfile = ref(false)

const languages = ref<Language[]>([])
const languagesLoading = ref(false)
const defaultLanguage = ref<string>(store.user?.default_language ?? '')
const savingLanguage = ref(false)

const currentPassword = ref('')
const nextPassword = ref('')
const confirmPassword = ref('')
const savingPassword = ref(false)
const boundEmail = ref<string | null>(null)

const sessions = ref<ActiveSessionItem[]>([])
const sessionsLoading = ref(false)
const sessionsError = ref('')
const revokingAll = ref(false)
const revokingId = ref<string | null>(null)

let disposed = false

const enabledLanguages = computed(() => languages.value.filter((item) => item.enabled))
const otherSessionsCount = computed(() => sessions.value.filter((s) => !s.is_current).length)

const themeOptions: Array<{ value: SiteTheme; label: string; hint: string; icon: OjIconName }> = [
  { value: 'system', label: '跟随系统', hint: '随操作系统深浅色切换', icon: 'monitor' },
  { value: 'light', label: '浅色', hint: '高对比日间视图', icon: 'sun' },
  { value: 'dark', label: '深色', hint: '低眩光夜间视图', icon: 'moon' },
]

const previewTheme = computed(() =>
  editorPreferences.value.theme === 'light' || editorPreferences.value.theme === 'dark'
    ? editorPreferences.value.theme
    : resolvedTheme.value,
)

const editorSampleLines = computed(() => {
  const indent = ' '.repeat(editorPreferences.value.tabSize)
  return [
    '#include <iostream>',
    'using namespace std;',
    '',
    'int main() {',
    `${indent}long long a, b;`,
    `${indent}if (cin >> a >> b) cout << a + b << "\\n"; // 长注释会在开启自动换行时自然折行`,
    `${indent}return 0;`,
    '}',
  ].join('\n')
})

function syncProfileForm(): void {
  profileNickname.value = store.user?.nickname ?? ''
  profileBio.value = store.user?.bio ?? ''
  profileOrg.value = store.user?.organization ?? ''
  profileWebsite.value = store.user?.website ?? ''
  profileAvatarColor.value = (store.user?.avatar_color as AvatarColor | null) ?? 'sky'
  defaultLanguage.value = store.user?.default_language ?? ''
}

const dateTimeFormat = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'short', timeStyle: 'medium', hour12: false })
const dateOnlyFormat = new Intl.DateTimeFormat('zh-CN')

function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? value : dateTimeFormat.format(d)
}

function formatDateOnly(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? value : dateOnlyFormat.format(d)
}

function onTabKeydown(event: KeyboardEvent, index: number): void {
  const last = sections.length - 1
  let next: number | null = null
  if (event.key === 'ArrowDown' || event.key === 'ArrowRight') next = index === last ? 0 : index + 1
  else if (event.key === 'ArrowUp' || event.key === 'ArrowLeft') next = index === 0 ? last : index - 1
  else if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = last
  if (next === null) return
  event.preventDefault()
  const target = sections[next]
  if (!target) return
  activeSection.value = target.key
  const el = document.getElementById(`settings-tab-${target.key}`)
  el?.focus()
}

async function loadLanguages(): Promise<void> {
  if (languagesLoading.value || !store.user) return
  languagesLoading.value = true
  try {
    const res = await getLanguages()
    if (!disposed) languages.value = res.items
  } catch {
    // 保留空列表兜底，不影响其他设置操作
  } finally {
    if (!disposed) languagesLoading.value = false
  }
}

async function loadSessions(): Promise<void> {
  if (!store.user) return
  const generation = store.sessionGeneration
  const owns = () => !disposed && store.sessionGeneration === generation
  sessionsLoading.value = true
  sessionsError.value = ''
  try {
    const res = await getActiveSessions({ notifyUnauthorized: owns })
    if (!owns()) return
    sessions.value = res.items
  } catch (error) {
    if (!owns()) return
    sessionsError.value = error instanceof ApiError ? error.message : '无法加载登录会话'
  } finally {
    if (owns()) sessionsLoading.value = false
  }
}

watch(
  [() => store.sessionGeneration, () => store.user?.id],
  () => {
    syncProfileForm()
    currentPassword.value = ''
    nextPassword.value = ''
    confirmPassword.value = ''
    savingProfile.value = false
    savingLanguage.value = false
    savingPassword.value = false
    sessions.value = []
    sessionsError.value = ''
    boundEmail.value = null
    if (store.user) {
      void loadLanguages()
      void loadSessions()
    }
  },
  { immediate: true },
)

async function saveProfile(): Promise<void> {
  if (savingProfile.value) return
  const nickname = profileNickname.value.trim()
  if (!nickname) {
    ElMessage.warning('昵称不能为空')
    return
  }
  const website = profileWebsite.value.trim()
  if (website && !/^https?:\/\/\S+$/i.test(website)) {
    ElMessage.warning('个人主页仅支持 http:// 或 https:// 链接，且不能包含空格')
    return
  }
  const generation = store.sessionGeneration
  const owns = () => !disposed && store.sessionGeneration === generation
  savingProfile.value = true
  try {
    const updated = await store.updateProfile({
      nickname,
      bio: profileBio.value.trim() || null,
      organization: profileOrg.value.trim() || null,
      website: website || null,
      avatar_color: profileAvatarColor.value,
    })
    if (!updated || !owns()) return
    syncProfileForm()
    ElMessage.success('个人资料已保存')
  } catch (error) {
    if (!owns()) return
    ElMessage.error(error instanceof ApiError ? error.message : '网络错误')
  } finally {
    if (owns()) savingProfile.value = false
  }
}

async function saveDefaultLanguage(): Promise<void> {
  if (savingLanguage.value || !store.user) return
  const generation = store.sessionGeneration
  const owns = () => !disposed && store.sessionGeneration === generation
  const selected = defaultLanguage.value || null
  savingLanguage.value = true
  try {
    const updated = await store.updateProfile({ default_language: selected })
    if (!updated || !owns()) return
    if (selected && store.user?.id) {
      savePreferredLanguage(store.user.id, selected)
    } else if (store.user?.id) {
      try {
        localStorage.removeItem(`oj:preferred-language:${store.user.id}`)
      } catch {
        // 忽略本地存储限制
      }
    }
    ElMessage.success(selected ? '默认语言已更新' : '已设为跟随最近使用语言')
  } catch (error) {
    if (!owns()) return
    ElMessage.error(error instanceof ApiError ? error.message : '保存默认语言失败')
  } finally {
    if (owns()) savingLanguage.value = false
  }
}

async function savePassword(): Promise<void> {
  if (savingPassword.value) return
  if (nextPassword.value.length < 8) {
    ElMessage.warning('新密码至少 8 位')
    return
  }
  if (nextPassword.value !== confirmPassword.value) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  const generation = store.sessionGeneration
  savingPassword.value = true
  try {
    const changed = await store.changePassword(currentPassword.value, nextPassword.value)
    if (!changed || disposed) return
    ElMessage.success('密码已修改，请重新登录')
    await router.push({ name: 'login' })
  } catch (error) {
    if (disposed || store.sessionGeneration !== generation) return
    ElMessage.error(error instanceof ApiError ? error.message : '网络错误')
  } finally {
    if (!disposed && store.sessionGeneration === generation) savingPassword.value = false
  }
}

async function handleRevokeSession(sessionId: string): Promise<void> {
  if (revokingId.value || revokingAll.value) return
  const generation = store.sessionGeneration
  const owns = () => !disposed && store.sessionGeneration === generation
  revokingId.value = sessionId
  try {
    await store.write((csrf) => revokeSession(sessionId, csrf, { notifyUnauthorized: owns }))
    if (!owns()) return
    sessions.value = sessions.value.filter((item) => item.id !== sessionId)
    ElMessage.success('已下线该会话')
  } catch (error) {
    if (!owns()) return
    ElMessage.error(error instanceof ApiError ? error.message : '下线会话失败')
  } finally {
    if (owns()) revokingId.value = null
  }
}

async function handleRevokeOthers(): Promise<void> {
  if (revokingAll.value || otherSessionsCount.value === 0) return
  const generation = store.sessionGeneration
  const owns = () => !disposed && store.sessionGeneration === generation
  revokingAll.value = true
  try {
    const res = await store.write((csrf) => revokeOtherSessions(csrf, { notifyUnauthorized: owns }))
    if (!owns()) return
    sessions.value = sessions.value.filter((item) => item.is_current)
    ElMessage.success(`已下线 ${res.revoked} 个其他设备会话`)
  } catch (error) {
    if (!owns()) return
    ElMessage.error(error instanceof ApiError ? error.message : '操作失败')
  } finally {
    if (owns()) revokingAll.value = false
  }
}

onBeforeUnmount(() => {
  disposed = true
})
</script>

<template>
  <div class="settings-page">
    <header class="page-head oj-stagger" style="--stagger: 0">
      <h1 class="page-title">个人设置</h1>
    </header>

    <div class="settings-layout">
      <aside class="settings-sidebar">
        <div class="account-summary oj-stagger" style="--stagger: 1">
          <div class="account-head">
            <span class="account-avatar" :style="avatarStyle(profileAvatarColor)" aria-hidden="true">
              {{ avatarInitial(profileNickname || store.user?.username) }}
            </span>
            <div class="account-identity">
              <p class="account-name">{{ profileNickname || store.user?.nickname || store.user?.username }}</p>
              <p class="account-username">@{{ store.user?.username }}</p>
            </div>
          </div>

          <div class="account-badges">
            <span class="pill" :class="{ admin: store.isAdmin }">
              {{ store.isAdmin ? '管理员' : '普通用户' }}
            </span>
            <span class="pill" :class="boundEmail ? 'verified' : 'unverified'">
              {{ boundEmail ? '已绑定邮箱' : '未绑定邮箱' }}
            </span>
          </div>

          <dl class="account-meta">
            <div>
              <dt>账号 ID</dt>
              <dd class="mono-num">#{{ store.user?.id ?? '—' }}</dd>
            </div>
            <div>
              <dt>注册日期</dt>
              <dd class="mono-num">{{ formatDateOnly(store.user?.created_at) }}</dd>
            </div>
            <div v-if="store.user?.organization">
              <dt>学校 / 组织</dt>
              <dd>{{ store.user.organization }}</dd>
            </div>
          </dl>

          <router-link class="profile-link" :to="{ name: 'profile' }">
            <span>查看个人主页</span>
            <OjIcon name="arrow-up-right" :size="14" />
          </router-link>
        </div>

        <nav class="section-nav oj-stagger" style="--stagger: 2" role="tablist" aria-label="设置分组">
          <button
            v-for="(item, index) in sections"
            :id="`settings-tab-${item.key}`"
            :key="item.key"
            type="button"
            role="tab"
            class="section-tab"
            :class="{ active: activeSection === item.key }"
            :aria-selected="activeSection === item.key"
            :aria-controls="`settings-panel-${item.key}`"
            :tabindex="activeSection === item.key ? 0 : -1"
            @click="activeSection = item.key"
            @keydown="onTabKeydown($event, index)"
          >
            <OjIcon :name="item.icon" :size="15" />
            <span>{{ item.label }}</span>
          </button>
        </nav>
      </aside>

      <main class="settings-main">
        <!-- 基本资料 -->
        <section
          v-show="activeSection === 'profile'"
          id="settings-panel-profile"
          role="tabpanel"
          aria-labelledby="settings-tab-profile"
          class="panel-stack"
        >
          <section class="settings-card">
            <header class="settings-card-head">
              <h2>基本资料与展示名片</h2>
            </header>
            <div class="settings-card-body">
              <div class="avatar-picker-block">
                <span class="field-label">头像背景配色</span>
                <div class="swatch-row" role="group" aria-label="头像背景配色">
                  <button
                    v-for="preset in AVATAR_PRESETS"
                    :key="preset.key"
                    type="button"
                    class="swatch-btn"
                    :class="{ selected: profileAvatarColor === preset.key }"
                    :style="{ background: preset.solid }"
                    :title="preset.label"
                    :aria-label="`头像配色：${preset.label}`"
                    :aria-pressed="profileAvatarColor === preset.key"
                    @click="profileAvatarColor = preset.key"
                  >
                    <OjIcon v-if="profileAvatarColor === preset.key" name="check" :size="14" />
                  </button>
                </div>
              </div>

              <el-form label-position="top" @submit.prevent="saveProfile">
                <div class="form-grid-2">
                  <el-form-item label="用户名（不可修改）">
                    <el-input :model-value="store.user?.username" disabled />
                  </el-form-item>
                  <el-form-item label="昵称">
                    <el-input v-model="profileNickname" name="nickname" maxlength="32" placeholder="展示名称" />
                  </el-form-item>
                  <el-form-item label="学校 / 组织">
                    <el-input
                      v-model="profileOrg"
                      name="organization"
                      maxlength="64"
                      clearable
                      placeholder="如：某某大学 / 算法集训队"
                    />
                  </el-form-item>
                  <el-form-item label="个人主页 / GitHub 链接">
                    <el-input
                      v-model="profileWebsite"
                      name="website"
                      type="url"
                      :spellcheck="false"
                      maxlength="200"
                      clearable
                      placeholder="https://github.com/username"
                    />
                  </el-form-item>
                </div>

                <el-form-item label="个人简介 / 签名">
                  <el-input
                    v-model="profileBio"
                    type="textarea"
                    :rows="3"
                    maxlength="160"
                    show-word-limit
                    placeholder="介绍一下你的擅长方向或近期目标…"
                  />
                </el-form-item>

                <div class="form-actions">
                  <el-button
                    type="primary"
                    native-type="submit"
                    :loading="savingProfile"
                    :disabled="savingProfile"
                  >
                    保存资料
                  </el-button>
                  <el-button :disabled="savingProfile" @click="syncProfileForm">
                    重置修改
                  </el-button>
                </div>
              </el-form>
            </div>
          </section>
        </section>

        <!-- 外观与编程偏好 -->
        <section
          v-show="activeSection === 'preferences'"
          id="settings-panel-preferences"
          role="tabpanel"
          aria-labelledby="settings-tab-preferences"
          class="panel-stack"
        >
          <section class="settings-card">
            <header class="settings-card-head">
              <h2>站点外观与默认语言</h2>
            </header>
            <div class="settings-card-body">
              <div class="pref-section">
                <span class="field-label">界面主题</span>
                <div class="theme-cards" role="group" aria-label="界面主题">
                  <button
                    v-for="opt in themeOptions"
                    :key="opt.value"
                    type="button"
                    class="theme-card"
                    :class="{ active: siteTheme === opt.value }"
                    :aria-pressed="siteTheme === opt.value"
                    @click="setTheme(opt.value)"
                  >
                    <span class="theme-card-top">
                      <OjIcon :name="opt.icon" :size="16" />
                      <span class="theme-card-title">{{ opt.label }}</span>
                    </span>
                    <span class="theme-card-hint">{{ opt.hint }}</span>
                  </button>
                </div>
              </div>

              <div class="pref-divider" />

              <div class="pref-section">
                <span class="field-label">做题默认编程语言</span>
                <p class="field-help">开启新题时优先使用该语言（同步至账号，跨设备生效）。</p>
                <div class="inline-control-row">
                  <el-select
                    v-model="defaultLanguage"
                    aria-label="做题默认编程语言"
                    :loading="languagesLoading"
                    style="width: min(320px, 100%)"
                    placeholder="跟随最近使用"
                  >
                    <el-option label="跟随最近使用（本机记忆）" value="" />
                    <el-option
                      v-for="lang in enabledLanguages"
                      :key="lang.language_key"
                      :label="`${lang.display_name}（${lang.environment_version}）`"
                      :value="lang.language_key"
                    />
                  </el-select>
                  <el-button
                    type="primary"
                    :loading="savingLanguage"
                    :disabled="savingLanguage"
                    @click="saveDefaultLanguage"
                  >
                    保存默认语言
                  </el-button>
                </div>
              </div>
            </div>
          </section>

          <section class="settings-card">
            <header class="settings-card-head">
              <h2>代码编辑器偏好</h2>
              <span class="head-meta">即时保存至本机</span>
            </header>
            <div class="settings-card-body">
              <div class="editor-pref-grid">
                <div class="pref-control">
                  <span class="field-label">字体大小</span>
                  <div class="seg-group" role="group" aria-label="编辑器字号">
                    <button
                      v-for="size in [13, 14, 16]"
                      :key="size"
                      type="button"
                      class="seg-btn"
                      :class="{ active: editorPreferences.fontSize === size }"
                      :aria-pressed="editorPreferences.fontSize === size"
                      @click="updateEditorPreferences({ fontSize: size })"
                    >
                      {{ size }}px
                    </button>
                  </div>
                </div>

                <div class="pref-control">
                  <span class="field-label">Tab 缩进</span>
                  <div class="seg-group" role="group" aria-label="Tab 缩进宽度">
                    <button
                      v-for="tab in [2, 4]"
                      :key="tab"
                      type="button"
                      class="seg-btn"
                      :class="{ active: editorPreferences.tabSize === tab }"
                      :aria-pressed="editorPreferences.tabSize === tab"
                      @click="updateEditorPreferences({ tabSize: tab })"
                    >
                      {{ tab }} 空格
                    </button>
                  </div>
                </div>

                <div class="pref-control">
                  <span class="field-label">编辑器配色</span>
                  <div class="seg-group" role="group" aria-label="编辑器配色">
                    <button
                      v-for="opt in [
                        { value: 'site', label: '跟随站点' },
                        { value: 'light', label: '浅色' },
                        { value: 'dark', label: '暗黑' },
                      ]"
                      :key="opt.value"
                      type="button"
                      class="seg-btn"
                      :class="{ active: editorPreferences.theme === opt.value }"
                      :aria-pressed="editorPreferences.theme === opt.value"
                      @click="updateEditorPreferences({ theme: opt.value })"
                    >
                      {{ opt.label }}
                    </button>
                  </div>
                </div>

                <div class="pref-control">
                  <span class="field-label">长行自动换行</span>
                  <div class="switch-row">
                    <el-switch
                      :model-value="editorPreferences.wrap"
                      aria-label="长行自动换行"
                      @update:model-value="(val: string | number | boolean) => updateEditorPreferences({ wrap: Boolean(val) })"
                    />
                    <span class="field-help inline">{{ editorPreferences.wrap ? '已开启折行' : '保持横向滚动' }}</span>
                  </div>
                </div>
              </div>

              <pre
                class="editor-preview"
                :class="[previewTheme, { wrap: editorPreferences.wrap }]"
                :style="{ fontSize: `${editorPreferences.fontSize}px` }"
              ><code>{{ editorSampleLines }}</code></pre>
            </div>
          </section>
        </section>

        <!-- 账号与安全 -->
        <section
          v-show="activeSection === 'security'"
          id="settings-panel-security"
          role="tabpanel"
          aria-labelledby="settings-tab-security"
          class="panel-stack"
        >
          <div class="security-grid">
            <section class="settings-card">
              <header class="settings-card-head">
                <h2>修改密码</h2>
                <span class="head-meta">修改后全设备需重新登录</span>
              </header>
              <div class="settings-card-body">
                <el-form label-position="top" @submit.prevent="savePassword">
                  <el-form-item label="当前密码">
                    <el-input
                      v-model="currentPassword"
                      name="current_password"
                      type="password"
                      autocomplete="current-password"
                      show-password
                    />
                  </el-form-item>
                  <el-form-item label="新密码（至少 8 位）">
                    <el-input
                      v-model="nextPassword"
                      name="new_password"
                      type="password"
                      autocomplete="new-password"
                      show-password
                    />
                  </el-form-item>
                  <el-form-item label="确认新密码">
                    <el-input
                      v-model="confirmPassword"
                      name="confirm_password"
                      type="password"
                      autocomplete="new-password"
                      show-password
                    />
                  </el-form-item>
                  <el-button
                    type="primary"
                    native-type="submit"
                    :loading="savingPassword"
                    :disabled="savingPassword"
                  >
                    修改密码
                  </el-button>
                </el-form>
              </div>
            </section>

            <EmailSettings class="email-settings-box" @bound="boundEmail = $event" />
          </div>

          <section class="settings-card">
            <header class="settings-card-head sessions-head">
              <h2>活跃登录会话（{{ sessions.length }}）</h2>
              <div class="sessions-actions">
                <el-button size="small" :loading="sessionsLoading" @click="loadSessions">
                  刷新
                </el-button>
                <el-button
                  size="small"
                  type="danger"
                  plain
                  :loading="revokingAll"
                  :disabled="sessionsLoading || revokingAll || otherSessionsCount === 0"
                  @click="handleRevokeOthers"
                >
                  下线其他设备
                </el-button>
              </div>
            </header>
            <div class="settings-card-body">
              <p v-if="sessionsError" class="session-error" role="alert">{{ sessionsError }}</p>
              <div v-else-if="sessionsLoading && sessions.length === 0" class="session-empty">正在加载活跃会话…</div>
              <div v-else-if="sessions.length === 0" class="session-empty">暂无活跃会话记录。</div>
              <ul v-else class="session-list">
                <li v-for="item in sessions" :key="item.id" class="session-row">
                  <div class="session-info">
                    <div class="session-title-row">
                      <span class="session-pill" :class="{ current: item.is_current }">
                        {{ item.is_current ? '当前设备' : '已登录会话' }}
                      </span>
                      <span class="session-id">会话 #{{ item.id }}</span>
                    </div>
                    <p class="session-times">
                      <span>登录：{{ formatDateTime(item.created_at) }}</span>
                      <span>最近活跃：{{ formatDateTime(item.last_seen_at) }}</span>
                      <span>到期：{{ formatDateTime(item.expires_at) }}</span>
                    </p>
                  </div>
                  <el-button
                    v-if="!item.is_current"
                    size="small"
                    :loading="revokingId === item.id"
                    :disabled="revokingAll || revokingId !== null"
                    @click="handleRevokeSession(item.id)"
                  >
                    下线
                  </el-button>
                </li>
              </ul>
            </div>
          </section>
        </section>
      </main>
    </div>
  </div>
</template>

<style scoped>
.settings-page {
  max-width: 1080px;
  margin: 0 auto;
}

.page-head {
  padding-bottom: 14px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--line);
}

.settings-layout {
  display: grid;
  grid-template-columns: 224px minmax(0, 1fr);
  gap: 28px;
  align-items: start;
}

.settings-sidebar {
  position: sticky;
  top: 76px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.account-summary {
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
}

.account-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.account-avatar {
  display: grid;
  place-items: center;
  width: 40px;
  height: 40px;
  border-radius: var(--radius);
  font-size: 1.05rem;
  font-weight: 700;
  flex-shrink: 0;
}

.account-identity {
  min-width: 0;
}

.account-name {
  margin: 0;
  font-size: 0.95rem;
  font-weight: 650;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.account-username {
  margin: 1px 0 0;
  color: var(--muted);
  font-size: 0.8rem;
}

.account-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 10px;
}

.pill {
  display: inline-flex;
  align-items: center;
  padding: 1px 7px;
  border-radius: var(--radius-sm);
  font-size: 0.72rem;
  font-weight: 550;
  background: var(--subtle);
  color: var(--ink-secondary);
  border: 1px solid var(--line);
}

.pill.admin,
.pill.verified {
  background: var(--accent-soft);
  color: var(--accent-strong);
  border-color: var(--info-border);
}

.account-meta {
  display: grid;
  gap: 6px;
  margin: 12px 0;
  font-size: 0.8rem;
}

.account-meta > div {
  display: flex;
  justify-content: space-between;
  gap: 8px;
}

.account-meta dt {
  color: var(--muted);
}

.account-meta dd {
  margin: 0;
  color: var(--ink);
  font-weight: 500;
  text-align: right;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.mono-num {
  font-variant-numeric: tabular-nums;
}

.profile-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--accent-strong);
  font-size: 0.82rem;
  font-weight: 550;
  text-decoration: none;
}

.profile-link:hover {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.section-nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.section-tab {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  padding: 9px 11px;
  border: 0;
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--ink-secondary);
  font-size: 0.9rem;
  font-weight: 500;
  text-align: left;
  cursor: pointer;
  transition: background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.section-tab:hover {
  background: var(--subtle);
  color: var(--ink);
}

.section-tab.active {
  background: var(--accent-soft);
  color: var(--accent-strong);
  font-weight: 600;
}

.settings-main {
  min-width: 0;
}

.panel-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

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
  padding: 14px 20px;
  border-bottom: 1px solid var(--line);
}

.settings-card-head h2 {
  margin: 0;
  font-size: 1rem;
  font-weight: 650;
  color: var(--ink);
}

.head-meta {
  color: var(--muted);
  font-size: 0.8125rem;
}

.settings-card-body {
  padding: 20px;
}

.email-settings-box {
  box-shadow: none;
}

.field-label {
  display: block;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--ink);
  margin-bottom: 8px;
}

.field-help {
  margin: 0 0 10px;
  font-size: 0.825rem;
  color: var(--muted);
}

.field-help.inline {
  margin: 0;
}

.avatar-picker-block {
  margin-bottom: 20px;
}

.swatch-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.swatch-btn {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-sm);
  border: 2px solid transparent;
  color: #ffffff;
  cursor: pointer;
  transition: opacity var(--dur-fast) ease, border-color var(--dur-fast) ease;
}

.swatch-btn:hover {
  opacity: 0.9;
}

.swatch-btn.selected {
  border-color: var(--ink);
  box-shadow: inset 0 0 0 2px var(--surface);
}

.form-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.form-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 6px;
}

.pref-section + .pref-section,
.pref-divider {
  margin-top: 18px;
}

.pref-divider {
  border-top: 1px solid var(--line);
  margin-bottom: 18px;
}

.theme-cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

.theme-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  padding: 12px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--ink-secondary);
  text-align: left;
  cursor: pointer;
  transition: border-color var(--dur-fast) ease, background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.theme-card:hover {
  border-color: var(--line-strong);
  color: var(--ink);
}

.theme-card.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent-strong);
}

.theme-card-top {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.theme-card-title {
  font-size: 0.875rem;
  font-weight: 600;
}

.theme-card-hint {
  font-size: 0.75rem;
  color: var(--muted);
}

.inline-control-row {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}

.editor-pref-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
}

.seg-group {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
}

.seg-btn {
  padding: 5px 11px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--ink-secondary);
  font-size: 0.82rem;
  cursor: pointer;
  transition: border-color var(--dur-fast) ease, background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.seg-btn:hover {
  border-color: var(--line-strong);
  color: var(--ink);
}

.seg-btn.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent-strong);
  font-weight: 600;
}

.switch-row {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 32px;
}

.editor-preview {
  margin: 18px 0 0;
  padding: 14px 16px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--line);
  font-family: var(--mono);
  line-height: 1.55;
  overflow-x: auto;
  white-space: pre;
}

.editor-preview.wrap {
  white-space: pre-wrap;
  word-break: break-word;
}

.editor-preview.light {
  background: #fafafa;
  color: #18181b;
}

.editor-preview.dark {
  background: #0d1117;
  color: #e6edf3;
  border-color: #293240;
}

.security-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
  align-items: start;
}

.sessions-head {
  flex-wrap: wrap;
}

.sessions-actions {
  display: flex;
  gap: 8px;
}

.session-list {
  list-style: none;
  margin: 0;
  padding: 0;
  border: 1px solid var(--line);
  border-radius: var(--radius-sm);
  overflow: hidden;
}

.session-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 11px 14px;
  background: var(--surface);
}

.session-row + .session-row {
  border-top: 1px solid var(--line);
}

.session-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.session-pill {
  padding: 1px 7px;
  border-radius: var(--radius-sm);
  font-size: 0.72rem;
  font-weight: 600;
  background: var(--subtle);
  color: var(--ink-secondary);
  border: 1px solid var(--line);
}

.session-pill.current {
  background: var(--accent-soft);
  color: var(--accent-strong);
  border-color: var(--info-border);
}

.session-id {
  font-size: 0.8rem;
  color: var(--muted);
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
}

.session-times {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin: 0;
  font-size: 0.78rem;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.session-empty,
.session-error {
  margin: 0;
  font-size: 0.85rem;
  color: var(--muted);
}

.session-error {
  color: var(--danger);
}

@media (max-width: 1080px) {
  .security-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 900px) {
  .settings-layout {
    grid-template-columns: 1fr;
    gap: 18px;
  }

  .settings-sidebar {
    position: static;
  }

  .section-nav {
    flex-direction: row;
    overflow-x: auto;
    border-bottom: 1px solid var(--line);
    padding-bottom: 8px;
  }

  .section-tab {
    width: auto;
    white-space: nowrap;
  }
}

@media (max-width: 640px) {
  .form-grid-2,
  .theme-cards,
  .editor-pref-grid {
    grid-template-columns: 1fr;
  }
}
</style>
