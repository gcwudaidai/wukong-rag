import { createRouter, createWebHistory } from 'vue-router'
import type { RouteRecordRaw } from 'vue-router'

import { isAuthenticated, readCurrentUser } from '@/api/auth'
import AppRootShell from '@/layouts/AppRootShell.vue'

const routes: RouteRecordRaw[] = [
  {
    // 登录页：不套全局布局，整页左右分栏
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { title: '登录', public: true },
  },
  {
    // 注册页：与登录页共用左右分栏外壳
    path: '/register',
    name: 'register',
    component: () => import('@/views/RegisterView.vue'),
    meta: { title: '注册', public: true },
  },
  {
    // 全局布局：aside + header + main
    path: '/',
    component: AppRootShell,
    // 根路径重定向到知识库
    redirect: '/docs',
    children: [
      {
        path: 'kb',
        name: 'kb',
        component: () => import('@/views/KnowledgeBaseView.vue'),
        meta: { title: '知识入库' },
      },
      {
        path: 'docs',
        name: 'docs',
        component: () => import('@/views/DocumentManagementView.vue'),
        // 顶栏标题 & document.title 都取这个值；页面内的 h1 也是「知识库」
        meta: { title: '知识库' },
      },
      {
        // 资料管理 → 文件夹详情（按需求使用 /kb/f/:folderId 前缀）
        path: 'kb/f/:folderId',
        name: 'folder-detail',
        component: () => import('@/views/FolderDetailView.vue'),
        meta: { title: '文件夹详情' },
      },
      {
        // 文件夹 → 文档详情
        path: 'kb/f/:folderId/d/:docId',
        name: 'file-detail',
        component: () => import('@/views/FileDetailView.vue'),
        meta: { title: '文档详情' },
      },
      {
        path: 'chat',
        name: 'chat',
        component: () => import('@/views/ChatView.vue'),
        meta: { title: '智能助手' },
      },
      {
        path: 'orders',
        name: 'orders',
        component: () => import('@/views/OrdersView.vue'),
        meta: { title: '工单中心' },
      },
      {
        path: 'legal',
        name: 'legal',
        component: () => import('@/views/LegalView.vue'),
        meta: { title: '法务审查' },
      },
      {
        path: 'eval',
        name: 'eval',
        component: () => import('@/views/EvalView.vue'),
        meta: { title: '问答评测' },
      },
      {
        path: 'intent',
        name: 'intent',
        component: () => import('@/views/IntentView.vue'),
        meta: { title: '意图路由' },
      },
      {
        path: 'audit',
        name: 'audit',
        component: () => import('@/views/AuditView.vue'),
        meta: { title: '审计日志' },
      },
      {
        path: 'admin/users',
        name: 'admin-users',
        component: () => import('@/views/UserManagementView.vue'),
        meta: { title: '用户管理', adminOnly: true },
      },
    ],
  },
  {
    // 兜底：未知路径回到知识库
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    redirect: '/kb',
  },
]

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.afterEach((to) => {
  const title = to.meta.title as string | undefined
  document.title = title ? `${title} · wukong-rag-web` : 'wukong-rag-web'
})

/**
 * 登录守卫：
 * - 未登录访问任何业务页 → 跳 /login 并带上 redirect（登录成功后原路返回）；
 * - 已登录再进 /login 或 /register → 直接送回 redirect 或知识库，避免二次登录/重复注册。
 */
router.beforeEach((to) => {
  const logged = isAuthenticated()
  const redirectOf = (): string => {
    const redirect = typeof to.query.redirect === 'string' ? to.query.redirect : '/kb'
    return redirect.startsWith('/') ? redirect : '/kb'
  }

  // meta.public 的页面（登录、注册）未登录时放行
  if (to.meta.public) {
    return logged ? redirectOf() : true
  }

  if (!logged) {
    return { path: '/login', query: to.fullPath === '/' ? {} : { redirect: to.fullPath } }
  }

  if (to.meta.adminOnly && !(readCurrentUser()?.roles ?? []).includes('admin')) {
    return { path: '/docs' }
  }

  return true
})

export default router
