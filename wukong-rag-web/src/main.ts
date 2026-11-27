import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'

import App from './App.vue'
import router from './router'
import http from './api/http'
import '@/assets/styles/index.scss'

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
