<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { useAuthStore } from '@/stores/auth'

const store = useAuthStore()
const router = useRouter()

const profile = reactive({ nickname: store.user?.nickname ?? '' })
const savingProfile = ref(false)

const password = reactive({ current: '', next: '', confirm: '' })
const savingPassword = ref(false)

async function saveProfile() {
  if (!profile.nickname) {
    ElMessage.warning('昵称不能为空')
    return
  }
  savingProfile.value = true
  try {
    await store.updateNickname(profile.nickname)
    ElMessage.success('昵称已更新')
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '网络错误')
  } finally {
    savingProfile.value = false
  }
}

async function savePassword() {
  if (password.next.length < 8) {
    ElMessage.warning('新密码至少 8 位')
    return
  }
  if (password.next !== password.confirm) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  savingPassword.value = true
  try {
    await store.changePassword(password.current, password.next)
    ElMessage.success('密码已修改，请重新登录')
    await router.push({ name: 'login' })
  } catch (error) {
    ElMessage.error(error instanceof ApiError ? error.message : '网络错误')
  } finally {
    savingPassword.value = false
  }
}
</script>

<template>
  <div class="settings">
    <h2>个人设置</h2>

    <el-card class="card">
      <template #header>资料</template>
      <el-form label-position="top" @submit.prevent="saveProfile">
        <el-form-item label="用户名（不可修改）">
          <el-input :model-value="store.user?.username" disabled />
        </el-form-item>
        <el-form-item label="昵称">
          <el-input v-model="profile.nickname" maxlength="32" />
        </el-form-item>
        <el-button type="primary" :loading="savingProfile" @click="saveProfile">
          保存资料
        </el-button>
      </el-form>
    </el-card>

    <el-card class="card">
      <template #header>修改密码（修改后所有设备需重新登录）</template>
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
        <el-button type="primary" :loading="savingPassword" @click="savePassword">
          修改密码
        </el-button>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.settings {
  max-width: 560px;
  margin: 0 auto;
}

.settings h2 {
  font-size: 22px;
}

.card {
  margin-bottom: 20px;
}
</style>
