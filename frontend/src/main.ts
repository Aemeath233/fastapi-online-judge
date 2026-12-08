import { createPinia } from 'pinia'
import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import '@fontsource-variable/inter'
import 'misans/lib/Normal/MiSansVF.min.css'

import App from './App.vue'
import { setUnauthorizedHandler } from './api/http'
import router from './router'
import { useAuthStore } from './stores/auth'

const pinia = createPinia()
const app = createApp(App)
app.use(pinia)
app.use(router)
app.use(ElementPlus, { locale: zhCn })

// 401：仅“会话失效”错误码清空登录态（R5）——凭据错误等其它 401 不影响登录态
setUnauthorizedHandler((error) => {
  if (error.code === 'AUTH_REQUIRED' || error.code === 'SESSION_EXPIRED') {
    useAuthStore(pinia).expireSession()
  }
}, () => useAuthStore(pinia).sessionGeneration)

app.mount('#app')
