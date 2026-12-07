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
const sections: Array<{ key: SettingsSection; label: string; icon: OjIconName; desc: string }> = [
  { key: 'profile', label: '基本资料', icon: 'user', desc: '昵称、简介、学校组织与头像配色' },
  { key: 'preferences', label: '外观与编程偏好', icon: 'sliders', desc: '主题配色、默认语言与代码编辑器' },
  { key: 'security', label: '账号与安全', icon: 'shield', desc: '密码、安全邮箱与活跃登录会话' },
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
  { value: 'system', label: '跟随系统', hint: '自动适配操作系统深浅色', icon: 'monitor' },
  { value: 'light', label: '清新浅色', hint: '高对比日间阅读体验', icon: 'sun' },
  { value: 'dark', label: '柔和暗色', hint: '夜间低眩光护眼配色', icon: 'moon' },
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
    `${indent}if (cin >> a >> b) cout << a + b << "\\n"; // 长注释会在开启自动换行时自然折行，无需左右拖动`,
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

function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? value : d.toLocaleString('zh-CN', { hour12: false })
}

function formatDateOnly(value: string | null | undefined): string {
  if (!value) return '—'
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString('zh-CN')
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
      <div class="head-title">
        <span class="head-icon" aria-hidden="true">
          <OjIcon name="settings" :size="20" />
        </span>
        <div>
          <h1 class="page-title">个人设置</h1>
          <p>统一管理个人资料、外观与编程偏好、密码与活跃会话。</p>
        </div>
      </div>
    </header>

    <div class="settings-layout">
      <aside class="settings-sidebar">
        <el-card shadow="never" class="account-card oj-stagger" style="--stagger: 1">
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
              <dd>#{{ store.user?.id ?? '—' }}</dd>
            </div>
            <div>
              <dt>注册日期</dt>
              <dd>{{ formatDateOnly(store.user?.created_at) }}</dd>
            </div>
            <div v-if="store.user?.organization">
              <dt>学校 / 组织</dt>
              <dd>{{ store.user.organization }}</dd>
            </div>
          </dl>

          <router-link class="oj-button profile-link" :to="{ name: 'my-profile' }">
            <span>查看个人主页</span>
            <OjIcon name="arrow-up-right" :size="14" />
          </router-link>
        </el-card>

        <nav class="section-nav oj-stagger" style="--stagger: 2" role="tablist" aria-label="设置分组">
          <button
            v-for="item in sections"
            :key="item.key"
            type="button"
            role="tab"
            class="section-tab"
            :class="{ active: activeSection === item.key }"
            :aria-selected="activeSection === item.key"
            @click="activeSection = item.key"
          >
            <OjIcon :name="item.icon" :size="16" />
            <span class="section-tab-text">
              <span class="section-tab-title">{{ item.label }}</span>
              <span class="section-tab-desc">{{ item.desc }}</span>
            </span>
          </button>
        </nav>
      </aside>

      <main class="settings-main">
        <!-- 基本资料 -->
        <section v-show="activeSection === 'profile'" role="tabpanel" aria-label="基本资料" class="panel-stack">
          <el-card shadow="never" class="card oj-stagger" style="--stagger: 1">
            <template #header>
              <span class="card-title"><OjIcon name="user" :size="16" /><span>基本资料与展示名片</span></span>
            </template>

            <div class="avatar-picker-block">
              <span class="field-label">头像背景配色</span>
              <div class="swatch-row" role="radiogroup" aria-label="头像背景配色">
                <button
                  v-for="preset in AVATAR_PRESETS"
                  :key="preset.key"
                  type="button"
                  class="swatch-btn"
                  :class="{ selected: profileAvatarColor === preset.key }"
                  :style="{ background: preset.gradient }"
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
                  <el-input v-model="profileNickname" maxlength="32" placeholder="展示名称" />
                </el-form-item>
                <el-form-item label="学校 / 组织">
                  <el-input
                    v-model="profileOrg"
                    maxlength="64"
                    clearable
                    placeholder="如：某某大学 / 算法集训队"
                  />
                </el-form-item>
                <el-form-item label="个人主页 / GitHub 链接">
                  <el-input
                    v-model="profileWebsite"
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
          </el-card>
        </section>

        <!-- 外观与编程偏好 -->
        <section v-show="activeSection === 'preferences'" role="tabpanel" aria-label="外观与编程偏好" class="panel-stack">
          <el-card shadow="never" class="card oj-stagger" style="--stagger: 1">
            <template #header>
              <span class="card-title"><OjIcon name="sun" :size="16" /><span>站点外观与默认语言</span></span>
            </template>

            <div class="pref-section">
              <span class="field-label">界面主题</span>
              <div class="theme-cards" role="radiogroup" aria-label="界面主题">
                <button
                  v-for="opt in themeOptions"
                  :key="opt.value"
                  type="button"
                  class="theme-card"
                  :class="{ active: siteTheme === opt.value }"
                  :aria-pressed="siteTheme === opt.value"
                  @click="setTheme(opt.value)"
                >
                  <OjIcon :name="opt.icon" :size="18" />
                  <span class="theme-card-title">{{ opt.label }}</span>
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
          </el-card>

          <el-card shadow="never" class="card oj-stagger" style="--stagger: 2">
            <template #header>
              <span class="card-title"><OjIcon name="code" :size="16" /><span>代码编辑器偏好（即时保存至本机）</span></span>
            </template>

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
          </el-card>
        </section>

        <!-- 账号与安全 -->
        <section v-show="activeSection === 'security'" role="tabpanel" aria-label="账号与安全" class="panel-stack">
          <div class="security-grid">
            <el-card shadow="never" class="card">
              <template #header>
                <span class="card-title"><OjIcon name="shield" :size="16" /><span>修改密码（修改后全设备重登）</span></span>
              </template>
              <el-form label-position="top" @submit.prevent="savePassword">
                <el-form-item label="当前密码">
                  <el-input v-model="currentPassword" type="password" show-password />
                </el-form-item>
                <el-form-item label="新密码（至少 8 位）">
                  <el-input v-model="nextPassword" type="password" show-password />
                </el-form-item>
                <el-form-item label="确认新密码">
                  <el-input v-model="confirmPassword" type="password" show-password />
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
            </el-card>

            <EmailSettings class="card" @bound="boundEmail = $event" />
          </div>

          <el-card shadow="never" class="card">
            <template #header>
              <div class="sessions-head">
                <span class="card-title"><OjIcon name="monitor" :size="16" /><span>活跃登录会话（{{ sessions.length }}）</span></span>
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
              </div>
            </template>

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
          </el-card>
        </section>
      </main>
    </div>
  </div>
</template>

<style scoped>
.settings-page {
  max-width: 1100px;
  margin: 0 auto;
}

.page-head {
  margin-bottom: 22px;
}

.head-title {
  display: flex;
  align-items: center;
  gap: 14px;
}

.head-icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 12px;
  background: var(--accent-soft);
  border: 1px solid var(--easy-border);
  color: var(--accent-strong);
  flex-shrink: 0;
}

.head-title p {
  margin: 4px 0 0;
  color: var(--muted);
  font-size: 0.9rem;
}

.settings-layout {
  display: grid;
  grid-template-columns: 272px minmax(0, 1fr);
  gap: 24px;
  align-items: start;
}

.settings-sidebar {
  position: sticky;
  top: 76px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.account-card :deep(.el-card__body) {
  padding: 18px;
}

.account-head {
  display: flex;
  align-items: center;
  gap: 12px;
}

.account-avatar {
  display: grid;
  place-items: center;
  width: 54px;
  height: 54px;
  border-radius: 15px;
  font-size: 1.35rem;
  font-weight: 800;
  flex-shrink: 0;
  box-shadow: 0 6px 16px var(--accent-glow);
}

.account-identity {
  min-width: 0;
}

.account-name {
  margin: 0;
  font-size: 1.02rem;
  font-weight: 700;
  color: var(--ink);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.account-username {
  margin: 2px 0 0;
  color: var(--muted);
  font-size: 0.82rem;
}

.account-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 14px;
}

.pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 600;
  background: var(--subtle);
  color: var(--ink-secondary);
  border: 1px solid var(--line);
}

.pill.admin {
  background: var(--accent-soft);
  color: var(--accent-strong);
  border-color: var(--easy-border);
}

.pill.verified {
  background: var(--accent-soft);
  color: var(--accent-strong);
  border-color: var(--easy-border);
}

.account-meta {
  display: grid;
  gap: 8px;
  margin: 14px 0 16px;
  padding: 12px 0;
  border-top: 1px solid var(--line);
  border-bottom: 1px solid var(--line);
  font-size: 0.82rem;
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

.profile-link {
  width: 100%;
  justify-content: center;
  gap: 6px;
}

.section-nav {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.section-tab {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  width: 100%;
  padding: 11px 14px;
  border-radius: var(--radius);
  border: 1px solid var(--line);
  background: var(--surface);
  color: var(--ink-secondary);
  text-align: left;
  cursor: pointer;
  transition: border-color var(--dur-fast) ease, background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.section-tab:hover {
  border-color: var(--accent);
  color: var(--ink);
}

.section-tab.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent-strong);
}

.section-tab-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.section-tab-title {
  font-size: 0.9rem;
  font-weight: 650;
}

.section-tab-desc {
  font-size: 0.76rem;
  color: var(--muted);
}

.settings-main {
  min-width: 0;
}

.panel-stack {
  display: flex;
  flex-direction: column;
  gap: 18px;
}

.card {
  box-shadow: var(--shadow-sm);
}

.card-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
}

.field-label {
  display: block;
  font-size: 0.85rem;
  font-weight: 600;
  color: var(--ink);
  margin-bottom: 8px;
}

.field-help {
  margin: 0 0 10px;
  font-size: 0.82rem;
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
  width: 34px;
  height: 34px;
  border-radius: 10px;
  border: 2px solid transparent;
  color: #ffffff;
  cursor: pointer;
  transition: transform var(--dur-fast) ease, box-shadow var(--dur-fast) ease;
}

.swatch-btn:hover {
  transform: translateY(-1px);
}

.swatch-btn.selected {
  border-color: var(--ink);
  box-shadow: 0 0 0 2px var(--surface), 0 4px 12px var(--accent-glow);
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
  gap: 12px;
}

.theme-card {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 6px;
  padding: 14px;
  border-radius: var(--radius);
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--ink-secondary);
  text-align: left;
  cursor: pointer;
  transition: border-color var(--dur-fast) ease, background-color var(--dur-fast) ease, color var(--dur-fast) ease;
}

.theme-card:hover {
  border-color: var(--accent);
}

.theme-card.active {
  background: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent-strong);
}

.theme-card-title {
  font-size: 0.9rem;
  font-weight: 650;
}

.theme-card-hint {
  font-size: 0.76rem;
  color: var(--muted);
}

.inline-control-row {
  display: flex;
  align-items: center;
  gap: 12px;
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
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--subtle);
  color: var(--ink-secondary);
  font-size: 0.84rem;
  cursor: pointer;
  transition: border-color var(--dur-fast) ease, background-color var(--dur-fast) ease, color var(--dur-fast) ease;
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
  border-radius: var(--radius);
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
  background: #f8fafc;
  color: #0f172a;
}

.editor-preview.dark {
  background: #0b1220;
  color: #e2e8f0;
  border-color: rgb(148 163 184 / 20%);
}

.security-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 18px;
  align-items: start;
}

.sessions-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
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
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.session-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 14px;
  border-radius: var(--radius);
  border: 1px solid var(--line);
  background: var(--subtle);
}

.session-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
}

.session-pill {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 0.74rem;
  font-weight: 600;
  background: var(--surface);
  color: var(--ink-secondary);
  border: 1px solid var(--line);
}

.session-pill.current {
  background: var(--accent-soft);
  color: var(--accent-strong);
  border-color: var(--easy-border);
}

.session-id {
  font-size: 0.82rem;
  color: var(--muted);
  font-family: var(--mono);
}

.session-times {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin: 0;
  font-size: 0.8rem;
  color: var(--muted);
  font-variant-numeric: tabular-nums;
}

.session-empty,
.session-error {
  margin: 0;
  font-size: 0.88rem;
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
  }

  .settings-sidebar {
    position: static;
  }

  .section-nav {
    flex-direction: row;
    overflow-x: auto;
  }

  .section-tab {
    flex: 1 0 auto;
    min-width: 150px;
  }

  .section-tab-desc {
    display: none;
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
