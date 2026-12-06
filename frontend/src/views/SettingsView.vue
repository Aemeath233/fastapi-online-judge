<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import EmailSettings from '@/components/EmailSettings.vue'
import OjIcon from '@/components/OjIcon.vue'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

const profile = reactive({ nickname: store.user?.nickname ?? '' })
const savingProfile = ref(false)

const password = reactive({ current: '', next: '', confirm: '' })
const savingPassword = ref(false)
let disposed = false

watch([() => store.sessionGeneration, () => store.user?.id], () => {
  profile.nickname = store.user?.nickname ?? ''
  Object.assign(password, { current: '', next: '', confirm: '' })
  savingProfile.value = false
  savingPassword.value = false
})

async function saveProfile() {
  if (savingProfile.value) return
  if (!profile.nickname) {
    ElMessage.warning('昵称不能为空')
    return
  }
  const generation = store.sessionGeneration
  const owns = () => !disposed && store.sessionGeneration === generation
  savingProfile.value = true
  try {
    const updated = await store.updateNickname(profile.nickname)
    if (!updated || !owns()) return
    ElMessage.success('昵称已更新')
  } catch (error) {
    if (!owns()) return
    ElMessage.error(error instanceof ApiError ? error.message : '网络错误')
  } finally {
    if (owns()) savingProfile.value = false
  }
}

async function savePassword() {
  if (savingPassword.value) return
  if (password.next.length < 8) {
    ElMessage.warning('新密码至少 8 位')
    return
  }
  if (password.next !== password.confirm) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  const generation = store.sessionGeneration
  savingPassword.value = true
  try {
    const changed = await store.changePassword(password.current, password.next)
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

onBeforeUnmount(() => {
  disposed = true
})
</script>

<template>
  <div class="settings">
    <header class="page-head oj-stagger" style="--stagger: 0">
      <div class="head-title">
        <span class="head-icon" aria-hidden="true">
          <OjIcon name="settings" :size="20" />
        </span>
        <div>
          <h1 class="page-title">个人设置</h1>
          <p>管理昵称、登录密码与账号安全邮箱。</p>
        </div>
      </div>
    </header>

    <el-card class="card oj-stagger" style="--stagger: 1">
      <template #header>
        <span class="card-title"><OjIcon name="user" :size="15" /><span>资料</span></span>
      </template>
      <el-form label-position="top" @submit.prevent="saveProfile">
        <el-form-item label="用户名（不可修改）">
          <el-input :model-value="store.user?.username" disabled />
        </el-form-item>
        <el-form-item label="昵称">
          <el-input v-model="profile.nickname" maxlength="32" />
        </el-form-item>
        <el-button
          type="primary"
          native-type="submit"
          :loading="savingProfile"
          :disabled="savingProfile"
        >
          保存资料
        </el-button>
      </el-form>
    </el-card>

    <el-card class="card oj-stagger" style="--stagger: 2">
      <template #header>
        <span class="card-title"><OjIcon name="shield" :size="15" /><span>修改密码（修改后所有设备需重新登录）</span></span>
      </template>
      <el-form label-position="top" @submit.prevent="savePassword">
        <el-form-item label="当前密码">
          <el-input v-model="password.current" type="password" show-password />
        </el-form-item>
        <el-form-item label="新密码（至少 8 位）">
          <el-input v-model="password.next" type="password" show-password />
        </el-form-item>
        <el-form-item label="确认新密码">
          <el-input v-model="password.confirm" type="password" show-password />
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
    <EmailSettings class="card oj-stagger" style="--stagger: 3" />
  </div>
</template>

<style scoped>
.settings {
  max-width: 600px;
  margin: 0 auto;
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

.card-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
}

.card {
  margin-bottom: 20px;
  box-shadow: var(--shadow-sm);
}
</style>
