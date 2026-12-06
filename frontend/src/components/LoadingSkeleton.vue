<script setup lang="ts">
withDefaults(defineProps<{ label: string; rows?: number }>(), { rows: 3 })
</script>

<template>
  <div class="loading-skeleton" role="status" :aria-label="label">
    <span v-for="number in rows" :key="number" aria-hidden="true" />
  </div>
</template>

<style scoped>
.loading-skeleton { display: grid; gap: 12px; padding: 24px; }
.loading-skeleton span {
  border-radius: 5px;
  width: 88%;
  height: .8rem;
  background: var(--subtle);
  animation: skeleton-pulse 1.3s ease-in-out infinite alternate;
}
.loading-skeleton span:nth-child(3n + 1) { width: 65%; }
.loading-skeleton span:nth-child(3n + 2) { width: 76%; }
@keyframes skeleton-pulse { from { opacity: .5; } to { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .loading-skeleton span { animation: none; } }
</style>
