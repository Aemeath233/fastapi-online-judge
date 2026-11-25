<script setup lang="ts">
import { ElMessage } from 'element-plus'
import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useRouter } from 'vue-router'

import { ApiError } from '@/api/http'
import { importProblemPackage } from '@/api/problems'
import { useAuthStore } from '@/stores/auth'

const open = defineModel<boolean>({ required: true })
const router = useRouter()
const auth = useAuthStore()
const file = shallowRef<File | null>(null)
const pending = ref(false)
const error = ref('')
const details = ref<Array<{ message: string; path?: string }>>([])
let generation = 0

watch(open, () => {
  generation += 1
  file.value = null
  pending.value = false
  error.value = ''
  details.value = []
}, { flush: 'sync' })
onBeforeUnmount(() => { generation += 1 })

function choose(event: Event) {
  const input = event.target as HTMLInputElement
  file.value = input.files?.[0] ?? null
  error.value = ''
  details.value = []
}

async function submit() {
  if (!file.value || pending.value || !auth.isAdmin) return
  const archive = file.value
  const scope = generation
  const actor = auth.user?.id
  const session = auth.sessionGeneration
  const current = () =>
    generation === scope && open.value && auth.isAdmin && auth.user?.id === actor &&
    auth.sessionGeneration === session
  error.value = ''
  details.value = []
  pending.value = true
  try {
    const result = await auth.write((csrf) => current()
      ? importProblemPackage(archive, csrf, { notifyUnauthorized: current })
      : Promise.resolve(null))
    if (!current() || !result) return
    open.value = false
    ElMessage.success(`已导入 ${result.report.case_count} 个测试点，草稿已创建`)
    await router.push({ name: 'admin-problem-detail', params: { id: result.problem.id } })
  } catch (cause) {
    if (!current()) return
    error.value = cause instanceof ApiError ? cause.message : '网络错误，请稍后重试。'
    if (cause instanceof ApiError) {
      const report = cause.details as { errors?: Array<{ message: string; path?: string }> } | null
      details.value = report?.errors?.slice(0, 12) ?? []
    }
  } finally {
    if (scope === generation) pending.value = false
  }
}
</script>

<template>
  <el-dialog
    v-model="open"
    title="导入整题 ZIP"
    width="min(520px, calc(100% - 32px))"
    destroy-on-close
    :show-close="!pending"
    :close-on-click-modal="!pending"
    :close-on-press-escape="!pending"
  >
    <p class="description">导入后创建私有草稿。检查题面、样例和测试点后，可在详情页发布。</p>
    <p class="description">
      ZIP 根放置 <code>problem.json</code>、<code>statement.md</code> 和 <code>tests/</code>。
    </p>
    <a href="/examples/problem-package-v1.zip" download>下载示例 ZIP</a>
    <form class="import-form" @submit.prevent="submit">
      <label for="problem-import-zip">选择题目 ZIP</label>
      <input id="problem-import-zip" type="file" accept=".zip,application/zip" :disabled="pending" @change="choose" />
      <div v-if="error" class="import-error" role="alert">
        <p>{{ error }}</p>
        <ul v-if="details.length">
          <li v-for="(issue, index) in details" :key="index">
            <code v-if="issue.path">{{ issue.path }} </code>{{ issue.message }}
          </li>
        </ul>
      </div>
      <div class="actions">
        <el-button :disabled="pending" @click="open = false">取消</el-button>
        <el-button type="primary" native-type="submit" :loading="pending" :disabled="!file || pending">
          导入草稿
        </el-button>
      </div>
    </form>
  </el-dialog>
</template>

<style scoped>
.description {
  margin: 0 0 8px;
  color: var(--muted);
}

.import-form {
  margin-top: 18px;
  display: grid;
  gap: 8px;
}

.import-form input {
  width: 100%;
}

.import-error {
  color: var(--danger);
  overflow-wrap: anywhere;
}

.import-error p {
  margin: 0;
}

.actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}
</style>
