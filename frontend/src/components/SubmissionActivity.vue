<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue'

import { getMySubmissionActivity, type SubmissionActivityResponse } from '@/api/users'
import AnimatedNumber from '@/components/AnimatedNumber.vue'
import LoadingSkeleton from '@/components/LoadingSkeleton.vue'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const activity = shallowRef<SubmissionActivityResponse | null>(null)
const loading = ref(false)
const failed = ref(false)
const scroller = ref<HTMLDivElement | null>(null)
const activeIndex = ref(0)
const hoverIndex = ref<number | null>(null)
let request: AbortController | undefined

const dayMs = 86_400_000
const dateLabel = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'long', timeZone: 'UTC' })
const weekdays = ['', '周一', '', '周三', '', '周五', '', '']
const levels = [
  { level: 0, label: '0 次' },
  { level: 1, label: '1–2 次' },
  { level: 2, label: '3–5 次' },
  { level: 3, label: '6–9 次' },
  { level: 4, label: '10 次及以上' },
]

const calendar = computed(() => {
  const data = activity.value
  if (!data) return null
  const start = Date.parse(data.start_date)
  const stop = Date.parse(data.end_date)
  const weekday = (new Date(start).getUTCDay() + 6) % 7
  const counts = new Map(data.days.map((day) => [day.date, day.submissions]))
  const days = Array.from({ length: (stop - start) / dayMs + 1 }, (_, index) => {
    const date = new Date(start + index * dayMs)
    const key = date.toISOString().slice(0, 10)
    const count = counts.get(key) ?? 0
    const position = weekday + index
    return {
      key,
      row: position % 7 + 2,
      column: Math.floor(position / 7) + 2,
      month: date.getUTCDate() === 1 ? `${date.getUTCMonth() + 1}月` : null,
      label: `${dateLabel.format(date)} · ${count} 次提交`,
      level: count === 0 ? 0 : count < 3 ? 1 : count < 6 ? 2 : count < 10 ? 3 : 4,
    }
  })
  return {
    days,
    months: days.filter((day) => day.month),
    weeks: Math.ceil((weekday + days.length) / 7),
    total: data.days.reduce((sum, day) => sum + day.submissions, 0),
  }
})

async function load() {
  request?.abort()
  activity.value = null
  failed.value = false
  loading.value = false
  hoverIndex.value = null
  const userId = auth.user?.id
  const generation = auth.sessionGeneration
  if (!userId) return

  const controller = new AbortController()
  request = controller
  const current = () =>
    !controller.signal.aborted && auth.user?.id === userId && auth.sessionGeneration === generation
  loading.value = true
  try {
    const result = await getMySubmissionActivity({
      signal: controller.signal,
      notifyUnauthorized: current,
    })
    if (current()) {
      activity.value = result
      activeIndex.value = (calendar.value?.days.length ?? 1) - 1
    }
  } catch {
    if (current()) failed.value = true
  } finally {
    if (current()) loading.value = false
  }
  await nextTick()
  if (current() && scroller.value) scroller.value.scrollLeft = scroller.value.scrollWidth
}

function moveCursor(event: KeyboardEvent) {
  if (!calendar.value || !(event.target instanceof HTMLButtonElement)) return
  const steps: Record<string, number> = { ArrowLeft: -7, ArrowRight: 7, ArrowUp: -1, ArrowDown: 1 }
  const last = calendar.value.days.length - 1
  let next: number
  if (event.key === 'Home') next = 0
  else if (event.key === 'End') next = last
  else if (event.key in steps) next = activeIndex.value + steps[event.key]!
  else return
  event.preventDefault()
  next = Math.max(0, Math.min(next, last))
  scroller.value?.querySelector<HTMLButtonElement>(`[data-index="${next}"]`)?.focus()
}

watch([() => auth.user?.id, () => auth.sessionGeneration], load, { immediate: true })
onBeforeUnmount(() => request?.abort())
</script>

<template>
  <section class="activity" aria-labelledby="submission-activity-title">
    <header class="activity-head">
      <h2 id="submission-activity-title">提交日历</h2>
      <p v-if="calendar && activity" class="totals">
        最近 365 天 · <strong><AnimatedNumber :value="calendar.total" /></strong> 次提交 ·
        <strong><AnimatedNumber :value="activity.days.length" /></strong> 天有提交
      </p>
    </header>
    <LoadingSkeleton v-if="loading" label="正在读取提交记录…" :rows="2" />
    <div v-else-if="failed" class="activity-head state" role="status">
      <p>提交记录暂时加载失败。</p>
      <el-button size="small" @click="load">重试</el-button>
    </div>
    <template v-else-if="calendar">
      <div ref="scroller" class="scroller" @mouseleave="hoverIndex = null">
        <div
          class="calendar"
          :style="{ '--weeks': calendar.weeks }"
          role="group"
          aria-label="每日提交次数（UTC+8），方向键浏览"
          @keydown="moveCursor"
        >
          <span
            v-for="(weekday, index) in weekdays"
            :key="index"
            class="weekday"
            :style="{ gridRow: index + 1 }"
            aria-hidden="true"
          >{{ weekday }}</span>
          <span
            v-for="day in calendar.months"
            :key="day.key"
            class="month"
            :style="{ gridColumn: day.column }"
            aria-hidden="true"
          >{{ day.month }}</span>
          <button
            v-for="(day, index) in calendar.days"
            :key="day.key"
            type="button"
            class="dot"
            :style="{ gridRow: day.row, gridColumn: day.column }"
            :data-level="day.level"
            :data-index="index"
            :tabindex="activeIndex === index ? 0 : -1"
            :aria-label="day.label"
            :aria-pressed="activeIndex === index"
            @focus="activeIndex = index; hoverIndex = null"
            @click="activeIndex = index"
            @mouseenter="hoverIndex = index"
          />
        </div>
      </div>
      <div class="activity-foot">
        <p aria-live="polite">{{ calendar.days[hoverIndex ?? activeIndex]?.label }}</p>
        <div class="legend" title="颜色越深，提交越多">
          <span>少</span>
          <span
            v-for="entry in levels"
            :key="entry.level"
            class="legend-dot"
            :data-level="entry.level"
            :title="entry.label"
          />
          <span>多</span>
        </div>
      </div>
    </template>
  </section>
</template>

<style scoped>
.activity {
  padding: 18px 20px;
  border: 1px solid var(--line);
  border-radius: var(--radius);
  background: var(--surface);
  box-shadow: var(--shadow-card);
  min-width: 0;
}

.activity-head,
.activity-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
}

.activity-head h2 {
  margin: 0;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--ink);
}

.totals,
.activity-foot,
.state {
  margin: 0;
  color: var(--muted);
  font-size: 0.8rem;
}

.state {
  margin-top: 12px;
}

.totals strong {
  color: var(--ink);
  font-weight: 600;
  font-family: var(--mono);
  font-variant-numeric: tabular-nums;
}

.scroller {
  margin-top: 14px;
  overflow-x: auto;
  scrollbar-width: thin;
}

.calendar {
  --day-width: 15px;
  --day-height: 18px;
  display: grid;
  min-width: calc(37px + var(--weeks) * var(--day-width));
  grid-template-columns: 34px repeat(var(--weeks), minmax(var(--day-width), 1fr));
  grid-template-rows: 22px repeat(7, var(--day-height));
  align-items: stretch;
  padding: 0 3px 4px 0;
}

.weekday,
.month {
  font-size: 12px;
  color: var(--muted);
  white-space: nowrap;
}

.weekday {
  position: sticky;
  left: 0;
  z-index: 1;
  grid-column: 1;
  align-content: center;
  background: var(--surface);
}

.month {
  grid-row: 1;
  padding-left: 2px;
}

.dot {
  display: grid;
  place-items: center;
  padding: 0;
  border: 0;
  background: transparent;
  border-radius: 4px;
  cursor: pointer;
}

.dot::before,
.legend-dot {
  background: var(--day-color, var(--heat-0));
}

.dot::before {
  width: min(13px, calc(100% - 4px));
  aspect-ratio: 1;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px var(--heat-ring);
  content: '';
  transition: transform var(--dur-fast) var(--ease-spring), outline-color var(--dur-fast) ease;
}

[data-level='0'] { --day-color: var(--heat-0); }
[data-level='1'] { --day-color: var(--heat-1); }
[data-level='2'] { --day-color: var(--heat-2); }
[data-level='3'] { --day-color: var(--heat-3); }
[data-level='4'] { --day-color: var(--heat-4); }

.dot:hover::before {
  transform: scale(1.18);
  outline: 1.5px solid var(--accent);
  outline-offset: 1px;
}

.dot:focus-visible {
  outline: none;
}

.dot:focus-visible::before {
  outline: 2px solid var(--accent);
  outline-offset: 1px;
}

.activity-foot {
  margin-top: 10px;
}

.activity-foot p {
  margin: 0;
  font-size: 12.5px;
  font-variant-numeric: tabular-nums;
}

.legend {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
}

.legend-dot {
  height: 10px;
  width: 10px;
  border-radius: 2.5px;
  box-shadow: inset 0 0 0 1px var(--heat-ring);
}

@media (max-width: 600px) {
  .calendar {
    --day-width: 24px;
    --day-height: 24px;
  }
}
</style>
