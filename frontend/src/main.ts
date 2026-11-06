import { createPinia } from 'pinia'
import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'

import App from './App.vue'
import { setUnauthorizedHandler } from './api/http'
import router from './router'
import { useAuthStore } from './stores/auth'

const pinia = createPinia()
const app = createApp(App)
app.use(pinia)
app.use(router)
app.use(ElementPlus, { locale: zhCn })

// 401：清空登录态（是否跳转由路由守卫与页面处理）
setUnauthorizedHandler(() => {
  const store = useAuthStore(pinia)
  store.user = null
  store.csrfToken = null
})

app.mount('#app')
