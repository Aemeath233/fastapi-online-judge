import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vitest/config'

// 单测只覆盖纯 TS 模块（store / api），无需 @vitejs/plugin-vue
export default defineConfig({
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  test: {
    environment: 'node',
    include: ['src/**/*.spec.ts'],
  },
})
