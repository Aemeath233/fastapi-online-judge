<script setup lang="ts">
withDefaults(
  defineProps<{
    label: string
    rows?: number
    variant?: 'lines' | 'cards' | 'table'
  }>(),
  { rows: 3, variant: 'lines' },
)
</script>

<template>
  <div class="loading-skeleton" :class="`is-${variant}`" role="status" :aria-label="label">
    <template v-if="variant === 'cards'">
      <div v-for="number in rows" :key="number" class="skeleton-card" aria-hidden="true">
        <span class="skeleton-line is-short" />
        <span class="skeleton-line is-tall" />
      </div>
    </template>
    <template v-else-if="variant === 'table'">
      <div v-for="number in rows" :key="number" class="skeleton-row" aria-hidden="true">
        <span class="skeleton-line is-badge" />
        <span class="skeleton-line is-wide" />
        <span class="skeleton-line is-pill" />
        <span class="skeleton-line is-short" />
      </div>
    </template>
    <template v-else>
      <span v-for="number in rows" :key="number" class="skeleton-line" aria-hidden="true" />
    </template>
  </div>
</template>

<style scoped>
.loading-skeleton {
  display: grid;
  gap: 12px;
  padding: 20px;
}

.loading-skeleton.is-cards {
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
}

.skeleton-card {
  display: grid;
  gap: 10px;
  padding: 14px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--line);
  background: var(--subtle);
}

.skeleton-row {
  display: grid;
  grid-template-columns: 48px minmax(0, 1fr) 72px 54px;
  align-items: center;
  gap: 14px;
  padding: 6px 0;
}

.skeleton-line {
  display: block;
  width: 88%;
  height: 0.85rem;
  border-radius: 999px;
  background: linear-gradient(
    90deg,
    var(--subtle) 0%,
    var(--subtle-hover) 45%,
    var(--subtle) 90%
  );
  background-size: 200% 100%;
  animation: oj-shimmer 1.5s linear infinite;
}

.loading-skeleton.is-lines .skeleton-line:nth-child(3n + 1) {
  width: 62%;
}

.loading-skeleton.is-lines .skeleton-line:nth-child(3n + 2) {
  width: 78%;
}

.skeleton-line.is-short {
  width: 48%;
}

.skeleton-line.is-tall {
  width: 72%;
  height: 1.4rem;
}

.skeleton-line.is-badge {
  width: 100%;
  height: 1rem;
}

.skeleton-line.is-wide {
  width: 75%;
}

.skeleton-line.is-pill {
  width: 100%;
  height: 1.35rem;
}

@media (prefers-reduced-motion: reduce) {
  .skeleton-line {
    animation: none;
  }
}
</style>
