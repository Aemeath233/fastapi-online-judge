<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'

const props = withDefaults(
  defineProps<{
    value?: number | null
    placeholder?: string
    duration?: number
  }>(),
  { value: null, placeholder: '—', duration: 540 },
)

const display = ref<string>(props.value !== null && props.value !== undefined && Number.isFinite(props.value)
  ? String(Math.round(props.value))
  : props.placeholder)

let rafId: number | null = null
let currentNumber = props.value ?? 0

function stopRaf(): void {
  if (rafId !== null && typeof window !== 'undefined' && typeof window.cancelAnimationFrame === 'function') {
    window.cancelAnimationFrame(rafId)
  }
  rafId = null
}

function easeOutExpo(t: number): number {
  return t >= 1 ? 1 : 1 - Math.pow(2, -10 * t)
}

watch(
  () => props.value,
  (next) => {
    stopRaf()
    if (next === null || next === undefined || !Number.isFinite(next)) {
      currentNumber = 0
      display.value = props.placeholder
      return
    }
    const target = Math.round(next)
    const reduced =
      typeof window === 'undefined' ||
      typeof window.requestAnimationFrame !== 'function' ||
      window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
    if (reduced || currentNumber === target) {
      currentNumber = target
      display.value = String(target)
      return
    }

    const from = currentNumber
    const started = performance.now()
    const step = (now: number) => {
      const elapsed = now - started
      const progress = Math.min(1, elapsed / props.duration)
      const value = Math.round(from + (target - from) * easeOutExpo(progress))
      currentNumber = value
      display.value = String(value)
      if (progress < 1) {
        rafId = window.requestAnimationFrame(step)
      } else {
        rafId = null
        currentNumber = target
        display.value = String(target)
      }
    }
    rafId = window.requestAnimationFrame(step)
  },
  { immediate: true },
)

onBeforeUnmount(stopRaf)
</script>

<template>
  <span class="animated-number">{{ display }}</span>
</template>

<style scoped>
.animated-number {
  font-variant-numeric: tabular-nums;
}
</style>
