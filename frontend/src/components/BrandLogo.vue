<script setup lang="ts">
withDefaults(
  defineProps<{
    size?: number
  }>(),
  { size: 26 },
)
</script>

<template>
  <svg
    class="brand-logo"
    :width="size"
    :height="size"
    viewBox="0 0 28 28"
    fill="none"
    aria-hidden="true"
  >
    <path
      d="M8.5 2.5H19.5L25.5 8.5V19.5L19.5 25.5H8.5L2.5 19.5V8.5Z"
      fill="var(--btn-primary-bg, #1e4e79)"
      stroke="rgba(255, 255, 255, 0.16)"
      stroke-width="1"
    />
    <path
      d="M7.8 10.6L11.5 14L7.8 17.4"
      stroke="rgba(255, 255, 255, 0.78)"
      stroke-width="2.1"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
    <path
      d="M13.5 15L16.2 17.7L20.8 11.2"
      stroke="#ffffff"
      stroke-width="2.2"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
  </svg>
</template>

<style scoped>
.brand-logo {
  display: block;
  flex-shrink: 0;
}
</style>
