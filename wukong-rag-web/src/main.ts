import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'

import App from './App.vue'
import router from './router'
import http, { onUnauthorized } from './api/http'
import '@/assets/styles/index.scss'

// 登录态失效（401）：http 拦截器清完本地缓存后回调这里，带着原地址跳登录页
onUnauthorized(() => {
  const finish = () => {
    const current = router.currentRoute.value
    if (current.path === '/login') return
    const redirect = current.fullPath && current.fullPath !== '/' ? current.fullPath : undefined
    void router.replace({ path: '/login', query: redirect ? { redirect } : {} })
  }
  // 首次加载时路由可能还没 ready，等它就绪再跳
  void router.isReady().then(finish, finish)
})

const app = createApp(App)

// 状态管理
app.use(createPinia())

// 路由
app.use(router)

// Element Plus（中文语言包）
app.use(ElementPlus, { locale: zhCn })

// axios 实例挂到全局，模板内可用 $http
app.config.globalProperties.$http = http

app.mount('#app')
